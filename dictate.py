"""Dictator - Local voice assistant for Linux."""
from __future__ import annotations

import argparse
import os
import queue
import re
import subprocess
import sys
import threading
import time
from enum import IntEnum

import sounddevice as sd
from pynput.keyboard import GlobalHotKeys

from src import config as cfg_mod
from src.audio import fetch_audio, play_sound, start_stream
from src.devices import DeviceManager, resolve
from src.transcriber import force_reset, load_model, transcribe_loop
from src.inject import backspace, type_text
from src.wake_listener import WakeWordListener
from src.agent import process_command
from src.ui import monitor

ROUTING_DURATION = 4.0

DICTATION_KEYWORDS = ("dictat", "typing", "typ", "write this")
AGENT_KEYWORDS = ("start agent", "co-pilot", "copilot", "lets talk", "let's talk")
EXIT_COMMANDS = ("stop", "exit", "quit", "go to sleep", "close agent")

config = cfg_mod.load()


class State(IntEnum):
    IDLE = 0
    ROUTING = 1
    DICTATING = 2
    AGENT_LOOP = 3


current_state = State.IDLE
exit_flag = False
committed = ""
hotkey_listener: GlobalHotKeys | None = None
wake_processor: WakeWordListener | None = None
audio_manager: AudioManager | None = None


def notify(message: str) -> None:
    try:
        subprocess.run(
            ["notify-send", "-u", "normal", "-i", "audio-input-microphone", "Dictator", message],
            check=False,
        )
    except FileNotFoundError:
        pass


class AudioManager:
    """Owns the audio stream; supports reopening when the mic changes.

    Device events land in a queue (fed by the DeviceManager watcher thread);
    the main loop drains it at a safe point (between state iterations).
    """

    def __init__(self):
        self.stream = None
        self.stream_iterator = None
        self.device_events: queue.Queue = queue.Queue()
        self.manager = DeviceManager(on_event=self.device_events.put)
        self._pending_switch: str | None = None  # device name to switch to at next safe point

    def open(self) -> bool:
        """Open (or reopen) the stream on the best device. Returns True on success."""
        self.close()

        preferred = config.audio.preferred_device or None
        self.manager.update_settings(
            config.audio.preferred_device,
            config.audio.fallback_enabled,
            config.audio.auto_switch_back,
        )

        index, reason = resolve(preferred)
        if index is None:
            print("[Audio] No input devices available")
            return False

        try:
            stream = start_stream(device_index=index)
            stream.start()
        except Exception as e:
            print(f"[Audio] Failed to open device {index}: {e}")
            return False

        name = sd.query_devices(index)["name"]
        self.stream = stream
        self.manager.set_current(index, name)
        print(f"[Audio] Streaming from '{name}' ({reason})")
        if reason.startswith("fallback") and preferred:
            notify(f"Mic: '{preferred}' not found - using '{name}'")
        self.stream_iterator = fetch_audio()
        force_reset()
        return True

    def close(self) -> None:
        if self.stream is not None:
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None
            self.stream_iterator = None
            self.manager.set_current(None, "")

    def pump(self) -> None:
        """Process device events. Called from the main loop each iteration.

        Switches are deferred to a safe point: only when the state machine is
        IDLE (state handlers hold a reference to the current generator, so
        swapping the stream mid-dictation would corrupt them).
        """
        try:
            event = self.device_events.get_nowait()
        except queue.Empty:
            event = None

        if event is None and not self._pending_switch:
            return

        if event:
            if event.kind == "switched":
                self._pending_switch = event.device_name
            elif event.kind == "lost":
                notify("Microphone lost - waiting for a device")
                print("[Audio] Current mic lost and no fallback available")
            elif event.kind == "restored":
                print(f"[Audio] Device restored: {event.device_name}")

        if self._pending_switch and current_state == State.IDLE:
            target, self._pending_switch = self._pending_switch, None
            current = self.manager.current_name
            if target != current:
                print(f"[Audio] Switching mic: '{current}' -> '{target}'")
                if self.open():
                    notify(f"Mic switched to '{target}'")

    def ensure(self) -> bool:
        """Make sure a stream is open; retry if we have none. Called from main loop."""
        if self.stream is not None:
            return True
        return self.open()


def clean_text(text: str) -> str:
    """Remove repeated consecutive words."""
    return re.sub(r"\b(\w+)\s+\1\b", r"\1", text, flags=re.IGNORECASE)


def toggle_dictation() -> None:
    global current_state
    if current_state == State.DICTATING:
        print("[Hotkey] Stopping dictation")
        current_state = State.IDLE
        monitor.update_status("idle")
        monitor.update_text("Dictation Stopped")
        notify("Dictation Stopped")
        play_sound("exit")
        force_reset()
    else:
        print("[Hotkey] Starting dictation")
        current_state = State.DICTATING
        monitor.update_status("listening")
        monitor.update_text("Dictating...")
        notify("Dictation Started")
        play_sound("success")
        force_reset()


def toggle_agent() -> None:
    global current_state
    if current_state == State.AGENT_LOOP:
        print("[Hotkey] Stopping agent")
        current_state = State.IDLE
        notify("Agent Stopped")
        monitor.update_status("idle")
        monitor.update_text("Agent Paused")
        play_sound("exit")
        force_reset()
    else:
        print("[Hotkey] Starting agent")
        current_state = State.AGENT_LOOP
        notify("Agent Started")
        monitor.update_status("agent")
        monitor.update_text("Agent Listening...")
        play_sound("success")
        force_reset()


def toggle_ui() -> None:
    monitor.toggle()


def toggle_log() -> None:
    monitor.toggle_log()


def hide_all() -> None:
    monitor.hide_all()


def handle_routing(stream_iterator) -> None:
    """Listen for a few seconds and classify intent."""
    global current_state, committed, agent_busy

    print(f"[Routing] Listening for {ROUTING_DURATION}s...")
    start_t = time.time()
    captured_text = ""

    for result in transcribe_loop(stream=stream_iterator):
        text, is_final = result
        if text:
            monitor.update_text(text)

        if current_state == State.DICTATING:
            break

        if time.time() - start_t > ROUTING_DURATION:
            break

        if text is None:
            continue

        captured_text = text

        cmd_check = text.lower()
        if "start dictation" in cmd_check or "dictate mode" in cmd_check:
            break

    print(f"[Routing] Captured: '{captured_text}'")
    cmd = captured_text.lower().strip()

    if current_state == State.DICTATING:
        return

    if any(k in cmd for k in DICTATION_KEYWORDS):
        print("[Routing] Intent: dictation")
        notify("Starting Dictation")
        monitor.update_text("Dictating...")
        monitor.update_status("listening")
        play_sound("success")
        current_state = State.DICTATING
        force_reset()

    elif any(k in cmd for k in AGENT_KEYWORDS):
        print("[Routing] Intent: agent loop")
        notify("Agent Mode")
        monitor.update_status("agent")
        monitor.update_text("Ready for commands...")
        play_sound("success")
        current_state = State.AGENT_LOOP
        force_reset()

    elif cmd:
        print(f"[Routing] Intent: one-shot command '{cmd}'")
        monitor.update_log_user(cmd)
        play_sound("success")
        monitor.update_status("processing")

        # Dispatch in background so the state machine stays responsive;
        # result is picked up by _pump_agent_results in the main loop.
        agent_busy = True
        threading.Thread(
            target=_run_agent_task, args=(cmd,), daemon=True, name="agent-task"
        ).start()

        current_state = State.IDLE
        force_reset()
    else:
        print("[Routing] Intent: none (silence)")
        current_state = State.IDLE
        monitor.update_status("idle")
        monitor.update_text("...")
        force_reset()


def handle_dictation(stream_iterator, no_partial: bool | None = None) -> None:
    """Continuous voice-to-text dictation."""
    global current_state, committed

    if no_partial is None:
        no_partial = not config.transcription.live_partial

    print("[State] DICTATING")

    for result in transcribe_loop(stream=stream_iterator):
        if current_state != State.DICTATING:
            break

        text, is_final = result
        if text:
            monitor.update_text(text)
        if text is None:
            continue

        if is_final:
            text = clean_text(text)
            if committed:
                backspace(len(committed))
                committed = ""
            if text:
                type_text(text + " ")
        else:
            if no_partial:
                continue
            text = clean_text(text)
            if committed:
                backspace(len(committed))
            if text:
                type_text(text)
            committed = text

    committed = ""


# --- Agent task execution (background, so hotkeys/state stay responsive) ---

agent_result_queue: queue.Queue = queue.Queue()
agent_busy = False


def _run_agent_task(cmd: str) -> None:
    """Worker: execute an agent command, deliver result via queue."""
    try:
        response = process_command(cmd)
        agent_result_queue.put((cmd, str(response), None))
    except Exception as e:
        agent_result_queue.put((cmd, None, str(e)))


def _pump_agent_results() -> None:
    """Main loop: drain finished agent tasks and show their responses."""
    global agent_busy
    while True:
        try:
            cmd, response, error = agent_result_queue.get_nowait()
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
    """Continuous agent command loop."""
    global current_state

    print("[State] AGENT_LOOP")

    for result in transcribe_loop(stream=stream_iterator):
        if current_state != State.AGENT_LOOP:
            break

        # Show finished background tasks promptly
        _pump_agent_results()

        text, is_final = result
        if text:
            monitor.update_text(text)
        if text is None:
            continue

        if not is_final:
            continue

        cmd = text.lower().strip()
        if not cmd:
            continue

        print(f"[Agent Loop] Command: '{cmd}'")

        if cmd in EXIT_COMMANDS:
            print("[Agent Loop] Exiting")
            notify("Agent Sleeping")
            monitor.update_status("idle")
            monitor.update_text("Agent Sleeping")
            play_sound("exit")
            current_state = State.IDLE
            force_reset()
            break

        # One command at a time: ignore new commands while a task runs
        # (audio keeps flowing, exit commands still work)
        if agent_busy:
            print("[Agent Loop] Busy - command ignored")
            force_reset()
            continue

        monitor.update_log_user(cmd)
        # Dispatch to worker thread: main loop keeps consuming audio and
        # hotkeys stay responsive while the command (possibly a long Claude
        # task) executes.
        agent_busy = True
        monitor.update_status("processing")
        threading.Thread(
            target=_run_agent_task, args=(cmd,), daemon=True, name="agent-task"
        ).start()
        force_reset()


def _build_hotkeys() -> GlobalHotKeys:
    hk = config.hotkeys
    return GlobalHotKeys({
        hk.dictate_alt: toggle_dictation,
        hk.dictate: toggle_dictation,
        hk.agent: toggle_agent,
        hk.toggle_ui: toggle_ui,
        hk.toggle_log: toggle_log,
        hk.hide_all: hide_all,
    })


def apply_config(new_cfg) -> None:
    """Live-apply a (possibly changed) config. Called by the config watcher."""
    global config, hotkey_listener
    old_model = config.transcription.model
    old_device = config.audio.preferred_device
    old_hk = (
        config.hotkeys.dictate, config.hotkeys.dictate_alt, config.hotkeys.agent,
        config.hotkeys.toggle_ui, config.hotkeys.toggle_log, config.hotkeys.hide_all,
    )
    config = new_cfg

    # Wake word settings (live)
    wake_processor.threshold = config.wake_word.threshold

    # UI settings (live)
    monitor.apply_settings(config.ui)

    # Hotkeys changed -> recreate listener
    new_hk = (
        config.hotkeys.dictate, config.hotkeys.dictate_alt, config.hotkeys.agent,
        config.hotkeys.toggle_ui, config.hotkeys.toggle_log, config.hotkeys.hide_all,
    )
    if new_hk != old_hk:
        try:
            hotkey_listener.stop()
        except Exception:
            pass
        hotkey_listener = _build_hotkeys()
        hotkey_listener.start()
        print("[Config] Hotkeys reloaded")

    # Whisper model is restart-only
    if config.transcription.model != old_model:
        monitor.update_text(f"Model changed to {config.transcription.model} - restart to apply")

    # Mic preference changed -> let the device manager pick it up
    old_audio = (old_device, config.audio.fallback_enabled, config.audio.auto_switch_back)
    new_audio = (
        config.audio.preferred_device,
        config.audio.fallback_enabled,
        config.audio.auto_switch_back,
    )
    if new_audio != old_audio and audio_manager is not None:
        audio_manager.manager.update_settings(*new_audio)
        # Preferred mic changed: re-resolve now if idle, else at next safe point
        if config.audio.preferred_device != old_device and current_state == State.IDLE:
            audio_manager._pending_switch = config.audio.preferred_device or ""
        print(f"[Config] Audio settings updated (preferred: '{config.audio.preferred_device}')")


def main() -> None:
    global current_state, exit_flag, hotkey_listener, audio_manager

    parser = argparse.ArgumentParser(description="Dictator - Voice Assistant for Linux")
    parser.add_argument("--device", type=str, default=None, help="Mic device name or index (overrides config)")
    parser.add_argument("--model", type=str, default=None, help="Whisper model size (overrides config)")
    parser.add_argument("--no-partial", action="store_true", help="Disable live partial typing (overrides config)")
    args = parser.parse_args()

    # CLI overrides on top of config file
    if args.device is not None:
        config.audio.preferred_device = args.device
    if args.model is not None:
        config.transcription.model = args.model
    if args.no_partial:
        config.transcription.live_partial = False

    print("--- Dictator: Voice Assistant ---")
    print(f"[Config] Loaded from {cfg_mod.CONFIG_PATH}")
    load_model(config.transcription.model)

    hotkey_listener = _build_hotkeys()
    hotkey_listener.start()

    monitor.start()
    monitor.apply_settings(config.ui)
    monitor.update_text("Dictator Ready (F9: Dictate, F10: Agent)")
    monitor.update_status("idle")

    wake_processor = WakeWordListener()
    wake_processor.threshold = config.wake_word.threshold

    # Live config reload
    cfg_mod.watcher.on_change(apply_config)
    cfg_mod.watcher.start()

    print("[Init] Starting audio stream...")
    audio = AudioManager()
    audio_manager = audio
    audio.manager.start()
    try:
        if not audio.open():
            print("[Init] No mic yet - will keep retrying")
        print("[Init] Stream active. Waiting for 'Hey Jarvis'...")
        while not exit_flag:
            try:
                audio.pump()
                audio.ensure()
                _pump_agent_results()

                if audio.stream_iterator is None:
                    time.sleep(1.0)
                    continue

                if current_state == State.IDLE:
                    chunk = next(audio.stream_iterator)
                    if not config.wake_word.enabled:
                        continue
                    word = wake_processor.process_chunk(chunk)

                    if word:
                        print(f"\n[Wake] Detected: {word}")
                        monitor.update_text("Dictating...")
                        monitor.update_status("listening")
                        play_sound("wake")
                        current_state = State.DICTATING
                        force_reset()

                elif current_state == State.ROUTING:
                    handle_routing(audio.stream_iterator)

                elif current_state == State.DICTATING:
                    handle_dictation(audio.stream_iterator)

                elif current_state == State.AGENT_LOOP:
                    handle_agent_loop(audio.stream_iterator)

            except StopIteration:
                print("[Error] Audio stream ended unexpectedly.")
                audio.close()
                time.sleep(1.0)

    except KeyboardInterrupt:
        print("\nExiting...")
        audio.close()
        audio.manager.stop()
        cfg_mod.watcher.stop()
        monitor.stop()
        # Skip interpreter teardown: the Qt daemon thread can't be torn down
        # safely from here and corrupts the heap during normal exit
        os._exit(0)
    except Exception as e:
        print(f"[Fatal] {e}")
        import traceback
        traceback.print_exc()
        audio.close()
        audio.manager.stop()
        cfg_mod.watcher.stop()
        monitor.stop()
        os._exit(1)


if __name__ == "__main__":
    main()
