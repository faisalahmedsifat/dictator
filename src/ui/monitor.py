"""OverlayMonitor: thread-safe bridge between the app and the Qt UI thread.

Public methods may be called from ANY thread; they only enqueue messages.
A QTimer in the Qt thread drains the queue and drives the widgets.
"""
from __future__ import annotations

import queue
import subprocess
import threading

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import theme
from .log_panel import LogOverlayPanel
from .main_panel import MainOverlayPanel


def _make_tray_icon(color: str = "#38BDF8") -> QIcon:
    """Draw a simple rounded-rect mic-dot icon."""
    pix = QPixmap(64, 64)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor(0, 0, 0, 0))
    p.setBrush(QColor(color))
    p.drawEllipse(12, 12, 40, 40)  # mic head
    p.drawRoundedRect(26, 40, 12, 16, 6, 6)  # stem
    p.end()
    return QIcon(pix)


class OverlayMonitor:
    def __init__(self):
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="ui")
        self.main_panel: MainOverlayPanel | None = None
        self.log_panel: LogOverlayPanel | None = None

    # --- public API (any thread; only touches queue.Queue) ---

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._queue.put(("quit", None))
        self._thread.join(timeout=2)
        self._stop_event.set()

    def update_text(self, text: str) -> None:
        self._queue.put(("text", text))

    def update_status(self, status: str) -> None:
        self._queue.put(("status", status))

    def show_agent_response(self, text: str) -> None:
        self._queue.put(("agent", text))

    def toggle(self) -> None:
        self._queue.put(("toggle_main", None))

    def toggle_log(self) -> None:
        self._queue.put(("toggle_log", None))

    def hide_all(self) -> None:
        self._queue.put(("hide_all", None))

    def update_log(self, text: str) -> None:
        self._queue.put(("log", text))

    def update_log_user(self, text: str) -> None:
        self._queue.put(("log_user", text))

    def apply_settings(self, ui_cfg) -> None:
        self._queue.put(("settings", ui_cfg))

    def set_state_label(self, label: str) -> None:
        """Update the tray tooltip."""
        self._queue.put(("state_label", label))

    # --- Qt thread ---

    def _run(self) -> None:
        app = QApplication([])
        app.setQuitOnLastWindowClosed(False)
        app.setApplicationName("Dictator")
        self._apply_fonts(app)

        self.main_panel = MainOverlayPanel()
        self.log_panel = LogOverlayPanel()
        self.log_panel.hide()

        self._setup_tray()

        timer = QTimer()
        timer.timeout.connect(self._drain_queue)
        timer.start(33)
        app.exec()
        self._stop_event.set()

    def _setup_tray(self) -> None:
        """System tray icon with quick actions."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            print("[UI] No system tray available")
            return

        self._tray = QSystemTrayIcon(_make_tray_icon())
        self._tray.setToolTip("Dictator")

        menu = QMenu()
        settings_action = QAction("Open Settings")
        settings_action.triggered.connect(self._open_settings)
        menu.addAction(settings_action)
        self._tray_toggle_overlay = QAction("Hide Overlay")
        self._tray_toggle_overlay.triggered.connect(self.toggle)
        menu.addAction(self._tray_toggle_overlay)
        self._tray_toggle_log = QAction("Hide Log Panel")
        self._tray_toggle_log.triggered.connect(self.toggle_log)
        menu.addAction(self._tray_toggle_log)
        menu.addSeparator()
        quit_action = QAction("Quit Dictator")
        quit_action.triggered.connect(self._quit_app)
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)
        self._tray.show()

    def _open_settings(self) -> None:
        """Spawn the standalone settings app (fire and forget)."""
        import sys
        try:
            subprocess.Popen(
                [sys.executable, "-m", "src.settings_app"],
                cwd=str(__import__("pathlib").Path(__file__).resolve().parent.parent.parent),
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            print(f"[UI] Could not open settings: {e}")

    def _quit_app(self) -> None:
        import os
        os.kill(os.getpid(), 15)  # SIGTERM; main app handles cleanup

    def _apply_fonts(self, app: QApplication) -> None:
        from PySide6.QtGui import QFontDatabase
        db = QFontDatabase.families()
        fam = theme.resolve_font(db, theme.FONT_STACK, app.font().family())
        mono = theme.resolve_font(db, theme.MONO_STACK, "monospace")
        app.setFont(app.font())
        self.font_family = fam
        self.mono_family = mono

    def _drain_queue(self) -> None:
        while True:
            try:
                kind, data = self._queue.get_nowait()
            except queue.Empty:
                return

            if kind == "quit":
                from PySide6.QtWidgets import QApplication
                QApplication.quit()
                return

            main, log = self.main_panel, self.log_panel

            if kind == "text" and main:
                main.set_text(str(data), theme.TEXT)
            elif kind == "agent" and main and log:
                main.set_text(str(data), theme.ACCENT_AGENT)
                log.append_agent(str(data))
            elif kind == "status" and main:
                main.set_status(str(data))
                if getattr(self, "_tray", None):
                    _, label = theme.STATUS.get(str(data), theme.STATUS["idle"])
                    self._tray.setToolTip(f"Dictator - {label}")
                if log:
                    if data == "agent":
                        log.show_animated()
                    elif data == "idle":
                        log.hide_animated()
            elif kind == "toggle_main" and main:
                main.toggle()
            elif kind == "toggle_log" and log:
                log.toggle()
            elif kind == "hide_all":
                if main:
                    main.hide_animated()
                if log:
                    log.hide_animated()
            elif kind == "log_user" and log:
                log.append_user(str(data))
            elif kind == "log" and log:
                log.append_stream_line(str(data))
            elif kind == "settings":
                if main:
                    main.apply_settings(data)
            elif kind == "state_label":
                if getattr(self, "_tray", None):
                    self._tray.setToolTip(f"Dictator - {data}")
            if main and getattr(self, "_tray_toggle_overlay", None):
                self._tray_toggle_overlay.setText(
                    "Hide Overlay" if main.isVisible() else "Show Overlay"
                )


monitor = OverlayMonitor()
