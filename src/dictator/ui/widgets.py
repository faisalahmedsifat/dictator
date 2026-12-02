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
        self._phase = 0.0
        self.setFixedHeight(22)
        self.setMinimumWidth(72)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(theme.DUR_PULSE)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_phase)

    def _on_phase(self, v) -> None:
        self._phase = float(v)
        self.update()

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
        fm = self.fontMetrics()
        self.setFixedWidth(18 + fm.horizontalAdvance(self._label) + 4)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        cy = self.height() / 2.0
        cx = 7.0
        pulse = (0.5 + 0.5 * math.sin(self._phase * 2 * math.pi)) if self._active else 0.0

        # Subtle ring pulse only when actively listening/processing
        p.setPen(Qt.NoPen)
        if self._active:
            ring_c = QColor(self._color)
            ring_c.setAlpha(int(80 * (1.0 - pulse * 0.6)))
            p.setBrush(ring_c)
            r_outer = 4.5 + 3.0 * pulse
            p.drawEllipse(QPointF(cx, cy), r_outer, r_outer)

        p.setBrush(self._color)
        p.drawEllipse(QPointF(cx, cy), 4.0, 4.0)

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
    """Compact 11-bar voice waveform embedded cleanly inside the floating capsule."""

    N_BARS = 11

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(58, 18)
        self._level = 0.0
        self._t = 0
        self._status_color = QColor(theme.SEMANTIC_OK)
        rng = random.Random(42)
        # Symmetric bell envelope so center bars respond tallest like a real voice capsule
        mid_idx = (self.N_BARS - 1) / 2.0
        self._profile = [
            (0.45 + 0.55 * (1.0 - abs(i - mid_idx) / (mid_idx + 0.5))) * (0.85 + 0.25 * rng.random())
            for i in range(self.N_BARS)
        ]
        self._phase = [rng.random() * 2 * math.pi for _ in range(self.N_BARS)]

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def set_status_color(self, color_hex: str) -> None:
        self._status_color = QColor(color_hex)

    def _tick(self) -> None:
        target = audio.get_audio_level()
        self._level += (target - self._level) * 0.35
        self._t += 1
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
        bar_w = 2.6

        for i in range(self.N_BARS):
            jitter = 0.72 + 0.28 * math.sin(self._t * 0.22 + self._phase[i])
            bar_h = 3.0 + self._level * (h - 4.0) * self._profile[i] * jitter
            x = i * slot_w + (slot_w - bar_w) / 2.0
            c = QColor(self._status_color)
            c.setAlpha(220 if self._level > 0.03 else 130)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, mid - bar_h / 2.0, bar_w, bar_h), bar_w / 2.0, bar_w / 2.0)
