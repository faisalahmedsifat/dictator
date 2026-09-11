"""Dictator configuration app: standalone settings window.

Runs as its own process (dictator-config). Communicates with the daemon
exclusively through the watched config file - no IPC needed.
"""
from __future__ import annotations

import subprocess
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from src import config as cfg_mod
from src import devices as devices_mod
from src.ui import theme


def _pynput_key_name(key) -> str | None:
    """Convert a pynput key to its hotkey-spec fragment (e.g. '<f9>')."""
    from pynput import keyboard
    if isinstance(key, keyboard.Key):
        name = key.name  # e.g. 'f9', 'space', 'enter'
        return f"<{name}>"
    if isinstance(key, keyboard.KeyCode):
        if key.vk is not None and key.vk >= 1000:  # media keys etc.
            return f"<{key.vk}>"
        if key.char:
            return key.char
    return None


class HotkeyCapture(QPushButton):
    """Button that captures the next key combo pressed."""

    def __init__(self, current: str, on_captured, parent=None):
        super().__init__(current, parent)
        self._on_captured = on_captured
        self._capturing = False
        self._mods: set = set()
        self.clicked.connect(self._start_capture)

    def _start_capture(self):
        self._capturing = True
        self._mods = set()
        self.setText("Press keys... (Esc to cancel)")
        self.grabKeyboard()

    def keyPressEvent(self, event):
        if not self._capturing:
            super().keyPressEvent(event)
            return
        from pynput import keyboard
        key = event.key()
        if key == Qt.Key_Escape:
            self._cancel()
            return
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            self._mods.add(key)
            return
        # Non-modifier key pressed with modifiers held, or alone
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
        if text and text.isprintable() and not mod_names:
            spec = text
        else:
            # Map Qt key to name
            from PySide6.QtGui import QKeySequence
            name = QKeySequence(key).toString().lower()
            spec = f"<{name.split('\t')[0]}>"
        combo = "+".join(mod_names + [spec]) if mod_names else spec
        self._finish(combo)

    def _cancel(self):
        self._capturing = False
        self.releaseKeyboard()
        self.setText(self._current)

    def _finish(self, combo: str):
        self._capturing = False
        self.releaseKeyboard()
        self.setText(combo)
        if self._on_captured:
            self._on_captured(combo)

    @property
    def _current(self) -> str:
        return self.property("hotkey") or ""

    def set_current(self, combo: str):
        self.setProperty("hotkey", combo)
        if not self._capturing:
            self.setText(combo)


class SettingsWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Dictator Settings")
        self.setMinimumWidth(560)
        self.cfg = cfg_mod.load()
        self._build_ui()

    # --- helpers ---

    def _group(self, title: str) -> tuple[QGroupBox, QFormLayout]:
        box = QGroupBox(title)
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignRight)
        return box, form

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setSpacing(12)

        # --- Audio ---
        audio_box, audio_form = self._group("Audio")
        self.device_combo = QComboBox()
        self.device_combo.addItem("System default", None)
        for d in devices_mod.list_inputs():
            self.device_combo.addItem(d["name"], d["index"])
        current_device = self.cfg.audio.preferred_device
        idx = self.device_combo.findText(current_device) if current_device else -1
        if idx == -1 and current_device:
            self.device_combo.addItem(f"{current_device} (not connected)", current_device)
            idx = self.device_combo.count() - 1
        elif idx == -1:
            idx = 0
        self.device_combo.setCurrentIndex(idx)
        audio_form.addRow("Preferred microphone:", self.device_combo)

        self.fallback_check = QCheckBox("Fall back to another mic if preferred is missing")
        self.fallback_check.setChecked(self.cfg.audio.fallback_enabled)
        audio_form.addRow("", self.fallback_check)

        self.switch_back_check = QCheckBox("Switch back automatically when preferred mic returns")
        self.switch_back_check.setChecked(self.cfg.audio.auto_switch_back)
        audio_form.addRow("", self.switch_back_check)
        root.addWidget(audio_box)

        # --- Transcription ---
        tr_box, tr_form = self._group("Transcription")
        self.model_combo = QComboBox()
        for m in ("tiny.en", "base.en", "small.en", "medium.en"):
            self.model_combo.addItem(m)
        self.model_combo.setCurrentText(self.cfg.transcription.model)
        tr_form.addRow("Whisper model (restart required):", self.model_combo)

        self.partial_check = QCheckBox("Live partial typing while dictating")
        self.partial_check.setChecked(self.cfg.transcription.live_partial)
        tr_form.addRow("", self.partial_check)
        root.addWidget(tr_box)

        # --- Wake word ---
        wake_box, wake_form = self._group("Wake Word")
        self.wake_check = QCheckBox("Listen for 'Hey Jarvis'")
        self.wake_check.setChecked(self.cfg.wake_word.enabled)
        wake_form.addRow("", self.wake_check)

        self.threshold_slider = QSlider(Qt.Horizontal)
        self.threshold_slider.setRange(30, 90)  # x100
        self.threshold_slider.setValue(int(self.cfg.wake_word.threshold * 100))
        self.threshold_label = QLabel(f"{self.cfg.wake_word.threshold:.2f}")
        self.threshold_slider.valueChanged.connect(
            lambda v: self.threshold_label.setText(f"{v / 100:.2f}")
        )
        thresh_row = QHBoxLayout()
        thresh_row.addWidget(self.threshold_slider)
        thresh_row.addWidget(self.threshold_label)
        wrap = QWidget()
        wrap.setLayout(thresh_row)
        wake_form.addRow("Detection threshold (lower = easier):", wrap)
        root.addWidget(wake_box)

        # --- Hotkeys ---
        hk_box, hk_form = self._group("Hotkeys (click a row, then press keys)")
        self.hotkey_buttons: dict[str, HotkeyCapture] = {}
        for field_name, label in [
            ("dictate", "Toggle dictation (primary)"),
            ("dictate_alt", "Toggle dictation (alternate)"),
            ("agent", "Toggle agent mode"),
            ("toggle_ui", "Toggle overlay"),
            ("toggle_log", "Toggle log panel"),
            ("hide_all", "Hide all UI"),
        ]:
            btn = HotkeyCapture(getattr(self.cfg.hotkeys, field_name), None)
            btn.set_current(getattr(self.cfg.hotkeys, field_name))
            self.hotkey_buttons[field_name] = btn
            hk_form.addRow(f"{label}:", btn)
        root.addWidget(hk_box)

        # --- Appearance ---
        ui_box, ui_form = self._group("Appearance")
        self.anim_check = QCheckBox("Animations")
        self.anim_check.setChecked(self.cfg.ui.animations)
        ui_form.addRow("", self.anim_check)

        self.viz_check = QCheckBox("Audio visualizer")
        self.viz_check.setChecked(self.cfg.ui.visualizer)
        ui_form.addRow("", self.viz_check)

        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(40, 100)
        self.opacity_slider.setValue(int(self.cfg.ui.overlay_opacity * 100))
        self.opacity_label = QLabel(f"{self.cfg.ui.overlay_opacity:.2f}")
        self.opacity_slider.valueChanged.connect(
            lambda v: self.opacity_label.setText(f"{v / 100:.2f}")
        )
        op_row = QHBoxLayout()
        op_row.addWidget(self.opacity_slider)
        op_row.addWidget(self.opacity_label)
        op_wrap = QWidget()
        op_wrap.setLayout(op_row)
        ui_form.addRow("Overlay opacity:", op_wrap)
        root.addWidget(ui_box)

        # --- Sounds ---
        snd_box, snd_form = self._group("Sounds")
        self.sound_check = QCheckBox("Feedback sounds")
        self.sound_check.setChecked(self.cfg.sounds.enabled)
        snd_form.addRow("", self.sound_check)
        root.addWidget(snd_box)

        # --- Service ---
        svc_box, svc_form = self._group("Service")
        self.status_label = QLabel()
        svc_form.addRow("Status:", self.status_label)

        restart_btn = QPushButton("Restart Dictator")
        restart_btn.clicked.connect(self._restart_service)
        svc_form.addRow("", restart_btn)
        root.addWidget(svc_box)

        self._refresh_status()

        # --- Save ---
        save_btn = QPushButton("Save")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save)
        root.addWidget(save_btn)

    def _refresh_status(self):
        try:
            result = subprocess.run(
                ["systemctl", "--user", "is-active", "dictator"],
                capture_output=True, text=True, timeout=5,
            )
            status = result.stdout.strip()
        except Exception:
            status = "unknown"
        self.status_label.setText(status)

    def _restart_service(self):
        try:
            subprocess.run(
                ["systemctl", "--user", "restart", "dictator"],
                check=True, capture_output=True, timeout=30,
            )
            self._refresh_status()
        except Exception as e:
            self.status_label.setText(f"restart failed: {e}")

    def _collect(self) -> cfg_mod.Config:
        # "System default" item carries data=None -> empty preference
        if self.device_combo.currentData() is None:
            self.cfg.audio.preferred_device = ""
        else:
            name = self.device_combo.currentText()
            # Strip the "(not connected)" marker we add for absent devices
            self.cfg.audio.preferred_device = name.replace(" (not connected)", "")
        self.cfg.audio.fallback_enabled = self.fallback_check.isChecked()
        self.cfg.audio.auto_switch_back = self.switch_back_check.isChecked()
        self.cfg.transcription.model = self.model_combo.currentText()
        self.cfg.transcription.live_partial = self.partial_check.isChecked()
        self.cfg.wake_word.enabled = self.wake_check.isChecked()
        self.cfg.wake_word.threshold = self.threshold_slider.value() / 100
        for field_name, btn in self.hotkey_buttons.items():
            setattr(self.cfg.hotkeys, field_name, btn.text() if not btn._capturing else btn._current)
        self.cfg.ui.animations = self.anim_check.isChecked()
        self.cfg.ui.visualizer = self.viz_check.isChecked()
        self.cfg.ui.overlay_opacity = self.opacity_slider.value() / 100
        self.cfg.sounds.enabled = self.sound_check.isChecked()
        return self.cfg

    def _save(self):
        cfg_mod.save(self._collect())
        self.status_label.setText("Saved - daemon will pick up changes")
        self._refresh_status()


def main():
    # Overlay-friendly but focusable settings window
    app = QApplication(sys.argv)
    app.setApplicationName("Dictator Settings")
    db = QFontDatabase.families()
    fam = theme.resolve_font(db, theme.FONT_STACK, app.font().family())
    font = app.font()
    font.setFamily(fam)
    app.setFont(font)

    win = SettingsWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
