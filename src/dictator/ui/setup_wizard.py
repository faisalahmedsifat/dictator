"""In-app First-Run Setup Studio for Dictator (zero-terminal installation experience).

Shown automatically when Dictator is launched for the first time (no config.toml yet)
or on demand via `dictator setup --gui` / Settings -> System & Health.

Lets the user:
  1. Confirm their auto-detected microphone with a live 30 fps VU meter.
  2. Pick their local offline speech model and download it with live progress.
  3. Choose one of the 3 curated studio themes with live preview.
  4. Enable background auto-start on login (systemd / LaunchAgent / Windows Startup).
"""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .. import audio as audio_mod
from .. import config as cfg_mod
from .. import devices as devices_mod
from .. import inject as inject_mod
from .. import service as svc_mod
from .. import transcriber as tr_mod
from ..settings_app import LevelMeterWidget, RadioDot
from . import icons, theme
from .widgets import ToggleSwitch

_SETUP_MODEL_IDS = ("moonshine-small", "moonshine-medium", "parakeet-tdt-0.6b-v3")


class _SetupWorker(QThread):
    """Downloads selected speech model, writes config.toml, and registers auto-start."""

    progress = Signal(int, str)
    finished_setup = Signal(bool, str, bool)  # (ok, message, handed_off_to_service)

    def __init__(
        self,
        *,
        cfg: cfg_mod.Config,
        enable_autostart: bool,
        allow_service_handoff: bool = True,
    ) -> None:
        super().__init__()
        self._cfg = cfg
        self._enable_autostart = enable_autostart
        self._allow_handoff = allow_service_handoff

    def run(self) -> None:
        try:
            spec = tr_mod.get_model_spec(self._cfg.transcription.model)
            if tr_mod.is_model_downloaded(spec.id):
                self.progress.emit(75, f"{spec.name} already cached locally.")
            else:
                self.progress.emit(5, f"Downloading {spec.name} (~{spec.disk_mb} MB)...")

                def _on_prog(frac: float, msg: str) -> None:
                    pct = max(5, min(80, int(5 + frac * 75)))
                    self.progress.emit(pct, msg or f"Downloading {spec.name}...")

                tr_mod.download_model(spec.id, on_progress=_on_prog)

            self.progress.emit(86, "Saving configuration...")
            cfg_mod.save(self._cfg)

            handed_off = False
            if self._enable_autostart:
                self.progress.emit(92, f"Configuring {svc_mod.service_backend_label()}...")
                # On Linux & macOS, hand off to systemd / LaunchAgent so the OS manages
                # the single background daemon immediately. On Windows, register HKCU Run
                # for future logins and keep running in the current process.
                should_start_service = self._allow_handoff and (svc_mod.IS_LINUX or svc_mod.IS_MACOS)
                ok, msg = svc_mod.install_service(start=should_start_service)
                if not ok:
                    self.progress.emit(100, f"Ready (auto-start skipped: {msg})")
                    self.finished_setup.emit(True, f"Setup complete (auto-start warning: {msg})", False)
                    return
                handed_off = should_start_service

            self.progress.emit(100, "Ready to launch Dictator!")
            self.finished_setup.emit(True, "Setup complete.", handed_off)
        except Exception as exc:
            self.finished_setup.emit(False, str(exc), False)


class _SetupModelRow(QFrame):
    """Selectable studio card for one curated speech model during first-run setup."""

    clicked = Signal(str)

    def __init__(self, spec: tr_mod.ModelSpec, selected: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.model_id = spec.id
        self._spec = spec
        self._selected = selected
        self.setObjectName("SelectRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(56)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        self._dot = RadioDot()
        self._dot.set_selected(selected)
        lay.addWidget(self._dot, 0, Qt.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(7)

        self._name_lbl = QLabel(spec.name)
        self._name_lbl.setObjectName("RowTitle")
        title_row.addWidget(self._name_lbl)

        if spec.recommended:
            self._rec_pill = QLabel("Recommended")
            self._rec_pill.setObjectName("BadgeRecommended")
            title_row.addWidget(self._rec_pill)
        else:
            self._rec_pill = None
        title_row.addStretch()
        text_col.addLayout(title_row)

        self._meta_lbl = QLabel(f"{spec.languages}  ·  ~{spec.ram_mb} MB RAM")
        self._meta_lbl.setObjectName("RowSub")
        text_col.addWidget(self._meta_lbl)
        lay.addLayout(text_col, 1)

        cached = tr_mod.is_model_downloaded(spec.id)
        self._status_lbl = QLabel("Cached" if cached else f"~{spec.disk_mb} MB")
        self._status_lbl.setObjectName("BadgeCached" if cached else "BadgeSize")
        lay.addWidget(self._status_lbl, 0, Qt.AlignVCenter)

        self.set_selected(selected)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._dot.set_selected(selected)
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.model_id)
        super().mousePressEvent(event)


class _ThemePill(QFrame):
    """Compact studio theme selector chip with live color swatch."""

    clicked = Signal(str)

    def __init__(self, pal: theme.ThemePalette, selected: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.theme_id = pal.id
        self._pal = pal
        self.setObjectName("ThemeCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(38)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)

        swatch = QFrame()
        swatch.setFixedSize(14, 14)
        swatch.setStyleSheet(
            f"background: {pal.accent}; border-radius: 7px; border: 1px solid rgba(255,255,255,0.22);"
        )
        lay.addWidget(swatch)

        lbl = QLabel(pal.name)
        lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        lay.addWidget(lbl)
        lay.addStretch()

        self.set_selected(selected)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.theme_id)
        super().mousePressEvent(event)


class SetupWizardDialog(QDialog):
    """Calm, single-screen obsidian studio setup dialog for zero-terminal onboarding."""

    def __init__(
        self,
        cfg: cfg_mod.Config | None = None,
        *,
        allow_service_handoff: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._cfg = cfg or cfg_mod.load()
        self._allow_handoff = allow_service_handoff
        self._completed = False
        self._handed_off = False
        self._worker: _SetupWorker | None = None
        self._devices: list[devices_mod.AudioDevice] = []
        self._model_rows: dict[str, _SetupModelRow] = {}
        self._theme_pills: dict[str, _ThemePill] = {}
        self._selected_model_id = (
            self._cfg.transcription.model
            if self._cfg.transcription.model in _SETUP_MODEL_IDS
            else _SETUP_MODEL_IDS[0]
        )

        theme.set_theme(self._cfg.ui.theme)
        self.setWindowTitle(f"Set up Dictator {__version__}")
        self.setWindowIcon(icons.tray_mic_icon(theme.ACCENT))
        self.setFixedWidth(590)

        self._level_monitor = audio_mod.MicLevelMonitor()
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(33)
        self._meter_timer.timeout.connect(self._tick_meter)

        self._build_ui()
        self._apply_theme_styles()
        self._refresh_microphones()
        self._start_level_monitor()
        self._center_on_screen()

    @property
    def completed(self) -> bool:
        return self._completed

    @property
    def handed_off_to_service(self) -> bool:
        return self._handed_off

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)
        root.setSizeConstraint(QLayout.SetFixedSize)

        # --- Header ---
        header = QHBoxLayout()
        header.setSpacing(12)

        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(36, 36)
        header.addWidget(self._icon_lbl, 0, Qt.AlignTop)

        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        title = QLabel("Welcome to Dictator")
        title.setObjectName("PageTitle")
        head_text.addWidget(title)

        sub = QLabel(
            "100% offline voice dictation. Confirm your microphone, pick a speech model, and launch."
        )
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        head_text.addWidget(sub)
        header.addLayout(head_text, 1)
        root.addLayout(header)

        # --- Card 1: Microphone + Live VU Meter ---
        mic_card = QFrame()
        mic_card.setObjectName("Panel")
        mic_lay = QVBoxLayout(mic_card)
        mic_lay.setContentsMargins(16, 14, 16, 14)
        mic_lay.setSpacing(10)

        mic_head = QHBoxLayout()
        mic_title = QLabel("1. MICROPHONE")
        mic_title.setObjectName("SectionHeading")
        mic_head.addWidget(mic_title)
        mic_head.addStretch()

        self._btn_refresh_mics = QPushButton("Refresh")
        self._btn_refresh_mics.setFixedHeight(26)
        self._btn_refresh_mics.setFocusPolicy(Qt.NoFocus)
        self._btn_refresh_mics.setCursor(Qt.PointingHandCursor)
        self._btn_refresh_mics.clicked.connect(self._refresh_microphones)
        mic_head.addWidget(self._btn_refresh_mics)
        mic_lay.addLayout(mic_head)

        self._mic_combo = QComboBox()
        self._mic_combo.setMinimumHeight(34)
        self._mic_combo.currentIndexChanged.connect(self._on_mic_changed)
        mic_lay.addWidget(self._mic_combo)

        meter_row = QHBoxLayout()
        meter_row.setSpacing(10)
        meter_lbl = QLabel("Live Input")
        meter_lbl.setObjectName("Muted")
        meter_lbl.setFixedWidth(68)
        meter_row.addWidget(meter_lbl)

        self._meter = LevelMeterWidget()
        meter_row.addWidget(self._meter, 1)
        mic_lay.addLayout(meter_row)

        root.addWidget(mic_card)

        # --- Card 2: Speech Model ---
        model_card = QFrame()
        model_card.setObjectName("Panel")
        model_lay = QVBoxLayout(model_card)
        model_lay.setContentsMargins(16, 14, 16, 14)
        model_lay.setSpacing(8)

        model_head = QHBoxLayout()
        m_title = QLabel("2. SPEECH ENGINE (OFFLINE)")
        m_title.setObjectName("SectionHeading")
        model_head.addWidget(m_title)
        model_head.addStretch()
        m_hint = QLabel("Switch models anytime in Settings")
        m_hint.setObjectName("Muted")
        model_head.addWidget(m_hint)
        model_lay.addLayout(model_head)

        for mid in _SETUP_MODEL_IDS:
            spec = tr_mod.get_model_spec(mid)
            row = _SetupModelRow(spec, selected=(mid == self._selected_model_id))
            row.clicked.connect(self._select_model)
            self._model_rows[mid] = row
            model_lay.addWidget(row)

        root.addWidget(model_card)

        # --- Card 3: Theme & Auto-Start ---
        pref_card = QFrame()
        pref_card.setObjectName("Panel")
        pref_lay = QVBoxLayout(pref_card)
        pref_lay.setContentsMargins(16, 14, 16, 14)
        pref_lay.setSpacing(12)

        pref_title = QLabel("3. APPEARANCE & STARTUP")
        pref_title.setObjectName("SectionHeading")
        pref_lay.addWidget(pref_title)

        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        for tid in theme.THEME_ORDER:
            pal = theme.THEMES[tid]
            pill = _ThemePill(pal, selected=(tid == self._cfg.ui.theme))
            pill.clicked.connect(self._select_theme)
            self._theme_pills[tid] = pill
            theme_row.addWidget(pill, 1)
        pref_lay.addLayout(theme_row)

        div = QFrame()
        div.setObjectName("Divider")
        pref_lay.addWidget(div)

        auto_row = QHBoxLayout()
        auto_row.setSpacing(12)
        auto_col = QVBoxLayout()
        auto_col.setSpacing(2)
        auto_lbl = QLabel("Start Dictator automatically on login")
        auto_lbl.setObjectName("RowTitle")
        auto_col.addWidget(auto_lbl)
        auto_sub = QLabel(f"Uses {svc_mod.service_backend_label()} — runs quietly in your system tray")
        auto_sub.setObjectName("RowSub")
        auto_col.addWidget(auto_sub)
        auto_row.addLayout(auto_col, 1)

        self._autostart_toggle = ToggleSwitch(checked=True)
        auto_row.addWidget(self._autostart_toggle, 0, Qt.AlignVCenter)
        pref_lay.addLayout(auto_row)

        # OS-specific subtle readiness notice (only shown when relevant)
        notice_text = self._platform_notice()
        if notice_text:
            self._notice_lbl = QLabel(notice_text)
            self._notice_lbl.setWordWrap(True)
            self._notice_lbl.setObjectName("NoticeBanner")
            pref_lay.addWidget(self._notice_lbl)

        root.addWidget(pref_card)

        # --- Progress Area (revealed while setting up) ---
        self._progress_box = QWidget()
        prog_lay = QVBoxLayout(self._progress_box)
        prog_lay.setContentsMargins(0, 2, 0, 0)
        prog_lay.setSpacing(6)

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("Muted")
        prog_lay.addWidget(self._status_lbl)

        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setFixedHeight(6)
        prog_lay.addWidget(self._progress_bar)
        self._progress_box.hide()
        root.addWidget(self._progress_box)

        # --- Error label (hidden unless setup fails) ---
        self._error_lbl = QLabel("")
        self._error_lbl.setWordWrap(True)
        self._error_lbl.hide()
        root.addWidget(self._error_lbl)

        # --- Footer CTA Row ---
        footer = QHBoxLayout()
        footer.setSpacing(10)

        shortcut_hint = QLabel("F9 Dictate  ·  F8 Push-to-Talk  ·  Ctrl+Alt+, Settings")
        shortcut_hint.setObjectName("Muted")
        shortcut_hint.setStyleSheet("font-size: 11.5px;")
        footer.addWidget(shortcut_hint, 1)

        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.setFixedHeight(36)
        self._btn_cancel.setFocusPolicy(Qt.NoFocus)
        self._btn_cancel.setCursor(Qt.PointingHandCursor)
        self._btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self._btn_cancel)

        self._btn_start = QPushButton("Set Up && Launch")
        self._btn_start.setObjectName("PrimaryAction")
        self._btn_start.setCursor(Qt.PointingHandCursor)
        self._btn_start.setDefault(True)
        self._btn_start.setFixedHeight(36)
        self._btn_start.setMinimumWidth(148)
        self._btn_start.clicked.connect(self._begin_setup)
        footer.addWidget(self._btn_start)
        self._btn_start.setFocus()

        root.addLayout(footer)

    def _platform_notice(self) -> str:
        if svc_mod.IS_LINUX:
            missing = []
            if not inject_mod.has_xdotool():
                missing.append("xdotool")
            if not inject_mod.has_xclip():
                missing.append("xclip")
            if missing:
                pkgs = " ".join(missing)
                return f"Optional system tools missing ({pkgs}) — install via apt/dnf/pacman for clipboard paste."
        elif svc_mod.IS_MACOS:
            return "macOS will prompt for Microphone & Accessibility permissions on first dictation."
        return ""

    def _apply_theme_styles(self) -> None:
        pal = theme.get_theme()
        base_qss = theme.build_settings_stylesheet()
        extra_qss = f"""
            QDialog {{
                background-color: {pal.bg_canvas};
                color: {pal.text};
            }}
            QLabel#BadgeRecommended {{
                background-color: {pal.selected_bg};
                color: {pal.accent};
                border: 1px solid {pal.accent};
                border-radius: 5px;
                padding: 1px 6px;
                font-size: 10px;
                font-weight: 700;
            }}
            QLabel#BadgeCached {{
                background-color: rgba(52, 211, 153, 0.14);
                color: {pal.semantic_ok};
                border-radius: 6px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QLabel#BadgeSize {{
                background-color: {pal.bg_elevated};
                color: {pal.text_secondary};
                border-radius: 6px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 500;
            }}
            QLabel#NoticeBanner {{
                background-color: {pal.bg_elevated};
                color: {pal.semantic_warn};
                border: 1px solid {pal.border_subtle};
                border-radius: 8px;
                padding: 8px 10px;
                font-size: 11.5px;
            }}
        """
        self.setStyleSheet(base_qss + extra_qss)
        self._icon_lbl.setPixmap(icons.tray_mic_icon(pal.accent).pixmap(34, 34))
        self.setWindowIcon(icons.tray_mic_icon(pal.accent))
        self._error_lbl.setStyleSheet(f"color: {pal.semantic_err}; font-size: 12px;")
        self._autostart_toggle.update()
        self._meter.update()
        for row in self._model_rows.values():
            row.set_selected(row.model_id == self._selected_model_id)
        for tid, pill in self._theme_pills.items():
            pill.set_selected(tid == self._cfg.ui.theme)

    def _center_on_screen(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            self.move(max(geo.x(), x), max(geo.y(), y))

    # --- Microphone Selection & Live Meter ---

    def _refresh_microphones(self) -> None:
        self._mic_combo.blockSignals(True)
        self._mic_combo.clear()
        try:
            self._devices = devices_mod.list_inputs()
        except Exception:
            self._devices = []

        resolved, _ = devices_mod.resolve(
            self._cfg.audio.preferred_device or None,
            self._cfg.audio.preferred_source_name or None,
        )

        auto_label = (
            f"Auto-select ({resolved.name})" if resolved else "System Default (Auto-select)"
        )
        self._mic_combo.addItem(auto_label, None)

        selected_idx = 0
        for dev in self._devices:
            tags = []
            if dev.bus != "audio":
                tags.append(dev.bus.upper() if dev.bus == "usb" else dev.bus.title())
            if dev.is_default:
                tags.append("Default")
            if dev.muted:
                tags.append("Muted")
            suffix = f"  [{', '.join(tags)}]" if tags else ""
            self._mic_combo.addItem(f"{dev.name}{suffix}", dev)
            if self._cfg.audio.preferred_source_name and dev.id == self._cfg.audio.preferred_source_name:
                selected_idx = self._mic_combo.count() - 1

        self._mic_combo.setCurrentIndex(selected_idx)
        self._mic_combo.blockSignals(False)
        self._restart_level_monitor()

    def _selected_device(self) -> devices_mod.AudioDevice | None:
        return self._mic_combo.currentData()

    def _on_mic_changed(self, _index: int) -> None:
        self._restart_level_monitor()

    def _start_level_monitor(self) -> None:
        self._restart_level_monitor()
        self._meter_timer.start()

    def _restart_level_monitor(self) -> None:
        dev = self._selected_device()
        if dev is None:
            dev, _ = devices_mod.resolve(None, None)
        try:
            self._level_monitor.switch_device(dev)
        except Exception:
            pass

    def _stop_level_monitor(self) -> None:
        self._meter_timer.stop()
        try:
            self._level_monitor.stop()
        except Exception:
            pass

    def _tick_meter(self) -> None:
        lvl, peak = self._level_monitor.get_levels()
        self._meter.set_levels(lvl, peak)

    # --- Model & Theme Selection ---

    def _select_model(self, model_id: str) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._selected_model_id = model_id
        for mid, row in self._model_rows.items():
            row.set_selected(mid == model_id)

    def _select_theme(self, theme_id: str) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._cfg.ui.theme = theme.set_theme(theme_id).id
        self._apply_theme_styles()

    # --- Setup Execution ---

    def _set_controls_enabled(self, enabled: bool) -> None:
        self._mic_combo.setEnabled(enabled)
        self._btn_refresh_mics.setEnabled(enabled)
        self._autostart_toggle.setEnabled(enabled)
        self._btn_start.setEnabled(enabled)
        self._btn_cancel.setEnabled(enabled)

    def _begin_setup(self) -> None:
        self._error_lbl.hide()
        self._stop_level_monitor()
        self._set_controls_enabled(False)
        self._btn_start.setText("Setting up...")
        self._progress_box.show()
        self._progress_bar.setValue(4)
        self._status_lbl.setText("Preparing Dictator...")

        dev = self._selected_device()
        if dev is not None:
            self._cfg.audio.preferred_device = dev.name
            self._cfg.audio.preferred_source_name = dev.id
        else:
            self._cfg.audio.preferred_device = ""
            self._cfg.audio.preferred_source_name = ""

        self._cfg.transcription.model = self._selected_model_id

        self._worker = _SetupWorker(
            cfg=self._cfg,
            enable_autostart=self._autostart_toggle.isChecked(),
            allow_service_handoff=self._allow_handoff,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_setup.connect(self._on_finished)
        self._worker.start()

    def _on_progress(self, pct: int, message: str) -> None:
        self._progress_bar.setValue(pct)
        self._status_lbl.setText(message)

    def _on_finished(self, ok: bool, message: str, handed_off: bool) -> None:
        if ok:
            self._completed = True
            self._handed_off = handed_off
            self._progress_bar.setValue(100)
            self._status_lbl.setText(message)
            QTimer.singleShot(350, self.accept)
        else:
            self._set_controls_enabled(True)
            self._btn_start.setText("Retry Setup")
            self._error_lbl.setText(f"Setup failed: {message}")
            self._error_lbl.show()
            self._start_level_monitor()

    def closeEvent(self, event) -> None:
        self._stop_level_monitor()
        super().closeEvent(event)


def run_setup_wizard(
    cfg: cfg_mod.Config | None = None,
    *,
    allow_service_handoff: bool = True,
) -> tuple[bool, bool]:
    """Show the First-Run Setup Studio modally and return (completed, handed_off_to_service)."""
    app = QApplication.instance()
    owns_app = app is None
    if owns_app:
        app = QApplication(sys.argv[:1] or ["dictator"])
        app.setApplicationName("Dictator")
        db = QFontDatabase.families()
        for fam in theme.FONT_STACK:
            if fam in db:
                font = app.font()
                font.setFamily(fam)
                app.setFont(font)
                break

    dlg = SetupWizardDialog(cfg=cfg, allow_service_handoff=allow_service_handoff)
    dlg.exec()
    completed = dlg.completed
    handed_off = dlg.handed_off_to_service
    dlg.deleteLater()
    if owns_app:
        app.processEvents()
        app.quit()
    return completed, handed_off
