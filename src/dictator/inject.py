"""Cross-platform text injection (Linux X11, macOS, Windows): clipboard paste + minimal diffing."""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time

from .context import is_active_window_terminal

IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"

_clipboard_lock = threading.Lock()
_kb = None
_Key = None


def _get_kb():
    """Lazily initialize pynput keyboard Controller so headless CLI calls don't require DISPLAY."""
    global _kb, _Key
    if _kb is None:
        from pynput.keyboard import Controller, Key

        _kb = Controller()
        _Key = Key
    return _kb, _Key


def has_xclip() -> bool:
    return shutil.which("xclip") is not None


def has_xdotool() -> bool:
    return shutil.which("xdotool") is not None


# ---------------------------------------------------------------------------
# Cross-platform clipboard helpers
# ---------------------------------------------------------------------------


def _get_clipboard() -> str | None:
    if IS_LINUX:
        if not has_xclip():
            return None
        try:
            res = subprocess.run(
                ["xclip", "-o", "-selection", "clipboard"],
                capture_output=True,
                timeout=0.5,
                check=False,
            )
            return res.stdout.decode("utf-8", errors="replace") if res.returncode == 0 else None
        except Exception:
            return None

    if IS_MACOS:
        try:
            res = subprocess.run(["pbpaste"], capture_output=True, timeout=0.5, check=False)
            return res.stdout.decode("utf-8", errors="replace") if res.returncode == 0 else None
        except Exception:
            return None

    if IS_WINDOWS:
        try:
            import ctypes

            CF_UNICODETEXT = 13
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            if not user32.OpenClipboard(0):
                return None
            try:
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if not handle:
                    return None
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return None
                try:
                    return ctypes.wstring_at(ptr)
                finally:
                    kernel32.GlobalUnlock(handle)
            finally:
                user32.CloseClipboard()
        except Exception:
            return None

    return None


def _set_clipboard(text: str) -> bool:
    if IS_LINUX:
        if not has_xclip():
            return False
        try:
            proc = subprocess.Popen(
                ["xclip", "-i", "-selection", "clipboard"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            assert proc.stdin is not None
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
            proc.wait(timeout=0.5)
            return proc.returncode == 0
        except Exception:
            return False

    if IS_MACOS:
        try:
            res = subprocess.run(
                ["pbcopy"],
                input=text.encode("utf-8"),
                timeout=0.5,
                check=False,
            )
            return res.returncode == 0
        except Exception:
            return False

    if IS_WINDOWS:
        try:
            import ctypes

            CF_UNICODETEXT = 13
            GMEM_MOVEABLE = 0x0002
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            encoded = (text + "\0").encode("utf-16-le")
            if not user32.OpenClipboard(0):
                return False
            try:
                user32.EmptyClipboard()
                hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
                if not hmem:
                    return False
                ptr = kernel32.GlobalLock(hmem)
                ctypes.memmove(ptr, encoded, len(encoded))
                kernel32.GlobalUnlock(hmem)
                user32.SetClipboardData(CF_UNICODETEXT, hmem)
                return True
            finally:
                user32.CloseClipboard()
        except Exception:
            return False

    return False


def _send_paste_shortcut() -> None:
    if IS_LINUX:
        if not has_xdotool():
            return
        shortcut = "ctrl+shift+v" if is_active_window_terminal() else "ctrl+v"
        subprocess.run(
            ["xdotool", "key", "--clearmodifiers", shortcut],
            check=False,
            stderr=subprocess.DEVNULL,
        )
        return

    if IS_MACOS:
        kb, Key = _get_kb()
        with kb.pressed(Key.cmd):
            kb.tap("v")
        return

    if IS_WINDOWS:
        kb, Key = _get_kb()
        if is_active_window_terminal():
            with kb.pressed(Key.ctrl, Key.shift):
                kb.tap("v")
        else:
            with kb.pressed(Key.ctrl):
                kb.tap("v")


def _paste_via_clipboard(text: str, restore_clipboard: bool = True) -> bool:
    if IS_LINUX and (not has_xclip() or not has_xdotool()):
        return False

    with _clipboard_lock:
        previous = _get_clipboard() if restore_clipboard else None
        if not _set_clipboard(text):
            return False
        _send_paste_shortcut()

        if restore_clipboard and previous is not None:
            def _restore(prev: str) -> None:
                time.sleep(0.18)
                with _clipboard_lock:
                    _set_clipboard(prev)

            threading.Thread(target=_restore, args=(previous,), daemon=True).start()

    return True


def type_text_direct(text: str) -> None:
    """Type text directly character-by-character (xdotool on Linux, pynput on macOS/Windows)."""
    if not text:
        return
    if IS_LINUX and has_xdotool():
        parts = text.split("\n")
        for idx, part in enumerate(parts):
            if part:
                subprocess.run(
                    ["xdotool", "type", "--delay", "1", "--clearmodifiers", "--", part],
                    check=False,
                    stderr=subprocess.DEVNULL,
                )
            if idx < len(parts) - 1:
                subprocess.run(
                    ["xdotool", "key", "--clearmodifiers", "Return"],
                    check=False,
                    stderr=subprocess.DEVNULL,
                )
        return

    kb, Key = _get_kb()
    parts = text.split("\n")
    for idx, part in enumerate(parts):
        if part:
            kb.type(part)
        if idx < len(parts) - 1:
            kb.tap(Key.enter)


def type_text(
    text: str,
    *,
    method: str = "auto",
    restore_clipboard: bool = True,
) -> None:
    """Inject text into the active window using clipboard paste or direct typing."""
    if not text:
        return
    if method in ("auto", "clipboard"):
        if _paste_via_clipboard(text, restore_clipboard=restore_clipboard):
            return
    type_text_direct(text)


def backspace(n: int) -> None:
    if n <= 0:
        return
    if IS_LINUX and has_xdotool():
        cmd = ["xdotool", "key", "--delay", "1", "--clearmodifiers"] + ["BackSpace"] * n
        subprocess.run(cmd, check=False, stderr=subprocess.DEVNULL)
        return
    kb, Key = _get_kb()
    for _ in range(n):
        kb.tap(Key.backspace)


def common_prefix_len(a: str, b: str) -> int:
    limit = min(len(a), len(b))
    i = 0
    while i < limit and a[i] == b[i]:
        i += 1
    return i


def apply_partial_diff(old_text: str, new_text: str) -> None:
    if old_text == new_text:
        return
    prefix = common_prefix_len(old_text, new_text)
    to_delete = len(old_text) - prefix
    to_insert = new_text[prefix:]
    if to_delete > 0:
        backspace(to_delete)
    if to_insert:
        type_text_direct(to_insert)
