"""Custom painted widgets: StatusDot, CompactWaveform, ThinkingDots, and macOS-grade ToggleSwitch."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

from .. import audio
from . import theme


class ToggleSwitch(QAbstractButton):
    """Crisp animated pill toggle switch (replaces blank Qt QCheckBox squares)."""

    toggled_changed = Signal(bool)

    def __init__(self, checked: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(38, 22)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 1.0 if checked else 0.0

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

        self.toggled.connect(self._start_anim)

    def _on_anim(self, val) -> None:
        self._pos = float(val)
        self.update()

    def _start_anim(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()
        self.toggled_changed.emit(checked)

    def setCheckedSilent(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self._pos = 1.0 if checked else 0.0
        self.blockSignals(False)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        r = h / 2.0
        pal = theme.get_theme()

        off_c = QColor(pal.toggle_off)
        on_c = QColor(pal.accent)
        t = self._pos
        track = QColor(
            int(off_c.red() + (on_c.red() - off_c.red()) * t),
            int(off_c.green() + (on_c.green() - off_c.green()) * t),
            int(off_c.blue() + (on_c.blue() - off_c.blue()) * t),
        )
        if not self.isEnabled():
            track.setAlpha(110)

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(track))
        p.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        # High-contrast thumb interpolates cleanly for both dark-ink (amber/ivory) & light-ink (vermilion) tracks
        pad = 3.0
        knob_d = h - pad * 2
        x = pad + (w - knob_d - pad * 2) * t
        k_off = QColor(pal.text)
        k_on = QColor(pal.toggle_knob_on)
        knob_c = QColor(
            int(k_off.red() + (k_on.red() - k_off.red()) * t),
            int(k_off.green() + (k_on.green() - k_off.green()) * t),
            int(k_off.blue() + (k_on.blue() - k_off.blue()) * t),
        )
        if not self.isEnabled():
            knob_c.setAlpha(130)
        p.setBrush(knob_c)
        p.drawEllipse(QRectF(x, pad, knob_d, knob_d))


class StatusPill(QWidget):
    """Minimal pulsing status dot + crisp label inside the obsidian overlay capsule."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._color = QColor(theme.STATUS["idle"][0])
        self._label = theme.STATUS["idle"][1]
        self._active = False
        self._compact = False
        self._phase = 0.0
        self.setFixedHeight(22)
        self.setMinimumWidth(16)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(theme.DUR_PULSE)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_phase)

    def _on_phase(self, v) -> None:
        self._phase = float(v)
        self.update()

    def set_compact(self, compact: bool) -> None:
        """Dot-only mode when live transcription is visible (saves horizontal space, zero redundancy)."""
        if self._compact != compact:
            self._compact = compact
            self._update_width()
            self.update()

    def _update_width(self) -> None:
        if self._compact:
            self.setFixedWidth(18)
        else:
            font = self.font()
            font.setPointSizeF(9.0)
            font.setWeight(font.Weight.DemiBold)
            from PySide6.QtGui import QFontMetrics

            fm = QFontMetrics(font)
            self.setFixedWidth(20 + fm.horizontalAdvance(self._label) + 8)

    def set_status(self, status: str) -> None:
        color_hex, label = theme.STATUS.get(status, theme.STATUS["idle"])
        self._color = QColor(color_hex)
        self._label = label
        self._active = status in ("listening", "agent", "processing")
        if self._active:
            if self._anim.state() != QVariantAnimation.Running:
                self._anim.start()
        else:
            self._anim.stop()
            self._phase = 0.0
        self._update_width()
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        cy = self.height() / 2.0
        cx = 7.5
        pulse = (0.5 + 0.5 * math.sin(self._phase * 2 * math.pi)) if self._active else 0.0

        # Subtle ring pulse only when actively listening/processing
        p.setPen(Qt.NoPen)
        if self._active:
            ring_c = QColor(self._color)
            ring_c.setAlpha(int(95 * (1.0 - pulse * 0.55)))
            p.setBrush(ring_c)
            r_outer = 4.5 + 3.0 * pulse
            p.drawEllipse(QPointF(cx, cy), r_outer, r_outer)

        p.setBrush(self._color)
        p.drawEllipse(QPointF(cx, cy), 4.0, 4.0)

        if not self._compact:
            p.setPen(QColor(theme.TEXT if self._active else theme.TEXT_SECONDARY))
            font = p.font()
            font.setPointSizeF(9.0)
            font.setWeight(font.Weight.DemiBold)
            p.setFont(font)
            fm = p.fontMetrics()
            p.drawText(QPointF(cx + 9.0, cy + (fm.ascent() - fm.descent()) / 2.0), self._label)


class ThinkingDots(QWidget):
    """Compact three-dot progress indicator while processing."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._color = QColor(theme.SEMANTIC_WARN)
        self._phase = 0.0
        self.setFixedSize(36, 18)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(theme.DUR_DOTS)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_phase)
        self.hide()

    def _on_phase(self, v) -> None:
        self._phase = float(v)
        self.update()

    def showEvent(self, event) -> None:
        self._anim.start()

    def hideEvent(self, event) -> None:
        self._anim.pause()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for i in range(3):
            t = (self._phase + i / 3.0) % 1.0
            bounce = math.sin(t * 2 * math.pi)
            x = 6 + i * 11
            y = self.height() / 2.0 - bounce * 2.2
            c = QColor(self._color)
            c.setAlpha(int(255 * (0.4 + 0.6 * (0.5 + 0.5 * bounce))))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), 2.8, 2.8)


class VisualizerBar(QWidget):
    """Fluid 60 fps 13-bar voice waveform modeled after Dynamic Island live audio."""

    N_BARS = 13

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(70, 20)
        self._level = 0.0
        self._t = 0.0
        self._status_color = QColor(theme.SEMANTIC_OK)
        rng = random.Random(42)
        mid_idx = (self.N_BARS - 1) / 2.0
        # Smooth symmetric bell envelope: center bars surge tallest, outer bars taper softly
        self._profile = [
            (0.32 + 0.68 * math.cos(((i - mid_idx) / (mid_idx + 1.0)) * (math.pi / 2.0)))
            * (0.88 + 0.22 * rng.random())
            for i in range(self.N_BARS)
        ]
        self._phase = [i * 0.62 + rng.random() * 0.4 for i in range(self.N_BARS)]
        self._bars = [4.8] * self.N_BARS

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # 60 fps fluid motion
        self._timer.timeout.connect(self._tick)

    def set_status_color(self, color_hex: str) -> None:
        self._status_color = QColor(color_hex)

    def set_demo_level(self, level: float) -> None:
        """Set a deterministic level for visual testing / previews."""
        self._level = max(0.0, min(1.0, float(level)))
        h = self.height()
        for i in range(self.N_BARS):
            wave = 0.68 + 0.32 * math.sin(1.4 + self._phase[i])
            floor = 4.4 + 2.4 * self._profile[i] * (0.65 + 0.35 * math.sin(0.8 + self._phase[i]))
            self._bars[i] = floor + self._level * (h - floor - 1.5) * self._profile[i] * wave
        self.update()

    def _tick(self) -> None:
        target = audio.get_audio_level()
        # Fast attack, smooth liquid release
        coeff = 0.42 if target > self._level else 0.18
        self._level += (target - self._level) * coeff
        self._t += 0.14
        h = self.height()
        for i in range(self.N_BARS):
            # Luminous resting wave between words + vivid surge while speaking
            wave = 0.66 + 0.34 * math.sin(self._t * 1.35 + self._phase[i])
            idle_floor = 4.4 + 2.6 * (0.5 + 0.5 * math.sin(self._t * 0.85 + self._phase[i])) * self._profile[i]
            desired = idle_floor + self._level * (h - idle_floor - 1.5) * self._profile[i] * wave
            b_coeff = 0.48 if desired > self._bars[i] else 0.24
            self._bars[i] += (desired - self._bars[i]) * b_coeff
        self.update()

    def showEvent(self, event) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)

        h = self.height()
        mid = h / 2.0
        slot_w = self.width() / self.N_BARS
        bar_w = 2.8

        for i in range(self.N_BARS):
            bar_h = max(4.2, min(h - 1.5, self._bars[i]))
            x = i * slot_w + (slot_w - bar_w) / 2.0
            c = QColor(self._status_color)
            norm = (bar_h - 4.2) / max(1.0, h - 5.7)
            c.setAlpha(int(190 + 65 * min(1.0, norm + 0.15)))
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, mid - bar_h / 2.0, bar_w, bar_h), bar_w / 2.0, bar_w / 2.0)
