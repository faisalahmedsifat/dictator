"""Dictator Settings & Audio Studio — embedded & standalone PySide6 desktop UI.

Designed in Operate mode (precision, restraint, high contrast, immediate feedback):
  - Lives directly inside the running Dictator app (opens instantly from tray,
    overlay gear button, or Ctrl+Alt+,) AND also works standalone via `dictator-config`.
  - Audio & Microphone Studio: real physical mics only (PipeWire/CoreAudio/WASAPI),
    custom circular radio rows, live 30fps VU meter with peak hold, live gain/mute
    (on PipeWire/PulseAudio), and 3-second Mic + Transcription end-to-end test.
  - Speech Model Manager: Moonshine v2, Parakeet TDT 0.6B v2/v3 INT8, Whisper fallback,
    cache status, background downloads with progress, custom vocabulary & injection.
  - Hotkeys & Wake Word: Toggle Dictation, Push-to-Talk, Open Settings, Agent, UI.
  - Appearance & Auto-Start: cross-platform service controls + inline diagnostics.
"""
from __future__ import annotations

import sys
from typing import Callable

import sounddevice as sd
from PySide6.QtCore import QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontDatabase,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import audio as audio_mod
from . import config as cfg_mod
from . import devices as devices_mod
from . import service as svc_mod
from . import transcriber as tr_mod
from .ui import icons, theme

# ---------------------------------------------------------------------------
# Operate-Mode Precision Dark Stylesheet (high contrast >= 4.5:1, single border elevation)
# ---------------------------------------------------------------------------

STYLESHEET = """
QWidget {
    background-color: #0B0D12;
    color: #F3F4F6;
    font-size: 13px;
}
QScrollArea, QScrollArea > QWidget > QWidget {
    background-color: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #272E3E;
    border-radius: 3px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #384359;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QWidget#SidebarRail {
    background-color: #10131B;
    border-right: 1px solid rgba(255, 255, 255, 0.08);
}
QFrame#FooterBar {
    background-color: #10131B;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
}
QListWidget#Sidebar {
    background-color: #10131B;
    border: none;
    padding: 8px;
    outline: 0;
}
QListWidget#Sidebar::item {
    padding: 10px 12px;
    border-radius: 8px;
    margin: 2px 0px;
    color: #A0AABF;
    font-weight: 500;
}
QListWidget#Sidebar::item:hover {
    background-color: #181D29;
    color: #F3F4F6;
}
QListWidget#Sidebar::item:selected {
    background-color: #1C2436;
    color: #FFFFFF;
    font-weight: 600;
}
QFrame#Panel {
    background-color: #131720;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
}
QFrame#RadioRow {
    background-color: #131720;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 10px;
}
QFrame#RadioRow:hover {
    background-color: #181E2B;
    border-color: rgba(255, 255, 255, 0.16);
}
QFrame#RadioRow[selected="true"] {
    background-color: #12211A;
    border: 1px solid #22C55E;
}
QFrame#ModelRow {
    background-color: #131720;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 10px;
}
QFrame#ModelRow:hover {
    background-color: #181E2B;
    border-color: rgba(255, 255, 255, 0.16);
}
QFrame#ModelRow[selected="true"] {
    background-color: #11202F;
    border: 1px solid #38BDF8;
}
QLabel#PageTitle {
    font-size: 19px;
    font-weight: 700;
    color: #FFFFFF;
    background: transparent;
}
QLabel#PageSubtitle {
    font-size: 12.5px;
    color: #9CA6BA;
    background: transparent;
}
QLabel#SectionTitle {
    font-size: 13.5px;
    font-weight: 600;
    color: #E5E7EB;
    background: transparent;
}
QLabel#Dim {
    color: #9CA6BA;
    font-size: 12px;
    background: transparent;
}
QLabel#Badge {
    background-color: #1E2433;
    color: #CBD5E1;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#BadgeGreen {
    background-color: rgba(34, 197, 94, 0.16);
    color: #4ADE80;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#BadgeBlue {
    background-color: rgba(56, 189, 248, 0.16);
    color: #7DD3FC;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#BadgeAmber {
    background-color: rgba(245, 158, 11, 0.18);
    color: #FCD34D;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#BadgeRed {
    background-color: rgba(239, 68, 68, 0.18);
    color: #FCA5A5;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton {
    background-color: #1B2130;
    color: #F3F4F6;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 8px;
    padding: 7px 13px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #242C3F;
    border-color: rgba(255, 255, 255, 0.22);
}
QPushButton:focus {
    border: 1.5px solid #38BDF8;
}
QPushButton:pressed {
    background-color: #161B27;
}
QPushButton:disabled {
    color: #64748B;
    background-color: #141822;
    border-color: rgba(255, 255, 255, 0.05);
}
QPushButton#Primary {
    background-color: #22C55E;
    color: #05140A;
    border: none;
    font-weight: 700;
    padding: 8px 18px;
}
QPushButton#Primary:hover {
    background-color: #2ED46D;
}
QPushButton#Accent {
    background-color: #38BDF8;
    color: #04131E;
    border: none;
    font-weight: 700;
}
QPushButton#Accent:hover {
    background-color: #5CC9FA;
}
QPushButton#Danger {
    background-color: rgba(239, 68, 68, 0.15);
    color: #FCA5A5;
    border: 1px solid rgba(239, 68, 68, 0.35);
}
QPushButton#Danger:hover {
    background-color: rgba(239, 68, 68, 0.26);
}
QComboBox {
    background-color: #181D29;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 8px;
    padding: 6px 12px;
    min-height: 20px;
}
QComboBox:focus {
    border-color: #38BDF8;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #181D29;
    border: 1px solid rgba(255, 255, 255, 0.14);
    selection-background-color: #263147;
}
QPlainTextEdit {
    background-color: #0D1017;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 8px 10px;
    color: #F3F4F6;
    font-family: monospace;
    font-size: 12px;
}
QPlainTextEdit:focus {
    border-color: #38BDF8;
}
QCheckBox {
    spacing: 9px;
    background: transparent;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1.5px solid rgba(255, 255, 255, 0.26);
    background-color: #0D1017;
}
QCheckBox::indicator:checked {
    background-color: #22C55E;
    border-color: #22C55E;
}
QSlider::groove:horizontal {
    height: 5px;
    background: #232A3A;
    border-radius: 2.5px;
}
QSlider::sub-page:horizontal {
    background: #38BDF8;
    border-radius: 2.5px;
}
QSlider::handle:horizontal {
    background: #FFFFFF;
    width: 15px;
    height: 15px;
    margin: -5px 0;
    border-radius: 7.5px;
}
QProgressBar {
    background-color: #1D2332;
    border: none;
    border-radius: 3px;
    height: 6px;
}
QProgressBar::chunk {
    background-color: #38BDF8;
    border-radius: 3px;
}
"""


# ---------------------------------------------------------------------------
# Custom Crisp Widgets
# ---------------------------------------------------------------------------


class RadioDot(QWidget):
    """Crisp circular selection indicator drawn via QPainter."""

    def __init__(self, accent: str = "#22C55E", parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self._selected = False
        self._accent = QColor(accent)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._selected:
            p.setPen(QPen(self._accent, 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(2, 2, 14, 14))
            p.setPen(Qt.NoPen)
            p.setBrush(self._accent)
            p.drawEllipse(QRectF(5.5, 5.5, 7, 7))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 75), 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(2, 2, 14, 14))


class LevelMeterWidget(QWidget):
    """Smooth 30fps VU meter with peak hold and calibrated scale ticks."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(22)
        self._level = 0.0
        self._peak = 0.0

    def set_levels(self, level: float, peak: float) -> None:
        self._level = max(0.0, min(1.0, level))
        self._peak = max(0.0, min(1.0, peak))
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        track_h = 10
        y = (h - track_h) / 2.0

        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1E2433"))
        p.drawRoundedRect(QRectF(0, y, w, track_h), 5, 5)

        fill_w = w * self._level
        if fill_w > 2:
            grad = QLinearGradient(0, 0, w, 0)
            grad.setColorAt(0.0, QColor("#22C55E"))
            grad.setColorAt(0.70, QColor("#4ADE80"))
            grad.setColorAt(0.86, QColor("#F59E0B"))
            grad.setColorAt(1.0, QColor("#EF4444"))
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(QRectF(0, y, fill_w, track_h), 5, 5)

        if self._peak > 0.04:
            px = max(3.0, min(w - 3.0, w * self._peak))
            p.setBrush(QColor("#EF4444") if self._peak > 0.90 else QColor("#F8FAFC"))
            p.drawRoundedRect(QRectF(px - 1.5, y - 2, 3, track_h + 4), 1.5, 1.5)

        p.setPen(QPen(QColor(11, 13, 18, 150), 1.5))
        for frac in (0.25, 0.50, 0.75, 0.90):
            tx = w * frac
            p.drawLine(int(tx), int(y), int(tx), int(y + track_h))


class ClickableRow(QFrame):
    clicked = Signal()

    def __init__(self, object_name: str, accent: str = "#22C55E", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setCursor(Qt.PointingHandCursor)
        self.radio = RadioDot(accent=accent, parent=self)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.radio.set_selected(selected)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class HotkeyCapture(QPushButton):
    changed = Signal(str)

    def __init__(self, current: str, parent=None) -> None:
        super().__init__(current, parent)
        self._capturing = False
        self._mods: set = set()
        self._hotkey = current
        self.setMinimumWidth(195)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._start_capture)

    def _start_capture(self) -> None:
        self._capturing = True
        self._mods = set()
        self.setText("Press shortcut... (Esc cancels)")
        self.grabKeyboard()

    def keyPressEvent(self, event) -> None:
        if not self._capturing:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key_Escape:
            self._cancel()
            return
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            self._mods.add(key)
            return
        mod_names = []
        for m in self._mods:
            if m == Qt.Key_Control:
                mod_names.append("<ctrl>")
            elif m == Qt.Key_Shift:
                mod_names.append("<shift>")
            elif m == Qt.Key_Alt:
                mod_names.append("<alt>")
            elif m == Qt.Key_Meta:
                mod_names.append("<cmd>")
        text = event.text()
        if text and text.isprintable() and not mod_names and text.strip():
            spec = text.lower()
        else:
            name = QKeySequence(key).toString().lower().split("\t")[0]
            spec = f"<{name}>" if name else "<space>"
        combo = "+".join(mod_names + [spec]) if mod_names else spec
        self._finish(combo)

    def _cancel(self) -> None:
        self._capturing = False
        self.releaseKeyboard()
        self.setText(self._hotkey)

    def _finish(self, combo: str) -> None:
        self._capturing = False
        self.releaseKeyboard()
        self._hotkey = combo
        self.setText(combo)
        self.changed.emit(combo)

    def hotkey(self) -> str:
        return self._hotkey


class ModelDownloadWorker(QThread):
    progress = Signal(float, str)
    finished_ok = Signal(str)
    failed = Signal(str, str)

    def __init__(self, model_id: str) -> None:
        super().__init__()
        self.model_id = model_id

    def run(self) -> None:
        try:
            tr_mod.download_model(
                self.model_id,
                on_progress=lambda p, msg: self.progress.emit(p, msg),
            )
            self.finished_ok.emit(self.model_id)
        except Exception as e:
            self.failed.emit(self.model_id, str(e))


class MicTestWorker(QThread):
    status_changed = Signal(str)
    finished_test = Signal(str)

    def __init__(self, monitor: audio_mod.MicLevelMonitor, model_id: str) -> None:
        super().__init__()
        self._monitor = monitor
        self._model_id = model_id

    def run(self) -> None:
        self.status_changed.emit("Recording 3 seconds — speak a short sentence now...")
        clip = self._monitor.record_seconds(3.0)
        if len(clip) == 0:
            self.finished_test.emit("No audio captured — check that the mic is connected and unmuted.")
            return

        rms = float((clip**2).mean() ** 0.5)
        if rms < 0.0015:
            self.finished_test.emit(
                "Very quiet signal (silence detected). Raise input gain or unmute the mic."
            )
            return

        self.status_changed.emit("Playing back recording...")
        try:
            sd.play(clip, samplerate=audio_mod.TARGET_RATE)
            sd.wait()
        except Exception as e:
            print(f"[MicTest] Playback error: {e}")

        if tr_mod.is_model_downloaded(self._model_id):
            spec = tr_mod.get_model_spec(self._model_id)
            self.status_changed.emit(f"Transcribing with {spec.name}...")
            try:
                if tr_mod.current_model_id() != self._model_id:
                    tr_mod.load_model(self._model_id)
                heard = tr_mod.transcribe_clip(clip)
                if heard:
                    self.finished_test.emit(f'Heard ({spec.name}): "{heard}"')
                else:
                    self.finished_test.emit(f"Mic signal OK (RMS {rms:.3f}), no speech recognized.")
                return
            except Exception as e:
                self.finished_test.emit(f"Playback OK (STT test error: {e})")
                return

        self.finished_test.emit(f"Mic test passed (RMS {rms:.3f}) — playback finished.")


def _badge(text: str, style: str = "Badge") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(style)
    return lbl


# ---------------------------------------------------------------------------
# Main Embedded / Standalone Settings Window
# ---------------------------------------------------------------------------


class SettingsWindow(QWidget):
    def __init__(
        self,
        *,
        embedded: bool = False,
        on_saved: Callable[[cfg_mod.Config], None] | None = None,
    ) -> None:
        super().__init__()
        self._embedded = embedded
        self._on_saved = on_saved
        self._dirty = False

        self.setWindowTitle("Dictator — Settings & Audio Devices")
        self.setWindowIcon(icons.tray_mic_icon("#38BDF8"))
        self.resize(920, 660)
        self.setMinimumSize(800, 560)

        self.cfg = cfg_mod.load()
        self._devices: list[devices_mod.AudioDevice] = []
        self._selected_source_id: str = self.cfg.audio.preferred_source_name
        self._selected_device_name: str = self.cfg.audio.preferred_device
        self._selected_model_id: str = self.cfg.transcription.model
        self._mic_rows: dict[str, ClickableRow] = {}
        self._model_rows: dict[str, ClickableRow] = {}
        self._model_status_widgets: dict[str, tuple[QLabel, QPushButton, QProgressBar]] = {}
        self._download_workers: dict[str, ModelDownloadWorker] = {}
        self._mic_test_worker: MicTestWorker | None = None
        self._suppress_gain_signal = False

        self._mic_monitor = audio_mod.MicLevelMonitor()

        self._build_layout()
        self._refresh_devices(start_monitor=not embedded)
        self._refresh_service_status()

        # Keyboard shortcuts (Operate mode UX)
        QShortcut(QKeySequence("Ctrl+S"), self, self._save)
        QShortcut(QKeySequence("Escape"), self, self.close)

        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(33)
        self._meter_timer.timeout.connect(self._tick_meter)
        if not embedded:
            self._meter_timer.start()

        self._hotplug_timer = QTimer(self)
        self._hotplug_timer.setInterval(4000)
        self._hotplug_timer.timeout.connect(self._poll_hotplug)
        if not embedded:
            self._hotplug_timer.start()

    def prepare_show(self, tab_index: int | None = None) -> None:
        """Called before showing the embedded window: reload latest config, refresh mics & start VU meter."""
        self.cfg = cfg_mod.load()
        self._selected_source_id = self.cfg.audio.preferred_source_name
        self._selected_device_name = self.cfg.audio.preferred_device
        self._selected_model_id = self.cfg.transcription.model
        for mid, row in self._model_rows.items():
            row.set_selected(mid == self._selected_model_id)
        if tab_index is not None and 0 <= tab_index < self.sidebar.count():
            self.sidebar.setCurrentRow(tab_index)
        self._refresh_devices(start_monitor=True)
        self._refresh_service_status()
        self._set_dirty(False)
        if not self._meter_timer.isActive():
            self._meter_timer.start()
        if not self._hotplug_timer.isActive():
            self._hotplug_timer.start()

    def shutdown(self) -> None:
        self._meter_timer.stop()
        self._hotplug_timer.stop()
        self._mic_monitor.stop()

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = dirty
        if dirty:
            self.dirty_badge.show()
        else:
            self.dirty_badge.hide()

    # --- layout ---

    def _build_layout(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left navigation sidebar
        rail = QWidget()
        rail.setObjectName("SidebarRail")
        rail.setFixedWidth(220)
        rail_lay = QVBoxLayout(rail)
        rail_lay.setContentsMargins(0, 18, 0, 14)
        rail_lay.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(16, 0, 14, 12)
        brand_row.setSpacing(9)
        brand_icon = QLabel()
        brand_icon.setPixmap(icons.tray_mic_icon("#38BDF8").pixmap(24, 24))
        brand_icon.setStyleSheet("background: transparent;")
        brand_text_col = QVBoxLayout()
        brand_text_col.setSpacing(0)
        brand_name = QLabel("Dictator")
        brand_name.setStyleSheet(
            "font-size: 16px; font-weight: 700; color: #FFFFFF; background: transparent;"
        )
        brand_sub = QLabel("Voice Studio")
        brand_sub.setStyleSheet(
            "font-size: 11.5px; color: #7B869C; background: transparent;"
        )
        brand_text_col.addWidget(brand_name)
        brand_text_col.addWidget(brand_sub)
        brand_row.addWidget(brand_icon)
        brand_row.addLayout(brand_text_col, 1)
        rail_lay.addLayout(brand_row)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setIconSize(QSize(17, 17))
        nav_items = [
            ("Audio & Mic", "mic"),
            ("Speech Model", "cpu"),
            ("Hotkeys & Wake", "keyboard"),
            ("Appearance & App", "sliders"),
        ]
        for label, icon_name in nav_items:
            item = QListWidgetItem(icons.svg_icon(icon_name, "#A0AABF", 17), f"  {label}")
            self.sidebar.addItem(item)
        self.sidebar.setCurrentRow(0)
        self.sidebar.currentRowChanged.connect(self._on_tab_changed)
        rail_lay.addWidget(self.sidebar, 1)

        # Bottom sidebar service status pill
        self.rail_service_pill = _badge("Checking...", "Badge")
        self.rail_service_pill.setAlignment(Qt.AlignCenter)
        rail_pill_box = QHBoxLayout()
        rail_pill_box.setContentsMargins(12, 0, 12, 2)
        rail_pill_box.addWidget(self.rail_service_pill)
        rail_lay.addLayout(rail_pill_box)

        body.addWidget(rail)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._wrap_scroll(self._build_audio_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_model_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_hotkeys_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_appearance_service_page()))
        body.addWidget(self.pages, 1)

        outer.addLayout(body, 1)

        # Sticky footer bar
        footer = QFrame()
        footer.setObjectName("FooterBar")
        foot_lay = QHBoxLayout(footer)
        foot_lay.setContentsMargins(20, 10, 20, 10)
        foot_lay.setSpacing(10)

        self.dirty_badge = _badge("Unsaved changes", "BadgeAmber")
        self.dirty_badge.hide()
        self.toast_label = QLabel("Changes apply live to Dictator (Ctrl+S to save).")
        self.toast_label.setObjectName("Dim")
        foot_lay.addWidget(self.dirty_badge)
        foot_lay.addWidget(self.toast_label, 1)

        save_btn = QPushButton("  Save && Apply")
        save_btn.setIcon(icons.svg_icon("check", "#05140A", 15, stroke_width=2.4))
        save_btn.setObjectName("Primary")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.clicked.connect(self._save)
        foot_lay.addWidget(save_btn)
        outer.addWidget(footer)

    def _wrap_scroll(self, content: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(content)
        return sc

    def _on_tab_changed(self, idx: int) -> None:
        self.pages.setCurrentIndex(idx)
        if idx == 3:
            self._refresh_service_status()

    # -----------------------------------------------------------------------
    # Page 1: Audio & Microphone Studio
    # -----------------------------------------------------------------------

    def _build_audio_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(16)

        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        t = QLabel("Audio & Microphone")
        t.setObjectName("PageTitle")
        sub = QLabel(f"Backend: {devices_mod.pulse_server_name()}  •  Real input devices only")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(t)
        t_col.addWidget(sub)
        hdr.addLayout(t_col, 1)

        refresh_btn = QPushButton("  Refresh")
        refresh_btn.setIcon(icons.svg_icon("refresh", "#CBD5E1", 15))
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.clicked.connect(lambda: self._refresh_devices(start_monitor=True))
        hdr.addWidget(refresh_btn)
        lay.addLayout(hdr)

        # Live Input Monitor & Mic Test Panel
        meter_panel = QFrame()
        meter_panel.setObjectName("Panel")
        mp_lay = QVBoxLayout(meter_panel)
        mp_lay.setContentsMargins(16, 14, 16, 14)
        mp_lay.setSpacing(11)

        top_row = QHBoxLayout()
        self.monitor_title = QLabel("Live Input Level")
        self.monitor_title.setObjectName("SectionTitle")
        self.signal_badge = _badge("Silence", "Badge")
        top_row.addWidget(self.monitor_title)
        top_row.addStretch(1)
        top_row.addWidget(self.signal_badge)
        mp_lay.addLayout(top_row)

        self.level_meter = LevelMeterWidget()
        mp_lay.addWidget(self.level_meter)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(10)

        # PulseAudio/PipeWire live gain + mute controls (shown only on Linux Pulse/PipeWire)
        self._gain_container = QWidget()
        self._gain_container.setStyleSheet("background: transparent;")
        g_lay = QHBoxLayout(self._gain_container)
        g_lay.setContentsMargins(0, 0, 0, 0)
        g_lay.setSpacing(10)
        gain_lbl = QLabel("Gain")
        gain_lbl.setObjectName("Dim")
        self.gain_slider = QSlider(Qt.Horizontal)
        self.gain_slider.setRange(0, 120)
        self.gain_slider.setValue(100)
        self.gain_slider.valueChanged.connect(self._on_gain_changed)
        self.gain_pct_lbl = QLabel("100%")
        self.gain_pct_lbl.setFixedWidth(38)
        self.gain_pct_lbl.setObjectName("Dim")
        self.mute_btn = QPushButton("  Mute")
        self.mute_btn.setIcon(icons.svg_icon("volume_x", "#CBD5E1", 15))
        self.mute_btn.setCheckable(True)
        self.mute_btn.setCursor(Qt.PointingHandCursor)
        self.mute_btn.clicked.connect(self._on_mute_toggled)
        g_lay.addWidget(gain_lbl)
        g_lay.addWidget(self.gain_slider, 1)
        g_lay.addWidget(self.gain_pct_lbl)
        g_lay.addWidget(self.mute_btn)

        ctrl_row.addWidget(self._gain_container, 1)

        self.test_btn = QPushButton("  Test Mic (3s)")
        self.test_btn.setIcon(icons.svg_icon("play", "#04131E", 14))
        self.test_btn.setObjectName("Accent")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_btn.clicked.connect(self._run_mic_test)
        ctrl_row.addWidget(self.test_btn)
        mp_lay.addLayout(ctrl_row)

        self.test_result_lbl = QLabel("")
        self.test_result_lbl.setWordWrap(True)
        self.test_result_lbl.setStyleSheet(
            "color: #7DD3FC; font-size: 12.5px; background: transparent; padding-top: 2px;"
        )
        self.test_result_lbl.hide()
        mp_lay.addWidget(self.test_result_lbl)

        lay.addWidget(meter_panel)

        # Input devices section
        sec_lbl = QLabel("Input Device")
        sec_lbl.setObjectName("SectionTitle")
        sec_lbl.setContentsMargins(0, 4, 0, 0)
        lay.addWidget(sec_lbl)

        self.mic_list_container = QVBoxLayout()
        self.mic_list_container.setSpacing(8)
        lay.addLayout(self.mic_list_container)

        # Hotplug behavior
        fb_panel = QFrame()
        fb_panel.setObjectName("Panel")
        fb_lay = QVBoxLayout(fb_panel)
        fb_lay.setContentsMargins(16, 13, 16, 13)
        fb_lay.setSpacing(9)
        self.fallback_check = QCheckBox(
            "Automatically fall back to another microphone if the selected one is disconnected"
        )
        self.fallback_check.setChecked(self.cfg.audio.fallback_enabled)
        self.fallback_check.stateChanged.connect(lambda: self._set_dirty(True))
        self.switch_back_check = QCheckBox(
            "Switch back automatically when the preferred microphone returns"
        )
        self.switch_back_check.setChecked(self.cfg.audio.auto_switch_back)
        self.switch_back_check.stateChanged.connect(lambda: self._set_dirty(True))
        fb_lay.addWidget(self.fallback_check)
        fb_lay.addWidget(self.switch_back_check)
        lay.addWidget(fb_panel)

        lay.addStretch(1)
        return page

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _refresh_devices(self, start_monitor: bool = False) -> None:
        self._devices = devices_mod.list_inputs()
        self._clear_layout(self.mic_list_container)
        self._mic_rows.clear()

        default_dev = next((d for d in self._devices if d.is_default), None)
        using_default = not self._selected_source_id and not self._selected_device_name

        # System Default row
        def_row = ClickableRow("RadioRow", accent="#22C55E")
        dr_lay = QHBoxLayout(def_row)
        dr_lay.setContentsMargins(14, 12, 14, 12)
        dr_lay.setSpacing(12)
        dr_lay.addWidget(def_row.radio)
        dc_col = QVBoxLayout()
        dc_col.setSpacing(2)
        dc_name = QLabel("System Default")
        dc_name.setStyleSheet("font-weight: 600; font-size: 13.5px; background: transparent;")
        dc_sub = QLabel(
            "Follows your OS Sound settings"
            + (f"  —  active: {default_dev.name}" if default_dev else "")
        )
        dc_sub.setObjectName("Dim")
        dc_col.addWidget(dc_name)
        dc_col.addWidget(dc_sub)
        dr_lay.addLayout(dc_col, 1)
        dr_lay.addWidget(_badge("Auto", "BadgeBlue"))
        def_row.set_selected(using_default)
        def_row.clicked.connect(lambda: self._select_mic(None))
        self.mic_list_container.addWidget(def_row)
        self._mic_rows["__default__"] = def_row

        matched_dev: devices_mod.AudioDevice | None = None
        for dev in self._devices:
            is_sel = not using_default and (
                dev.id == self._selected_source_id or dev.name == self._selected_device_name
            )
            if is_sel:
                matched_dev = dev

            row = ClickableRow("RadioRow", accent="#22C55E")
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(14, 12, 14, 12)
            r_lay.setSpacing(12)
            r_lay.addWidget(row.radio)

            col = QVBoxLayout()
            col.setSpacing(2)
            name_lbl = QLabel(dev.name)
            name_lbl.setStyleSheet("font-weight: 600; font-size: 13.5px; background: transparent;")
            meta = (
                f"Input gain {int(round(dev.volume * 100))}%  •  {dev.backend.title()}"
                if dev.backend == "pulse"
                else f"Audio backend: {dev.backend.upper()}"
            )
            sub_lbl = QLabel(meta)
            sub_lbl.setObjectName("Dim")
            col.addWidget(name_lbl)
            col.addWidget(sub_lbl)
            r_lay.addLayout(col, 1)

            if dev.bus != "audio":
                r_lay.addWidget(_badge(dev.bus.upper() if dev.bus == "usb" else dev.bus.title()))
            if dev.is_default:
                r_lay.addWidget(_badge("Default", "BadgeGreen"))
            if dev.muted:
                r_lay.addWidget(_badge("Muted", "BadgeRed"))

            row.set_selected(is_sel)
            row.clicked.connect(lambda d=dev: self._select_mic(d))
            self.mic_list_container.addWidget(row)
            self._mic_rows[dev.id] = row

        active_for_meter = matched_dev or default_dev or (self._devices[0] if self._devices else None)
        self._update_gain_controls(active_for_meter)
        if start_monitor and active_for_meter is not None:
            self.monitor_title.setText(f"Live Input Level — {active_for_meter.name}")
            self._mic_monitor.switch_device(active_for_meter)
        elif active_for_meter is None:
            self.monitor_title.setText("No microphone detected — connect a mic and click Refresh")

    def _select_mic(self, dev: devices_mod.AudioDevice | None) -> None:
        if dev is None:
            self._selected_source_id = ""
            self._selected_device_name = ""
            for k, row in self._mic_rows.items():
                row.set_selected(k == "__default__")
            target = next((d for d in self._devices if d.is_default), None) or (
                self._devices[0] if self._devices else None
            )
        else:
            self._selected_source_id = dev.id
            self._selected_device_name = dev.name
            for k, row in self._mic_rows.items():
                row.set_selected(k == dev.id)
            target = dev

        self._set_dirty(True)
        self._update_gain_controls(target)
        if target is not None:
            self.monitor_title.setText(f"Live Input Level — {target.name}")
            self._mic_monitor.switch_device(target)

    def _current_monitored_device(self) -> devices_mod.AudioDevice | None:
        if self._selected_source_id:
            for d in self._devices:
                if d.id == self._selected_source_id:
                    return d
        if self._selected_device_name:
            for d in self._devices:
                if d.name == self._selected_device_name:
                    return d
        return next((d for d in self._devices if d.is_default), None) or (
            self._devices[0] if self._devices else None
        )

    def _update_gain_controls(self, dev: devices_mod.AudioDevice | None) -> None:
        self._suppress_gain_signal = True
        can_ctrl = dev is not None and dev.backend == "pulse"
        self._gain_container.setVisible(can_ctrl)
        if dev is not None and can_ctrl:
            pct = max(0, min(120, int(round(dev.volume * 100))))
            self.gain_slider.setValue(pct)
            self.gain_pct_lbl.setText(f"{pct}%")
            self.mute_btn.setChecked(dev.muted)
            self.mute_btn.setText("  Unmute" if dev.muted else "  Mute")
        self._suppress_gain_signal = False

    def _on_gain_changed(self, value: int) -> None:
        self.gain_pct_lbl.setText(f"{value}%")
        if self._suppress_gain_signal:
            return
        dev = self._current_monitored_device()
        if dev and dev.backend == "pulse":
            devices_mod.set_source_volume(dev.id, value / 100.0)

    def _on_mute_toggled(self, checked: bool) -> None:
        self.mute_btn.setText("  Unmute" if checked else "  Mute")
        if self._suppress_gain_signal:
            return
        dev = self._current_monitored_device()
        if dev and dev.backend == "pulse":
            devices_mod.set_source_mute(dev.id, checked)

    def _tick_meter(self) -> None:
        lvl, peak = self._mic_monitor.get_levels()
        self.level_meter.set_levels(lvl, peak)
        if peak > 0.90:
            txt, obj = "Clipping — lower gain", "BadgeRed"
        elif lvl > 0.14:
            txt, obj = "Good signal", "BadgeGreen"
        elif lvl > 0.03:
            txt, obj = "Quiet", "BadgeAmber"
        else:
            txt, obj = "Silence", "Badge"
        if self.signal_badge.text() != txt:
            self.signal_badge.setText(txt)
            self.signal_badge.setObjectName(obj)
            self.signal_badge.style().unpolish(self.signal_badge)
            self.signal_badge.style().polish(self.signal_badge)

    def _poll_hotplug(self) -> None:
        if not self.isVisible() or self.pages.currentIndex() != 0:
            return
        latest = devices_mod.list_inputs()
        if [d.id for d in latest] != [d.id for d in self._devices]:
            self._refresh_devices(start_monitor=True)

    def _run_mic_test(self) -> None:
        if self._mic_test_worker and self._mic_test_worker.isRunning():
            return
        self.test_btn.setEnabled(False)
        self.test_result_lbl.show()
        self.test_result_lbl.setText("Starting 3-second test...")
        w = MicTestWorker(self._mic_monitor, self._selected_model_id)
        w.status_changed.connect(self.test_result_lbl.setText)
        w.finished_test.connect(self._on_mic_test_done)
        self._mic_test_worker = w
        w.start()

    def _on_mic_test_done(self, msg: str) -> None:
        self.test_result_lbl.setText(msg)
        self.test_btn.setEnabled(True)

    # -----------------------------------------------------------------------
    # Page 2: Speech Model & Dictation Accuracy
    # -----------------------------------------------------------------------

    def _build_model_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(14)

        t = QLabel("Speech Model & Dictation")
        t.setObjectName("PageTitle")
        sub = QLabel(
            "Runs 100% offline on your CPU (ONNX / INT8). Switching models hot-reloads live."
        )
        sub.setObjectName("PageSubtitle")
        lay.addWidget(t)
        lay.addWidget(sub)

        for spec in tr_mod.MODEL_CATALOG:
            row = ClickableRow("ModelRow", accent="#38BDF8")
            outer = QHBoxLayout(row)
            outer.setContentsMargins(14, 12, 14, 12)
            outer.setSpacing(12)
            outer.addWidget(row.radio, 0, Qt.AlignTop)

            c_lay = QVBoxLayout()
            c_lay.setSpacing(6)

            top = QHBoxLayout()
            name_lbl = QLabel(spec.name)
            name_lbl.setStyleSheet("font-weight: 700; font-size: 13.5px; background: transparent;")
            top.addWidget(name_lbl)
            if spec.recommended:
                top.addWidget(_badge("Recommended", "BadgeGreen"))
            top.addStretch(1)

            cached = tr_mod.is_model_downloaded(spec.id)
            status_lbl = _badge("Cached" if cached else f"~{spec.disk_mb} MB", "BadgeGreen" if cached else "Badge")
            dl_btn = QPushButton("  Download")
            dl_btn.setIcon(icons.svg_icon("download", "#CBD5E1", 14))
            dl_btn.setCursor(Qt.PointingHandCursor)
            dl_btn.setVisible(not cached)
            dl_btn.clicked.connect(lambda _c, mid=spec.id: self._download_model(mid))
            top.addWidget(status_lbl)
            top.addWidget(dl_btn)
            c_lay.addLayout(top)

            pills = QHBoxLayout()
            pills.setSpacing(6)
            pills.addWidget(_badge(f"Accuracy: {spec.accuracy_label}", "BadgeBlue"))
            pills.addWidget(_badge(spec.speed_label))
            pills.addWidget(_badge(f"~{spec.ram_mb} MB RAM"))
            pills.addWidget(_badge(spec.languages))
            pills.addStretch(1)
            c_lay.addLayout(pills)

            desc = QLabel(spec.description)
            desc.setObjectName("Dim")
            desc.setWordWrap(True)
            c_lay.addWidget(desc)

            pbar = QProgressBar()
            pbar.setRange(0, 100)
            pbar.setValue(0)
            pbar.hide()
            c_lay.addWidget(pbar)

            outer.addLayout(c_lay, 1)

            row.set_selected(spec.id == self._selected_model_id)
            row.clicked.connect(lambda mid=spec.id: self._select_model(mid))
            self._model_rows[spec.id] = row
            self._model_status_widgets[spec.id] = (status_lbl, dl_btn, pbar)
            lay.addWidget(row)

        beh_panel = QFrame()
        beh_panel.setObjectName("Panel")
        b_lay = QVBoxLayout(beh_panel)
        b_lay.setContentsMargins(16, 14, 16, 14)
        b_lay.setSpacing(10)

        bt = QLabel("Text Injection & Vocabulary")
        bt.setObjectName("SectionTitle")
        b_lay.addWidget(bt)

        inj_row = QHBoxLayout()
        inj_lbl = QLabel("Text injection method:")
        self.inject_combo = QComboBox()
        self.inject_combo.addItem("Auto — Clipboard Paste (Instant, full Unicode)", "auto")
        self.inject_combo.addItem("Direct Keystroke Typing", "direct")
        idx = self.inject_combo.findData(self.cfg.dictation.injection_method)
        self.inject_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.inject_combo.currentIndexChanged.connect(lambda: self._set_dirty(True))
        inj_row.addWidget(inj_lbl)
        inj_row.addWidget(self.inject_combo, 1)
        b_lay.addLayout(inj_row)

        self.restore_clip_check = QCheckBox("Restore previous clipboard after pasting")
        self.restore_clip_check.setChecked(self.cfg.dictation.restore_clipboard)
        self.restore_clip_check.stateChanged.connect(lambda: self._set_dirty(True))
        self.trailing_space_check = QCheckBox("Append a space after each finalized phrase")
        self.trailing_space_check.setChecked(self.cfg.dictation.trailing_space)
        self.trailing_space_check.stateChanged.connect(lambda: self._set_dirty(True))
        self.partial_check = QCheckBox(
            "Type live partial words into active window (off = overlay preview, paste on pause)"
        )
        self.partial_check.setChecked(self.cfg.transcription.live_partial)
        self.partial_check.stateChanged.connect(lambda: self._set_dirty(True))
        b_lay.addWidget(self.restore_clip_check)
        b_lay.addWidget(self.trailing_space_check)
        b_lay.addWidget(self.partial_check)

        sil_row = QHBoxLayout()
        sil_lbl = QLabel("Pause before finalizing (VAD models):")
        self.silence_slider = QSlider(Qt.Horizontal)
        self.silence_slider.setRange(300, 1500)
        self.silence_slider.setSingleStep(50)
        self.silence_slider.setValue(self.cfg.transcription.silence_commit_ms)
        self.silence_val_lbl = QLabel(f"{self.cfg.transcription.silence_commit_ms} ms")
        self.silence_val_lbl.setFixedWidth(56)
        self.silence_slider.valueChanged.connect(
            lambda v: (self.silence_val_lbl.setText(f"{v} ms"), self._set_dirty(True))
        )
        sil_row.addWidget(sil_lbl)
        sil_row.addWidget(self.silence_slider, 1)
        sil_row.addWidget(self.silence_val_lbl)
        b_lay.addLayout(sil_row)

        vocab_lbl = QLabel("Custom Vocabulary / Keyterms (boosts recognition of technical terms & names):")
        vocab_lbl.setObjectName("Dim")
        self.vocab_edit = QPlainTextEdit()
        self.vocab_edit.setFixedHeight(72)
        self.vocab_edit.setPlaceholderText("e.g. PySide6, PipeWire, Pop!_OS, Kubernetes, Tensorify")
        self.vocab_edit.setPlainText(", ".join(self.cfg.transcription.custom_vocabulary))
        self.vocab_edit.textChanged.connect(lambda: self._set_dirty(True))
        b_lay.addWidget(vocab_lbl)
        b_lay.addWidget(self.vocab_edit)

        lay.addWidget(beh_panel)
        lay.addStretch(1)
        return page

    def _select_model(self, model_id: str) -> None:
        self._selected_model_id = model_id
        for mid, row in self._model_rows.items():
            row.set_selected(mid == model_id)
        self._set_dirty(True)

    def _download_model(self, model_id: str) -> None:
        if model_id in self._download_workers and self._download_workers[model_id].isRunning():
            return
        status_lbl, dl_btn, pbar = self._model_status_widgets[model_id]
        dl_btn.setEnabled(False)
        pbar.setValue(5)
        pbar.show()
        status_lbl.setText("Downloading...")
        status_lbl.setObjectName("BadgeAmber")
        status_lbl.style().unpolish(status_lbl)
        status_lbl.style().polish(status_lbl)

        worker = ModelDownloadWorker(model_id)
        worker.progress.connect(
            lambda pct, msg, mid=model_id: self._on_dl_progress(mid, pct, msg)
        )
        worker.finished_ok.connect(self._on_dl_done)
        worker.failed.connect(self._on_dl_failed)
        self._download_workers[model_id] = worker
        worker.start()

    def _on_dl_progress(self, model_id: str, pct: float, _msg: str) -> None:
        status_lbl, _dl_btn, pbar = self._model_status_widgets[model_id]
        pbar.setValue(int(pct * 100))
        status_lbl.setText(f"{int(pct * 100)}%")

    def _on_dl_done(self, model_id: str) -> None:
        status_lbl, dl_btn, pbar = self._model_status_widgets[model_id]
        pbar.hide()
        dl_btn.hide()
        status_lbl.setText("Cached")
        status_lbl.setObjectName("BadgeGreen")
        status_lbl.style().unpolish(status_lbl)
        status_lbl.style().polish(status_lbl)
        self._select_model(model_id)
        self.toast_label.setText(
            f"Downloaded {tr_mod.get_model_spec(model_id).name}. Click Save & Apply to switch."
        )

    def _on_dl_failed(self, model_id: str, err: str) -> None:
        status_lbl, dl_btn, pbar = self._model_status_widgets[model_id]
        pbar.hide()
        dl_btn.setEnabled(True)
        status_lbl.setText("Failed")
        status_lbl.setObjectName("BadgeRed")
        status_lbl.style().unpolish(status_lbl)
        status_lbl.style().polish(status_lbl)
        self.toast_label.setText(f"Download failed: {err}")

    # -----------------------------------------------------------------------
    # Page 3: Hotkeys & Wake Word
    # -----------------------------------------------------------------------

    def _build_hotkeys_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(14)

        t = QLabel("Hotkeys & Wake Word")
        t.setObjectName("PageTitle")
        sub = QLabel("Click any shortcut to rebind it. Press Esc while capturing to cancel.")
        sub.setObjectName("PageSubtitle")
        lay.addWidget(t)
        lay.addWidget(sub)

        hk_panel = QFrame()
        hk_panel.setObjectName("Panel")
        hk_lay = QVBoxLayout(hk_panel)
        hk_lay.setContentsMargins(16, 14, 16, 14)
        hk_lay.setSpacing(11)

        self.hotkey_buttons: dict[str, HotkeyCapture] = {}
        rows = [
            ("dictate", "Toggle Dictation (Primary)", "Start or stop continuous dictation"),
            ("dictate_alt", "Toggle Dictation (Alternate)", "Secondary toggle shortcut"),
            ("push_to_talk", "Push-to-Talk (Hold)", "Hold key to speak, release to transcribe & paste"),
            ("open_settings", "Open Settings Window", "Focus this Settings & Audio Studio from anywhere"),
            ("agent", "Toggle Agent Mode", "Route voice commands through Claude CLI"),
            ("toggle_ui", "Toggle Floating Overlay", "Show or hide the bottom transcript pill"),
            ("toggle_log", "Toggle Agent Log Panel", "Show or hide the agent response panel"),
            ("hide_all", "Hide All UI", "Dismiss both overlay and log panel"),
        ]
        for field_name, title, desc in rows:
            row = QHBoxLayout()
            col = QVBoxLayout()
            col.setSpacing(1)
            l1 = QLabel(title)
            l1.setStyleSheet("font-weight: 600; background: transparent;")
            l2 = QLabel(desc)
            l2.setObjectName("Dim")
            col.addWidget(l1)
            col.addWidget(l2)
            btn = HotkeyCapture(getattr(self.cfg.hotkeys, field_name))
            btn.changed.connect(lambda _v: self._set_dirty(True))
            self.hotkey_buttons[field_name] = btn
            row.addLayout(col, 1)
            row.addWidget(btn)
            hk_lay.addLayout(row)

        lay.addWidget(hk_panel)

        wake_panel = QFrame()
        wake_panel.setObjectName("Panel")
        w_lay = QVBoxLayout(wake_panel)
        w_lay.setContentsMargins(16, 14, 16, 14)
        w_lay.setSpacing(10)

        wt = QLabel("Hands-Free Wake Word")
        wt.setObjectName("SectionTitle")
        w_lay.addWidget(wt)

        self.wake_check = QCheckBox("Listen for 'Hey Jarvis' in background (uses a little extra idle CPU)")
        self.wake_check.setChecked(self.cfg.wake_word.enabled)
        self.wake_check.stateChanged.connect(lambda: self._set_dirty(True))
        w_lay.addWidget(self.wake_check)

        t_row = QHBoxLayout()
        t_lbl = QLabel("Detection threshold (lower = easier trigger):")
        self.threshold_slider = QSlider(Qt.Horizontal)
        self.threshold_slider.setRange(30, 90)
        self.threshold_slider.setValue(int(self.cfg.wake_word.threshold * 100))
        self.threshold_label = QLabel(f"{self.cfg.wake_word.threshold:.2f}")
        self.threshold_label.setFixedWidth(40)
        self.threshold_slider.valueChanged.connect(
            lambda v: (self.threshold_label.setText(f"{v / 100:.2f}"), self._set_dirty(True))
        )
        t_row.addWidget(t_lbl)
        t_row.addWidget(self.threshold_slider, 1)
        t_row.addWidget(self.threshold_label)
        w_lay.addLayout(t_row)

        lay.addWidget(wake_panel)
        lay.addStretch(1)
        return page

    # -----------------------------------------------------------------------
    # Page 4: Appearance & Auto-Start Service
    # -----------------------------------------------------------------------

    def _build_appearance_service_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(14)

        t = QLabel("Appearance & Application")
        t.setObjectName("PageTitle")
        sub = QLabel(
            f"Config file: {cfg_mod.CONFIG_PATH}"
        )
        sub.setObjectName("PageSubtitle")
        lay.addWidget(t)
        lay.addWidget(sub)

        ui_panel = QFrame()
        ui_panel.setObjectName("Panel")
        u_lay = QVBoxLayout(ui_panel)
        u_lay.setContentsMargins(16, 14, 16, 14)
        u_lay.setSpacing(10)

        ut = QLabel("Floating Overlay & Feedback")
        ut.setObjectName("SectionTitle")
        u_lay.addWidget(ut)

        self.anim_check = QCheckBox("Smooth animations")
        self.anim_check.setChecked(self.cfg.ui.animations)
        self.anim_check.stateChanged.connect(lambda: self._set_dirty(True))
        self.viz_check = QCheckBox("Audio-reactive waveform visualizer")
        self.viz_check.setChecked(self.cfg.ui.visualizer)
        self.viz_check.stateChanged.connect(lambda: self._set_dirty(True))
        self.sound_check = QCheckBox("Audio chime feedback when starting/stopping")
        self.sound_check.setChecked(self.cfg.sounds.enabled)
        self.sound_check.stateChanged.connect(lambda: self._set_dirty(True))
        u_lay.addWidget(self.anim_check)
        u_lay.addWidget(self.viz_check)
        u_lay.addWidget(self.sound_check)

        op_row = QHBoxLayout()
        op_lbl = QLabel("Overlay opacity:")
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(40, 100)
        self.opacity_slider.setValue(int(self.cfg.ui.overlay_opacity * 100))
        self.opacity_label = QLabel(f"{int(self.cfg.ui.overlay_opacity * 100)}%")
        self.opacity_label.setFixedWidth(44)
        self.opacity_slider.valueChanged.connect(
            lambda v: (self.opacity_label.setText(f"{v}%"), self._set_dirty(True))
        )
        op_row.addWidget(op_lbl)
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_label)
        u_lay.addLayout(op_row)

        lay.addWidget(ui_panel)

        svc_panel = QFrame()
        svc_panel.setObjectName("Panel")
        s_lay = QVBoxLayout(svc_panel)
        s_lay.setContentsMargins(16, 14, 16, 14)
        s_lay.setSpacing(10)

        s_top = QHBoxLayout()
        st_lbl = QLabel(f"Background Auto-Start ({svc_mod.service_backend_label()})")
        st_lbl.setObjectName("SectionTitle")
        self.svc_status_badge = _badge("checking...", "Badge")
        s_top.addWidget(st_lbl)
        s_top.addStretch(1)
        s_top.addWidget(self.svc_status_badge)
        s_lay.addLayout(s_top)

        btn_row = QHBoxLayout()
        restart_btn = QPushButton("  Start / Restart")
        restart_btn.setIcon(icons.svg_icon("power", "#04131E", 14))
        restart_btn.setObjectName("Accent")
        restart_btn.setCursor(Qt.PointingHandCursor)
        restart_btn.clicked.connect(lambda: self._do_service("restart"))

        stop_btn = QPushButton("Stop")
        stop_btn.setObjectName("Danger")
        stop_btn.setCursor(Qt.PointingHandCursor)
        stop_btn.clicked.connect(lambda: self._do_service("stop"))

        repair_btn = QPushButton("Install / Repair Auto-Start")
        repair_btn.setCursor(Qt.PointingHandCursor)
        repair_btn.clicked.connect(self._repair_service)

        diag_btn = QPushButton("  Run Health Check")
        diag_btn.setIcon(icons.svg_icon("activity", "#CBD5E1", 14))
        diag_btn.setCursor(Qt.PointingHandCursor)
        diag_btn.clicked.connect(self._run_diagnostics)

        btn_row.addWidget(restart_btn)
        btn_row.addWidget(stop_btn)
        btn_row.addWidget(repair_btn)
        btn_row.addWidget(diag_btn)
        btn_row.addStretch(1)
        s_lay.addLayout(btn_row)

        self.diag_box = QPlainTextEdit()
        self.diag_box.setReadOnly(True)
        self.diag_box.setFixedHeight(145)
        self.diag_box.hide()
        s_lay.addWidget(self.diag_box)

        lay.addWidget(svc_panel)
        lay.addStretch(1)
        return page

    def _refresh_service_status(self) -> None:
        st = svc_mod.service_status()
        style = "BadgeGreen" if st == "active" else ("BadgeRed" if st == "failed" else "BadgeAmber")
        for lbl, prefix in ((self.svc_status_badge, ""), (self.rail_service_pill, "Service: ")):
            lbl.setText(f"{prefix}{st}")
            lbl.setObjectName(style)
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

    def _do_service(self, action: str) -> None:
        _ok, msg = svc_mod.control_service(action)
        self.toast_label.setText(msg)
        self._refresh_service_status()

    def _repair_service(self) -> None:
        _ok, msg = svc_mod.install_service(start=True)
        self.toast_label.setText(msg)
        self._refresh_service_status()

    def _run_diagnostics(self) -> None:
        results = svc_mod.run_diagnostics()
        lines = []
        for r in results:
            icon = "[OK]  " if r.ok else "[WARN]"
            lines.append(f"{icon} {r.name}: {r.detail}")
            if r.hint:
                lines.append(f"       -> {r.hint}")
        self.diag_box.setPlainText("\n".join(lines))
        self.diag_box.show()

    # -----------------------------------------------------------------------
    # Collect, Save, & Embedded Hide Behavior
    # -----------------------------------------------------------------------

    def _collect(self) -> cfg_mod.Config:
        self.cfg.audio.preferred_device = self._selected_device_name
        self.cfg.audio.preferred_source_name = self._selected_source_id
        self.cfg.audio.fallback_enabled = self.fallback_check.isChecked()
        self.cfg.audio.auto_switch_back = self.switch_back_check.isChecked()

        self.cfg.transcription.model = self._selected_model_id
        self.cfg.transcription.live_partial = self.partial_check.isChecked()
        self.cfg.transcription.silence_commit_ms = int(self.silence_slider.value())

        raw_vocab = self.vocab_edit.toPlainText().replace("\n", ",")
        self.cfg.transcription.custom_vocabulary = [
            w.strip() for w in raw_vocab.split(",") if w.strip()
        ]

        self.cfg.dictation.injection_method = str(self.inject_combo.currentData())
        self.cfg.dictation.restore_clipboard = self.restore_clip_check.isChecked()
        self.cfg.dictation.trailing_space = self.trailing_space_check.isChecked()

        self.cfg.wake_word.enabled = self.wake_check.isChecked()
        self.cfg.wake_word.threshold = self.threshold_slider.value() / 100.0

        for field_name, btn in self.hotkey_buttons.items():
            setattr(self.cfg.hotkeys, field_name, btn.hotkey())

        self.cfg.ui.animations = self.anim_check.isChecked()
        self.cfg.ui.visualizer = self.viz_check.isChecked()
        self.cfg.ui.overlay_opacity = self.opacity_slider.value() / 100.0
        self.cfg.sounds.enabled = self.sound_check.isChecked()
        return self.cfg

    def _save(self) -> None:
        updated = self._collect()
        cfg_mod.watcher.mark_saved()
        cfg_mod.save(updated)
        self._set_dirty(False)
        if self._on_saved is not None:
            self._on_saved(updated)
            self.toast_label.setText("Saved and applied immediately.")
        else:
            self.toast_label.setText(f"Saved to {cfg_mod.CONFIG_PATH} — live daemon will apply.")
        self._refresh_service_status()

    def closeEvent(self, event) -> None:
        self._meter_timer.stop()
        self._hotplug_timer.stop()
        self._mic_monitor.stop()
        if self._embedded:
            # Hide cleanly to tray without killing the running app
            event.ignore()
            self.hide()
        else:
            super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Dictator Settings")
    db = QFontDatabase.families()
    fam = theme.resolve_font(db, theme.FONT_STACK, app.font().family())
    font = app.font()
    font.setFamily(fam)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)

    win = SettingsWindow(embedded=False)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
