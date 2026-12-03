"""OverlayMonitor: thread-safe Qt UI bridge hosting overlay, agent log, tray icon, AND embedded Settings.

Key fixes & architecture:
  - Keeps self._tray_menu, submenus, and action groups as persistent instance references
    so PySide6 never garbage-collects the system tray menu (critical for GNOME AppIndicator).
  - Eagerly populates Microphone and Speech Model submenus AND refreshes them live so
    D-Bus StatusNotifierItem menus always render all entries reliably.
  - Embeds SettingsWindow directly inside the running Qt QApplication: clicking the tray
    icon, choosing "Open Settings...", clicking the overlay gear icon, or pressing
    Ctrl+Alt+, opens Settings instantaneously in-process and applies changes live.
"""
from __future__ import annotations

import os
import queue
import signal
import threading
from typing import Callable

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import devices as devices_mod
from .. import transcriber as tr_mod
from . import icons, theme
from .log_panel import LogOverlayPanel
from .main_panel import MainOverlayPanel


class OverlayMonitor:
    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="ui")
        self.main_panel: MainOverlayPanel | None = None
        self.log_panel: LogOverlayPanel | None = None
        self._settings_win = None  # Lazy-created embedded SettingsWindow

        # Persistent tray object references (prevents PySide6 GC breaking GNOME/macOS/Win menus!)
        self._tray: QSystemTrayIcon | None = None
        self._tray_menu: QMenu | None = None
        self._mic_menu: QMenu | None = None
        self._model_menu: QMenu | None = None
        self._mic_group: QActionGroup | None = None
        self._model_group: QActionGroup | None = None

        self._active_device_id: str = ""
        self._active_device_name: str = ""
        self._active_model_id: str = ""
        self._active_model_name: str = ""
        self._current_status: str = "idle"
        self._show_overlay_on_start: bool = True
        self._started: bool = False

        self._on_toggle_dictation: Callable[[], None] | None = None
        self._on_toggle_agent: Callable[[], None] | None = None
        self._on_select_mic: Callable[[devices_mod.AudioDevice | None], None] | None = None
        self._on_select_model: Callable[[str], None] | None = None
        self._on_config_saved: Callable[[object], None] | None = None

    def set_callbacks(
        self,
        *,
        on_toggle_dictation: Callable[[], None] | None = None,
        on_toggle_agent: Callable[[], None] | None = None,
        on_select_mic: Callable[[devices_mod.AudioDevice | None], None] | None = None,
        on_select_model: Callable[[str], None] | None = None,
        on_config_saved: Callable[[object], None] | None = None,
    ) -> None:
        self._on_toggle_dictation = on_toggle_dictation
        self._on_toggle_agent = on_toggle_agent
        self._on_select_mic = on_select_mic
        self._on_select_model = on_select_model
        self._on_config_saved = on_config_saved

    # --- public thread-safe API ---

    def start(self, *, show_overlay: bool = True) -> None:
        if self._started:
            return
        self._show_overlay_on_start = show_overlay
        self._started = True
        self._thread.start()

    def is_started(self) -> bool:
        return self._started

    def reveal_daemon_ui(self) -> None:
        self._queue.put(("reveal_daemon_ui", None))

    def run_first_run_setup(
        self,
        cfg,
        *,
        allow_service_handoff: bool = True,
    ) -> tuple[bool, bool]:
        """Run the First-Run Setup Studio modally on the Qt thread and wait for completion."""
        done = threading.Event()
        result: list[tuple[bool, bool]] = [(False, False)]
        self._queue.put(("first_run_setup", (cfg, allow_service_handoff, done, result)))
        done.wait()
        return result[0]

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

    def open_settings(self, tab_index: int | None = None) -> None:
        self._queue.put(("open_settings", tab_index))

    def notify(self, title: str, message: str) -> None:
        self._queue.put(("notify", (title, message)))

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

    def set_active_device(self, dev_id: str, dev_name: str) -> None:
        self._queue.put(("active_device", (dev_id, dev_name)))

    def set_active_model(self, model_id: str, model_name: str) -> None:
        self._queue.put(("active_model", (model_id, model_name)))

    def set_state_label(self, label: str) -> None:
        self._queue.put(("state_label", label))

    # --- Qt thread ---

    def _run(self) -> None:
        app = QApplication([])
        app.setQuitOnLastWindowClosed(False)
        app.setApplicationName("Dictator")
        app.setWindowIcon(icons.tray_mic_icon(theme.ACCENT))
        self._apply_fonts(app)

        self.main_panel = MainOverlayPanel()
        self.main_panel.settings_requested.connect(lambda: self._show_settings(0))

        self.log_panel = LogOverlayPanel()
        self.log_panel.hide()

        if self._show_overlay_on_start:
            self._setup_tray()
        else:
            self.main_panel.hide()

        timer = QTimer()
        timer.timeout.connect(self._drain_queue)
        timer.start(33)
        app.exec()
        self._stop_event.set()

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            print("[UI] Warning: system tray not available on this desktop")
            return

        self._tray = QSystemTrayIcon(icons.tray_mic_icon(theme.STATUS["idle"][0]))
        self._tray.setToolTip("Dictator — Idle")
        self._tray.activated.connect(self._on_tray_activated)

        # IMPORTANT: store menu as self._tray_menu so Python never GCs it!
        self._tray_menu = QMenu()

        self._tray_header = QAction("Dictator  •  Idle", self._tray_menu)
        self._tray_header.setEnabled(False)
        self._tray_menu.addAction(self._tray_header)
        self._tray_menu.addSeparator()

        # Primary navigation into embedded Settings window (right at the top!)
        self._act_open_settings = QAction("Open Settings & Audio Devices...", self._tray_menu)
        font = self._act_open_settings.font()
        font.setBold(True)
        self._act_open_settings.setFont(font)
        self._act_open_settings.triggered.connect(lambda: self._show_settings(0))
        self._tray_menu.addAction(self._act_open_settings)

        self._act_dictate = QAction("Start / Stop Dictation  (F9)", self._tray_menu)
        self._act_dictate.triggered.connect(
            lambda: self._on_toggle_dictation and self._on_toggle_dictation()
        )
        self._tray_menu.addAction(self._act_dictate)

        self._act_agent = QAction("Start / Stop Agent  (F10)", self._tray_menu)
        self._act_agent.triggered.connect(
            lambda: self._on_toggle_agent and self._on_toggle_agent()
        )
        self._tray_menu.addAction(self._act_agent)
        self._tray_menu.addSeparator()

        # Microphone submenu — eagerly populated AND refreshed on open & device change
        self._mic_menu = QMenu("Microphone", self._tray_menu)
        self._mic_menu.aboutToShow.connect(self._populate_mic_menu)
        self._tray_menu.addMenu(self._mic_menu)

        # Speech Model submenu — eagerly populated AND refreshed on open & model change
        self._model_menu = QMenu("Speech Model", self._tray_menu)
        self._model_menu.aboutToShow.connect(self._populate_model_menu)
        self._tray_menu.addMenu(self._model_menu)
        self._tray_menu.addSeparator()

        self._tray_toggle_overlay = QAction("Hide Floating Overlay", self._tray_menu)
        self._tray_toggle_overlay.triggered.connect(self.toggle)
        self._tray_menu.addAction(self._tray_toggle_overlay)

        self._tray_toggle_log = QAction("Show Agent Log", self._tray_menu)
        self._tray_toggle_log.triggered.connect(self.toggle_log)
        self._tray_menu.addAction(self._tray_toggle_log)
        self._tray_menu.addSeparator()

        self._act_quit = QAction("Quit Dictator", self._tray_menu)
        self._act_quit.triggered.connect(self._quit_app)
        self._tray_menu.addAction(self._act_quit)

        # Eagerly populate submenus now so D-Bus AppIndicator sees them immediately
        self._populate_mic_menu()
        self._populate_model_menu()

        self._tray.setContextMenu(self._tray_menu)
        self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # Left-click or double-click on tray icon directly opens embedded Settings
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._show_settings(0)

    def _populate_mic_menu(self) -> None:
        if self._mic_menu is None:
            return
        self._mic_menu.clear()
        self._mic_group = QActionGroup(self._mic_menu)
        self._mic_group.setExclusive(True)

        default_act = QAction("System Default", self._mic_menu)
        default_act.setCheckable(True)
        default_act.setChecked(not self._active_device_id)
        default_act.triggered.connect(lambda _c: self._on_select_mic and self._on_select_mic(None))
        self._mic_group.addAction(default_act)
        self._mic_menu.addAction(default_act)
        self._mic_menu.addSeparator()

        try:
            mics = devices_mod.list_inputs()
        except Exception:
            mics = []

        if not mics:
            empty = QAction("No microphones detected", self._mic_menu)
            empty.setEnabled(False)
            self._mic_menu.addAction(empty)
        else:
            for dev in mics:
                tags = []
                if dev.bus != "audio":
                    tags.append(dev.bus.upper() if dev.bus == "usb" else dev.bus.title())
                if dev.is_default:
                    tags.append("Default")
                if dev.muted:
                    tags.append("Muted")
                suffix = f"  [{', '.join(tags)}]" if tags else ""
                act = QAction(f"{dev.name}{suffix}", self._mic_menu)
                act.setCheckable(True)
                act.setChecked(dev.id == self._active_device_id)
                act.triggered.connect(
                    lambda _checked, d=dev: self._on_select_mic and self._on_select_mic(d)
                )
                self._mic_group.addAction(act)
                self._mic_menu.addAction(act)

        self._mic_menu.addSeparator()
        manage_act = QAction("Audio Settings & Mic Test...", self._mic_menu)
        manage_act.triggered.connect(lambda: self._show_settings(0))
        self._mic_menu.addAction(manage_act)

    def _populate_model_menu(self) -> None:
        if self._model_menu is None:
            return
        self._model_menu.clear()
        self._model_group = QActionGroup(self._model_menu)
        self._model_group.setExclusive(True)

        for spec in tr_mod.MODEL_CATALOG:
            cached = tr_mod.is_model_downloaded(spec.id)
            label = spec.name + ("  [Cached]" if cached else f"  [~{spec.disk_mb} MB]")
            act = QAction(label, self._model_menu)
            act.setCheckable(True)
            act.setChecked(spec.id == self._active_model_id)
            act.triggered.connect(
                lambda _checked, mid=spec.id: self._on_select_model and self._on_select_model(mid)
            )
            self._model_group.addAction(act)
            self._model_menu.addAction(act)

        self._model_menu.addSeparator()
        manage_act = QAction("Manage Models...", self._model_menu)
        manage_act.triggered.connect(lambda: self._show_settings(1))
        self._model_menu.addAction(manage_act)

    def _show_settings(self, tab_index: int | None = None) -> None:
        """Show and focus the embedded Settings window inside this Qt app."""
        from ..settings_app import SettingsWindow

        if self._settings_win is None:
            self._settings_win = SettingsWindow(
                embedded=True,
                on_saved=self._on_config_saved,
            )

        self._settings_win.prepare_show(tab_index)
        self._settings_win.show()
        self._settings_win.raise_()
        self._settings_win.activateWindow()

    def _quit_app(self) -> None:
        os.kill(os.getpid(), signal.SIGTERM)

    def _apply_fonts(self, app: QApplication) -> None:
        from PySide6.QtGui import QFontDatabase

        db = QFontDatabase.families()
        fam = theme.resolve_font(db, theme.FONT_STACK, app.font().family())
        mono = theme.resolve_font(db, theme.MONO_STACK, "monospace")
        font = app.font()
        font.setFamily(fam)
        app.setFont(font)
        self.font_family = fam
        self.mono_family = mono

    def _refresh_tray_meta(self) -> None:
        if self._tray is None:
            return
        color_hex, label = theme.STATUS.get(self._current_status, theme.STATUS["idle"])
        self._tray.setIcon(icons.tray_mic_icon(color_hex))
        parts = [f"Dictator — {label}"]
        if self._active_model_name:
            parts.append(f"Model: {self._active_model_name}")
        if self._active_device_name:
            parts.append(f"Mic: {self._active_device_name}")
        self._tray.setToolTip("\n".join(parts))
        if getattr(self, "_tray_header", None):
            self._tray_header.setText(f"{self._active_model_name or 'Dictator'}  •  {label}")

    def _drain_queue(self) -> None:
        while True:
            try:
                kind, data = self._queue.get_nowait()
            except queue.Empty:
                return

            if kind == "quit":
                if self._settings_win is not None:
                    self._settings_win.shutdown()
                QApplication.quit()
                return

            main, log = self.main_panel, self.log_panel

            if kind == "text" and main:
                main.set_text(str(data), theme.TEXT)
            elif kind == "agent" and main and log:
                main.set_text(str(data), theme.ACCENT_AGENT)
                log.append_agent(str(data))
            elif kind == "status" and main:
                self._current_status = str(data)
                main.set_status(self._current_status)
                self._refresh_tray_meta()
                if log:
                    if data == "agent":
                        log.show_animated()
                    elif data == "idle":
                        log.hide_animated()
            elif kind == "open_settings":
                self._show_settings(data if isinstance(data, int) else None)
            elif kind == "first_run_setup":
                cfg, allow_handoff, done_evt, result_box = data  # type: ignore[misc]
                try:
                    from .setup_wizard import SetupWizardDialog

                    dlg = SetupWizardDialog(cfg=cfg, allow_service_handoff=allow_handoff)
                    dlg.exec()
                    result_box[0] = (dlg.completed, dlg.handed_off_to_service)
                    dlg.deleteLater()
                except Exception as exc:
                    print(f"[Setup] Error in setup wizard: {exc}")
                    result_box[0] = (False, False)
                finally:
                    done_evt.set()
            elif kind == "reveal_daemon_ui":
                if self._tray is None:
                    self._setup_tray()
                if main:
                    main.ensure_visible()
            elif kind == "notify":
                title, msg = data  # type: ignore[misc]
                if self._tray is not None:
                    self._tray.showMessage(str(title), str(msg), QSystemTrayIcon.Information, 2500)
            elif kind == "active_device":
                self._active_device_id, self._active_device_name = data  # type: ignore[misc]
                self._refresh_tray_meta()
                self._populate_mic_menu()
            elif kind == "active_model":
                self._active_model_id, self._active_model_name = data  # type: ignore[misc]
                self._refresh_tray_meta()
                self._populate_model_menu()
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
                theme.set_theme(getattr(data, "theme", theme.DEFAULT_THEME_ID))
                if main:
                    main.apply_settings(data)
                if log:
                    log.update()
                self._refresh_tray_meta()
            elif kind == "state_label":
                if self._tray is not None:
                    self._tray.setToolTip(f"Dictator — {data}")

            if main and getattr(self, "_tray_toggle_overlay", None):
                self._tray_toggle_overlay.setText(
                    "Hide Floating Overlay" if main.isVisible() else "Show Floating Overlay"
                )
            if log and getattr(self, "_tray_toggle_log", None):
                self._tray_toggle_log.setText(
                    "Hide Agent Log" if log.isVisible() else "Show Agent Log"
                )


monitor = OverlayMonitor()
