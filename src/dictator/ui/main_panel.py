"""Main overlay panel: precision obsidian floating voice capsule (legible over any light or dark window).

Design principles (Operate mode + anti-slop):
  - High-contrast dark obsidian capsule backdrop (rgba(16, 16, 20, 240)) + crisp 1px border
    ensures >13:1 text legibility on top of white browsers, terminals, or dark IDEs.
  - Compact single-row pill in idle/listening states; expands cleanly downward/upward only when
    multi-line transcript text arrives.
  - Built-in subtle Settings gear button (always discoverable on right edge, never hidden mystery)
    and draggable anywhere on screen.
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QEasingCurve, QPoint, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme
from .widgets import StatusPill, ThinkingDots, VisualizerBar

MIN_HEIGHT = 40
MAX_HEIGHT = 180
PANEL_WIDTH = 480
BOTTOM_MARGIN = 84  # Clears floating docks (Pop!_OS Cosmic Dock, macOS Dock, Windows Taskbar)
PAD_H = 14
PAD_V = 8


class MainOverlayPanel(QWidget):
    settings_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Dictator Overlay")
        # On Linux X11 (GNOME Mutter / pop-shell), Qt.Tool gets iconified or trapped on
        # Workspace 0 when no normal parent window exists. Qt.ToolTip stays floating,
        # non-focus-stealing, always-on-top across all workspaces, and never iconified.
        if sys.platform.startswith("linux"):
            flags = (
                Qt.FramelessWindowHint
                | Qt.WindowStaysOnTopHint
                | Qt.ToolTip
                | Qt.WindowDoesNotAcceptFocus
            )
        else:
            flags = (
                Qt.FramelessWindowHint
                | Qt.WindowStaysOnTopHint
                | Qt.Tool
                | Qt.WindowDoesNotAcceptFocus
            )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._ui_enabled = True
        self._viz_enabled = True
        self._status = "idle"
        self._drag_offset: QPoint | None = None
        self._custom_pos = False

        # --- Top control row inside the obsidian capsule ---
        self.pill = StatusPill()
        self.visualizer = VisualizerBar()
        self.visualizer.hide()
        self.dots = ThinkingDots()
        self.dots.hide()

        self.inline_label = QLabel()
        self.inline_label.setTextFormat(Qt.PlainText)
        self.inline_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font-size: 12.5px; background: transparent;"
        )
        self.inline_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        self.settings_btn = QPushButton()
        self.settings_btn.setIcon(icons.svg_icon("settings", "#A1A1AA", 14))
        self.settings_btn.setIconSize(QSize(14, 14))
        self.settings_btn.setFixedSize(24, 24)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip("Open Dictator Settings (Ctrl+Alt+,)")
        self.settings_btn.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 12px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.10);
            }
            """
        )
        self.settings_btn.clicked.connect(self.settings_requested.emit)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)
        top_row.addWidget(self.pill, 0, Qt.AlignVCenter)
        top_row.addWidget(self.visualizer, 0, Qt.AlignVCenter)
        top_row.addWidget(self.dots, 0, Qt.AlignVCenter)
        top_row.addWidget(self.inline_label, 1, Qt.AlignVCenter)
        top_row.addWidget(self.settings_btn, 0, Qt.AlignVCenter)

        # Multi-line live transcript area (hidden when text fits cleanly in one line)
        self.transcript_label = QLabel()
        self.transcript_label.setWordWrap(True)
        self.transcript_label.setTextFormat(Qt.PlainText)
        self.transcript_label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13px; background: transparent; padding-top: 2px;"
        )
        self.transcript_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.transcript_label.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(PAD_H, PAD_V, PAD_H - 4, PAD_V)
        layout.setSpacing(4)
        layout.addLayout(top_row)
        layout.addWidget(self.transcript_label)

        # --- Position (bottom-center on primary screen; auto-tracks monitor changes!) ---
        self._height = MIN_HEIGHT
        self._target_height = MIN_HEIGHT
        self._screen_bottom = 1080
        self._x = 0
        self._sync_screen_geometry()

        app_inst = QGuiApplication.instance()
        if app_inst is not None:
            app_inst.primaryScreenChanged.connect(self._on_screens_changed)
            app_inst.screenAdded.connect(self._on_screens_changed)
            app_inst.screenRemoved.connect(self._on_screens_changed)
            primary = QGuiApplication.primaryScreen()
            if primary is not None:
                primary.availableGeometryChanged.connect(self._on_screens_changed)
                primary.geometryChanged.connect(self._on_screens_changed)

        # --- Animations ---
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

        self.show()

    # --- Dragging ---

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            new_pos = event.globalPosition().toPoint() - self._drag_offset
            self._custom_pos = True
            self._x = new_pos.x()
            self.move(new_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    # --- Painting the obsidian capsule ---

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        # Full pill radius when single-line compact; locked 14px card radius when expanded
        radius = min(rect.height() / 2.0, 20.0) if not self.transcript_label.isVisible() else theme.RADIUS

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        p.fillPath(path, QBrush(QColor(*theme.BG_RGB, theme.BG_ALPHA)))

        # Crisp 1px neutral border; subtle semantic tint only while actively listening
        pal = theme.get_theme()
        if self._status == "listening":
            border = QColor(pal.semantic_ok)
            border.setAlpha(125)
        elif self._status == "agent":
            border = QColor(pal.accent)
            border.setAlpha(135)
        elif self._status == "processing":
            border = QColor(pal.semantic_warn)
            border.setAlpha(125)
        else:
            border = QColor(*pal.overlay_border_rgba)

        p.setPen(QPen(border, 1.0))
        p.drawPath(path)

    # --- Geometry & screen tracking ---

    def _current_avail_geometry(self):
        screen = QGuiApplication.primaryScreen() or self.screen()
        return screen.availableGeometry() if screen is not None else None

    def _sync_screen_geometry(self) -> None:
        avail = self._current_avail_geometry()
        if avail is not None:
            self._screen_bottom = avail.y() + avail.height()
            if not self._custom_pos:
                self._x = avail.x() + (avail.width() - PANEL_WIDTH) // 2
            else:
                # Clamp user-dragged position inside the current monitor bounds
                self._x = max(avail.x(), min(self._x, avail.x() + avail.width() - PANEL_WIDTH))
                cur_y = max(avail.y(), min(self.y(), self._screen_bottom - self._height))
                self.move(self._x, cur_y)
        self._apply_height(self._height)

    def _on_screens_changed(self, *_args) -> None:
        primary = QGuiApplication.primaryScreen()
        if primary is not None:
            try:
                primary.availableGeometryChanged.connect(
                    self._on_screens_changed, Qt.UniqueConnection
                )
            except Exception:
                pass
        self._sync_screen_geometry()

    def ensure_visible(self) -> None:
        """Guarantee the capsule is un-minimized, centered on the current monitor, and visible."""
        self._sync_screen_geometry()
        self.setWindowState(Qt.WindowNoState)
        if not self.isVisible():
            self.show()
        self.raise_()

    def _apply_height(self, height: int) -> None:
        self._height = height
        if self._custom_pos:
            self.resize(PANEL_WIDTH, height)
        else:
            y = self._screen_bottom - height - BOTTOM_MARGIN
            self.setGeometry(self._x, y, PANEL_WIDTH, height)
        self.update()

    def _on_height_anim(self, h) -> None:
        self._apply_height(int(h))

    def _on_slide(self, off) -> None:
        self._slide_offset = int(off)
        if not self._custom_pos:
            y = self._screen_bottom - self._height - BOTTOM_MARGIN + self._slide_offset
            self.move(self._x, y)

    def set_text(self, text: str, color: str) -> None:
        clean = (text or "").strip()
        # Avoid repeating the status pill label right next to itself (e.g. "Listening  Listening...")
        status_label = theme.STATUS.get(self._status, ("", ""))[1].lower()
        if clean.lower().rstrip(".… ") == status_label:
            clean = ""

        fm_inline = QFontMetrics(self.inline_label.font())
        avail_inline = max(140, PANEL_WIDTH - 190)

        # Short single-line status/phrase stays inside the ultra-clean compact pill
        if "\n" not in clean and fm_inline.horizontalAdvance(clean) <= avail_inline:
            self.transcript_label.hide()
            self.inline_label.show()
            txt_color = theme.TEXT if self._status != "idle" else theme.TEXT_SECONDARY
            self.inline_label.setStyleSheet(
                f"color: {color if color != theme.TEXT else txt_color}; font-size: 12.5px; background: transparent;"
            )
            self.inline_label.setText(clean)
            needed = MIN_HEIGHT
        else:
            self.inline_label.setText("")
            self.transcript_label.setStyleSheet(
                f"color: {color}; font-size: 13px; background: transparent; padding-top: 2px;"
            )
            self.transcript_label.setText(clean)
            self.transcript_label.show()
            fm = QFontMetrics(self.transcript_label.font())
            content_w = PANEL_WIDTH - PAD_H * 2
            text_h = fm.boundingRect(0, 0, content_w, 0, Qt.TextWordWrap, clean).height()
            needed = max(MIN_HEIGHT + 28, min(MIN_HEIGHT + text_h + PAD_V * 2 + 4, MAX_HEIGHT))

        if abs(needed - self._target_height) >= 2:
            self._target_height = needed
            if self._ui_enabled:
                self._height_anim.stop()
                self._height_anim.setStartValue(float(self._height))
                self._height_anim.setEndValue(float(needed))
                self._height_anim.start()
            else:
                self._apply_height(needed)
        self.update()

    def set_status(self, status: str) -> None:
        self._status = status
        color_hex, _ = theme.STATUS.get(status, theme.STATUS["idle"])
        self.pill.set_status(status)
        self.visualizer.set_status_color(color_hex)

        show_viz = self._viz_enabled and status in ("listening", "agent")
        self.visualizer.setVisible(show_viz)
        self.dots.setVisible(status == "processing")
        if status in ("listening", "agent", "processing"):
            self.ensure_visible()
        self.update()

    def apply_settings(self, ui_cfg) -> None:
        theme.set_theme(getattr(ui_cfg, "theme", theme.DEFAULT_THEME_ID))
        self._ui_enabled = ui_cfg.animations
        self._viz_enabled = ui_cfg.visualizer
        self.setWindowOpacity(ui_cfg.overlay_opacity)
        self.settings_btn.setIcon(icons.svg_icon("settings", theme.TEXT_SECONDARY, 14))
        self.set_status(self._status)
        self.update()

    def _do_fade(self, show: bool) -> None:
        self._opacity_anim.stop()
        self._slide_anim.stop()
        if show:
            self.ensure_visible()
            self._slide_anim.setStartValue(18.0)
            self._slide_anim.setEndValue(0.0)
            self._slide_anim.start()
            self._opacity_anim.setStartValue(0.0)
            self._opacity_anim.setEndValue(1.0)
            self._opacity_anim.start()
        else:
            self._slide_anim.setStartValue(float(self._slide_offset))
            self._slide_anim.setEndValue(18.0)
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
