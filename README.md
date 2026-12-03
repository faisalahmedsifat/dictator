# Dictator

Local, privacy-first voice dictation and desktop assistant for **Linux, macOS, and Windows**. Built for fast CPU execution, clean microphone management, and accurate punctuation — 100% offline.

## Features

- **State-of-the-art Local CPU Speech Models** — switch live from Settings or the system tray:
  - **Moonshine v2 Small / Medium** *(default)*: native sliding-window streaming with built-in VAD, sub-second startup, custom keyterm boosting, and low RAM footprint (~380–950 MB).
  - **NVIDIA Parakeet TDT 0.6B v2 / v3 (INT8 ONNX)**: best-in-class English & 25-European-language accuracy with native punctuation at 4–5× real-time on CPU, gated by stateful 32 ms Silero VAD.
  - **Faster-Whisper (INT8 + Silero VAD)**: optional 99+ language fallback.
- **Embedded Settings & Audio Device Studio (Inside the App)**:
  - Open instantaneously from the **System Tray icon** (left-click or right-click → *Open Settings & Audio Devices...*), the **hover gear button** on the floating overlay, or **`Ctrl+Alt+,`** from any window.
  - Lists **real physical microphones only** (PipeWire/PulseAudio on Linux, CoreAudio on macOS, deduplicated WASAPI on Windows) with **on-demand mic release when idle** (preserves Bluetooth A2DP stereo, turns off the OS mic indicator, and plays cleanly alongside Zoom/Meet/Discord).
  - Live 30 fps VU input level meter with peak hold, live input gain & mute controls (Linux PipeWire/PulseAudio), and a **3-second Mic + Transcription Test**.
  - **Top-Center Dynamic Island Notch** — floats cleanly at top-center with interruptible 60 fps spring morphing (compact idle pill → active 13-bar audio waveform → expanded live transcription card that auto-collapses after 3.4 s; draggable with double-click snap-back).
  - **3 Curated Studio Color Themes** (*Studio Amber*, *Braun Vermilion*, *Noir Ivory*) with live switching across Settings, Dynamic Island notch, Agent Log, and tray icon.
  - **System Tray Quick Switchers** for both **Microphone** and **Speech Model**.
- **Clean Cross-Platform Text Injection**:
  - Instant clipboard paste with terminal awareness (`Ctrl+Shift+V` in terminals, `Ctrl+V` / `Cmd+V` elsewhere) and automatic clipboard restore.
  - Optional live partial typing uses longest-common-prefix diffing instead of wiping the whole line.
  - **Push-to-Talk (`F8` hold)** alongside **Toggle Dictation (`F9` / `Ctrl+Space`)**, `"scratch that"` undo, and `"new line"` / `"new paragraph"` replacements.
- **Smart Agent Mode (`F10`)** — natural language desktop and developer commands routed through [Claude CLI](https://docs.anthropic.com/en/docs/claude-cli) (optional; dictation works completely offline without it).

---

## Model Benchmarks (CPU-Only Reference)

Measured on a 4-core laptop CPU (**Intel Core i7-10510U**, AVX2, 16 GB RAM, no GPU):

| Model ID | Engine | Cold Load | 5s Utterance | Peak RAM | Disk | Languages |
|---|---|---|---|---|---|---|
| `moonshine-small` *(default)* | Moonshine v2 | **0.60 s** | **1.09 s** *(streaming)* | ~380–580 MB | ~140 MB | English |
| `moonshine-medium` | Moonshine v2 | **0.85 s** | 1.93 s *(streaming)* | ~950 MB | ~280 MB | English |
| `parakeet-tdt-0.6b-v2` | `onnx-asr` INT8 + Silero VAD | 5.88 s | **1.26 s** *(4–5× RT)* | ~1.3 GB | ~660 MB | English |
| `parakeet-tdt-0.6b-v3` | `onnx-asr` INT8 + Silero VAD | ~6 s | ~1.3 s *(4–5× RT)* | ~1.3 GB | ~660 MB | 25 EU languages |
| `whisper-small.en` / `whisper-small` | `faster-whisper` INT8 + Silero VAD | ~1.5 s | ~2.0 s | ~600 MB | ~250 MB | English / 99+ |

---

## Cross-Platform Support Matrix

| Capability | Linux (X11 / XWayland) | macOS | Windows |
|---|---|---|---|
| Audio Capture & Mic Selection | PipeWire / PulseAudio (`pulsectl`, zero-drop routing, live gain/mute) + ALSA fallback | CoreAudio (`sounddevice`) | Deduplicated WASAPI (`sounddevice`) |
| Text Injection | `xclip` + `xdotool` (terminal-aware `Ctrl+Shift+V`) | `pbcopy`/`pbpaste` + `Cmd+V` (`pynput`) | Native Win32 Unicode clipboard + `Ctrl+V` / `Ctrl+Shift+V` |
| Active Window / Terminal Detection | `xdotool` + `psutil` | AppleScript (`osascript`) + `psutil` | Win32 `ctypes` + `psutil` |
| Background Auto-Start | `systemd --user` (`graphical-session.target`) | `LaunchAgent` (`~/Library/LaunchAgents`) | `HKCU\...\Run` + Start Menu shortcuts |
| Config Location | `~/.config/dictator/config.toml` | `~/Library/Application Support/dictator/config.toml` | `%APPDATA%\dictator\config.toml` |

---

## Installation

Download a prebuilt installer directly from the **[Latest GitHub Release](https://github.com/faisalahmedsifat/dictator/releases/latest)**, or run the one-line installer for your operating system.

---

### Linux (Ubuntu / Pop!_OS / Debian / Fedora / Arch)

#### Option A — Direct `.deb` Package (Ubuntu / Pop!_OS / Debian)
1. Download `dictator_2.3.1_amd64.deb` from **[GitHub Releases](https://github.com/faisalahmedsifat/dictator/releases/latest)**.
2. Install via your Software Center (double-click the `.deb`) or terminal:
   ```bash
   sudo apt install ./dictator_2.3.1_amd64.deb
   ```
3. Open **Dictator** from your Applications menu — the built-in **First-Run Setup Studio** launches automatically to verify your mic with a live level meter, download your speech model, pick a theme, and enable background auto-start (no terminal required; `dictator setup` also remains available for CLI users).

#### Option B — One-Line Installer (All Linux Distros)
First install system audio/X11 tools if not already present:
- **Ubuntu / Pop!_OS / Debian:** `sudo apt install xdotool xclip libportaudio2 libxcb-cursor0 libxcb-xinerama0 libxkbcommon-x11-0`
- **Fedora:** `sudo dnf install xdotool xclip portaudio`
- **Arch:** `sudo pacman -S xdotool xclip portaudio`

Then run:
```bash
curl -fsSL https://raw.githubusercontent.com/faisalahmedsifat/dictator/main/install.sh | bash
```

---

### macOS (Apple Silicon / Intel)

#### Option A — Native `.dmg` App Bundle (Apple Silicon)
1. Download `Dictator-2.3.1-macos-arm64.dmg` from **[GitHub Releases](https://github.com/faisalahmedsifat/dictator/releases/latest)**.
2. Open the `.dmg` and drag **Dictator.app** into **Applications**.
3. Open **Dictator.app** (if macOS warns about an unidentified developer, right-click **Dictator.app → Open** or run `xattr -dr com.apple.quarantine /Applications/Dictator.app`).
4. Complete the in-app **Setup Studio** (mic test, offline model download, LaunchAgent auto-start) and grant **Microphone** & **Accessibility** permissions under *System Settings → Privacy & Security*.

#### Option B — One-Line Installer (Apple Silicon & Intel)
```bash
brew install portaudio
curl -fsSL https://raw.githubusercontent.com/faisalahmedsifat/dictator/main/install.sh | bash
```
Grant **Microphone** and **Accessibility** permissions when macOS prompts, and Dictator will run as a menu-bar app with LaunchAgent auto-start.

---

### Windows (10 / 11, 64-bit)

#### Option A — Direct Windows Installer (`.exe`)
1. Download `DictatorSetup-2.3.1-windows-x64.exe` (or the portable `.zip`) from **[GitHub Releases](https://github.com/faisalahmedsifat/dictator/releases/latest)**.
2. Run the installer (no admin privileges required). If SmartScreen prompts, click **More info → Run anyway**.
3. The built-in **Setup Studio** opens on first launch to test your mic, download the speech model, pick a theme, and enable Windows Startup — no terminal needed.

#### Option B — One-Line PowerShell Installer
Open **PowerShell** and run:
```powershell
irm https://raw.githubusercontent.com/faisalahmedsifat/dictator/main/install.ps1 | iex
```
Automatically provisions Python 3.12 via `uv`, creates Start Menu shortcuts (`Dictator` & `Dictator Settings`), caches Moonshine v2 Small, and enables Windows Startup.

---

### Install via `uv` Tool (Developers, Any OS)

```bash
uv tool install --python 3.12 git+https://github.com/faisalahmedsifat/dictator.git
dictator setup
```

### Build Native Packages Locally

```bash
make package
```

### Docker (Linux)

```bash
make docker-build
make docker-run
```

---

## Usage

### Navigating to Settings & Choosing Your Microphone

Settings live directly inside the running Dictator app:
1. **System Tray:** Left-click the tray icon, or right-click → **Open Settings & Audio Devices...** (you can also switch microphones or models directly from the tray submenus).
2. **Floating Overlay:** Hover over the floating pill to reveal the subtle gear icon.
3. **Keyboard Shortcut:** Press **`Ctrl+Alt+,`** from any app.
4. **CLI / App Launcher:** Run `dictator-config` or open **Dictator Settings** from your OS launcher.

### Default Hotkeys (All Rebindable in Settings)

| Shortcut | Action |
|---|---|
| **F9** / **Ctrl+Space** | Toggle continuous dictation |
| **F8** *(hold)* | Push-to-Talk (hold to speak, release to transcribe & paste) |
| **Ctrl+Alt+,** | Open embedded Settings & Audio Studio |
| **F10** | Toggle Agent mode (Claude CLI) |
| **Shift+Alt+Space** | Toggle floating overlay |
| **Ctrl+Alt+Enter** | Toggle Agent log panel |
| **Ctrl+Shift+Enter** | Hide all UI |

### CLI Reference

```bash
dictator                             # Run the daemon in the foreground
dictator-config                      # Open Settings & Audio Studio standalone
dictator doctor                      # Verify display, mics, injection, model cache, and auto-start
dictator devices                     # List detected physical microphones
dictator models                      # List available & cached speech models
dictator models download parakeet-tdt-0.6b-v3
dictator setup                       # Pre-download default model, save config, install service
dictator service install|status|start|stop|restart|uninstall
```

---

## Troubleshooting

Run `dictator doctor` first — it checks display/OS permissions, audio server & microphones, `xdotool`/`xclip`, speech model cache, and background service health.

- **Linux service logs:** `journalctl --user -u dictator -f`
- **Reset/repair systemd unit:** `dictator service install`
- **No tray icon on GNOME:** Ensure the AppIndicator extension (`ubuntu-appindicators@ubuntu.com`) is enabled, or open Settings via **`Ctrl+Alt+,`** or the floating overlay's hover gear button.

---

## Architecture

```
src/dictator/
  cli.py            Unified CLI (run, settings, devices, models, doctor, service, setup)
  app.py            Main state machine, global hotkeys, Push-to-Talk, live reload
  config.py         Cross-platform TOML config & mtime watcher (platformdirs)
  devices.py        PipeWire/PulseAudio, CoreAudio, and deduplicated WASAPI mic manager
  audio.py          Native 16 kHz capture, polyphase fallback, MicLevelMonitor, non-blocking chimes
  transcriber.py    Pluggable STT (Moonshine v2, Parakeet TDT INT8, Faster-Whisper + Silero VAD)
  inject.py         Cross-platform clipboard paste (terminal-aware) + longest-common-prefix diffing
  context.py        Active window, terminal, and project directory inference
  agent.py          Claude CLI voice command routing & OS action handlers
  service.py        Cross-platform auto-start (systemd / LaunchAgent / Windows Run) & diagnostics
  settings_app.py   Embedded & standalone PySide6 Settings & Audio Studio
  wake_listener.py  Optional OpenWakeWord ("Hey Jarvis") listener
  ui/
    monitor.py      Qt UI thread bridge, persistent system tray + mic/model submenus, embedded Settings
    main_panel.py   Floating transparent overlay with hover Settings trigger
    log_panel.py    Agent markdown response overlay
    widgets.py      StatusPill, ThinkingDots, audio-reactive VisualizerBar
    icons.py        Lucide-style vector SVG icon renderer
    theme.py        Palette, typography, and motion tokens
packaging/
  dictator.spec     Cross-platform PyInstaller bundle spec (Linux / macOS .app / Windows .exe)
  dictator.iss      Windows Inno Setup installer script
```

## License

MIT
