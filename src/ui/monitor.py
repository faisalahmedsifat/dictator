"""OverlayMonitor: thread-safe bridge between the app and the Qt UI thread.

Public methods may be called from ANY thread; they only enqueue messages.
A QTimer in the Qt thread drains the queue and drives the widgets.
"""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from . import theme
from .log_panel import LogOverlayPanel
from .main_panel import MainOverlayPanel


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

    # --- Qt thread ---

    def _run(self) -> None:
        app = QApplication([])
        app.setQuitOnLastWindowClosed(False)
        self._apply_fonts(app)

        self.main_panel = MainOverlayPanel()
        self.log_panel = LogOverlayPanel()
        self.log_panel.hide()

        timer = QTimer()
        timer.timeout.connect(self._drain_queue)
        timer.start(33)
        app.exec()
        self._stop_event.set()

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


monitor = OverlayMonitor()
