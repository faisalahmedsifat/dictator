"""Microphone device management: stable matching, fallback, and hotplug monitoring.

The preferred mic is matched by *normalized name* so it survives device index
changes, USB port changes, and serial-number suffix changes (e.g.
"Yeti USB Mic: Audio (hw:2,0)" matches "Yeti USB Mic").
"""
from __future__ import annotations

import re
import threading

import sounddevice as sd


def normalize_name(name: str) -> str:
    """Strip ALSA/PortAudio noise so names stay stable across replugs.

    Removes:
    - ALSA sub-device suffixes: ": Audio (hw:2,0)", ", device 0"
    - "default"/"sysdefault"/"front:" prefixes
    - Serial-number-ish suffixes (long digit runs)
    """
    n = name.strip().lower()
    # Strip trailing ALSA descriptors like ": USB Audio (hw:2,0)" or ": ALC294 Analog (hw:2,0)"
    n = re.sub(r":\s*.*\(\s*hw:\d+,\d+\s*\)\s*$", "", n)
    n = re.sub(r",\s*device\s*\d+$", "", n)
    # Strip leading qualifiers
    n = re.sub(r"^(sysdefault|default|front|hw):", "", n)
    # Strip serial-number-ish suffixes: "Yeti Nano-2319A", "Yeti X_98234KN"
    n = re.sub(r"[-_]\w*\d{4,}\w*$", "", n)
    return n.strip()


def list_inputs() -> list[dict]:
    """All input devices with useful fields."""
    return [
        {"index": i, "name": d["name"], "channels": d["max_input_channels"]}
        for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] > 0
    ]


def _default_input_index() -> int | None:
    try:
        return sd.default.device[0]
    except Exception:
        return None


def resolve(preferred: str | None) -> tuple[int | None, str]:
    """Resolve the preferred device to an index.

    Matching order: exact name -> normalized name -> substring.
    Returns (device_index, reason) where reason describes what was matched
    ("preferred", "fallback-default", "fallback-first", "none").
    """
    inputs = list_inputs()
    if not inputs:
        return None, "none"

    if preferred:
        # Exact name
        for d in inputs:
            if d["name"] == preferred:
                return d["index"], "preferred"

        # Normalized name
        target = normalize_name(preferred)
        for d in inputs:
            if normalize_name(d["name"]) == target:
                return d["index"], "preferred"

        # Substring (either direction)
        for d in inputs:
            if target and target in normalize_name(d["name"]):
                return d["index"], "preferred"
        for d in inputs:
            if target and normalize_name(d["name"]) in target:
                return d["index"], "preferred"

    # Fallback: system default input, else first input
    default_idx = _default_input_index()
    if default_idx is not None and default_idx >= 0:
        for d in inputs:
            if d["index"] == default_idx:
                return d["index"], "fallback-default"

    return inputs[0]["index"], "fallback-first"


class DeviceEvent:
    """Queued event when the device landscape changes."""

    def __init__(self, kind: str, device_name: str):
        self.kind = kind  # "switched" | "lost" | "restored"
        self.device_name = device_name

    def __repr__(self):
        return f"DeviceEvent({self.kind}, {self.device_name!r})"


class DeviceManager:
    """Watches for device changes and decides when to reopen the stream.

    Callbacks are invoked from the watcher thread; they should only enqueue
    work back to the main loop (never touch audio streams directly).
    """

    def __init__(self, on_event):
        self._on_event = on_event
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.current_index: int | None = None
        self.current_name: str = ""
        self.preferred: str = ""
        self.fallback_enabled: bool = True
        self.auto_switch_back: bool = True

    def update_settings(self, preferred: str, fallback_enabled: bool, auto_switch_back: bool) -> None:
        self.preferred = preferred
        self.fallback_enabled = fallback_enabled
        self.auto_switch_back = auto_switch_back

    def set_current(self, index: int | None, name: str) -> None:
        self.current_index = index
        self.current_name = name

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="device-watcher")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _run(self) -> None:
        known = {d["name"] for d in list_inputs()}
        while not self._stop_event.wait(4.0):
            try:
                inputs = list_inputs()
            except Exception as e:
                print(f"[Devices] Warning: query failed: {e}")
                continue

            names = {d["name"] for d in inputs}

            # Current device gone -> fallback
            if self.current_name and self.current_name not in names:
                idx, reason = self._pick()
                if idx is not None:
                    picked = next((d["name"] for d in inputs if d["index"] == idx), "")
                    if not self.fallback_enabled and reason.startswith("fallback"):
                        print(f"[Devices] '{self.current_name}' lost and fallback disabled; waiting for it to return")
                        self._on_event(DeviceEvent("lost", self.current_name))
                    else:
                        print(f"[Devices] '{self.current_name}' lost -> switching to '{picked}' ({reason})")
                        self._on_event(DeviceEvent("switched", picked))
                else:
                    self._on_event(DeviceEvent("lost", self.current_name))

            # Preferred device reappeared -> switch back
            elif (
                self.auto_switch_back
                and self.preferred
                and self.current_name
                and self.current_name != self.preferred
                and self._matches_preferred(names)
            ):
                idx, reason = resolve(self.preferred)
                if idx is not None:
                    picked = next((d["name"] for d in inputs if d["index"] == idx), "")
                    if picked != self.current_name:
                        print(f"[Devices] Preferred '{picked}' available -> switching back ({reason})")
                        self._on_event(DeviceEvent("switched", picked))
                    else:
                        self._on_event(DeviceEvent("restored", picked))

            known = names

    def _matches_preferred(self, names: set[str]) -> bool:
        target = normalize_name(self.preferred)
        return any(
            n == self.preferred or normalize_name(n) == target or (target and (target in normalize_name(n) or normalize_name(n) in target))
            for n in names
        )

    def _pick(self) -> tuple[int | None, str]:
        return resolve(self.preferred)
