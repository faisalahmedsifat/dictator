"""Cross-platform audio capture, PipeWire/PulseAudio zero-drop routing, CoreAudio/WASAPI support, and live VU metering."""
from __future__ import annotations

import math
import queue
import threading
import time

import numpy as np
import sounddevice as sd
from scipy import signal

from . import devices as devices_mod
from .devices import AudioDevice

TARGET_RATE = 16000
BLOCK_SAMPLES = 512  # 32 ms @ 16 kHz — aligns natively with Silero VAD
BLOCK_DURATION = BLOCK_SAMPLES / TARGET_RATE

audio_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=250)
current_native_rate: int = TARGET_RATE
_sounds_enabled: bool = True

_level_lock = threading.Lock()
audio_level: float = 0.0

_LEVEL_GAIN = 7.5
_LEVEL_RELEASE = 0.86


def set_sounds_enabled(enabled: bool) -> None:
    global _sounds_enabled
    _sounds_enabled = bool(enabled)


def _update_level(chunk: np.ndarray) -> None:
    global audio_level
    rms = float(np.sqrt(np.mean(np.square(chunk, dtype=np.float32))))
    lvl = min(1.0, rms * _LEVEL_GAIN)
    with _level_lock:
        audio_level = lvl if lvl > audio_level else audio_level * _LEVEL_RELEASE


def get_audio_level() -> float:
    with _level_lock:
        return audio_level


def reset_audio_level() -> None:
    global audio_level
    with _level_lock:
        audio_level = 0.0


def clear_queue() -> None:
    with audio_queue.mutex:
        audio_queue.queue.clear()


def _has_sd_device(name: str) -> bool:
    try:
        for d in sd.query_devices():
            if d["name"] == name and d["max_input_channels"] > 0:
                return True
    except Exception:
        pass
    return False


def _pick_capture_rate(sd_device: str | int | None) -> int:
    """Prefer 16 kHz natively when supported by the OS audio driver, else default samplerate."""
    try:
        sd.check_input_settings(device=sd_device, channels=1, samplerate=TARGET_RATE, dtype="float32")
        return TARGET_RATE
    except Exception:
        pass
    try:
        if sd_device is not None:
            info = sd.query_devices(sd_device, "input")
        else:
            info = sd.query_devices(kind="input")
        return int(info["default_samplerate"])
    except Exception:
        return 48000


def start_stream(device: AudioDevice | str | int | None = None) -> tuple[sd.InputStream, AudioDevice | None]:
    """Open a mono float32 InputStream for `device` across Linux, macOS, and Windows."""
    global current_native_rate

    resolved_dev: AudioDevice | None = None
    if isinstance(device, AudioDevice):
        resolved_dev = device
    elif isinstance(device, str):
        resolved_dev, _ = devices_mod.resolve(preferred=device)
    elif isinstance(device, int):
        for d in devices_mod.list_inputs():
            if d.index == device:
                resolved_dev = d
                break
    else:
        resolved_dev, _ = devices_mod.resolve()

    use_pulse = (
        devices_mod.IS_LINUX
        and resolved_dev is not None
        and resolved_dev.backend == "pulse"
        and _has_sd_device("pulse")
    )

    if use_pulse:
        sd_device: str | int | None = "pulse"
        native_rate = TARGET_RATE
    elif resolved_dev is not None and resolved_dev.index is not None and resolved_dev.backend != "pulse":
        sd_device = resolved_dev.index
        native_rate = _pick_capture_rate(sd_device)
    elif devices_mod.IS_LINUX and _has_sd_device("pulse"):
        sd_device = "pulse"
        native_rate = TARGET_RATE
    else:
        sd_device = None
        native_rate = _pick_capture_rate(None)

    current_native_rate = native_rate
    block_size = int(round(native_rate * BLOCK_DURATION))

    def audio_callback(indata: np.ndarray, frames: int, time_info, status) -> None:
        if status and "overflow" not in str(status).lower():
            print(f"[Audio] {status}")
        _update_level(indata)
        try:
            audio_queue.put_nowait(indata.copy())
        except queue.Full:
            try:
                audio_queue.get_nowait()
                audio_queue.put_nowait(indata.copy())
            except queue.Empty:
                pass

    clear_queue()
    reset_audio_level()

    stream = sd.InputStream(
        device=sd_device,
        samplerate=native_rate,
        channels=1,
        blocksize=block_size,
        callback=audio_callback,
        dtype=np.float32,
    )
    return stream, resolved_dev


def route_active_stream(device: AudioDevice | None) -> bool:
    if device is None or device.backend != "pulse":
        return False
    return devices_mod.route_pid_stream_to_source(device.id)


def resample_chunk(raw_chunk: np.ndarray, source_rate: int | None = None) -> np.ndarray:
    """Phase-clean polyphase resampling to 16 kHz float32."""
    rate = source_rate or current_native_rate
    flat = raw_chunk.reshape(-1).astype(np.float32, copy=False)
    if rate == TARGET_RATE:
        return flat
    g = math.gcd(TARGET_RATE, rate)
    up = TARGET_RATE // g
    down = rate // g
    return signal.resample_poly(flat, up, down).astype(np.float32)


def fetch_audio():
    while True:
        raw_chunk = audio_queue.get()
        yield resample_chunk(raw_chunk)


def _synth_tone(style: str, fs: int = 44100) -> np.ndarray | None:
    if style == "wake":
        duration = 0.16
        t = np.linspace(0, duration, int(fs * duration), endpoint=False)
        env = np.sin(np.pi * t / duration)
        return (0.35 * np.sin(2 * np.pi * 880.0 * t) * env).astype(np.float32)

    if style == "success":
        duration = 0.22
        t = np.linspace(0, duration, int(fs * duration), endpoint=False)
        half = len(t) // 2
        t1, t2 = t[:half], t[half:]
        env1 = np.sin(np.pi * np.linspace(0, 1, len(t1)))
        env2 = np.sin(np.pi * np.linspace(0, 1, len(t2)))
        w1 = 0.32 * np.sin(2 * np.pi * 784.0 * t1) * env1
        w2 = 0.32 * np.sin(2 * np.pi * 1046.5 * t2) * env2
        return np.concatenate([w1, w2]).astype(np.float32)

    if style == "exit":
        duration = 0.20
        t = np.linspace(0, duration, int(fs * duration), endpoint=False)
        f_start, f_end = 620.0, 340.0
        phase = 2 * np.pi * (f_start * t + (f_end - f_start) * t**2 / (2 * duration))
        env = np.sin(np.pi * t / duration)
        return (0.30 * np.sin(phase) * env).astype(np.float32)

    return None


def play_sound(style: str = "wake") -> None:
    if not _sounds_enabled:
        return
    wave = _synth_tone(style)
    if wave is None:
        return

    def _play() -> None:
        try:
            sd.play(wave, samplerate=44100, blocking=False)
        except Exception as e:
            print(f"[Audio] Warning: could not play sound: {e}")

    threading.Thread(target=_play, daemon=True, name="chime").start()


class MicLevelMonitor:
    """Standalone live microphone monitor for the embedded Settings UI (Linux/macOS/Windows)."""

    def __init__(self) -> None:
        self._stream: sd.InputStream | None = None
        self._device: AudioDevice | None = None
        self._lock = threading.Lock()
        self._level: float = 0.0
        self._peak: float = 0.0
        self._recording: bool = False
        self._rec_chunks: list[np.ndarray] = []
        self._native_rate: int = TARGET_RATE

    def start(self, device: AudioDevice | None) -> bool:
        self.stop()
        if device is None:
            return False
        self._device = device
        use_pulse = devices_mod.IS_LINUX and device.backend == "pulse" and _has_sd_device("pulse")
        sd_dev: str | int | None = "pulse" if use_pulse else device.index
        rate = TARGET_RATE if use_pulse else _pick_capture_rate(sd_dev)
        self._native_rate = rate
        block = int(round(rate * 0.032))

        def _cb(indata: np.ndarray, frames: int, time_info, status) -> None:
            rms = float(np.sqrt(np.mean(np.square(indata, dtype=np.float32))))
            peak = float(np.max(np.abs(indata))) if len(indata) else 0.0
            lvl = min(1.0, rms * 7.5)
            with self._lock:
                self._level = lvl if lvl > self._level else self._level * 0.85
                self._peak = peak if peak > self._peak else self._peak * 0.92
                if self._recording:
                    self._rec_chunks.append(indata.copy())

        try:
            st = sd.InputStream(
                device=sd_dev,
                samplerate=rate,
                channels=1,
                blocksize=block,
                callback=_cb,
                dtype=np.float32,
            )
            st.start()
            self._stream = st
            if use_pulse:
                threading.Thread(
                    target=devices_mod.route_pid_stream_to_source,
                    args=(device.id,),
                    daemon=True,
                ).start()
            return True
        except Exception as e:
            print(f"[Audio] Monitor failed for '{device.name}': {e}")
            self._stream = None
            return False

    def switch_device(self, device: AudioDevice | None) -> bool:
        if device is None:
            self.stop()
            return False
        if (
            self._stream is not None
            and self._device is not None
            and self._device.backend == "pulse"
            and device.backend == "pulse"
        ):
            self._device = device
            with self._lock:
                self._level = 0.0
                self._peak = 0.0
            threading.Thread(
                target=devices_mod.route_pid_stream_to_source,
                args=(device.id,),
                daemon=True,
            ).start()
            return True
        return self.start(device)

    def get_levels(self) -> tuple[float, float]:
        with self._lock:
            return self._level, self._peak

    def record_seconds(self, seconds: float = 3.0) -> np.ndarray:
        with self._lock:
            self._rec_chunks = []
            self._recording = True
        time.sleep(seconds)
        with self._lock:
            self._recording = False
            chunks = self._rec_chunks
            self._rec_chunks = []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        raw = np.concatenate(chunks, axis=0).reshape(-1).astype(np.float32)
        return resample_chunk(raw, source_rate=self._native_rate)

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        with self._lock:
            self._level = 0.0
            self._peak = 0.0
            self._recording = False
            self._rec_chunks = []
