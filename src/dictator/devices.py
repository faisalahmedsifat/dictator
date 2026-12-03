"""Cross-platform microphone device management (Linux PipeWire/PulseAudio, macOS CoreAudio, Windows WASAPI).

- Linux: uses pulsectl (PipeWire / PulseAudio) to show ONLY real physical microphones
  with live gain/mute control and zero-drop routing via source_output_move().
- Windows: uses sounddevice filtered to the preferred host API (WASAPI -> DirectSound -> MME),
  deduplicating duplicate driver entries and hiding virtual sound mappers / loopback monitors.
- macOS: uses CoreAudio via sounddevice with clean device names and bus inference.
"""
from __future__ import annotations

import os
import re
import sys
import threading
import time
from dataclasses import dataclass

import sounddevice as sd

IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"

if IS_LINUX:
    try:
        import pulsectl
    except ImportError:
        pulsectl = None
else:
    pulsectl = None


_NOISE_NAMES = {
    "sysdefault",
    "default",
    "spdif",
    "samplerate",
    "speexrate",
    "jack",
    "pipewire",
    "pulse",
    "upmix",
    "vdownmix",
    "dmix",
    "dsnoop",
    "null",
    "lavrate",
    "microsoft sound mapper - input",
    "primary sound capture driver",
}

_NOISE_SUBSTRINGS = (
    "stereo mix",
    "what u hear",
    "loopback",
    "monitor of ",
)


@dataclass(frozen=True)
class AudioDevice:
    """Represents a real physical microphone input device."""

    id: str  # Stable PulseAudio source name on Linux, or normalized device key on macOS/Windows
    name: str  # Clean human-readable display name
    backend: str  # "pulse" | "coreaudio" | "wasapi" | "alsa" | "portaudio"
    bus: str = "audio"  # "usb" | "built-in" | "bluetooth" | "audio"
    is_default: bool = False
    volume: float = 1.0  # 0.0 .. 1.5 (live on Linux Pulse/PipeWire)
    muted: bool = False
    state: str = "idle"
    index: int | None = None  # Pulse source index or sounddevice index


def normalize_name(name: str) -> str:
    """Strip driver/ALSA noise so device matching survives replugs."""
    n = name.strip().lower()
    n = re.sub(r":\s*.*\(\s*hw:\d+,\d+\s*\)\s*$", "", n)
    n = re.sub(r",\s*device\s*\d+$", "", n)
    n = re.sub(r"^(sysdefault|default|front|hw):", "", n)
    n = re.sub(r"[-_]\w*\d{4,}\w*$", "", n)
    return n.strip()


def _infer_bus(source_name: str, proplist: dict | None = None) -> str:
    props = proplist or {}
    bus = str(props.get("device.bus", "")).lower()
    low = source_name.lower()
    if any(k in low or k in bus for k in ("bluez", "bluetooth", "airpods", "hands-free", "headset")):
        return "bluetooth"
    if "usb" in bus or ".usb-" in low or "usb" in low or "webcam" in low or "yeti" in low or "rode" in low:
        return "usb"
    if any(k in low or k in bus for k in ("pci", "built-in", "internal", "macbook", "realtek", "array")):
        return "built-in"
    return "audio"


def has_pulse() -> bool:
    if pulsectl is None:
        return False
    try:
        with pulsectl.Pulse("dictator-probe") as p:
            _ = p.server_info()
        return True
    except Exception:
        return False


def pulse_server_name() -> str:
    """Return a friendly audio backend label for the current OS."""
    if IS_LINUX:
        if pulsectl is not None:
            try:
                with pulsectl.Pulse("dictator-info") as p:
                    return p.server_info().server_name
            except Exception:
                pass
        return "ALSA (Linux)"
    if IS_MACOS:
        return "CoreAudio (macOS)"
    if IS_WINDOWS:
        return "WASAPI (Windows)"
    return "PortAudio"


def _sd_default_input_index() -> int | None:
    try:
        idx = sd.default.device[0]
        return int(idx) if idx is not None and idx >= 0 else None
    except Exception:
        return None


def _preferred_hostapi_index() -> tuple[int | None, str]:
    """On Windows/macOS pick the cleanest native PortAudio host API."""
    try:
        apis = sd.query_hostapis()
    except Exception:
        return None, "portaudio"

    if IS_WINDOWS:
        for pref, tag in (("WASAPI", "wasapi"), ("Windows DirectSound", "portaudio"), ("MME", "portaudio")):
            for idx, api in enumerate(apis):
                if pref.lower() in api["name"].lower():
                    return idx, tag
    elif IS_MACOS:
        for idx, api in enumerate(apis):
            if "core audio" in api["name"].lower():
                return idx, "coreaudio"
    return None, "alsa" if IS_LINUX else "portaudio"


def list_inputs() -> list[AudioDevice]:
    """Return all real physical microphone input devices for the current OS."""
    # 1. Linux PipeWire / PulseAudio primary path
    if IS_LINUX and pulsectl is not None:
        try:
            with pulsectl.Pulse("dictator-list") as p:
                default_source = p.server_info().default_source_name
                devices: list[AudioDevice] = []
                for src in p.source_list():
                    if src.name.endswith(".monitor") or getattr(src, "monitor_of_sink_name", None):
                        continue
                    desc = (src.description or src.name).strip()
                    vol = float(src.volume.value_flat) if src.volume else 1.0
                    state_str = str(getattr(src, "state", "idle"))
                    if "=" in state_str:
                        state_str = state_str.split("=")[-1].rstrip(">")
                    devices.append(
                        AudioDevice(
                            id=src.name,
                            name=desc,
                            backend="pulse",
                            bus=_infer_bus(src.name, getattr(src, "proplist", None)),
                            is_default=(src.name == default_source),
                            volume=vol,
                            muted=bool(src.mute),
                            state=state_str,
                            index=src.index,
                        )
                    )
                devices.sort(key=lambda d: (not d.is_default, d.name.lower()))
                return devices
        except Exception as e:
            print(f"[Devices] PulseAudio query failed, falling back to PortAudio: {e}")

    # 2. macOS CoreAudio / Windows WASAPI / Linux ALSA fallback
    pref_api, backend_tag = _preferred_hostapi_index()
    default_idx = _sd_default_input_index()
    hostapi_default = None
    if pref_api is not None:
        try:
            hostapi_default = sd.query_hostapis(pref_api).get("default_input_device")
        except Exception:
            hostapi_default = None

    all_devs = sd.query_devices()
    candidates = [
        (i, d)
        for i, d in enumerate(all_devs)
        if d["max_input_channels"] > 0 and (pref_api is None or d["hostapi"] == pref_api)
    ]
    if not candidates:
        candidates = [(i, d) for i, d in enumerate(all_devs) if d["max_input_channels"] > 0]

    seen_norm: set[str] = set()
    out: list[AudioDevice] = []
    for i, d in candidates:
        name = str(d["name"]).strip()
        low = name.lower()
        if low in _NOISE_NAMES or any(sub in low for sub in _NOISE_SUBSTRINGS):
            continue
        norm = normalize_name(name)
        if norm in seen_norm:
            continue
        seen_norm.add(norm)
        is_def = (i == hostapi_default) if hostapi_default is not None and hostapi_default >= 0 else (i == default_idx)
        out.append(
            AudioDevice(
                id=f"{backend_tag}:{norm}",
                name=name,
                backend=backend_tag,
                bus=_infer_bus(name),
                is_default=is_def,
                index=i,
            )
        )
    out.sort(key=lambda d: (not d.is_default, d.name.lower()))
    return out


def resolve(
    preferred: str | None = None,
    preferred_source_name: str | None = None,
) -> tuple[AudioDevice | None, str]:
    """Resolve the best available microphone across platforms."""
    inputs = list_inputs()
    if not inputs:
        return None, "none"

    if preferred_source_name:
        for d in inputs:
            if d.id == preferred_source_name:
                return d, "preferred"

    if preferred:
        for d in inputs:
            if d.name == preferred or d.id == preferred:
                return d, "preferred"
        target = normalize_name(preferred)
        for d in inputs:
            if normalize_name(d.name) == target:
                return d, "preferred"
        if target:
            for d in inputs:
                nd = normalize_name(d.name)
                if target in nd or nd in target:
                    return d, "preferred"

    # System default (skip if muted when an unmuted alternative exists)
    default_dev = next((d for d in inputs if d.is_default), None)
    if default_dev is not None and not default_dev.muted:
        return (
            default_dev,
            "default" if not (preferred or preferred_source_name) else "fallback-default",
        )

    # Smart auto-pick: prefer unmuted external mic (USB > Bluetooth > Built-in) over a muted default
    bus_rank = {"usb": 0, "bluetooth": 1, "audio": 2, "built-in": 3}
    unmuted = [d for d in inputs if not d.muted]
    if unmuted:
        unmuted.sort(key=lambda d: (bus_rank.get(d.bus, 9), not d.is_default, d.name.lower()))
        return (
            unmuted[0],
            "auto-unmuted" if not (preferred or preferred_source_name) else "fallback-unmuted",
        )

    if default_dev is not None:
        return default_dev, "default" if not (preferred or preferred_source_name) else "fallback-default"

    return inputs[0], "first" if not (preferred or preferred_source_name) else "fallback-first"


def set_source_volume(source_id: str, volume: float) -> bool:
    if not IS_LINUX or pulsectl is None:
        return False
    vol = max(0.0, min(1.5, float(volume)))
    try:
        with pulsectl.Pulse("dictator-vol") as p:
            src = p.get_source_by_name(source_id)
            p.volume_set_all_chans(src, vol)
        return True
    except Exception as e:
        print(f"[Devices] Could not set volume on '{source_id}': {e}")
        return False


def set_source_mute(source_id: str, muted: bool) -> bool:
    if not IS_LINUX or pulsectl is None:
        return False
    try:
        with pulsectl.Pulse("dictator-mute") as p:
            src = p.get_source_by_name(source_id)
            p.mute(src, bool(muted))
        return True
    except Exception as e:
        print(f"[Devices] Could not set mute on '{source_id}': {e}")
        return False


def route_pid_stream_to_source(
    source_id: str,
    pid: int | None = None,
    retries: int = 8,
    delay: float = 0.05,
) -> bool:
    if not IS_LINUX or pulsectl is None or not source_id:
        return False
    target_pid = str(pid if pid is not None else os.getpid())
    for _ in range(retries):
        try:
            with pulsectl.Pulse("dictator-route") as p:
                target_src = p.get_source_by_name(source_id)
                outs = [
                    o
                    for o in p.source_output_list()
                    if o.proplist.get("application.process.id") == target_pid
                ]
                if outs:
                    for out in outs:
                        if out.source != target_src.index:
                            p.source_output_move(out.index, target_src.index)
                    return True
        except Exception as e:
            print(f"[Devices] Routing attempt failed: {e}")
            return False
        time.sleep(delay)
    return False


class DeviceEvent:
    def __init__(self, kind: str, device: AudioDevice | None, device_name: str = ""):
        self.kind = kind
        self.device = device
        self.device_name = device.name if device else device_name

    def __repr__(self) -> str:
        return f"DeviceEvent({self.kind}, {self.device_name!r})"


class DeviceManager:
    """Watches for microphone hotplug changes across Linux, macOS, and Windows."""

    def __init__(self, on_event):
        self._on_event = on_event
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.current_device: AudioDevice | None = None
        self.current_name: str = ""
        self.current_id: str = ""
        self.preferred: str = ""
        self.preferred_source_name: str = ""
        self.fallback_enabled: bool = True
        self.auto_switch_back: bool = True

    def update_settings(
        self,
        preferred: str,
        preferred_source_name: str = "",
        fallback_enabled: bool = True,
        auto_switch_back: bool = True,
    ) -> None:
        self.preferred = preferred
        self.preferred_source_name = preferred_source_name
        self.fallback_enabled = fallback_enabled
        self.auto_switch_back = auto_switch_back

    def set_current(self, device: AudioDevice | None) -> None:
        self.current_device = device
        self.current_name = device.name if device else ""
        self.current_id = device.id if device else ""

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="device-watcher")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _run(self) -> None:
        while not self._stop_event.wait(2.5):
            try:
                inputs = list_inputs()
            except Exception as e:
                print(f"[Devices] Warning: query failed: {e}")
                continue

            by_id = {d.id: d for d in inputs}

            if self.current_id and self.current_id not in by_id:
                picked, reason = resolve(self.preferred, self.preferred_source_name)
                if picked is not None:
                    if not self.fallback_enabled and reason.startswith("fallback"):
                        self._on_event(DeviceEvent("lost", None, self.current_name))
                    else:
                        self._on_event(DeviceEvent("switched", picked))
                else:
                    self._on_event(DeviceEvent("lost", None, self.current_name))
                continue

            if not self.preferred and not self.preferred_source_name:
                default_dev = next((d for d in inputs if d.is_default), None)
                if default_dev and self.current_id and default_dev.id != self.current_id:
                    self._on_event(DeviceEvent("switched", default_dev))
                continue

            if self.auto_switch_back and (self.preferred or self.preferred_source_name):
                picked, reason = resolve(self.preferred, self.preferred_source_name)
                if picked and reason == "preferred" and picked.id != self.current_id:
                    self._on_event(DeviceEvent("switched", picked))
