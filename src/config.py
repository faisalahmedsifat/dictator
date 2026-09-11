"""Configuration management for Dictator.

Reads/writes TOML config at ~/.config/dictator/config.toml.
CLI arguments act as overrides on top of the config file.
"""
from __future__ import annotations

import os
import threading
import tomllib
from dataclasses import dataclass, field, fields, asdict
from pathlib import Path

try:
    import tomli_w
except ImportError:  # tomli_w only needed when saving
    tomli_w = None

CONFIG_DIR = Path(os.environ.get("DICTATOR_CONFIG_DIR", Path.home() / ".config" / "dictator"))
CONFIG_PATH = CONFIG_DIR / "config.toml"


@dataclass
class AudioConfig:
    preferred_device: str = ""  # matched by normalized name; survives index/serial changes
    fallback_enabled: bool = True
    auto_switch_back: bool = True


@dataclass
class TranscriptionConfig:
    model: str = "base.en"  # requires restart to change
    live_partial: bool = True


@dataclass
class WakeWordConfig:
    enabled: bool = True
    threshold: float = 0.6  # live


@dataclass
class HotkeysConfig:
    dictate: str = "<f9>"
    dictate_alt: str = "<ctrl>+<space>"
    agent: str = "<f10>"
    toggle_ui: str = "<shift>+<alt>+<space>"
    toggle_log: str = "<ctrl>+<alt>+<enter>"
    hide_all: str = "<ctrl>+<shift>+<enter>"


@dataclass
class UIConfig:
    animations: bool = True
    overlay_opacity: float = 0.85
    visualizer: bool = True


@dataclass
class SoundsConfig:
    enabled: bool = True  # live


@dataclass
class AgentConfig:
    claude_path: str = ""  # empty = auto-detect in PATH


@dataclass
class Config:
    audio: AudioConfig = field(default_factory=AudioConfig)
    transcription: TranscriptionConfig = field(default_factory=TranscriptionConfig)
    wake_word: WakeWordConfig = field(default_factory=WakeWordConfig)
    hotkeys: HotkeysConfig = field(default_factory=HotkeysConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    sounds: SoundsConfig = field(default_factory=SoundsConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)

    # Which CLI overrides were set explicitly (so a change in config doesn't clobber them)
    cli_overrides: set = field(default_factory=set, repr=False, compare=False)


_SECTION_TYPES = {
    "audio": AudioConfig,
    "transcription": TranscriptionConfig,
    "wake_word": WakeWordConfig,
    "hotkeys": HotkeysConfig,
    "ui": UIConfig,
    "sounds": SoundsConfig,
    "agent": AgentConfig,
}


def load() -> Config:
    """Load config from disk, falling back to defaults for missing values."""
    cfg = Config()
    try:
        with open(CONFIG_PATH, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        return cfg
    except (tomllib.TOMLDecodeError, OSError) as e:
        print(f"[Config] Warning: could not parse {CONFIG_PATH}: {e}. Using defaults.")
        return cfg

    for section_name, section_type in _SECTION_TYPES.items():
        section_data = data.get(section_name, {})
        if not isinstance(section_data, dict):
            continue
        current: object = getattr(cfg, section_name)
        for f in fields(section_type):
            if f.name not in section_data:
                continue
            value = section_data[f.name]
            # TOML values arrive already typed; just sanity-check against the default's type
            default = getattr(current, f.name)
            if isinstance(default, bool) != isinstance(value, bool):
                print(f"[Config] Warning: invalid type for {section_name}.{f.name}: {value!r}")
            else:
                setattr(current, f.name, value)

    return cfg


def save(cfg: Config) -> None:
    """Write config to disk (creating the directory if needed)."""
    if tomli_w is None:
        raise RuntimeError("tomli_w not installed; cannot save config")
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {name: asdict(getattr(cfg, name)) for name in _SECTION_TYPES}
    with open(CONFIG_PATH, "wb") as f:
        tomli_w.dump(data, f)


class ConfigWatcher:
    """Polls the config file's mtime and invokes callbacks when it changes."""

    def __init__(self, interval: float = 2.0):
        self._interval = interval
        self._callbacks: list = []
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_mtime: float | None = None
        # Prevent re-entrant storms when we save from within this process
        self._suppress_until: float = 0.0
        self._lock = threading.Lock()

    def on_change(self, callback) -> None:
        self._callbacks.append(callback)

    def start(self) -> None:
        self._last_mtime = self._mtime()
        self._thread = threading.Thread(target=self._run, daemon=True, name="config-watcher")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def mark_saved(self) -> None:
        """Call after saving from this process so our own write doesn't trigger callbacks."""
        with self._lock:
            import time
            self._suppress_until = time.time() + self._interval * 1.5
            self._last_mtime = self._mtime()

    def _mtime(self) -> float | None:
        try:
            return CONFIG_PATH.stat().st_mtime
        except OSError:
            return None

    def _run(self) -> None:
        import time
        while not self._stop_event.wait(self._interval):
            mtime = self._mtime()
            if mtime is None or mtime == self._last_mtime:
                continue
            self._last_mtime = mtime
            if time.time() < self._suppress_until:
                continue
            print("[Config] Change detected, reloading...")
            new_cfg = load()
            for cb in self._callbacks:
                try:
                    cb(new_cfg)
                except Exception as e:
                    print(f"[Config] Error in change callback: {e}")


# Shared watcher instance
watcher = ConfigWatcher()
