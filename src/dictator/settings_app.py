"""Dictator Settings & Audio Studio — precision Operate-mode PySide6 desktop UI.

Anti-slop discipline:
  - Single cool-zinc neutral family (#09090B -> #101014 -> #15151A -> #1C1C23).
  - Single locked brand accent (#3B82F6) for selection, switches, sliders, and focus;
    semantic emerald/amber/red reserved strictly for live health & signal states.
  - Locked corner radius scale (12px panels, 8px rows/buttons/inputs, full pill toggles).
  - Custom animated ToggleSwitch rows (zero blank checkbox squares), human-readable
    keycap shortcuts (F9, Ctrl + Space), progressive disclosure for extra models, and
    instant-apply saving with zero Save-button anxiety.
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
from .ui.widgets import ToggleSwitch

# Primary 3 best-fit local models shown upfront; remaining 4 behind progressive disclosure
_PRIMARY_MODEL_IDS = ("moonshine-small", "moonshine-medium", "parakeet-tdt-0.6b-v3")

# Dynamic stylesheet generated from theme.py palettes
STYLESHEET = theme.build_settings_stylesheet()


# ---------------------------------------------------------------------------
# Helpers & Custom Controls
# ---------------------------------------------------------------------------


def _format_hotkey_display(spec: str) -> str:
    """Turn raw pynput spec ('<ctrl>+<alt>+,') into crisp keycap text ('Ctrl + Alt + ,')."""
    if not spec:
        return "Unset"
    pretty = {
        "ctrl": "Ctrl",
        "shift": "Shift",
        "alt": "Alt",
        "cmd": "Cmd",
        "space": "Space",
        "enter": "Enter",
        "return": "Enter",
        "tab": "Tab",
        "esc": "Esc",
    }
    parts = []
    for raw in spec.split("+"):
        token = raw.strip().lstrip("<").rstrip(">")
        low = token.lower()
        if low in pretty:
            parts.append(pretty[low])
        elif low.startswith("f") and low[1:].isdigit():
            parts.append(low.upper())
        else:
            parts.append(token.upper() if len(token) == 1 and token.isalpha() else token)
    return " + ".join(parts)


class RadioDot(QWidget):
    """Crisp circular selection indicator locked to the single brand accent."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self._selected = False

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._selected:
            p.setPen(QPen(QColor(theme.ACCENT), 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(2, 2, 14, 14))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(QRectF(5.5, 5.5, 7, 7))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 65), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(2, 2, 14, 14))


class LevelMeterWidget(QWidget):
    """Calibrated segmented live microphone VU meter with peak hold."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(18)
        self._level = 0.0
        self._peak = 0.0

    def set_levels(self, level: float, peak: float) -> None:
        self._level = max(0.0, min(1.0, level))
        self._peak = max(0.0, min(1.0, peak))
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.get_theme()
        w, h = self.width(), self.height()
        track_h = 8
        y = (h - track_h) / 2.0

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal.toggle_off))
        p.drawRoundedRect(QRectF(0, y, w, track_h), 4, 4)

        fill_w = w * self._level
        if fill_w > 2:
            grad = QLinearGradient(0, 0, w, 0)
            grad.setColorAt(0.0, QColor(pal.semantic_ok))
            grad.setColorAt(0.72, QColor("#4ADE80"))
            grad.setColorAt(0.86, QColor(pal.semantic_warn))
            grad.setColorAt(1.0, QColor(pal.semantic_err))
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(QRectF(0, y, fill_w, track_h), 4, 4)

        if self._peak > 0.04:
            px = max(3.0, min(w - 3.0, w * self._peak))
            p.setBrush(QColor(pal.semantic_err) if self._peak > 0.90 else QColor(pal.text))
            p.drawRoundedRect(QRectF(px - 1.5, y - 2, 3, track_h + 4), 1.5, 1.5)

        p.setPen(QPen(QColor(*pal.overlay_rgb, 175), 1.5))
        for frac in (0.25, 0.50, 0.75, 0.90):
            tx = w * frac
            p.drawLine(int(tx), int(y), int(tx), int(y + track_h))


class _SwatchPreview(QWidget):
    """Mini studio hardware swatch preview drawn cleanly for each ThemePalette."""

    def __init__(self, palette: theme.ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self._pal = palette
        self.setFixedHeight(34)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # Mini window frame (canvas + sidebar + surface card + accent pill)
        p.setPen(QPen(QColor(*self._pal.overlay_border_rgba), 1.0))
        p.setBrush(QColor(self._pal.bg_canvas))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)

        # Mini sidebar strip
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._pal.bg_sidebar))
        p.drawRoundedRect(QRectF(2, 2, w * 0.28, h - 4), 4, 4)

        # Mini surface card
        cx = w * 0.34
        cw = w * 0.60
        p.setBrush(QColor(self._pal.bg_surface))
        p.drawRoundedRect(QRectF(cx, 5, cw, h - 10), 4, 4)

        # Mini text bar + accent pill inside surface
        p.setBrush(QColor(self._pal.text_secondary))
        p.drawRoundedRect(QRectF(cx + 6, 11, cw * 0.45, 3), 1.5, 1.5)
        p.setBrush(QColor(self._pal.accent))
        p.drawRoundedRect(QRectF(cx + cw - 24, 10, 18, 12), 6, 6)
        p.setBrush(QColor(self._pal.toggle_knob_on))
        p.drawEllipse(QRectF(cx + cw - 15, 12.5, 7, 7))


class ThemeSwatchCard(QFrame):
    clicked = Signal()

    def __init__(self, palette: theme.ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.palette_id = palette.id
        self.setObjectName("ThemeCard")
        self.setCursor(Qt.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(11, 10, 11, 10)
        lay.setSpacing(7)

        lay.addWidget(_SwatchPreview(palette))

        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        name_lbl = QLabel(palette.name)
        name_lbl.setObjectName("RowTitle")
        self.dot = RadioDot()
        hdr.addWidget(name_lbl, 1)
        hdr.addWidget(self.dot)
        lay.addLayout(hdr)

        sub_lbl = QLabel(palette.subtitle)
        sub_lbl.setObjectName("Muted")
        lay.addWidget(sub_lbl)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.dot.set_selected(selected)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class SelectableRow(QFrame):
    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SelectRow")
        self.setCursor(Qt.PointingHandCursor)
        self.radio = RadioDot(parent=self)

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


class SettingToggleRow(QWidget):
    """Clean native settings row: Title + optional subtitle on left, ToggleSwitch on right."""

    toggled = Signal(bool)

    def __init__(self, title: str, subtitle: str = "", checked: bool = False, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(14)

        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(title)
        t.setObjectName("RowTitle")
        col.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("RowSub")
            s.setWordWrap(True)
            col.addWidget(s)
        lay.addLayout(col, 1)

        self.switch = ToggleSwitch(checked=checked)
        self.switch.toggled_changed.connect(self.toggled.emit)
        lay.addWidget(self.switch, 0, Qt.AlignVCenter)

    def isChecked(self) -> bool:
        return self.switch.isChecked()

    def setCheckedSilent(self, checked: bool) -> None:
        self.switch.setCheckedSilent(checked)


class HotkeyCapture(QPushButton):
    changed = Signal(str)

    def __init__(self, current: str, parent=None) -> None:
        super().__init__(_format_hotkey_display(current), parent)
        self.setObjectName("Keycap")
        self._capturing = False
        self._mods: set = set()
        self._hotkey = current
        self.setMinimumWidth(165)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._start_capture)

    def _set_capturing_prop(self, val: bool) -> None:
        self.setProperty("capturing", val)
        self.style().unpolish(self)
        self.style().polish(self)

    def _start_capture(self) -> None:
        self._capturing = True
        self._mods = set()
        self._set_capturing_prop(True)
        self.setText("Press keys… (Esc)")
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
        self._set_capturing_prop(False)
        self.releaseKeyboard()
        self.setText(_format_hotkey_display(self._hotkey))

    def _finish(self, combo: str) -> None:
        self._capturing = False
        self._set_capturing_prop(False)
        self.releaseKeyboard()
        self._hotkey = combo
        self.setText(_format_hotkey_display(combo))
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
        self.status_changed.emit("Recording 3 seconds — speak naturally now…")
        clip = self._monitor.record_seconds(3.0)
        if len(clip) == 0:
            self.finished_test.emit("No audio captured — check that the microphone is connected and unmuted.")
            return

        rms = float((clip**2).mean() ** 0.5)
        if rms < 0.0015:
            self.finished_test.emit(
                "Signal too quiet (silence). Raise input gain or unmute the selected mic."
            )
            return

        self.status_changed.emit("Playing back recording…")
        try:
            sd.play(clip, samplerate=audio_mod.TARGET_RATE)
            sd.wait()
        except Exception as e:
            print(f"[MicTest] Playback error: {e}")

        if tr_mod.is_model_downloaded(self._model_id):
            spec = tr_mod.get_model_spec(self._model_id)
            self.status_changed.emit(f"Transcribing with {spec.name}…")
            try:
                if tr_mod.current_model_id() != self._model_id:
                    tr_mod.load_model(self._model_id)
                heard = tr_mod.transcribe_clip(clip)
                if heard:
                    self.finished_test.emit(f'Heard ({spec.name}): "{heard}"')
                else:
                    self.finished_test.emit(f"Mic audio OK (RMS {rms:.3f}), no words recognized.")
                return
            except Exception as e:
                self.finished_test.emit(f"Playback OK (transcription error: {e})")
                return

        self.finished_test.emit(f"Mic test passed (RMS {rms:.3f}) — playback finished.")


def _divider() -> QFrame:
    d = QFrame()
    d.setObjectName("Divider")
    return d


def _meta_tag(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("MetaTag")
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
        self._suppress_autosave = True
        self._suppress_gain_signal = False

        self.setWindowTitle("Dictator")
        self.setWindowIcon(icons.tray_mic_icon(theme.ACCENT))
        self.resize(860, 680)
        self.setMinimumSize(760, 560)

        self.cfg = cfg_mod.load()
        self._selected_theme_id: str = theme.set_theme(self.cfg.ui.theme).id
        self._devices: list[devices_mod.AudioDevice] = []
        self._selected_source_id: str = self.cfg.audio.preferred_source_name
        self._selected_device_name: str = self.cfg.audio.preferred_device
        self._selected_model_id: str = self.cfg.transcription.model
        self._mic_rows: dict[str, SelectableRow] = {}
        self._model_rows: dict[str, SelectableRow] = {}
        self._theme_cards: dict[str, ThemeSwatchCard] = {}
        self._model_status_widgets: dict[str, tuple[QLabel, QPushButton, QProgressBar]] = {}
        self._download_workers: dict[str, ModelDownloadWorker] = {}
        self._mic_test_worker: MicTestWorker | None = None

        self._mic_monitor = audio_mod.MicLevelMonitor()

        # Debounced auto-save timer for sliders & text fields
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(260)
        self._autosave_timer.timeout.connect(self._persist_now)

        self._build_layout()
        self._apply_theme(self._selected_theme_id, save=False)
        self._refresh_devices(start_monitor=not embedded)
        self._refresh_service_status()
        self._suppress_autosave = False

        QShortcut(QKeySequence("Ctrl+S"), self, self._persist_now)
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
        self._suppress_autosave = True
        self.cfg = cfg_mod.load()
        self._apply_theme(self.cfg.ui.theme, save=False)
        self._selected_source_id = self.cfg.audio.preferred_source_name
        self._selected_device_name = self.cfg.audio.preferred_device
        self._selected_model_id = self.cfg.transcription.model
        for mid, row in self._model_rows.items():
            row.set_selected(mid == self._selected_model_id)
        if self._selected_model_id not in _PRIMARY_MODEL_IDS:
            self._set_extra_models_visible(True)
        if tab_index is not None and 0 <= tab_index < self.sidebar.count():
            self.sidebar.setCurrentRow(tab_index)
        self._refresh_devices(start_monitor=True)
        self._refresh_service_status()
        self._suppress_autosave = False
        self._set_status_whisper("All changes save automatically")
        if not self._meter_timer.isActive():
            self._meter_timer.start()
        if not self._hotplug_timer.isActive():
            self._hotplug_timer.start()

    def shutdown(self) -> None:
        self._autosave_timer.stop()
        self._meter_timer.stop()
        self._hotplug_timer.stop()
        self._mic_monitor.stop()

    def _set_status_whisper(self, text: str) -> None:
        self.status_whisper.setText(text)

    def _schedule_save(self, immediate: bool = False) -> None:
        if self._suppress_autosave:
            return
        if immediate:
            self._autosave_timer.stop()
            self._persist_now()
        else:
            self._autosave_timer.start()

    def _persist_now(self) -> None:
        if self._suppress_autosave:
            return
        updated = self._collect()
        cfg_mod.watcher.mark_saved()
        cfg_mod.save(updated)
        if self._on_saved is not None:
            self._on_saved(updated)
            self._set_status_whisper("Saved & applied live")
        else:
            self._set_status_whisper(f"Saved to {cfg_mod.CONFIG_PATH.name}")

    # --- layout ---

    def _build_layout(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left Navigation Rail
        rail = QWidget()
        rail.setObjectName("SidebarRail")
        rail.setFixedWidth(208)
        rail_lay = QVBoxLayout(rail)
        rail_lay.setContentsMargins(0, 18, 0, 14)
        rail_lay.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(16, 0, 14, 10)
        brand_row.setSpacing(10)
        self.brand_icon = QLabel()
        self.brand_icon.setPixmap(icons.tray_mic_icon(theme.ACCENT).pixmap(22, 22))
        self.brand_name = QLabel("Dictator")
        self.brand_name.setObjectName("PageTitle")
        self.brand_name.setStyleSheet("font-size: 15.5px; font-weight: 700;")
        brand_row.addWidget(self.brand_icon)
        brand_row.addWidget(self.brand_name)
        brand_row.addStretch(1)
        rail_lay.addLayout(brand_row)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setIconSize(QSize(16, 16))
        for label, icon_name in (
            ("Audio & Mic", "mic"),
            ("Speech Model", "cpu"),
            ("Shortcuts", "keyboard"),
            ("General", "sliders"),
        ):
            self.sidebar.addItem(
                QListWidgetItem(icons.svg_icon(icon_name, "#A1A1AA", 16), f"  {label}")
            )
        self.sidebar.setCurrentRow(0)
        self.sidebar.currentRowChanged.connect(self._on_tab_changed)
        rail_lay.addWidget(self.sidebar, 1)

        # Quiet bottom daemon status line (single semantic dot + text, no flashy pill)
        svc_row = QHBoxLayout()
        svc_row.setContentsMargins(16, 4, 16, 2)
        svc_row.setSpacing(7)
        self.rail_dot = QLabel("●")
        self.rail_dot.setStyleSheet("color: #71717A; font-size: 10px;")
        self.rail_service_lbl = QLabel("Checking…")
        self.rail_service_lbl.setObjectName("RowSub")
        svc_row.addWidget(self.rail_dot)
        svc_row.addWidget(self.rail_service_lbl, 1)
        rail_lay.addLayout(svc_row)

        body.addWidget(rail)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._wrap_scroll(self._build_audio_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_model_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_hotkeys_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_general_page()))
        body.addWidget(self.pages, 1)

        outer.addLayout(body, 1)

        # Quiet Footer Bar (no giant neon CTA — changes apply instantaneously)
        footer = QFrame()
        footer.setObjectName("FooterBar")
        foot_lay = QHBoxLayout(footer)
        foot_lay.setContentsMargins(20, 9, 20, 9)
        self.status_whisper = QLabel("All changes save automatically")
        self.status_whisper.setObjectName("Muted")
        foot_lay.addWidget(self.status_whisper, 1)

        done_btn = QPushButton("Done")
        done_btn.setCursor(Qt.PointingHandCursor)
        done_btn.clicked.connect(self.close)
        foot_lay.addWidget(done_btn)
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
    # Page 1: Audio & Microphone
    # -----------------------------------------------------------------------

    def _build_audio_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(18)

        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        t = QLabel("Audio & Microphone")
        t.setObjectName("PageTitle")
        sub = QLabel(f"Using {devices_mod.pulse_server_name()} — physical microphones only")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(t)
        t_col.addWidget(sub)
        hdr.addLayout(t_col, 1)

        refresh_btn = QPushButton("  Refresh")
        refresh_btn.setIcon(icons.svg_icon("refresh", "#D4D4D8", 14))
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.clicked.connect(lambda: self._refresh_devices(start_monitor=True))
        hdr.addWidget(refresh_btn)
        lay.addLayout(hdr)

        # Live Input Monitor & Mic Test
        meter_panel = QFrame()
        meter_panel.setObjectName("Panel")
        mp_lay = QVBoxLayout(meter_panel)
        mp_lay.setContentsMargins(16, 14, 16, 14)
        mp_lay.setSpacing(12)

        top_row = QHBoxLayout()
        self.monitor_title = QLabel("Input Level")
        self.monitor_title.setObjectName("RowTitle")
        self.signal_label = QLabel("Silence")
        self.signal_label.setObjectName("StatusNeutral")
        top_row.addWidget(self.monitor_title)
        top_row.addStretch(1)
        top_row.addWidget(self.signal_label)
        mp_lay.addLayout(top_row)

        self.level_meter = LevelMeterWidget()
        mp_lay.addWidget(self.level_meter)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(10)

        self._gain_container = QWidget()
        self._gain_container.setStyleSheet("background: transparent;")
        g_lay = QHBoxLayout(self._gain_container)
        g_lay.setContentsMargins(0, 0, 0, 0)
        g_lay.setSpacing(10)
        gain_lbl = QLabel("Gain")
        gain_lbl.setObjectName("RowSub")
        self.gain_slider = QSlider(Qt.Horizontal)
        self.gain_slider.setRange(0, 120)
        self.gain_slider.setValue(100)
        self.gain_slider.valueChanged.connect(self._on_gain_changed)
        self.gain_pct_lbl = QLabel("100%")
        self.gain_pct_lbl.setFixedWidth(38)
        self.gain_pct_lbl.setObjectName("RowSub")
        self.mute_btn = QPushButton("  Mute")
        self.mute_btn.setIcon(icons.svg_icon("volume_x", "#D4D4D8", 14))
        self.mute_btn.setCheckable(True)
        self.mute_btn.setCursor(Qt.PointingHandCursor)
        self.mute_btn.clicked.connect(self._on_mute_toggled)
        g_lay.addWidget(gain_lbl)
        g_lay.addWidget(self.gain_slider, 1)
        g_lay.addWidget(self.gain_pct_lbl)
        g_lay.addWidget(self.mute_btn)
        ctrl_row.addWidget(self._gain_container, 1)

        self.test_btn = QPushButton("  Test Mic (3s)")
        self.test_btn.setIcon(icons.svg_icon("play", theme.get_theme().accent_fg, 13))
        self.test_btn.setObjectName("PrimaryAction")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_btn.clicked.connect(self._run_mic_test)
        ctrl_row.addWidget(self.test_btn)
        mp_lay.addLayout(ctrl_row)

        self.test_result_lbl = QLabel("")
        self.test_result_lbl.setWordWrap(True)
        self.test_result_lbl.setStyleSheet(
            f"color: {theme.get_theme().agent_text}; font-size: 12.5px; padding-top: 2px;"
        )
        self.test_result_lbl.hide()
        mp_lay.addWidget(self.test_result_lbl)
        lay.addWidget(meter_panel)

        # Input Device Picker
        sec_lbl = QLabel("INPUT DEVICE")
        sec_lbl.setObjectName("SectionHeading")
        lay.addWidget(sec_lbl)

        self.mic_list_container = QVBoxLayout()
        self.mic_list_container.setSpacing(7)
        lay.addLayout(self.mic_list_container)

        # Hotplug Switch Group
        fb_panel = QFrame()
        fb_panel.setObjectName("Panel")
        fb_lay = QVBoxLayout(fb_panel)
        fb_lay.setContentsMargins(16, 12, 16, 12)
        fb_lay.setSpacing(10)

        self.fallback_row = SettingToggleRow(
            "Fallback if disconnected",
            "Automatically use another microphone when the preferred one is unplugged.",
            checked=self.cfg.audio.fallback_enabled,
        )
        self.fallback_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        self.switch_back_row = SettingToggleRow(
            "Auto-reconnect preferred mic",
            "Switch back automatically when your preferred microphone returns.",
            checked=self.cfg.audio.auto_switch_back,
        )
        self.switch_back_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))

        self.on_demand_row = SettingToggleRow(
            "Release microphone when idle",
            "Closes the mic 1.5s after dictating — preserves Bluetooth stereo and turns off the OS mic indicator.",
            checked=self.cfg.audio.on_demand,
        )
        self.on_demand_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))

        fb_lay.addWidget(self.on_demand_row)
        fb_lay.addWidget(_divider())
        fb_lay.addWidget(self.fallback_row)
        fb_lay.addWidget(_divider())
        fb_lay.addWidget(self.switch_back_row)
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
        def_row = SelectableRow()
        dr_lay = QHBoxLayout(def_row)
        dr_lay.setContentsMargins(14, 11, 14, 11)
        dr_lay.setSpacing(12)
        dr_lay.addWidget(def_row.radio)
        dc_col = QVBoxLayout()
        dc_col.setSpacing(1)
        dc_name = QLabel("System Default")
        dc_name.setObjectName("RowTitle")
        dc_sub = QLabel(
            f"Currently: {default_dev.name}" if default_dev else "Follows OS audio settings"
        )
        dc_sub.setObjectName("RowSub")
        dc_col.addWidget(dc_name)
        dc_col.addWidget(dc_sub)
        dr_lay.addLayout(dc_col, 1)
        dr_lay.addWidget(_meta_tag("Auto"))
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

            row = SelectableRow()
            r_lay = QHBoxLayout(row)
            r_lay.setContentsMargins(14, 11, 14, 11)
            r_lay.setSpacing(12)
            r_lay.addWidget(row.radio)

            col = QVBoxLayout()
            col.setSpacing(1)
            name_lbl = QLabel(dev.name)
            name_lbl.setObjectName("RowTitle")
            meta_parts = []
            if dev.bus != "audio":
                meta_parts.append(dev.bus.upper() if dev.bus == "usb" else dev.bus.title())
            if dev.backend == "pulse":
                meta_parts.append(f"Gain {int(round(dev.volume * 100))}%")
            if dev.is_default:
                meta_parts.append("System default")
            if dev.muted:
                meta_parts.append("Muted")
            sub_lbl = QLabel("  ·  ".join(meta_parts) if meta_parts else dev.backend.upper())
            sub_lbl.setObjectName("RowSub")
            col.addWidget(name_lbl)
            col.addWidget(sub_lbl)
            r_lay.addLayout(col, 1)

            row.set_selected(is_sel)
            row.clicked.connect(lambda d=dev: self._select_mic(d))
            self.mic_list_container.addWidget(row)
            self._mic_rows[dev.id] = row

        active_for_meter = matched_dev or default_dev or (self._devices[0] if self._devices else None)
        self._update_gain_controls(active_for_meter)
        if start_monitor and active_for_meter is not None:
            self.monitor_title.setText(f"Input Level — {active_for_meter.name}")
            self._mic_monitor.switch_device(active_for_meter)
        elif active_for_meter is None:
            self.monitor_title.setText("No microphone detected — connect one and click Refresh")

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

        self._update_gain_controls(target)
        if target is not None:
            self.monitor_title.setText(f"Input Level — {target.name}")
            self._mic_monitor.switch_device(target)
        self._schedule_save(immediate=True)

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
            txt, obj = "Clipping — lower gain", "StatusErr"
        elif lvl > 0.14:
            txt, obj = "● Good signal", "StatusOk"
        elif lvl > 0.03:
            txt, obj = "Quiet", "StatusWarn"
        else:
            txt, obj = "Silence", "StatusNeutral"
        if self.signal_label.text() != txt:
            self.signal_label.setText(txt)
            self.signal_label.setObjectName(obj)
            self.signal_label.style().unpolish(self.signal_label)
            self.signal_label.style().polish(self.signal_label)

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
        self.test_result_lbl.setText("Starting 3-second test…")
        w = MicTestWorker(self._mic_monitor, self._selected_model_id)
        w.status_changed.connect(self.test_result_lbl.setText)
        w.finished_test.connect(self._on_mic_test_done)
        self._mic_test_worker = w
        w.start()

    def _on_mic_test_done(self, msg: str) -> None:
        self.test_result_lbl.setText(msg)
        self.test_btn.setEnabled(True)

    # -----------------------------------------------------------------------
    # Page 2: Speech Model & Dictation (Distilled — 3 primary + progressive disclosure)
    # -----------------------------------------------------------------------

    def _build_model_row(self, spec: tr_mod.ModelSpec) -> SelectableRow:
        row = SelectableRow()
        outer = QHBoxLayout(row)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(12)
        outer.addWidget(row.radio, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(8)
        name_lbl = QLabel(spec.name)
        name_lbl.setObjectName("RowTitle")
        top.addWidget(name_lbl)
        if spec.recommended:
            top.addWidget(_meta_tag("Recommended"))
        top.addStretch(1)

        cached = tr_mod.is_model_downloaded(spec.id)
        status_lbl = QLabel("● Ready" if cached else f"~{spec.disk_mb} MB")
        status_lbl.setObjectName("StatusOk" if cached else "Muted")
        dl_btn = QPushButton("  Download")
        dl_btn.setIcon(icons.svg_icon("download", "#D4D4D8", 13))
        dl_btn.setCursor(Qt.PointingHandCursor)
        dl_btn.setVisible(not cached)
        dl_btn.clicked.connect(lambda _c, mid=spec.id: self._download_model(mid))
        top.addWidget(status_lbl)
        top.addWidget(dl_btn)
        col.addLayout(top)

        # Clean single-line metadata instead of 5 competing colored pills
        meta = QLabel(
            f"{spec.languages}  ·  {spec.accuracy_label} accuracy  ·  {spec.speed_label}  ·  ~{spec.ram_mb} MB RAM"
        )
        meta.setObjectName("RowSub")
        col.addWidget(meta)

        pbar = QProgressBar()
        pbar.setRange(0, 100)
        pbar.setValue(0)
        pbar.hide()
        col.addWidget(pbar)

        outer.addLayout(col, 1)
        row.set_selected(spec.id == self._selected_model_id)
        row.clicked.connect(lambda mid=spec.id: self._select_model(mid))
        self._model_rows[spec.id] = row
        self._model_status_widgets[spec.id] = (status_lbl, dl_btn, pbar)
        return row

    def _build_model_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(16)

        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        t = QLabel("Speech Model")
        t.setObjectName("PageTitle")
        sub = QLabel("Runs 100% locally on CPU. Selecting a model hot-reloads immediately.")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(t)
        t_col.addWidget(sub)
        lay.addLayout(t_col)

        # Primary 3 models (fits comfortably under 4-option cognitive load ceiling)
        primary_specs = [m for m in tr_mod.MODEL_CATALOG if m.id in _PRIMARY_MODEL_IDS]
        extra_specs = [m for m in tr_mod.MODEL_CATALOG if m.id not in _PRIMARY_MODEL_IDS]

        for spec in primary_specs:
            lay.addWidget(self._build_model_row(spec))

        # Progressive disclosure for multilingual & legacy models
        self._extra_models_container = QWidget()
        em_lay = QVBoxLayout(self._extra_models_container)
        em_lay.setContentsMargins(0, 4, 0, 0)
        em_lay.setSpacing(8)
        for spec in extra_specs:
            em_lay.addWidget(self._build_model_row(spec))
        show_extra_initially = self._selected_model_id not in _PRIMARY_MODEL_IDS
        self._extra_models_container.setVisible(show_extra_initially)

        self._toggle_extra_btn = QPushButton(
            "Hide multilingual and legacy models"
            if show_extra_initially
            else f"Show multilingual and legacy models ({len(extra_specs)})"
        )
        self._toggle_extra_btn.setObjectName("Ghost")
        self._toggle_extra_btn.setCursor(Qt.PointingHandCursor)
        self._toggle_extra_btn.clicked.connect(
            lambda: self._set_extra_models_visible(not self._extra_models_container.isVisible())
        )
        lay.addWidget(self._toggle_extra_btn, 0, Qt.AlignLeft)
        lay.addWidget(self._extra_models_container)

        # Dictation & Vocabulary Panel
        sec_lbl = QLabel("DICTATION & VOCABULARY")
        sec_lbl.setObjectName("SectionHeading")
        lay.addWidget(sec_lbl)

        beh_panel = QFrame()
        beh_panel.setObjectName("Panel")
        b_lay = QVBoxLayout(beh_panel)
        b_lay.setContentsMargins(16, 14, 16, 14)
        b_lay.setSpacing(12)

        inj_row = QHBoxLayout()
        inj_lbl = QLabel("Text insertion")
        inj_lbl.setObjectName("RowTitle")
        self.inject_combo = QComboBox()
        self.inject_combo.addItem("Clipboard paste (instant, full Unicode)", "auto")
        self.inject_combo.addItem("Direct keystrokes", "direct")
        idx = self.inject_combo.findData(self.cfg.dictation.injection_method)
        self.inject_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.inject_combo.currentIndexChanged.connect(lambda: self._schedule_save(immediate=True))
        inj_row.addWidget(inj_lbl)
        inj_row.addStretch(1)
        inj_row.addWidget(self.inject_combo)
        b_lay.addLayout(inj_row)
        b_lay.addWidget(_divider())

        self.restore_clip_row = SettingToggleRow(
            "Restore clipboard after pasting",
            "Keeps your previously copied text intact.",
            checked=self.cfg.dictation.restore_clipboard,
        )
        self.restore_clip_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        b_lay.addWidget(self.restore_clip_row)
        b_lay.addWidget(_divider())

        self.trailing_space_row = SettingToggleRow(
            "Append trailing space",
            "Adds a space after each finalized sentence.",
            checked=self.cfg.dictation.trailing_space,
        )
        self.trailing_space_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        b_lay.addWidget(self.trailing_space_row)
        b_lay.addWidget(_divider())

        self.partial_row = SettingToggleRow(
            "Live typing while speaking",
            "Off previews in the floating capsule and pastes cleanly on pause.",
            checked=self.cfg.transcription.live_partial,
        )
        self.partial_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        b_lay.addWidget(self.partial_row)
        b_lay.addWidget(_divider())

        sil_row = QHBoxLayout()
        sil_col = QVBoxLayout()
        sil_col.setSpacing(1)
        sil_t = QLabel("Pause before finalizing")
        sil_t.setObjectName("RowTitle")
        sil_s = QLabel("Used by Parakeet & Whisper VAD models")
        sil_s.setObjectName("RowSub")
        sil_col.addWidget(sil_t)
        sil_col.addWidget(sil_s)
        self.silence_slider = QSlider(Qt.Horizontal)
        self.silence_slider.setFixedWidth(180)
        self.silence_slider.setRange(300, 1500)
        self.silence_slider.setSingleStep(50)
        self.silence_slider.setValue(self.cfg.transcription.silence_commit_ms)
        self.silence_val_lbl = QLabel(f"{self.cfg.transcription.silence_commit_ms} ms")
        self.silence_val_lbl.setFixedWidth(52)
        self.silence_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.silence_val_lbl.setObjectName("RowSub")
        self.silence_slider.valueChanged.connect(
            lambda v: (self.silence_val_lbl.setText(f"{v} ms"), self._schedule_save(immediate=False))
        )
        sil_row.addLayout(sil_col, 1)
        sil_row.addWidget(self.silence_slider)
        sil_row.addWidget(self.silence_val_lbl)
        b_lay.addLayout(sil_row)
        b_lay.addWidget(_divider())

        vocab_t = QLabel("Custom vocabulary")
        vocab_t.setObjectName("RowTitle")
        vocab_s = QLabel("Comma-separated names or technical terms to boost accuracy (e.g. Flexx, PySide6, PipeWire)")
        vocab_s.setObjectName("RowSub")
        vocab_s.setWordWrap(True)
        self.vocab_edit = QPlainTextEdit()
        self.vocab_edit.setFixedHeight(64)
        self.vocab_edit.setPlaceholderText("Flexx, PySide6, PipeWire, Pop!_OS, Tensorify")
        self.vocab_edit.setPlainText(", ".join(self.cfg.transcription.custom_vocabulary))
        self.vocab_edit.textChanged.connect(lambda: self._schedule_save(immediate=False))
        b_lay.addWidget(vocab_t)
        b_lay.addWidget(vocab_s)
        b_lay.addWidget(self.vocab_edit)

        lay.addWidget(beh_panel)
        lay.addStretch(1)
        return page

    def _set_extra_models_visible(self, visible: bool) -> None:
        self._extra_models_container.setVisible(visible)
        extra_count = len([m for m in tr_mod.MODEL_CATALOG if m.id not in _PRIMARY_MODEL_IDS])
        self._toggle_extra_btn.setText(
            "Hide multilingual and legacy models"
            if visible
            else f"Show multilingual and legacy models ({extra_count})"
        )

    def _select_model(self, model_id: str) -> None:
        self._selected_model_id = model_id
        for mid, row in self._model_rows.items():
            row.set_selected(mid == model_id)
        self._schedule_save(immediate=True)

    def _download_model(self, model_id: str) -> None:
        if model_id in self._download_workers and self._download_workers[model_id].isRunning():
            return
        status_lbl, dl_btn, pbar = self._model_status_widgets[model_id]
        dl_btn.setEnabled(False)
        pbar.setValue(5)
        pbar.show()
        status_lbl.setText("Downloading…")
        status_lbl.setObjectName("StatusWarn")
        status_lbl.style().unpolish(status_lbl)
        status_lbl.style().polish(status_lbl)

        worker = ModelDownloadWorker(model_id)
        worker.progress.connect(lambda pct, msg, mid=model_id: self._on_dl_progress(mid, pct, msg))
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
        status_lbl.setText("● Ready")
        status_lbl.setObjectName("StatusOk")
        status_lbl.style().unpolish(status_lbl)
        status_lbl.style().polish(status_lbl)
        self._select_model(model_id)

    def _on_dl_failed(self, model_id: str, err: str) -> None:
        status_lbl, dl_btn, pbar = self._model_status_widgets[model_id]
        pbar.hide()
        dl_btn.setEnabled(True)
        status_lbl.setText("Failed")
        status_lbl.setObjectName("StatusErr")
        status_lbl.style().unpolish(status_lbl)
        status_lbl.style().polish(status_lbl)
        self._set_status_whisper(f"Download failed: {err}")

    # -----------------------------------------------------------------------
    # Page 3: Shortcuts & Wake Word
    # -----------------------------------------------------------------------

    def _build_hotkeys_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(16)

        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        t = QLabel("Shortcuts")
        t.setObjectName("PageTitle")
        sub = QLabel("Click any keycap to rebind. Changes apply immediately.")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(t)
        t_col.addWidget(sub)
        lay.addLayout(t_col)

        hk_panel = QFrame()
        hk_panel.setObjectName("Panel")
        hk_lay = QVBoxLayout(hk_panel)
        hk_lay.setContentsMargins(16, 12, 16, 12)
        hk_lay.setSpacing(10)

        self.hotkey_buttons: dict[str, HotkeyCapture] = {}
        rows = [
            ("dictate", "Toggle dictation", "Start or stop continuous dictation"),
            ("dictate_alt", "Alternate dictation shortcut", "Secondary toggle binding"),
            ("push_to_talk", "Push-to-Talk (hold)", "Hold to record, release to transcribe & paste"),
            ("open_settings", "Open Settings", "Bring this window to the front from any app"),
            ("agent", "Toggle Agent mode", "Send voice commands to Claude CLI"),
            ("toggle_ui", "Show / hide overlay", "Toggle the floating voice capsule"),
            ("toggle_log", "Show / hide agent log", "Toggle the agent response feed"),
            ("hide_all", "Hide all overlays", "Dismiss both floating panels"),
        ]
        for idx, (field_name, title, desc) in enumerate(rows):
            if idx > 0:
                hk_lay.addWidget(_divider())
            row = QHBoxLayout()
            col = QVBoxLayout()
            col.setSpacing(1)
            l1 = QLabel(title)
            l1.setObjectName("RowTitle")
            l2 = QLabel(desc)
            l2.setObjectName("RowSub")
            col.addWidget(l1)
            col.addWidget(l2)
            btn = HotkeyCapture(getattr(self.cfg.hotkeys, field_name))
            btn.changed.connect(lambda _v: self._schedule_save(immediate=True))
            self.hotkey_buttons[field_name] = btn
            row.addLayout(col, 1)
            row.addWidget(btn)
            hk_lay.addLayout(row)

        lay.addWidget(hk_panel)

        sec_w = QLabel("HANDS-FREE WAKE WORD")
        sec_w.setObjectName("SectionHeading")
        lay.addWidget(sec_w)

        wake_panel = QFrame()
        wake_panel.setObjectName("Panel")
        w_lay = QVBoxLayout(wake_panel)
        w_lay.setContentsMargins(16, 12, 16, 12)
        w_lay.setSpacing(12)

        self.wake_row = SettingToggleRow(
            "Listen for “Hey Jarvis”",
            "Activates dictation hands-free (uses slightly more idle CPU).",
            checked=self.cfg.wake_word.enabled,
        )
        self.wake_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        w_lay.addWidget(self.wake_row)
        w_lay.addWidget(_divider())

        t_row = QHBoxLayout()
        t_lbl = QLabel("Trigger sensitivity")
        t_lbl.setObjectName("RowTitle")
        self.threshold_slider = QSlider(Qt.Horizontal)
        self.threshold_slider.setFixedWidth(180)
        self.threshold_slider.setRange(30, 90)
        self.threshold_slider.setValue(int(self.cfg.wake_word.threshold * 100))
        self.threshold_label = QLabel(f"{self.cfg.wake_word.threshold:.2f}")
        self.threshold_label.setFixedWidth(40)
        self.threshold_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.threshold_label.setObjectName("RowSub")
        self.threshold_slider.valueChanged.connect(
            lambda v: (self.threshold_label.setText(f"{v / 100:.2f}"), self._schedule_save(immediate=False))
        )
        t_row.addWidget(t_lbl)
        t_row.addStretch(1)
        t_row.addWidget(self.threshold_slider)
        t_row.addWidget(self.threshold_label)
        w_lay.addLayout(t_row)

        lay.addWidget(wake_panel)
        lay.addStretch(1)
        return page

    # -----------------------------------------------------------------------
    # Page 4: General (Overlay & Background Auto-Start)
    # -----------------------------------------------------------------------

    def _build_general_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(16)

        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        t = QLabel("General")
        t.setObjectName("PageTitle")
        sub = QLabel(f"Configuration stored at {cfg_mod.CONFIG_PATH}")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(t)
        t_col.addWidget(sub)
        lay.addLayout(t_col)

        # Studio Color Theme Picker (3 curated hardware-inspired palettes)
        sec_th = QLabel("COLOR THEME")
        sec_th.setObjectName("SectionHeading")
        lay.addWidget(sec_th)

        th_row = QHBoxLayout()
        th_row.setSpacing(10)
        for tid in theme.THEME_ORDER:
            pal = theme.THEMES[tid]
            card = ThemeSwatchCard(pal)
            card.set_selected(tid == self._selected_theme_id)
            card.clicked.connect(lambda _tid=tid: self._apply_theme(_tid, save=True))
            self._theme_cards[tid] = card
            th_row.addWidget(card, 1)
        lay.addLayout(th_row)

        sec_ov = QLabel("FLOATING CAPSULE & AUDIO FEEDBACK")
        sec_ov.setObjectName("SectionHeading")
        lay.addWidget(sec_ov)

        ui_panel = QFrame()
        ui_panel.setObjectName("Panel")
        u_lay = QVBoxLayout(ui_panel)
        u_lay.setContentsMargins(16, 12, 16, 12)
        u_lay.setSpacing(10)

        self.auto_hide_row = SettingToggleRow(
            "Auto-hide notch when idle",
            "Slides the Dynamic Island out of sight when idle and drops down automatically when you dictate.",
            checked=self.cfg.ui.auto_hide_idle,
        )
        self.auto_hide_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        self.anim_row = SettingToggleRow(
            "Smooth animations",
            "Animate notch spring morphing and fade transitions.",
            checked=self.cfg.ui.animations,
        )
        self.anim_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        self.viz_row = SettingToggleRow(
            "Live voice waveform",
            "Show audio-reactive bars inside the notch while listening.",
            checked=self.cfg.ui.visualizer,
        )
        self.viz_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))
        self.sound_row = SettingToggleRow(
            "Feedback chimes",
            "Play subtle start and stop cues.",
            checked=self.cfg.sounds.enabled,
        )
        self.sound_row.toggled.connect(lambda _v: self._schedule_save(immediate=True))

        u_lay.addWidget(self.auto_hide_row)
        u_lay.addWidget(_divider())
        u_lay.addWidget(self.anim_row)
        u_lay.addWidget(_divider())
        u_lay.addWidget(self.viz_row)
        u_lay.addWidget(_divider())
        u_lay.addWidget(self.sound_row)
        u_lay.addWidget(_divider())

        op_row = QHBoxLayout()
        op_lbl = QLabel("Capsule opacity")
        op_lbl.setObjectName("RowTitle")
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setFixedWidth(180)
        self.opacity_slider.setRange(50, 100)
        self.opacity_slider.setValue(int(self.cfg.ui.overlay_opacity * 100))
        self.opacity_label = QLabel(f"{int(self.cfg.ui.overlay_opacity * 100)}%")
        self.opacity_label.setFixedWidth(40)
        self.opacity_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.opacity_label.setObjectName("RowSub")
        self.opacity_slider.valueChanged.connect(
            lambda v: (self.opacity_label.setText(f"{v}%"), self._schedule_save(immediate=False))
        )
        op_row.addWidget(op_lbl)
        op_row.addStretch(1)
        op_row.addWidget(self.opacity_slider)
        op_row.addWidget(self.opacity_label)
        u_lay.addLayout(op_row)
        lay.addWidget(ui_panel)

        sec_svc = QLabel(f"BACKGROUND SERVICE · {svc_mod.service_backend_label().upper()}")
        sec_svc.setObjectName("SectionHeading")
        lay.addWidget(sec_svc)

        svc_panel = QFrame()
        svc_panel.setObjectName("Panel")
        s_lay = QVBoxLayout(svc_panel)
        s_lay.setContentsMargins(16, 14, 16, 14)
        s_lay.setSpacing(12)

        s_top = QHBoxLayout()
        st_lbl = QLabel("Daemon status")
        st_lbl.setObjectName("RowTitle")
        self.svc_status_lbl = QLabel("checking…")
        self.svc_status_lbl.setObjectName("StatusNeutral")
        s_top.addWidget(st_lbl)
        s_top.addStretch(1)
        s_top.addWidget(self.svc_status_lbl)
        s_lay.addLayout(s_top)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.restart_btn = QPushButton("  Restart")
        self.restart_btn.setIcon(icons.svg_icon("power", theme.get_theme().accent_fg, 13))
        self.restart_btn.setObjectName("PrimaryAction")
        self.restart_btn.setCursor(Qt.PointingHandCursor)
        self.restart_btn.clicked.connect(lambda: self._do_service("restart"))

        stop_btn = QPushButton("Stop")
        stop_btn.setObjectName("Destructive")
        stop_btn.setCursor(Qt.PointingHandCursor)
        stop_btn.clicked.connect(lambda: self._do_service("stop"))

        repair_btn = QPushButton("Repair Auto-Start")
        repair_btn.setCursor(Qt.PointingHandCursor)
        repair_btn.clicked.connect(self._repair_service)

        diag_btn = QPushButton("  Diagnostics")
        diag_btn.setIcon(icons.svg_icon("activity", "#D4D4D8", 13))
        diag_btn.setCursor(Qt.PointingHandCursor)
        diag_btn.clicked.connect(self._run_diagnostics)

        wizard_btn = QPushButton("Setup Wizard")
        wizard_btn.setCursor(Qt.PointingHandCursor)
        wizard_btn.clicked.connect(self._launch_setup_wizard)

        btn_row.addWidget(self.restart_btn)
        btn_row.addWidget(stop_btn)
        btn_row.addWidget(repair_btn)
        btn_row.addWidget(diag_btn)
        btn_row.addWidget(wizard_btn)
        btn_row.addStretch(1)
        s_lay.addLayout(btn_row)

        self.diag_box = QPlainTextEdit()
        self.diag_box.setReadOnly(True)
        self.diag_box.setFixedHeight(140)
        self.diag_box.hide()
        s_lay.addWidget(self.diag_box)

        lay.addWidget(svc_panel)
        lay.addStretch(1)
        return page

    def _refresh_service_status(self) -> None:
        st = svc_mod.service_status()
        if st == "active":
            dot_c, obj, txt = theme.SEMANTIC_OK, "StatusOk", "● Running"
            rail_txt = "Running"
        elif st == "failed":
            dot_c, obj, txt = theme.SEMANTIC_ERR, "StatusErr", "● Failed"
            rail_txt = "Failed"
        else:
            dot_c, obj, txt = theme.SEMANTIC_WARN, "StatusWarn", f"● {st.capitalize()}"
            rail_txt = st.capitalize()

        self.svc_status_lbl.setText(txt)
        self.svc_status_lbl.setObjectName(obj)
        self.svc_status_lbl.style().unpolish(self.svc_status_lbl)
        self.svc_status_lbl.style().polish(self.svc_status_lbl)
        self.rail_dot.setStyleSheet(f"color: {dot_c}; font-size: 10px;")
        self.rail_service_lbl.setText(rail_txt)

    def _do_service(self, action: str) -> None:
        _ok, msg = svc_mod.control_service(action)
        self._set_status_whisper(msg)
        self._refresh_service_status()

    def _repair_service(self) -> None:
        _ok, msg = svc_mod.install_service(start=True)
        self._set_status_whisper(msg)
        self._refresh_service_status()

    def _run_diagnostics(self) -> None:
        results = svc_mod.run_diagnostics()
        lines = []
        for r in results:
            tag = "[OK]  " if r.ok else "[WARN]"
            lines.append(f"{tag} {r.name}: {r.detail}")
            if r.hint:
                lines.append(f"       -> {r.hint}")
        self.diag_box.setPlainText("\n".join(lines))
        self.diag_box.show()

    def _launch_setup_wizard(self) -> None:
        from .ui.setup_wizard import SetupWizardDialog

        dlg = SetupWizardDialog(cfg=cfg_mod.load(), allow_service_handoff=False, parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted and dlg.completed:
            self.cfg = cfg_mod.load()
            self._apply_theme(self.cfg.ui.theme, save=False)
            self._refresh_service_status()
            self._set_status_whisper("Setup updated")
            if self._on_saved:
                self._on_saved(self.cfg)
        dlg.deleteLater()

    # -----------------------------------------------------------------------
    # Collect & Close
    # -----------------------------------------------------------------------

    def _apply_theme(self, theme_id: str, *, save: bool = True) -> None:
        pal = theme.set_theme(theme_id)
        self._selected_theme_id = pal.id
        self.setStyleSheet(theme.build_settings_stylesheet(pal))
        self.setWindowIcon(icons.tray_mic_icon(pal.accent))
        self.brand_icon.setPixmap(icons.tray_mic_icon(pal.accent).pixmap(22, 22))
        self.test_btn.setIcon(icons.svg_icon("play", pal.accent_fg, 13))
        self.restart_btn.setIcon(icons.svg_icon("power", pal.accent_fg, 13))
        self.test_result_lbl.setStyleSheet(
            f"color: {pal.agent_text}; font-size: 12.5px; padding-top: 2px;"
        )
        for tid, card in self._theme_cards.items():
            card.set_selected(tid == pal.id)
        # Repaint custom-painted widgets (RadioDot, ToggleSwitch, LevelMeterWidget)
        for child in self.findChildren(QWidget):
            child.update()
        if save:
            self._schedule_save(immediate=True)

    def _collect(self) -> cfg_mod.Config:
        self.cfg.audio.preferred_device = self._selected_device_name
        self.cfg.audio.preferred_source_name = self._selected_source_id
        self.cfg.audio.fallback_enabled = self.fallback_row.isChecked()
        self.cfg.audio.auto_switch_back = self.switch_back_row.isChecked()
        self.cfg.audio.on_demand = self.on_demand_row.isChecked()

        self.cfg.transcription.model = self._selected_model_id
        self.cfg.transcription.live_partial = self.partial_row.isChecked()
        self.cfg.transcription.silence_commit_ms = int(self.silence_slider.value())

        raw_vocab = self.vocab_edit.toPlainText().replace("\n", ",")
        self.cfg.transcription.custom_vocabulary = [
            w.strip() for w in raw_vocab.split(",") if w.strip()
        ]

        self.cfg.dictation.injection_method = str(self.inject_combo.currentData())
        self.cfg.dictation.restore_clipboard = self.restore_clip_row.isChecked()
        self.cfg.dictation.trailing_space = self.trailing_space_row.isChecked()

        self.cfg.wake_word.enabled = self.wake_row.isChecked()
        self.cfg.wake_word.threshold = self.threshold_slider.value() / 100.0

        for field_name, btn in self.hotkey_buttons.items():
            setattr(self.cfg.hotkeys, field_name, btn.hotkey())

        self.cfg.ui.theme = self._selected_theme_id
        self.cfg.ui.auto_hide_idle = self.auto_hide_row.isChecked()
        self.cfg.ui.animations = self.anim_row.isChecked()
        self.cfg.ui.visualizer = self.viz_row.isChecked()
        self.cfg.ui.overlay_opacity = self.opacity_slider.value() / 100.0
        self.cfg.sounds.enabled = self.sound_row.isChecked()
        return self.cfg

    def closeEvent(self, event) -> None:
        if self._autosave_timer.isActive():
            self._autosave_timer.stop()
            self._persist_now()
        self._meter_timer.stop()
        self._hotplug_timer.stop()
        self._mic_monitor.stop()
        if self._embedded:
            event.ignore()
            self.hide()
        else:
            super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Dictator")
    db = QFontDatabase.families()
    fam = theme.resolve_font(db, theme.FONT_STACK, app.font().family())
    font = app.font()
    font.setFamily(fam)
    app.setFont(font)

    win = SettingsWindow(embedded=False)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
