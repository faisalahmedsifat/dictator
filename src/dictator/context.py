"""Cross-platform active window & project context detection (Linux X11, macOS, Windows)."""
from __future__ import annotations

import os
import re
import subprocess
import sys

import psutil

IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"

TERMINAL_NAMES = (
    "gnome-terminal",
    "konsole",
    "alacritty",
    "kitty",
    "xterm",
    "uxterm",
    "terminator",
    "wezterm",
    "tilix",
    "foot",
    "ghostty",
    "st",
    "urxvt",
    "xfce4-terminal",
    "mate-terminal",
    # macOS
    "terminal",
    "iterm",
    "iterm2",
    "warp",
    # Windows
    "windowsterminal",
    "wt.exe",
    "cmd.exe",
    "powershell",
    "pwsh",
    "mintty",
    "conemu",
)


def _linux_active_window() -> tuple[str, int | None, str]:
    try:
        win_id = subprocess.check_output(
            ["xdotool", "getactivewindow"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "", None, ""

    title, wclass, pid = "", "", None
    try:
        title = subprocess.check_output(
            ["xdotool", "getwindowname", win_id], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        pass
    try:
        wclass = subprocess.check_output(
            ["xdotool", "getwindowclassname", win_id], text=True, stderr=subprocess.DEVNULL
        ).strip().lower()
    except Exception:
        pass
    try:
        pid = int(
            subprocess.check_output(
                ["xdotool", "getwindowpid", win_id], text=True, stderr=subprocess.DEVNULL
            ).strip()
        )
    except Exception:
        pass
    return title, pid, wclass


def _macos_active_window() -> tuple[str, int | None, str]:
    script = (
        'tell application "System Events"\n'
        "  set frontApp to first application process whose frontmost is true\n"
        "  set appName to name of frontApp\n"
        "  set appPid to unix id of frontApp\n"
        '  set winTitle to ""\n'
        "  try\n"
        "    set winTitle to name of front window of frontApp\n"
        "  end try\n"
        '  return appName & "|||" & appPid & "|||" & winTitle\n'
        "end tell"
    )
    try:
        out = subprocess.check_output(
            ["osascript", "-e", script], text=True, stderr=subprocess.DEVNULL, timeout=1.5
        ).strip()
        parts = out.split("|||", 2)
        if len(parts) == 3:
            app_name = parts[0].strip().lower()
            pid = int(parts[1]) if parts[1].isdigit() else None
            return parts[2].strip(), pid, app_name
    except Exception:
        pass
    return "", None, ""


def _windows_active_window() -> tuple[str, int | None, str]:
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", None, ""

        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value

        pid_val = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
        pid = int(pid_val.value) if pid_val.value else None
        proc_name = ""
        if pid:
            try:
                proc_name = psutil.Process(pid).name().lower()
            except Exception:
                pass
        return title, pid, proc_name
    except Exception:
        return "", None, ""


def get_active_window_info() -> tuple[str, int | None, str]:
    """Return (window_title, pid, app_or_class_name_lower) on Linux, macOS, or Windows."""
    if IS_LINUX:
        return _linux_active_window()
    if IS_MACOS:
        return _macos_active_window()
    if IS_WINDOWS:
        return _windows_active_window()
    return "", None, ""


def is_active_window_terminal() -> bool:
    """Return True if the currently focused window is a terminal emulator."""
    _title, pid, wclass = get_active_window_info()
    if wclass and any(t in wclass for t in TERMINAL_NAMES):
        return True
    if pid:
        try:
            proc = psutil.Process(pid)
            name = proc.name().lower()
            cmdline = " ".join(proc.cmdline()).lower()
            if any(t in name or t in cmdline for t in TERMINAL_NAMES):
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return False


def get_shell_cwd(pid: int) -> str | None:
    try:
        parent = psutil.Process(pid)
        for child in parent.children(recursive=True):
            if child.name().lower().rstrip(".exe") in ("bash", "zsh", "fish", "sh", "pwsh", "powershell", "cmd"):
                return child.cwd()
        return parent.cwd()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def find_project_in_workspace(project_name: str) -> str | None:
    roots = [
        os.path.expanduser("~/Workspace"),
        os.path.expanduser("~/Projects"),
        os.path.expanduser("~/Dev"),
        os.path.expanduser("~/git"),
    ]
    for root in roots:
        if not os.path.exists(root):
            continue
        target = os.path.join(root, project_name)
        if os.path.isdir(target):
            return target
        try:
            for item in os.listdir(root):
                sub_path = os.path.join(root, item)
                if os.path.isdir(sub_path):
                    target_sub = os.path.join(sub_path, project_name)
                    if os.path.isdir(target_sub):
                        return target_sub
        except PermissionError:
            continue
    return None


def infer_project_context() -> str | None:
    """Infer the active project directory from the focused terminal or IDE window."""
    title, pid, wclass = get_active_window_info()
    if not title and pid is None:
        return None

    if pid and (any(t in wclass for t in TERMINAL_NAMES) or is_active_window_terminal()):
        cwd = get_shell_cwd(pid)
        if cwd:
            return cwd

    if "Visual Studio Code" in title or "Code" in title:
        parts = title.split(" - ")
        if len(parts) >= 2:
            path = find_project_in_workspace(parts[-2].strip())
            if path:
                return path

    match = re.search(r"([~/][a-zA-Z0-9_\-/]+|[A-Za-z]:\\[^\s\"']+)", title)
    if match:
        return os.path.expanduser(match.group(1))

    return None
