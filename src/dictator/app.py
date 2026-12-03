"""Dictator daemon — main state machine, audio routing, hotkeys, and live reload."""
from __future__ import annotations

import os
import queue
import signal
import subprocess
import threading
import time
from enum import IntEnum

import numpy as np
from pynput import keyboard as pynput_kb
from pynput.keyboard import GlobalHotKeys

from . import config as cfg_mod
from .audio import (
    audio_queue,
    clear_queue,
    fetch_audio,
    play_sound,
    reset_audio_level,
    route_active_stream,
    set_sounds_enabled,
    start_stream,
)
from .devices import AudioDevice, DeviceManager, resolve
from .inject import apply_partial_diff, backspace, type_text
from .transcriber import (
    configure_active,
    force_reset,
    get_model_spec,
    load_model,
    request_stop_loop,
    transcribe_clip,
    transcribe_loop,
)
from .agent import process_command
from .ui import monitor

ROUTING_DURATION = 4.0
IDLE_CLOSE_GRACE_SEC = 1.5  # Keep mic warm briefly between back-to-back dictations
PTT_TAIL_SEC = 0.18  # Drain 180 ms after F8 release so final syllables never clip

DICTATION_KEYWORDS = ("dictat", "typing", "typ", "write this")
AGENT_KEYWORDS = ("start agent", "co-pilot", "copilot", "lets talk", "let's talk")
EXIT_COMMANDS = ("stop", "exit", "quit", "go to sleep", "close agent")
SCRATCH_PHRASES = ("scratch that", "undo that", "delete that")

config = cfg_mod.load()


class State(IntEnum):
    IDLE = 0
    ROUTING = 1
    DICTATING = 2
    AGENT_LOOP = 3
    PUSH_TO_TALK = 4


current_state = State.IDLE
exit_flag = False
committed = ""
last_injected_len = 0
hotkey_listener: GlobalHotKeys | None = None
ptt_listener: pynput_kb.Listener | None = None
wake_processor = None  # Lazy-loaded WakeWordListener when enabled
_wake_failed = False  # Prevents crash-loop if wake word model cannot load (e.g. offline first enable)
audio_manager: AudioManager | None = None
_pending_model_reload: str | None = None
_model_reloading = False
_state_wakeup = threading.Event()


def _needs_open_mic() -> bool:
    """True whenever the microphone stream must be actively capturing."""
    wake_active = config.wake_word.enabled and not _wake_failed
    return (current_state != State.IDLE) or wake_active or (not config.audio.on_demand)


def notify(message: str) -> None:
    """Send a cross-platform notification via system tray (with Linux notify-send fallback)."""
    monitor.notify("Dictator", message)
    if os.name == "posix" and not os.uname().sysname == "Darwin":
        try:
            subprocess.run(
                ["notify-send", "-u", "normal", "-i", "audio-input-microphone", "Dictator", message],
                check=False,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            pass


def _ensure_wake_processor():
    global wake_processor, _wake_failed
    if _wake_failed:
        return None
    if wake_processor is None:
        try:
            from .wake_listener import WakeWordListener

            wake_processor = WakeWordListener(threshold=config.wake_word.threshold)
        except Exception as e:
            _wake_failed = True
            print(f"[Wake] Wake word disabled (failed to load): {e}")
            notify("Wake word unavailable (needs internet once to download 3.8 MB model) — hotkeys still active.")
            return None
    else:
        wake_processor.threshold = config.wake_word.threshold
    return wake_processor


def _parse_ptt_key(spec: str):
    """Parse a single key spec like '<f8>' or '<ctrl_r>' into a pynput Key / KeyCode."""
    s = (spec or "").strip().lower()
    if not s or "+" in s:
        return None
    if s.startswith("<") and s.endswith(">"):
        name = s[1:-1]
        return getattr(pynput_kb.Key, name, None)
    if len(s) == 1:
        return pynput_kb.KeyCode.from_char(s)
    return getattr(pynput_kb.Key, s, None)


class AudioManager:
    """Owns the 16 kHz audio stream and supports zero-drop PipeWire/PulseAudio mic switching."""

    def __init__(self) -> None:
        self.stream = None
        self.stream_iterator = None
        self.device_events: queue.Queue = queue.Queue()
        self.manager = DeviceManager(on_event=self.device_events.put)
        self._pending_device: AudioDevice | None = None
        self._pending_reopen: bool = False
        self._idle_since: float | None = None

    def refresh_resolved_device(self) -> AudioDevice | None:
        """Resolve & advertise the active mic to tray/hotplug without opening the audio stream."""
        self.manager.update_settings(
            config.audio.preferred_device,
            config.audio.preferred_source_name,
            config.audio.fallback_enabled,
            config.audio.auto_switch_back,
        )
        dev, reason = resolve(
            config.audio.preferred_device or None,
            config.audio.preferred_source_name or None,
        )
        if dev is not None:
            self.manager.set_current(dev)
            monitor.set_active_device(dev.id, dev.name)
            print(f"[Audio] Standby mic: '{dev.name}' [{dev.backend}] ({reason})")
        return dev

    def open(self, target_device: AudioDevice | None = None) -> bool:
        self.release_stream(quiet=True)
        self._idle_since = None
        self.manager.update_settings(
            config.audio.preferred_device,
            config.audio.preferred_source_name,
            config.audio.fallback_enabled,
            config.audio.auto_switch_back,
        )

        if target_device is not None:
            dev, reason = target_device, "selected"
        else:
            dev, reason = resolve(
                config.audio.preferred_device or None,
                config.audio.preferred_source_name or None,
            )

        if dev is None:
            print("[Audio] No input devices available")
            return False

        try:
            stream, resolved = start_stream(device=dev)
            stream.start()
        except Exception as e:
            print(f"[Audio] Failed to open '{dev.name}': {e}")
            return False

        active = resolved or dev
        if active.backend == "pulse":
            route_active_stream(active)

        self.stream = stream
        self.manager.set_current(active)
        monitor.set_active_device(active.id, active.name)
        print(f"[Audio] Streaming from '{active.name}' [{active.backend}] ({reason})")
        if reason.startswith("fallback") and config.audio.preferred_device:
            notify(f"Mic '{config.audio.preferred_device}' missing — using '{active.name}'")
        self.stream_iterator = fetch_audio()
        force_reset()
        return True

    def switch_to(self, device: AudioDevice) -> bool:
        """Switch microphone immediately (zero-drop on PipeWire/PulseAudio)."""
        if self.stream is None and not _needs_open_mic():
            self.manager.set_current(device)
            monitor.set_active_device(device.id, device.name)
            print(f"[Audio] Standby mic switched -> '{device.name}'")
            return True
        if (
            self.stream is not None
            and self.manager.current_device is not None
            and self.manager.current_device.backend == "pulse"
            and device.backend == "pulse"
        ):
            if route_active_stream(device):
                self.manager.set_current(device)
                monitor.set_active_device(device.id, device.name)
                print(f"[Audio] Live-routed mic -> '{device.name}'")
                return True
        return self.open(target_device=device)

    def request_switch(self, device: AudioDevice | None = None) -> None:
        self._pending_device = device
        self._pending_reopen = True
        _state_wakeup.set()

    def release_stream(self, *, quiet: bool = False) -> None:
        """Release the OS mic capture stream while keeping DeviceManager & tray state intact."""
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
            self.stream_iterator = None
            clear_queue()
            reset_audio_level()
            if not quiet:
                print("[Audio] Released microphone (idle)")

    def manage_idle_release(self) -> None:
        """Close the mic stream after a brief grace period while idle in on-demand mode."""
        if _needs_open_mic():
            self._idle_since = None
            return
        if self.stream is not None:
            if self._idle_since is None:
                self._idle_since = time.monotonic()
            elif (time.monotonic() - self._idle_since) >= IDLE_CLOSE_GRACE_SEC:
                self.release_stream()
                self._idle_since = None

    def close(self) -> None:
        self.release_stream(quiet=True)
        self.manager.set_current(None)
        self._idle_since = None

    def pump(self) -> None:
        while True:
            try:
                event = self.device_events.get_nowait()
            except queue.Empty:
                break

            if event.kind == "switched" and event.device is not None:
                self._pending_device = event.device
                self._pending_reopen = True
            elif event.kind == "lost":
                notify("Microphone lost — waiting for a device")
                print("[Audio] Current mic lost and no fallback available")

        if self._pending_reopen and current_state == State.IDLE:
            target = self._pending_device
            self._pending_device = None
            self._pending_reopen = False
            if target is not None:
                if target.id != self.manager.current_id:
                    if self.switch_to(target):
                        notify(f"Mic switched to '{target.name}'")
            else:
                dev, _ = resolve(
                    config.audio.preferred_device or None,
                    config.audio.preferred_source_name or None,
                )
                if dev and dev.id != self.manager.current_id:
                    if self.switch_to(dev):
                        notify(f"Mic switched to '{dev.name}'")

    def ensure(self) -> bool:
        if self.stream is not None:
            return True
        return self.open()


def toggle_dictation() -> None:
    global current_state
    if _model_reloading:
        monitor.update_text("Loading speech model...")
        return
    if current_state == State.DICTATING:
        print("[Hotkey] Stopping dictation")
        current_state = State.IDLE
        request_stop_loop()
        monitor.update_status("idle")
        monitor.update_text("Dictation Stopped")
        play_sound("exit")
    else:
        print("[Hotkey] Starting dictation")
        clear_queue()
        current_state = State.DICTATING
        monitor.update_status("listening")
        monitor.update_text("Listening...")
        play_sound("success")
        force_reset()
    _state_wakeup.set()


def toggle_agent() -> None:
    global current_state
    if _model_reloading:
        monitor.update_text("Loading speech model...")
        return
    if current_state == State.AGENT_LOOP:
        print("[Hotkey] Stopping agent")
        current_state = State.IDLE
        request_stop_loop()
        monitor.update_status("idle")
        monitor.update_text("Agent Paused")
        play_sound("exit")
    else:
        print("[Hotkey] Starting agent")
        clear_queue()
        current_state = State.AGENT_LOOP
        monitor.update_status("agent")
        monitor.update_text("Agent Listening...")
        play_sound("success")
        force_reset()
    _state_wakeup.set()


def start_push_to_talk() -> None:
    global current_state
    if _model_reloading or current_state != State.IDLE:
        return
    print("[PTT] Hold started")
    clear_queue()
    current_state = State.PUSH_TO_TALK
    monitor.update_status("listening")
    monitor.update_text("Hold & speak...")
    play_sound("wake")
    _state_wakeup.set()


def stop_push_to_talk() -> None:
    global current_state
    if current_state != State.PUSH_TO_TALK:
        return
    print("[PTT] Released")
    current_state = State.IDLE
    _state_wakeup.set()


def toggle_ui() -> None:
    monitor.toggle()


def toggle_log() -> None:
    monitor.toggle_log()


def hide_all() -> None:
    monitor.hide_all()


def open_settings() -> None:
    monitor.open_settings(0)


def _inject_final(text: str) -> None:
    global last_injected_len
    if not text:
        return
    low = text.lower().strip(" .!?,")
    if low in SCRATCH_PHRASES and last_injected_len > 0:
        backspace(last_injected_len)
        last_injected_len = 0
        monitor.update_text("(undone)")
        return

    suffix = " " if (config.dictation.trailing_space and not text.endswith(("\n", " "))) else ""
    payload = text + suffix
    type_text(
        payload,
        method=config.dictation.injection_method,
        restore_clipboard=config.dictation.restore_clipboard,
    )
    last_injected_len = len(payload)


def handle_push_to_talk(stream_iterator) -> None:
    """Capture audio while PTT key is held (+ brief tail drain), then transcribe & paste once."""
    chunks: list[np.ndarray] = []
    start_t = time.monotonic()

    while current_state == State.PUSH_TO_TALK and not exit_flag:
        try:
            chunk = next(stream_iterator)
            chunks.append(chunk.reshape(-1))
            while not audio_queue.empty():
                chunks.append(next(stream_iterator).reshape(-1))
        except StopIteration:
            break
        if time.monotonic() - start_t > 30.0:
            break

    # Brief post-release tail capture so fast F8 release never clips final syllables
    if not exit_flag and chunks:
        tail_until = time.monotonic() + PTT_TAIL_SEC
        while time.monotonic() < tail_until and not exit_flag:
            try:
                chunks.append(next(stream_iterator).reshape(-1))
            except StopIteration:
                break

    if not chunks:
        monitor.update_status("idle")
        monitor.update_text("Ready")
        return

    monitor.update_status("processing")
    monitor.update_text("Transcribing...")
    wav = np.concatenate(chunks).astype(np.float32)
    text = transcribe_clip(wav)
    if text:
        monitor.update_text(text)
        _inject_final(text)
        play_sound("success")
    else:
        monitor.update_text("No speech detected")
        play_sound("exit")

    monitor.update_status("idle")


def handle_routing(stream_iterator) -> None:
    """Listen briefly after wake word and route to dictation or agent."""
    global current_state, agent_busy

    print(f"[Routing] Listening for {ROUTING_DURATION}s...")
    start_t = time.monotonic()
    captured_text = ""

    for text, is_final in transcribe_loop(
        stream=stream_iterator,
        stop_check=lambda: current_state != State.ROUTING or (time.monotonic() - start_t > ROUTING_DURATION),
    ):
        if text:
            monitor.update_text(text)
            captured_text = text
            cmd_check = text.lower()
            if "start dictation" in cmd_check or "dictate mode" in cmd_check:
                break
            if is_final:
                break

    cmd = captured_text.lower().strip()
    print(f"[Routing] Captured: '{captured_text}'")

    if current_state == State.DICTATING:
        return

    if any(k in cmd for k in DICTATION_KEYWORDS):
        monitor.update_text("Listening...")
        monitor.update_status("listening")
        play_sound("success")
        current_state = State.DICTATING
        force_reset()
    elif any(k in cmd for k in AGENT_KEYWORDS):
        monitor.update_status("agent")
        monitor.update_text("Ready for commands...")
        play_sound("success")
        current_state = State.AGENT_LOOP
        force_reset()
    elif cmd:
        monitor.update_log_user(cmd)
        play_sound("success")
        monitor.update_status("processing")
        agent_busy = True
        threading.Thread(target=_run_agent_task, args=(cmd,), daemon=True, name="agent-task").start()
        current_state = State.IDLE
        force_reset()
    else:
        current_state = State.IDLE
        monitor.update_status("idle")
        monitor.update_text("Ready")
        force_reset()


def handle_dictation(stream_iterator, no_partial: bool | None = None) -> None:
    """Continuous voice-to-text dictation."""
    global committed

    live_typing = config.transcription.live_partial if no_partial is None else (not no_partial)
    print(f"[State] DICTATING (live_partial={live_typing}, inject={config.dictation.injection_method})")

    for text, is_final in transcribe_loop(
        stream=stream_iterator,
        stop_check=lambda: current_state != State.DICTATING or exit_flag,
    ):
        if text:
            monitor.update_text(text)
        if text is None:
            continue

        if is_final:
            if live_typing and committed:
                # Minimal diff to final + trailing space
                suffix = " " if (config.dictation.trailing_space and not text.endswith(("\n", " "))) else ""
                apply_partial_diff(committed, text + suffix)
                committed = ""
            else:
                if committed:
                    backspace(len(committed))
                    committed = ""
                _inject_final(text)
        else:
            if not live_typing:
                continue
            apply_partial_diff(committed, text)
            committed = text

    committed = ""


# --- Agent task execution ---

agent_result_queue: queue.Queue = queue.Queue()
agent_busy = False


def _run_agent_task(cmd: str) -> None:
    try:
        response = process_command(cmd)
        agent_result_queue.put((cmd, str(response), None))
    except Exception as e:
        agent_result_queue.put((cmd, None, str(e)))


def _pump_agent_results() -> None:
    global agent_busy
    while True:
        try:
            _cmd, response, error = agent_result_queue.get_nowait()
        except queue.Empty:
            return
        agent_busy = False
        if error is not None:
            print(f"[Agent] Task error: {error}")
            response = f"Error: {error}"
        print(f"[Agent] Response: {response}")
        monitor.show_agent_response(response)
        play_sound("success")
        if current_state == State.AGENT_LOOP:
            monitor.update_status("agent")
        elif current_state == State.IDLE:
            monitor.update_status("idle")
        force_reset()


def handle_agent_loop(stream_iterator) -> None:
    global current_state, agent_busy
    print("[State] AGENT_LOOP")

    for text, is_final in transcribe_loop(
        stream=stream_iterator,
        stop_check=lambda: current_state != State.AGENT_LOOP or exit_flag,
    ):
        _pump_agent_results()

        if text:
            monitor.update_text(text)
        if text is None or not is_final:
            continue

        cmd = text.lower().strip(" .!?")
        if not cmd:
            continue

        print(f"[Agent Loop] Command: '{cmd}'")
        if cmd in EXIT_COMMANDS:
            monitor.update_status("idle")
            monitor.update_text("Agent Sleeping")
            play_sound("exit")
            current_state = State.IDLE
            force_reset()
            break

        if agent_busy:
            print("[Agent Loop] Busy - command ignored")
            force_reset()
            continue

        monitor.update_log_user(cmd)
        agent_busy = True
        monitor.update_status("processing")
        threading.Thread(target=_run_agent_task, args=(cmd,), daemon=True, name="agent-task").start()
        force_reset()


def _build_hotkeys() -> GlobalHotKeys:
    hk = config.hotkeys
    mapping: dict[str, object] = {}
    if hk.dictate:
        mapping[hk.dictate] = toggle_dictation
    if hk.dictate_alt:
        mapping[hk.dictate_alt] = toggle_dictation
    if hk.agent:
        mapping[hk.agent] = toggle_agent
    if hk.open_settings:
        mapping[hk.open_settings] = open_settings
    if hk.toggle_ui:
        mapping[hk.toggle_ui] = toggle_ui
    if hk.toggle_log:
        mapping[hk.toggle_log] = toggle_log
    if hk.hide_all:
        mapping[hk.hide_all] = hide_all
    return GlobalHotKeys(mapping)


def _start_ptt_listener() -> pynput_kb.Listener | None:
    ptt_key = _parse_ptt_key(config.hotkeys.push_to_talk)
    if ptt_key is None:
        return None

    def _on_press(key) -> None:
        if key == ptt_key:
            start_push_to_talk()

    def _on_release(key) -> None:
        if key == ptt_key:
            stop_push_to_talk()

    listener = pynput_kb.Listener(on_press=_on_press, on_release=_on_release)
    listener.daemon = True
    listener.start()
    return listener


def _sync_stt_settings() -> None:
    configure_active(
        language=config.transcription.language,
        silence_commit_ms=config.transcription.silence_commit_ms,
        custom_vocabulary=config.transcription.custom_vocabulary,
        replacements=config.transcription.replacements,
        emit_partials=True,
    )


def _reload_model_async(model_id: str) -> None:
    global _model_reloading
    _model_reloading = True
    spec = get_model_spec(model_id)
    monitor.update_status("processing")
    monitor.update_text(f"Loading {spec.name}...")
    try:
        load_model(
            model_id,
            language=config.transcription.language,
            silence_commit_ms=config.transcription.silence_commit_ms,
            custom_vocabulary=config.transcription.custom_vocabulary,
            replacements=config.transcription.replacements,
        )
        monitor.set_active_model(spec.id, spec.name)
        monitor.update_status("idle")
        monitor.update_text(f"Ready ({spec.name})")
        notify(f"Switched model to {spec.name}")
    except Exception as e:
        print(f"[STT] Model reload failed: {e}")
        monitor.update_status("idle")
        monitor.update_text(f"Model load failed: {e}")
    finally:
        _model_reloading = False


def _on_tray_select_mic(device: AudioDevice | None) -> None:
    """Called from tray menu when user picks a microphone (or System Default)."""
    if device is None:
        config.audio.preferred_device = ""
        config.audio.preferred_source_name = ""
    else:
        config.audio.preferred_device = device.name
        config.audio.preferred_source_name = device.id if device.backend == "pulse" else ""
    cfg_mod.watcher.mark_saved()
    cfg_mod.save(config)
    if audio_manager is not None:
        audio_manager.manager.update_settings(
            config.audio.preferred_device,
            config.audio.preferred_source_name,
            config.audio.fallback_enabled,
            config.audio.auto_switch_back,
        )
        audio_manager.request_switch(device)


def _on_tray_select_model(model_id: str) -> None:
    """Called from tray menu when user picks a different speech model."""
    global _pending_model_reload
    if model_id == config.transcription.model:
        return
    config.transcription.model = model_id
    cfg_mod.watcher.mark_saved()
    cfg_mod.save(config)
    _pending_model_reload = model_id


def apply_config(new_cfg: cfg_mod.Config) -> None:
    """Live-apply changes saved to config.toml."""
    global config, hotkey_listener, ptt_listener, _pending_model_reload, _wake_failed

    old_wake = config.wake_word.enabled
    old_model = config.transcription.model
    old_audio = (
        config.audio.preferred_device,
        config.audio.preferred_source_name,
        config.audio.fallback_enabled,
        config.audio.auto_switch_back,
    )
    old_hk = (
        config.hotkeys.dictate,
        config.hotkeys.dictate_alt,
        config.hotkeys.agent,
        config.hotkeys.open_settings,
        config.hotkeys.toggle_ui,
        config.hotkeys.toggle_log,
        config.hotkeys.hide_all,
    )
    old_ptt = config.hotkeys.push_to_talk
    config = new_cfg

    set_sounds_enabled(config.sounds.enabled)

    if config.wake_word.enabled != old_wake:
        _wake_failed = False
    if config.wake_word.enabled and wake_processor is not None:
        wake_processor.threshold = config.wake_word.threshold

    monitor.apply_settings(config.ui)
    _sync_stt_settings()

    new_hk = (
        config.hotkeys.dictate,
        config.hotkeys.dictate_alt,
        config.hotkeys.agent,
        config.hotkeys.open_settings,
        config.hotkeys.toggle_ui,
        config.hotkeys.toggle_log,
        config.hotkeys.hide_all,
    )
    if new_hk != old_hk:
        if hotkey_listener is not None:
            try:
                hotkey_listener.stop()
            except Exception:
                pass
        hotkey_listener = _build_hotkeys()
        hotkey_listener.start()
        print("[Config] Hotkeys reloaded")

    if config.hotkeys.push_to_talk != old_ptt:
        if ptt_listener is not None:
            try:
                ptt_listener.stop()
            except Exception:
                pass
        ptt_listener = _start_ptt_listener()
        print("[Config] Push-to-Talk hotkey reloaded")

    if config.transcription.model != old_model:
        _pending_model_reload = config.transcription.model
        print(f"[Config] Queued live model switch -> {config.transcription.model}")

    new_audio = (
        config.audio.preferred_device,
        config.audio.preferred_source_name,
        config.audio.fallback_enabled,
        config.audio.auto_switch_back,
    )
    if new_audio != old_audio and audio_manager is not None:
        audio_manager.manager.update_settings(*new_audio)
        if (config.audio.preferred_device, config.audio.preferred_source_name) != (old_audio[0], old_audio[1]):
            audio_manager.request_switch(None)
        print(f"[Config] Audio updated (preferred: '{config.audio.preferred_device or 'System default'}')")

    _state_wakeup.set()


_instance_lock_fp = None


def _acquire_instance_lock() -> bool:
    """Ensure only one Dictator daemon runs per user session."""
    global _instance_lock_fp
    try:
        cfg_mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
        lock_path = cfg_mod.DATA_DIR / "dictator.lock"
        fp = open(lock_path, "a+")
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fp.seek(0)
        fp.truncate()
        fp.write(str(os.getpid()))
        fp.flush()
        _instance_lock_fp = fp
        return True
    except OSError:
        return False


def _release_instance_lock() -> None:
    global _instance_lock_fp
    if _instance_lock_fp is not None:
        try:
            _instance_lock_fp.close()
        except Exception:
            pass
        _instance_lock_fp = None


def run_daemon(
    *,
    device_override: str | None = None,
    model_override: str | None = None,
    no_partial: bool = False,
) -> None:
    global config, current_state, exit_flag, hotkey_listener, ptt_listener
    global wake_processor, audio_manager, _pending_model_reload

    config = cfg_mod.load()
    if device_override is not None:
        config.audio.preferred_device = device_override
        config.audio.preferred_source_name = ""
    if model_override is not None:
        config.transcription.model = model_override
    if no_partial:
        config.transcription.live_partial = False

    set_sounds_enabled(config.sounds.enabled)

    def _handle_sig(_signum, _frame) -> None:
        global exit_flag
        exit_flag = True
        request_stop_loop()
        _state_wakeup.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    print("--- Dictator v2: Local Voice Dictation & Assistant ---")
    print(f"[Config] Path: {cfg_mod.CONFIG_PATH}")

    # Zero-terminal first-run onboarding: when launched without config.toml,
    # show the in-app Setup Studio (live mic check, model download, auto-start).
    if not cfg_mod.CONFIG_PATH.exists():
        print("[Setup] First launch detected — opening Setup Studio...")
        monitor.start(show_overlay=False)
        completed, handed_off = monitor.run_first_run_setup(config, allow_service_handoff=True)
        if not completed:
            print("[Setup] Setup cancelled.")
            monitor.stop()
            return
        if handed_off:
            print("[Setup] Background service started — handing off cleanly.")
            monitor.stop()
            return
        config = cfg_mod.load()
        if device_override is not None:
            config.audio.preferred_device = device_override
            config.audio.preferred_source_name = ""
        if model_override is not None:
            config.transcription.model = model_override
        if no_partial:
            config.transcription.live_partial = False
        set_sounds_enabled(config.sounds.enabled)

    # Single-instance guard: clicking Dictator in the app launcher while already
    # running opens Settings instead of spawning duplicate tray icons/hotkeys.
    if not _acquire_instance_lock():
        print("[Dictator] Already running — opening Settings & Audio Studio...")
        if monitor.is_started():
            monitor.stop()
        from .settings_app import main as settings_main

        settings_main()
        return

    monitor.set_callbacks(
        on_toggle_dictation=toggle_dictation,
        on_toggle_agent=toggle_agent,
        on_select_mic=_on_tray_select_mic,
        on_select_model=_on_tray_select_model,
        on_config_saved=apply_config,
    )
    if monitor.is_started():
        monitor.reveal_daemon_ui()
    else:
        monitor.start()
    monitor.apply_settings(config.ui)
    target_spec = get_model_spec(config.transcription.model)
    monitor.update_status("processing")
    monitor.update_text(f"Loading {target_spec.name}...")

    spec = load_model(
        config.transcription.model,
        language=config.transcription.language,
        silence_commit_ms=config.transcription.silence_commit_ms,
        custom_vocabulary=config.transcription.custom_vocabulary,
        replacements=config.transcription.replacements,
    )

    hotkey_listener = _build_hotkeys()
    hotkey_listener.start()
    ptt_listener = _start_ptt_listener()

    monitor.set_active_model(spec.id, spec.name)
    monitor.update_text(
        f"Ready ({spec.name}) — {config.hotkeys.dictate}: Dictate | {config.hotkeys.push_to_talk}: Push-to-Talk"
    )
    monitor.update_status("idle")

    if config.wake_word.enabled:
        _ensure_wake_processor()

    cfg_mod.watcher.on_change(apply_config)
    cfg_mod.watcher.start()

    print("[Init] Initializing audio manager...")
    audio = AudioManager()
    audio_manager = audio
    audio.manager.start()

    try:
        if _needs_open_mic():
            if not audio.open():
                print("[Init] No mic yet — will keep retrying")
        else:
            audio.refresh_resolved_device()
            print("[Init] On-demand mic capture active (mic stays released while idle)")

        while not exit_flag:
            try:
                audio.pump()
                _pump_agent_results()

                if _pending_model_reload and current_state == State.IDLE and not _model_reloading:
                    target_model = _pending_model_reload
                    _pending_model_reload = None
                    threading.Thread(
                        target=_reload_model_async,
                        args=(target_model,),
                        daemon=True,
                        name="model-reload",
                    ).start()

                if not _needs_open_mic():
                    audio.manage_idle_release()
                    if audio.stream is not None:
                        clear_queue()
                    _state_wakeup.wait(timeout=0.05)
                    _state_wakeup.clear()
                    continue

                if not audio.ensure() or audio.stream_iterator is None:
                    _state_wakeup.wait(timeout=0.35)
                    _state_wakeup.clear()
                    continue

                if current_state == State.IDLE:
                    if config.wake_word.enabled and not _wake_failed:
                        wp = _ensure_wake_processor()
                        if wp is None:
                            continue
                        chunk = next(audio.stream_iterator)
                        word = wp.process_chunk(chunk)
                        if word:
                            print(f"[Wake] Detected: {word}")
                            monitor.update_text("Listening...")
                            monitor.update_status("listening")
                            play_sound("wake")
                            clear_queue()
                            current_state = State.DICTATING
                            force_reset()
                    else:
                        # Always-on mode (on_demand=False): keep queue drained with negligible CPU
                        clear_queue()
                        _state_wakeup.wait(timeout=0.05)
                        _state_wakeup.clear()

                elif current_state == State.ROUTING:
                    handle_routing(audio.stream_iterator)

                elif current_state == State.DICTATING:
                    handle_dictation(audio.stream_iterator)

                elif current_state == State.PUSH_TO_TALK:
                    handle_push_to_talk(audio.stream_iterator)

                elif current_state == State.AGENT_LOOP:
                    handle_agent_loop(audio.stream_iterator)

            except StopIteration:
                print("[Error] Audio stream ended unexpectedly.")
                audio.release_stream()
                _state_wakeup.wait(timeout=0.5)
                _state_wakeup.clear()

    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"[Fatal] {e}")
        import traceback

        traceback.print_exc()
    finally:
        print("\n[Dictator] Shutting down...")
        audio.close()
        audio.manager.stop()
        cfg_mod.watcher.stop()
        if hotkey_listener:
            try:
                hotkey_listener.stop()
            except Exception:
                pass
        if ptt_listener:
            try:
                ptt_listener.stop()
            except Exception:
                pass
        monitor.stop()
        _release_instance_lock()
        os._exit(0)
