"""Cross-platform background startup / service management & diagnostics (Linux, macOS, Windows)."""
from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import config as cfg_mod
from . import devices as devices_mod
from . import inject as inject_mod
from . import transcriber as tr_mod

IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"

SERVICE_NAME = "dictator.service"
SERVICE_PATH = Path.home() / ".config" / "systemd" / "user" / SERVICE_NAME
DESKTOP_PATH = Path.home() / ".local" / "share" / "applications" / "dictator-config.desktop"
APP_DESKTOP_PATH = Path.home() / ".local" / "share" / "applications" / "dictator.desktop"

MACOS_LABEL = "com.dictator.app"
MACOS_PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{MACOS_LABEL}.plist"

WIN_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WIN_RUN_VALUE = "Dictator"


def _resolve_launcher_argv() -> tuple[list[str], list[str]]:
    """Return (daemon_argv, settings_argv) for frozen PyInstaller bundle OR Python install."""
    if getattr(sys, "frozen", False):
        exe = str(Path(sys.executable).resolve())
        return [exe, "run"], [exe, "settings"]

    venv_python = Path(sys.executable).resolve()
    venv_dir = venv_python.parent
    exe_suffix = ".exe" if IS_WINDOWS else ""
    local_dictator = venv_dir / f"dictator{exe_suffix}"
    local_config = venv_dir / f"dictator-config{exe_suffix}"

    if local_dictator.is_file():
        daemon_argv = [str(local_dictator), "run"]
    elif shutil.which("dictator"):
        daemon_argv = [shutil.which("dictator") or "dictator", "run"]
    else:
        daemon_argv = [str(venv_python), "-u", "-m", "dictator.cli", "run"]

    if local_config.is_file():
        settings_argv = [str(local_config)]
    elif shutil.which("dictator-config"):
        settings_argv = [shutil.which("dictator-config") or "dictator-config"]
    else:
        settings_argv = [str(venv_python), "-m", "dictator.settings_app"]

    return daemon_argv, settings_argv


def service_backend_label() -> str:
    if IS_LINUX:
        return "systemd --user (Linux)"
    if IS_MACOS:
        return "LaunchAgent (macOS)"
    if IS_WINDOWS:
        return "Windows Startup (HKCU)"
    return "Background Service"


def generate_service_unit() -> str:
    """Generate a resilient Linux systemd user unit (never hardcodes DISPLAY)."""
    daemon_argv, _ = _resolve_launcher_argv()
    daemon_cmd = " ".join(f'"{a}"' if " " in a else a for a in daemon_argv)
    user_local_bin = str(Path.home() / ".local" / "bin")
    base_path = f"{user_local_bin}:/usr/local/bin:/usr/bin:/bin"

    return f"""[Unit]
Description=Dictator - Local Voice Dictation & Assistant
PartOf=graphical-session.target
After=graphical-session.target pipewire-pulse.service pulseaudio.service sound.target
StartLimitBurst=5
StartLimitIntervalSec=60

[Service]
Type=simple
Environment=PYTHONUNBUFFERED=1
Environment=QT_QPA_PLATFORM=xcb
Environment=QT_LOGGING_RULES=*.warning=false
Environment=PATH={base_path}
ExecStart={daemon_cmd}
Restart=on-failure
RestartSec=3

[Install]
WantedBy=graphical-session.target
"""


def install_service(start: bool = True) -> tuple[bool, str]:
    """Install/repair background auto-start on Linux, macOS, or Windows."""
    daemon_argv, settings_argv = _resolve_launcher_argv()

    if IS_LINUX:
        try:
            SERVICE_PATH.parent.mkdir(parents=True, exist_ok=True)
            SERVICE_PATH.write_text(generate_service_unit(), encoding="utf-8")

            settings_cmd = " ".join(f'"{a}"' if " " in a else a for a in settings_argv)
            daemon_cmd = " ".join(f'"{a}"' if " " in a else a for a in daemon_argv)
            DESKTOP_PATH.parent.mkdir(parents=True, exist_ok=True)
            DESKTOP_PATH.write_text(
                f"""[Desktop Entry]
Type=Application
Name=Dictator Settings
Comment=Configure Dictator microphones, speech models, and shortcuts
Exec={settings_cmd}
Icon=audio-input-microphone
Terminal=false
Categories=AudioVideo;Utility;Settings;
""",
                encoding="utf-8",
            )
            APP_DESKTOP_PATH.write_text(
                f"""[Desktop Entry]
Type=Application
Name=Dictator
Comment=Local offline voice dictation & assistant
Exec={daemon_cmd}
Icon=audio-input-microphone
Terminal=false
Categories=AudioVideo;Utility;
""",
                encoding="utf-8",
            )

            env_vars = [
                v
                for v in ("DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
                if os.environ.get(v)
            ]
            if env_vars:
                subprocess.run(
                    ["systemctl", "--user", "import-environment", *env_vars],
                    check=False,
                    capture_output=True,
                )

            subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, capture_output=True)
            subprocess.run(["systemctl", "--user", "enable", "dictator"], check=True, capture_output=True)
            if start:
                subprocess.run(["systemctl", "--user", "reset-failed", "dictator"], check=False, capture_output=True)
                subprocess.run(["systemctl", "--user", "restart", "dictator"], check=True, capture_output=True)
            return True, f"Installed systemd service at {SERVICE_PATH}"
        except Exception as e:
            return False, f"Failed to install Linux service: {e}"

    if IS_MACOS:
        try:
            MACOS_PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
            log_dir = cfg_mod.DATA_DIR / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            plist = {
                "Label": MACOS_LABEL,
                "ProgramArguments": daemon_argv,
                "RunAtLoad": True,
                "KeepAlive": {"SuccessfulExit": False},
                "StandardOutPath": str(log_dir / "dictator.out.log"),
                "StandardErrorPath": str(log_dir / "dictator.err.log"),
                "EnvironmentVariables": {
                    "PYTHONUNBUFFERED": "1",
                    "PATH": f"{Path.home() / '.local' / 'bin'}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
                },
            }
            with open(MACOS_PLIST_PATH, "wb") as f:
                plistlib.dump(plist, f)
            subprocess.run(["launchctl", "unload", str(MACOS_PLIST_PATH)], check=False, capture_output=True)
            if start:
                subprocess.run(["launchctl", "load", "-w", str(MACOS_PLIST_PATH)], check=True, capture_output=True)
            return True, f"Installed macOS LaunchAgent at {MACOS_PLIST_PATH}"
        except Exception as e:
            return False, f"Failed to install macOS LaunchAgent: {e}"

    if IS_WINDOWS:
        try:
            import winreg

            cmd = " ".join(f'"{a}"' if " " in a else a for a in daemon_argv)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, WIN_RUN_VALUE, 0, winreg.REG_SZ, cmd)
            if start:
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.Popen(daemon_argv, creationflags=flags)
            return True, "Registered Dictator in Windows Startup (HKCU Run)."
        except Exception as e:
            return False, f"Failed to register Windows startup: {e}"

    return False, f"Unsupported platform: {sys.platform}"


def uninstall_service() -> tuple[bool, str]:
    if IS_LINUX:
        try:
            subprocess.run(["systemctl", "--user", "stop", "dictator"], check=False, capture_output=True)
            subprocess.run(["systemctl", "--user", "disable", "dictator"], check=False, capture_output=True)
            for p in (SERVICE_PATH, DESKTOP_PATH, APP_DESKTOP_PATH):
                if p.exists():
                    p.unlink()
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=False, capture_output=True)
            return True, "Removed Linux systemd service and desktop launchers."
        except Exception as e:
            return False, str(e)

    if IS_MACOS:
        try:
            subprocess.run(["launchctl", "unload", str(MACOS_PLIST_PATH)], check=False, capture_output=True)
            if MACOS_PLIST_PATH.exists():
                MACOS_PLIST_PATH.unlink()
            return True, "Removed macOS LaunchAgent."
        except Exception as e:
            return False, str(e)

    if IS_WINDOWS:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, WIN_RUN_VALUE)
                except FileNotFoundError:
                    pass
            return True, "Removed Dictator from Windows Startup."
        except Exception as e:
            return False, str(e)

    return False, "Unsupported platform"


def service_status() -> str:
    """Return 'active', 'inactive', 'failed', or 'not-installed'."""
    if IS_LINUX:
        if not SERVICE_PATH.exists():
            return "not-installed"
        try:
            res = subprocess.run(
                ["systemctl", "--user", "is-active", "dictator"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.stdout.strip() or "unknown"
        except Exception:
            return "unknown"

    if IS_MACOS:
        if not MACOS_PLIST_PATH.exists():
            return "not-installed"
        try:
            res = subprocess.run(["launchctl", "list", MACOS_LABEL], capture_output=True, text=True, timeout=5)
            return "active" if res.returncode == 0 else "inactive"
        except Exception:
            return "unknown"

    if IS_WINDOWS:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_RUN_KEY, 0, winreg.KEY_READ) as key:
                winreg.QueryValueEx(key, WIN_RUN_VALUE)
            return "active"
        except FileNotFoundError:
            return "not-installed"
        except Exception:
            return "unknown"

    return "unknown"


def control_service(action: str) -> tuple[bool, str]:
    if action not in ("start", "stop", "restart"):
        return False, f"Invalid action: {action}"

    if IS_LINUX:
        try:
            if action in ("start", "restart"):
                env_vars = [
                    v
                    for v in ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS")
                    if os.environ.get(v)
                ]
                if env_vars:
                    subprocess.run(
                        ["systemctl", "--user", "import-environment", *env_vars],
                        check=False,
                        capture_output=True,
                    )
                subprocess.run(["systemctl", "--user", "reset-failed", "dictator"], check=False, capture_output=True)
            res = subprocess.run(
                ["systemctl", "--user", action, "dictator"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if res.returncode != 0:
                return False, res.stderr.strip() or f"systemctl {action} failed"
            return True, f"Service {action}ed."
        except Exception as e:
            return False, str(e)

    if IS_MACOS:
        try:
            if action in ("stop", "restart"):
                subprocess.run(["launchctl", "unload", str(MACOS_PLIST_PATH)], check=False, capture_output=True)
            if action in ("start", "restart"):
                subprocess.run(["launchctl", "load", "-w", str(MACOS_PLIST_PATH)], check=True, capture_output=True)
            return True, f"LaunchAgent {action}ed."
        except Exception as e:
            return False, str(e)

    if IS_WINDOWS:
        if action in ("start", "restart"):
            daemon_argv, _ = _resolve_launcher_argv()
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(daemon_argv, creationflags=flags)
            return True, "Dictator started."
        return True, "Close Dictator from the system tray to stop."

    return False, "Unsupported platform"


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str
    hint: str = ""


def run_diagnostics() -> list[CheckResult]:
    checks: list[CheckResult] = []
    cfg = cfg_mod.load()

    # 1. Platform / Display
    if IS_LINUX:
        disp = os.environ.get("DISPLAY", "")
        session_type = os.environ.get("XDG_SESSION_TYPE", "unknown")
        checks.append(
            CheckResult(
                name="Display (Linux X11)",
                ok=bool(disp),
                detail=f"DISPLAY={disp or 'unset'} (session={session_type})",
                hint="Dictator requires an active X11/XWayland session." if not disp else "",
            )
        )
    elif IS_MACOS:
        checks.append(
            CheckResult(
                name="Platform (macOS)",
                ok=True,
                detail="Grant Accessibility & Microphone permissions in System Settings -> Privacy & Security",
            )
        )
    elif IS_WINDOWS:
        checks.append(CheckResult(name="Platform (Windows)", ok=True, detail="Windows desktop environment ready"))

    # 2. Audio server & microphones
    srv = devices_mod.pulse_server_name()
    mics = devices_mod.list_inputs()
    resolved, reason = devices_mod.resolve(
        cfg.audio.preferred_device or None,
        cfg.audio.preferred_source_name or None,
    )
    checks.append(
        CheckResult(
            name="Audio & Microphones",
            ok=len(mics) > 0,
            detail=f"{srv} — {len(mics)} mic(s); active: {resolved.name if resolved else 'none'} ({reason})",
            hint="Connect a microphone or check OS audio permissions." if not mics else "",
        )
    )

    # 3. Text injection tools
    if IS_LINUX:
        has_xd = inject_mod.has_xdotool()
        has_xc = inject_mod.has_xclip()
        checks.append(
            CheckResult(
                name="Text Injection (xdotool / xclip)",
                ok=has_xd and has_xc,
                detail=f"xdotool={'OK' if has_xd else 'MISSING'}, xclip={'OK' if has_xc else 'MISSING'}",
                hint="Install with: sudo apt install xdotool xclip" if not (has_xd and has_xc) else "",
            )
        )
    else:
        checks.append(
            CheckResult(
                name="Text Injection",
                ok=True,
                detail="Native clipboard + pynput keyboard controller",
            )
        )

    # 4. Speech model cache
    spec = tr_mod.get_model_spec(cfg.transcription.model)
    cached = tr_mod.is_model_downloaded(spec.id)
    checks.append(
        CheckResult(
            name="Speech Model",
            ok=cached,
            detail=f"{spec.name} ({spec.id}) — {'Cached locally' if cached else 'Not downloaded yet'}",
            hint=f"Run: dictator models download {spec.id}" if not cached else "",
        )
    )

    # 5. Background service
    st = service_status()
    hardcoded_disp = False
    if IS_LINUX and SERVICE_PATH.exists():
        hardcoded_disp = "Environment=DISPLAY=" in SERVICE_PATH.read_text(encoding="utf-8", errors="ignore")
    checks.append(
        CheckResult(
            name=f"Auto-Start ({service_backend_label()})",
            ok=(st == "active" and not hardcoded_disp),
            detail=f"status={st}" + (" (hardcoded DISPLAY!)" if hardcoded_disp else ""),
            hint="Run: dictator service install" if (st != "active" or hardcoded_disp) else "",
        )
    )

    # 6. Claude CLI (optional)
    claude = cfg.agent.claude_path.strip() or shutil.which("claude")
    checks.append(
        CheckResult(
            name="Claude CLI (Agent Mode)",
            ok=bool(claude),
            detail=claude or "Not found (optional — dictation works 100% offline)",
        )
    )

    return checks
