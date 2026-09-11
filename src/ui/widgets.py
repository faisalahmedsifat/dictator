"""Custom animated widgets: StatusPill, ThinkingDots, VisualizerBar."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from .. import audio
from . import theme


class StatusPill(QWidget):
    """Pulsing status indicator: colored dot + label."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = QColor(theme.STATUS["idle"][0])
        self._label = theme.STATUS["idle"][1]
        self._phase = 0.0
        self.setFixedHeight(26)
        self.setMinimumWidth(90)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(theme.DUR_PULSE)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_phase)
        self._anim.start()

    def _on_phase(self, v):
        self._phase = float(v)
        self.update()

    def set_status(self, status: str):
        color_hex, label = theme.STATUS.get(status, theme.STATUS["idle"])
        self._color = QColor(color_hex)
        self._label = label
        # Slower breathing when idle/sleep, lively pulse otherwise
        self._anim.setDuration(theme.DUR_PULSE if status in ("listening", "agent", "processing") else 2600)
        self._anim.setCurrentTime(0)
        # Resize to fit label
        fm = self.fontMetrics()
        self.setMinimumWidth(20 + fm.horizontalAdvance(self._label) + 24)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        pulse = 0.5 + 0.5 * math.sin(self._phase * 2 * math.pi)

        # Pill background
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        p.setPen(Qt.NoPen)
        bg = QColor(self._color)
        bg.setAlpha(46)
        p.setBrush(QBrush(bg))
        p.drawPath(path)

        # Dot + halo
        dot_r = 3.5 + 1.5 * pulse
        cx, cy = 14.0, h / 2
        halo = QRadialGradient(QPointF(cx, cy), 10)
        halo_color = QColor(self._color)
        halo_color.setAlpha(int(60 * (0.5 + 0.5 * pulse)))
        halo.setColorAt(0, halo_color)
        halo.setColorAt(1, QColor(self._color.red(), self._color.green(), self._color.blue(), 0))
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(cx, cy), 10, 10)
        p.setBrush(QBrush(self._color))
        p.drawEllipse(QPointF(cx, cy), dot_r, dot_r)

        # Label
        p.setPen(QColor(self._color))
        font = p.font()
        font.setPointSizeF(8.5)
        font.setBold(True)
        p.setFont(font)
        p.drawText(QPointF(cx + 10, cy + p.fontMetrics().height() / 2 - 3), self._label)


class ThinkingDots(QWidget):
    """Three bouncing dots shown while the agent processes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = QColor(theme.STATUS["processing"][0])
        self._phase = 0.0
        self.setFixedSize(70, 24)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(theme.DUR_DOTS)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_phase)
        # Only runs while visible
        self.hide()

    def _on_phase(self, v):
        self._phase = float(v)
        self.update()

    def showEvent(self, event):
        self._anim.start()

    def hideEvent(self, event):
        self._anim.pause()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)

        for i in range(3):
            t = (self._phase + i / 3.0) % 1.0
            bounce = math.sin(t * 2 * math.pi)
            x = 14 + i * 20
            y = self.height() / 2 - bounce * 3
            alpha = int(255 * (0.35 + 0.65 * (0.5 + 0.5 * bounce)))
            c = QColor(self._color)
            c.setAlpha(alpha)
            p.setBrush(QBrush(c))
            p.drawEllipse(QPointF(x, y), 4.0, 4.0)


class VisualizerBar(QWidget):
    """Audio-reactive bar visualizer driven by the live mic level tap."""

    N_BARS = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(34)
        self._level = 0.0
        self._t = 0
        self._status_color = QColor(theme.STATUS["listening"][0])
        # Static per-bar profile so bars look organic, not uniform
        rng = random.Random(42)
        self._profile = [0.35 + 0.65 * rng.random() for _ in range(self.N_BARS)]
        self._speed = [0.8 + 0.4 * rng.random() for _ in range(self.N_BARS)]
        self._phase = [rng.random() * 2 * math.pi for _ in range(self.N_BARS)]

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def set_status_color(self, color_hex: str):
        self._status_color = QColor(color_hex)

    def _tick(self):
        target = audio.get_audio_level()
        self._level += (target - self._level) * 0.30
        self._t += 1
        self.update()

    def showEvent(self, event):
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)

        h = self.height()
        mid = h / 2
        slot_w = self.width() / self.N_BARS
        bar_w = max(2.0, slot_w * 0.45)

        for i in range(self.N_BARS):
            jitter = 0.75 + 0.25 * math.sin(self._t * 0.15 * self._speed[i] + self._phase[i])
            bar_h = 3 + self._level * (h - 6) * self._profile[i] * jitter
            x = i * slot_w + (slot_w - bar_w) / 2

            grad = QLinearGradient(QPointF(0, mid - bar_h / 2), QPointF(0, mid + bar_h / 2))
            top = QColor(self._status_color)
            top.setAlpha(120)
            bottom = QColor(self._status_color)
            grad.setColorAt(0, top)
            grad.setColorAt(1, bottom)
            p.setBrush(QBrush(grad))

            p.drawRoundedRect(QRectF(x, mid - bar_h / 2, bar_w, bar_h), bar_w / 2, bar_w / 2)
