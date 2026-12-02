"""Main overlay panel: floating transparent transcript, visualizer, and hover Settings trigger."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFontMetrics
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme
from .widgets import StatusPill, ThinkingDots, VisualizerBar

DEFAULT_HEIGHT = 44
MAX_HEIGHT = 220
PANEL_WIDTH = 520
BOTTOM_MARGIN = 70
MARGIN_H = 8
MARGIN_V = 4
SPACING = 2


class MainOverlayPanel(QWidget):
    settings_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Dictator Overlay")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._ui_enabled = True
        self._viz_enabled = True
        self._status = "idle"

        # --- top row: status pill + subtle hover Settings button ---
        self.pill = StatusPill()
        self.pill.setFixedHeight(20)

        self.settings_btn = QPushButton()
        self.settings_btn.setIcon(icons.svg_icon("settings", "#CBD5E1", 14))
        self.settings_btn.setIconSize(QSize(14, 14))
        self.settings_btn.setFixedSize(22, 22)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip("Open Dictator Settings (Ctrl+Alt+,)")
        self.settings_btn.setStyleSheet(
            """
            QPushButton {
                background-color: rgba(15, 18, 26, 175);
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 11px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: rgba(30, 38, 54, 230);
                border-color: #38BDF8;
            }
            """
        )
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        self.settings_btn.hide()  # revealed on hover to keep overlay whisper-quiet

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)
        top_row.addWidget(self.pill, 0, Qt.AlignLeft | Qt.AlignVCenter)
        top_row.addWidget(self.settings_btn, 0, Qt.AlignLeft | Qt.AlignVCenter)
        top_row.addStretch(1)

        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px;")
        self.label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.label.setFixedHeight(16)

        for w in (self.label, self.pill):
            shadow = QGraphicsDropShadowEffect(w)
            shadow.setBlurRadius(8)
            shadow.setOffset(0, 1)
            shadow.setColor(QColor(0, 0, 0, 220))
            w.setGraphicsEffect(shadow)

        self.dots = ThinkingDots()
        self.dots.hide()
        self.visualizer = VisualizerBar()
        self.visualizer.setFixedHeight(22)
        self.visualizer.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN_H, MARGIN_V, MARGIN_H, MARGIN_V)
        layout.setSpacing(SPACING)
        layout.addLayout(top_row)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.dots, 0, Qt.AlignLeft)
        layout.addWidget(self.visualizer)

        # --- geometry (bottom-center) ---
        screen = self.screen().availableGeometry() if self.screen() else None
        self._screen_h = screen.height() if screen else 1080
        self._x = ((screen.width() - PANEL_WIDTH) // 2) if screen else 0
        self._height = DEFAULT_HEIGHT
        self._apply_height(DEFAULT_HEIGHT)

        # --- animations ---
        self._height_anim = QVariantAnimation(self)
        self._height_anim.setDuration(theme.DUR_HEIGHT)
        self._height_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._height_anim.valueChanged.connect(self._on_height_anim)

        self._slide_anim = QVariantAnimation(self)
        self._slide_anim.setDuration(theme.DUR_SLIDE)
        self._slide_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._slide_anim.valueChanged.connect(self._on_slide)
        self._slide_offset = 0

        self._opacity_anim = QVariantAnimation(self)
        self._opacity_anim.setDuration(theme.DUR_FADE)
        self._opacity_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._opacity_anim.valueChanged.connect(self.setWindowOpacity)
        self._opacity_anim.finished.connect(self._on_fade_finished)

        self._target_height = DEFAULT_HEIGHT
        self.show()

    def enterEvent(self, event) -> None:
        self.settings_btn.show()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.settings_btn.hide()
        super().leaveEvent(event)

    def _on_slide(self, off) -> None:
        self._slide_offset = int(off)
        y = self._screen_h - self._height - BOTTOM_MARGIN + self._slide_offset
        self.move(self._x, y)

    def paintEvent(self, event) -> None:
        pass

    def _apply_height(self, height: int) -> None:
        self._height = height
        y = self._screen_h - height - BOTTOM_MARGIN
        self.setGeometry(self._x, y, PANEL_WIDTH, height)

    def _on_height_anim(self, h) -> None:
        self._apply_height(int(h))

    def resizeEvent(self, event) -> None:
        self.label.setFixedWidth(PANEL_WIDTH - MARGIN_H * 2)

    def set_text(self, text: str, color: str) -> None:
        self.label.setStyleSheet(f"color: {color}; font-size: 13px;")
        self.label.setText(text)
        fm = QFontMetrics(self.label.font())
        line_h = fm.height()
        if not text:
            lines = 1
        else:
            lines = 0
            for paragraph in text.split("\n"):
                lines += max(1, (fm.horizontalAdvance(paragraph) // (PANEL_WIDTH - MARGIN_H * 2)) + 1)
        self._text_height = max(16, lines * line_h)
        self.label.setMinimumHeight(self._text_height)
        self.label.setMaximumHeight(self._text_height)
        self._animate_height_to_fit()

    def _animate_height_to_fit(self) -> None:
        text_h = getattr(self, "_text_height", 16)
        extras = (
            max(self.pill.height(), 22)
            + (self.dots.height() if self.dots.isVisible() else 0)
            + (self.visualizer.height() if self.visualizer.isVisible() else 0)
            + MARGIN_V * 2
            + SPACING * 2
        )
        needed = max(DEFAULT_HEIGHT, min(text_h + extras, MAX_HEIGHT))

        if abs(needed - self._target_height) < 4:
            return
        self._target_height = needed
        if self._ui_enabled:
            self._height_anim.stop()
            self._height_anim.setStartValue(float(self._height))
            self._height_anim.setEndValue(float(needed))
            self._height_anim.start()
        else:
            self._apply_height(needed)

    def set_status(self, status: str) -> None:
        self._status = status
        color_hex, _ = theme.STATUS.get(status, theme.STATUS["idle"])
        self.pill.set_status(status)
        self.visualizer.set_status_color(color_hex)

        show_viz = self._viz_enabled and status in ("listening", "agent", "processing")
        self.visualizer.setVisible(show_viz)
        self.dots.setVisible(status == "processing")
        self._animate_height_to_fit()

    def apply_settings(self, ui_cfg) -> None:
        self._ui_enabled = ui_cfg.animations
        self._viz_enabled = ui_cfg.visualizer
        self.setWindowOpacity(ui_cfg.overlay_opacity)
        self.set_status(self._status)

    def _do_fade(self, show: bool) -> None:
        self._opacity_anim.stop()
        self._slide_anim.stop()
        if show:
            self.show()
            self._slide_anim.setStartValue(40.0)
            self._slide_anim.setEndValue(0.0)
            self._slide_anim.start()
            self._opacity_anim.setStartValue(0.0)
            self._opacity_anim.setEndValue(1.0)
            self._opacity_anim.start()
        else:
            self._slide_anim.setStartValue(float(self._slide_offset))
            self._slide_anim.setEndValue(40.0)
            self._slide_anim.start()
            self._opacity_anim.setStartValue(self.windowOpacity())
            self._opacity_anim.setEndValue(0.0)
            self._opacity_anim.start()

    def _on_fade_finished(self) -> None:
        if self.windowOpacity() == 0.0:
            self.hide()
            self.setWindowOpacity(1.0)

    def toggle(self) -> None:
        self._do_fade(not self.isVisible() or self.windowOpacity() < 0.5)

    def hide_animated(self) -> None:
        if self.isVisible():
            self._do_fade(False)
