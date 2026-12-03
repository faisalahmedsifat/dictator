"""Cross-platform configuration management for Dictator (Linux, macOS, Windows).

Uses standard OS config directories via platformdirs:
  - Linux:   ~/.config/dictator/config.toml
  - macOS:   ~/Library/Application Support/dictator/config.toml
  - Windows: %APPDATA%\\dictator\\config.toml
"""
from __future__ import annotations

import os
import threading
import time
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from platformdirs import user_config_dir, user_data_dir

try:
    import tomli_w
except ImportError:
    tomli_w = None

CONFIG_DIR = Path(
    os.environ.get("DICTATOR_CONFIG_DIR", user_config_dir("dictator", appauthor=False))
)
CONFIG_PATH = CONFIG_DIR / "config.toml"
DATA_DIR = Path(
    os.environ.get("DICTATOR_DATA_DIR", user_data_dir("dictator", appauthor=False))
)

DEFAULT_REPLACEMENTS: dict[str, str] = {
    "new line": "\n",
    "new paragraph": "\n\n",
}


@dataclass
class AudioConfig:
    preferred_device: str = ""  # Human description or normalized name; "" = system default
    preferred_source_name: str = ""  # Exact OS source/device ID when available
    fallback_enabled: bool = True
    auto_switch_back: bool = True
    on_demand: bool = True  # Release mic when idle (preserves BT A2DP & turns off mic indicator)


@dataclass
class TranscriptionConfig:
    model: str = "moonshine-small"
    language: str = "en"
    live_partial: bool = False
    silence_commit_ms: int = 550
    custom_vocabulary: list[str] = field(default_factory=list)
    replacements: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_REPLACEMENTS))


@dataclass
class DictationConfig:
    mode: str = "toggle"  # "toggle" | "push_to_talk"
    injection_method: str = "auto"  # "auto" (clipboard paste) | "clipboard" | "direct"
    restore_clipboard: bool = True
    trailing_space: bool = True


@dataclass
class WakeWordConfig:
    enabled: bool = False
    threshold: float = 0.6


@dataclass
class HotkeysConfig:
    dictate: str = "<f9>"
    dictate_alt: str = "<ctrl>+<space>"
    push_to_talk: str = "<f8>"
    agent: str = "<f10>"
    open_settings: str = "<ctrl>+<alt>+,"
    toggle_ui: str = "<shift>+<alt>+<space>"
    toggle_log: str = "<ctrl>+<alt>+<enter>"
    hide_all: str = "<ctrl>+<shift>+<enter>"


@dataclass
class UIConfig:
    theme: str = "studio-amber"  # "studio-amber" | "braun-vermilion" | "noir-ivory"
    animations: bool = True
    overlay_opacity: float = 0.92
    visualizer: bool = True
    auto_hide_idle: bool = True  # Slide notch out of sight when idle; drops down on F9/F8/F10


@dataclass
class SoundsConfig:
    enabled: bool = True


@dataclass
class AgentConfig:
    claude_path: str = ""


@dataclass
class Config:
    audio: AudioConfig = field(default_factory=AudioConfig)
    transcription: TranscriptionConfig = field(default_factory=TranscriptionConfig)
    dictation: DictationConfig = field(default_factory=DictationConfig)
    wake_word: WakeWordConfig = field(default_factory=WakeWordConfig)
    hotkeys: HotkeysConfig = field(default_factory=HotkeysConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    sounds: SoundsConfig = field(default_factory=SoundsConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)

    cli_overrides: set = field(default_factory=set, repr=False, compare=False)


_SECTION_TYPES = {
    "audio": AudioConfig,
    "transcription": TranscriptionConfig,
    "dictation": DictationConfig,
    "wake_word": WakeWordConfig,
    "hotkeys": HotkeysConfig,
    "ui": UIConfig,
    "sounds": SoundsConfig,
    "agent": AgentConfig,
}

_LEGACY_MODEL_MAP = {
    "tiny.en": "whisper-tiny.en",
    "base.en": "whisper-base.en",
    "small.en": "whisper-small.en",
    "medium.en": "whisper-medium.en",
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
        current = getattr(cfg, section_name)
        for f in fields(section_type):
            if f.name not in section_data:
                continue
            value = section_data[f.name]
            default = getattr(current, f.name)
            if isinstance(default, bool) != isinstance(value, bool):
                print(f"[Config] Warning: invalid type for {section_name}.{f.name}: {value!r}")
                continue
            if isinstance(default, list) and not isinstance(value, list):
                continue
            if isinstance(default, dict) and not isinstance(value, dict):
                continue
            setattr(current, f.name, value)

    if cfg.transcription.model in _LEGACY_MODEL_MAP:
        cfg.transcription.model = _LEGACY_MODEL_MAP[cfg.transcription.model]
    if cfg.dictation.injection_method == "xdotool":
        cfg.dictation.injection_method = "direct"

    return cfg


def save(cfg: Config) -> None:
    """Write config atomically to disk."""
    if tomli_w is None:
        raise RuntimeError("tomli_w not installed; cannot save config")
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {name: asdict(getattr(cfg, name)) for name in _SECTION_TYPES}
    tmp_path = CONFIG_PATH.with_suffix(".toml.tmp")
    with open(tmp_path, "wb") as f:
        tomli_w.dump(data, f)
    os.replace(tmp_path, CONFIG_PATH)


class ConfigWatcher:
    """Polls config.toml mtime and invokes callbacks when updated externally."""

    def __init__(self, interval: float = 1.0):
        self._interval = interval
        self._callbacks: list = []
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_mtime: float | None = None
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
        with self._lock:
            self._suppress_until = time.time() + self._interval * 1.5
            self._last_mtime = self._mtime()

    def _mtime(self) -> float | None:
        try:
            return CONFIG_PATH.stat().st_mtime
        except OSError:
            return None

    def _run(self) -> None:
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


watcher = ConfigWatcher()
