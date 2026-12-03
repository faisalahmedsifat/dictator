"""Main overlay panel: top-center Dynamic Island notch with fluid 60 fps spring morphing.

Design principles (Apple Designing Fluid Interfaces + hardware studio polish):
  - Anchored at top-center of the active monitor (`TOP_MARGIN = 6` below the OS top bar)
    like an iPhone Dynamic Island — never blocks docks, taskbars, or window controls.
  - Real interruptible 60 fps physics springs (position + velocity) drive width, height,
    corner radius, and slide offset simultaneously from the top-center anchor so rapid
    start/stop/transcription transitions reverse mid-flight with zero stutter.
  - Four organic sizes:
      1. Idle compact notch (156 × 32) — quiet obsidian pill with minimal status dot.
      2. Idle hover (192 × 34) — gently widens to reveal the Settings gear button.
      3. Active listening / agent (280 × 40) — glowing status pill + fluid 60 fps waveform.
      4. Live transcription sheet (380–520 × 68–176) — expands smoothly downward with
         crisp high-contrast streaming text, then auto-collapses after 3.4 s once idle.
  - Draggable anywhere; double-click snaps smoothly back to top-center notch.
"""
from __future__ import annotations

import math
import sys

from PySide6.QtCore import QEasingCurve, QPoint, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme
from .widgets import StatusPill, ThinkingDots, VisualizerBar

# Dynamic Island geometry tokens
IDLE_WIDTH = 136
IDLE_HOVER_WIDTH = 168
IDLE_HEIGHT = 34
IDLE_HOVER_HEIGHT = 36

ACTIVE_WIDTH = 286
ACTIVE_HEIGHT = 40

TRANSCRIPT_MIN_WIDTH = 360
TRANSCRIPT_MAX_WIDTH = 520
TRANSCRIPT_MAX_HEIGHT = 176

TOP_MARGIN = 6
PAD_H = 14
PAD_V = 7
COLLAPSE_DELAY_MS = 3400


class _Spring:
    """Velocity-preserving 1D spring (Apple WWDC damping_ratio + response parameterization)."""

    def __init__(self, value: float, response: float = 0.30, damping_ratio: float = 0.86) -> None:
        self.value = float(value)
        self.target = float(value)
        self.velocity = 0.0
        self.response = float(response)
        self.damping_ratio = float(damping_ratio)

    def set_target(
        self,
        target: float,
        *,
        response: float | None = None,
        damping_ratio: float | None = None,
    ) -> None:
        self.target = float(target)
        if response is not None:
            self.response = float(response)
        if damping_ratio is not None:
            self.damping_ratio = float(damping_ratio)

    def snap(self, value: float) -> None:
        self.value = float(value)
        self.target = float(value)
        self.velocity = 0.0

    def step(self, dt: float) -> bool:
        """Advance spring by `dt` seconds. Returns True if still moving."""
        omega = 2.0 * math.pi / max(0.08, self.response)
        stiffness = omega * omega
        damping = 2.0 * self.damping_ratio * omega

        # Sub-step twice for unconditionally crisp stability at 60 fps
        sub_dt = min(dt, 0.032) * 0.5
        for _ in range(2):
            disp = self.value - self.target
            accel = -stiffness * disp - damping * self.velocity
            self.velocity += accel * sub_dt
            self.value += self.velocity * sub_dt

        if abs(self.value - self.target) < 0.35 and abs(self.velocity) < 1.2:
            self.value = self.target
            self.velocity = 0.0
            return False
        return True


class MainOverlayPanel(QWidget):
    settings_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Dictator Dynamic Island")
        # On Linux X11 (GNOME Mutter / pop-shell), Qt.ToolTip stays floating,
        # non-focus-stealing, always-on-top across all workspaces, and bypasses
        # WM resize lag so 60 fps spring morphing is completely flicker-free.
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
        self.setMouseTracking(True)

        self._ui_enabled = True
        self._viz_enabled = True
        self._auto_hide_idle = True
        self._target_opacity = 0.92
        self._status = "idle"
        self._hovered = False
        self._raw_text = ""
        self._text_color = theme.TEXT
        self._expanded_transcript = False
        self._drag_offset: QPoint | None = None
        self._custom_pos = False
        self._custom_x = 0
        self._custom_y = TOP_MARGIN

        # Screen anchor coordinates (top-center of primary screen)
        self._screen_cx = 960
        self._screen_top = 0
        self._screen_left = 0
        self._screen_right = 1920
        self._screen_bottom = 1080

        # --- Top header row inside the Dynamic Island ---
        self.pill = StatusPill()
        self.visualizer = VisualizerBar()
        self.visualizer.hide()
        self.dots = ThinkingDots()
        self.dots.hide()

        self.inline_label = QLabel()
        self.inline_label.setTextFormat(Qt.PlainText)
        self.inline_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font-size: 12px; background: transparent;"
        )
        self.inline_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.inline_label.hide()

        self._idle_hint = QLabel("F9")
        self._idle_hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 10.5px; font-weight: 600; "
            f"background: rgba(255, 255, 255, 0.06); border-radius: 6px; padding: 1px 6px;"
        )
        self._idle_hint.setAlignment(Qt.AlignCenter)

        self.settings_btn = QPushButton()
        self.settings_btn.setIcon(icons.svg_icon("settings", theme.TEXT_SECONDARY, 13))
        self.settings_btn.setIconSize(QSize(13, 13))
        self.settings_btn.setFixedSize(22, 22)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip("Open Dictator Settings (Ctrl+Alt+,)")
        self.settings_btn.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 11px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.12);
            }
            """
        )
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        self.settings_btn.hide()

        self._header_row = QHBoxLayout()
        self._header_row.setContentsMargins(0, 0, 0, 0)
        self._header_row.setSpacing(8)
        self._header_row.addWidget(self.pill, 0, Qt.AlignVCenter)
        self._header_row.addWidget(self.inline_label, 1, Qt.AlignVCenter)
        self._header_row.addStretch(0)
        self._header_row.addWidget(self.visualizer, 0, Qt.AlignVCenter)
        self._header_row.addWidget(self.dots, 0, Qt.AlignVCenter)
        self._header_row.addWidget(self._idle_hint, 0, Qt.AlignVCenter)
        self._header_row.addWidget(self.settings_btn, 0, Qt.AlignVCenter)

        # Hairline divider revealed only when live transcription sheet is open
        self._divider = QFrame()
        self._divider.setFixedHeight(1)
        self._divider.setStyleSheet("background-color: rgba(255, 255, 255, 0.08); border: none;")
        self._divider.hide()

        # Live streaming transcription area (expands smoothly downward below the notch header)
        self.transcript_label = QLabel()
        self.transcript_label.setWordWrap(True)
        self.transcript_label.setTextFormat(Qt.PlainText)
        self.transcript_label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13.5px; line-height: 1.35; "
            f"background: transparent; padding-top: 2px;"
        )
        self.transcript_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.transcript_label.hide()

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(PAD_H, PAD_V, PAD_H - 2, PAD_V)
        self._root_layout.setSpacing(6)
        self._root_layout.addLayout(self._header_row)
        self._root_layout.addWidget(self._divider)
        self._root_layout.addWidget(self.transcript_label)
        self._root_layout.addStretch(0)

        # --- Interruptible 60 fps spring physics ---
        self._w_spring = _Spring(IDLE_WIDTH, response=0.30, damping_ratio=0.84)
        self._h_spring = _Spring(IDLE_HEIGHT, response=0.30, damping_ratio=0.86)
        self._r_spring = _Spring(IDLE_HEIGHT / 2.0, response=0.28, damping_ratio=0.92)
        self._y_spring = _Spring(0.0, response=0.26, damping_ratio=0.92)

        self._spring_timer = QTimer(self)
        self._spring_timer.setInterval(16)  # 60 fps
        self._spring_timer.timeout.connect(self._tick_springs)

        # Auto-collapse back to sleek compact notch after showing a completed phrase
        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(COLLAPSE_DELAY_MS)
        self._collapse_timer.timeout.connect(self._collapse_to_idle_notch)

        # Opacity fade for hide/show toggle
        self._opacity_anim = QVariantAnimation(self)
        self._opacity_anim.setDuration(theme.DUR_FADE)
        self._opacity_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._opacity_anim.valueChanged.connect(self.setWindowOpacity)
        self._opacity_anim.finished.connect(self._on_fade_finished)

        self._sync_screen_geometry(snap=True)

        app_inst = QGuiApplication.instance()
        if app_inst is not None:
            app_inst.primaryScreenChanged.connect(self._on_screens_changed)
            app_inst.screenAdded.connect(self._on_screens_changed)
            app_inst.screenRemoved.connect(self._on_screens_changed)
            primary = QGuiApplication.primaryScreen()
            if primary is not None:
                primary.availableGeometryChanged.connect(self._on_screens_changed)
                primary.geometryChanged.connect(self._on_screens_changed)

        self.show()

    # --- Hover, Dragging & Double-Click Snap Back ---

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._collapse_timer.stop()
        self._recompute_layout(animate=True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._recompute_layout(animate=True)
        if self._status == "idle" and (self._raw_text or self._auto_hide_idle):
            self._collapse_timer.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            new_pos = event.globalPosition().toPoint() - self._drag_offset
            self._custom_pos = True
            self._custom_x = new_pos.x()
            self._custom_y = new_pos.y()
            self.move(new_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        """Double-click snaps a dragged island back to the top-center notch."""
        if event.button() == Qt.LeftButton and self._custom_pos:
            self._custom_pos = False
            self._apply_geometry()
        super().mouseDoubleClickEvent(event)

    # --- Painting the Dynamic Island Notch ---

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        rect = QRectF(1.0, 1.0, max(2.0, w - 2.0), max(2.0, h - 2.0))
        radius = min(self._r_spring.value, rect.height() / 2.0, rect.width() / 2.0)

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        # Deep iPhone-notch obsidian fill with subtle vertical depth gradient
        pal = theme.get_theme()
        r0, g0, b0 = pal.overlay_rgb
        grad = QLinearGradient(0.0, 0.0, 0.0, h)
        grad.setColorAt(0.0, QColor(max(0, r0 - 8), max(0, g0 - 8), max(0, b0 - 8), 248))
        grad.setColorAt(1.0, QColor(r0, g0, b0, 244))
        p.fillPath(path, QBrush(grad))

        # Subtle top specular highlight (gives the notch a machined hardware glass lip)
        p.save()
        p.setClipPath(path)
        spec_c = QColor(255, 255, 255, 22 if self._status == "idle" else 34)
        p.setPen(QPen(spec_c, 1.0))
        p.drawLine(QPoint(int(radius * 0.6), 2), QPoint(int(w - radius * 0.6), 2))
        p.restore()

        # Crisp 1px perimeter border with semantic live-state tint
        if self._status == "listening":
            border = QColor(pal.semantic_ok)
            border.setAlpha(155)
        elif self._status == "agent":
            border = QColor(pal.accent)
            border.setAlpha(165)
        elif self._status == "processing":
            border = QColor(pal.semantic_warn)
            border.setAlpha(145)
        elif self._hovered:
            border = QColor(255, 255, 255, 52)
        else:
            border = QColor(*pal.overlay_border_rgba)

        p.setPen(QPen(border, 1.0))
        p.drawPath(path)

    # --- Geometry, Springs & Monitor Tracking ---

    def _current_avail_geometry(self):
        screen = QGuiApplication.primaryScreen() or self.screen()
        return screen.availableGeometry() if screen is not None else None

    def _sync_screen_geometry(self, *, snap: bool = False) -> None:
        avail = self._current_avail_geometry()
        if avail is not None:
            self._screen_left = avail.x()
            self._screen_right = avail.x() + avail.width()
            self._screen_top = avail.y()
            self._screen_bottom = avail.y() + avail.height()
            self._screen_cx = avail.x() + avail.width() // 2
            if self._custom_pos:
                w = int(round(self._w_spring.value))
                h = int(round(self._h_spring.value))
                self._custom_x = max(self._screen_left, min(self._custom_x, self._screen_right - w))
                self._custom_y = max(self._screen_top, min(self._custom_y, self._screen_bottom - h))
        if snap:
            self._w_spring.snap(self._w_spring.target)
            self._h_spring.snap(self._h_spring.target)
            self._r_spring.snap(self._r_spring.target)
            self._y_spring.snap(self._y_spring.target)
        self._apply_geometry()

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

    def _apply_geometry(self) -> None:
        w = max(120, int(round(self._w_spring.value)))
        h = max(28, int(round(self._h_spring.value)))
        y_off = int(round(self._y_spring.value))
        if self._custom_pos:
            self.setGeometry(self._custom_x, self._custom_y + y_off, w, h)
        else:
            x = self._screen_cx - w // 2
            y = self._screen_top + TOP_MARGIN + y_off
            self.setGeometry(x, y, w, h)
        self.update()

    def _start_springs(self) -> None:
        if not self._ui_enabled:
            self._w_spring.snap(self._w_spring.target)
            self._h_spring.snap(self._h_spring.target)
            self._r_spring.snap(self._r_spring.target)
            self._y_spring.snap(self._y_spring.target)
            self._apply_geometry()
            return
        if not self._spring_timer.isActive():
            self._spring_timer.start()

    def _tick_springs(self) -> None:
        dt = 0.016
        moving = False
        moving |= self._w_spring.step(dt)
        moving |= self._h_spring.step(dt)
        moving |= self._r_spring.step(dt)
        moving |= self._y_spring.step(dt)
        self._apply_geometry()
        if not moving:
            self._spring_timer.stop()

    def ensure_visible(self) -> None:
        """Guarantee the notch is un-minimized, centered at top-center, and visible."""
        self._sync_screen_geometry()
        self.setWindowState(Qt.WindowNoState)
        if not self.isVisible():
            self.show()
        self.raise_()

    # --- Dynamic Island State & Layout Transitions ---

    def _collapse_to_idle_notch(self) -> None:
        if self._status == "idle" and not self._hovered:
            self._raw_text = ""
            if self._auto_hide_idle:
                self._do_fade(False)
            else:
                self._recompute_layout(animate=True)

    def _recompute_layout(self, *, animate: bool = True) -> None:
        clean = self._raw_text
        active = self._status in ("listening", "agent", "processing")
        show_viz = self._viz_enabled and self._status in ("listening", "agent")
        show_dots = self._status == "processing"

        # Hide redundant "Listening" word whenever live transcription text is visible
        hide_pill_label = bool(clean) and self._status in ("listening", "agent")
        self.pill.set_compact(hide_pill_label)

        self.visualizer.setVisible(show_viz)
        self.dots.setVisible(show_dots)

        # Settings gear appears cleanly on hover OR while expanded/active;
        # compact idle notch shows a subtle symmetric hotkey pill on the right.
        show_gear = self._hovered or self._expanded_transcript or active
        self.settings_btn.setVisible(show_gear)
        self._idle_hint.setVisible((not show_gear) and (not clean) and (not active))

        if not clean:
            # Pure compact notch (idle, hover, or active listening before first words arrive)
            self._expanded_transcript = False
            self._divider.hide()
            self.transcript_label.hide()
            self.inline_label.hide()

            if active:
                target_w = ACTIVE_WIDTH if show_viz else 232
                target_h = ACTIVE_HEIGHT
            elif self._hovered:
                target_w = IDLE_HOVER_WIDTH
                target_h = IDLE_HOVER_HEIGHT
            else:
                target_w = IDLE_WIDTH
                target_h = IDLE_HEIGHT

            target_r = target_h / 2.0
            self._root_layout.setContentsMargins(PAD_H, 5, PAD_H - 4, 5)
        else:
            # Measure whether text fits cleanly on one slim notch row or should expand downward
            fm_inline = QFontMetrics(self.inline_label.font())
            text_px = fm_inline.horizontalAdvance(clean)
            chrome_w = (
                self.pill.width()
                + (self.visualizer.width() + 8 if show_viz else 0)
                + (self.dots.width() + 8 if show_dots else 0)
                + (self.settings_btn.width() + 8 if show_gear else 0)
                + PAD_H * 2
                + 24
            )
            single_line_total = chrome_w + text_px

            if "\n" not in clean and single_line_total <= 430 and len(clean) <= 44:
                # Slim horizontal pill expansion (great for short phrases like "Dictation Stopped" or 3-5 words)
                self._expanded_transcript = False
                self._divider.hide()
                self.transcript_label.hide()
                txt_color = theme.TEXT if active else theme.TEXT_SECONDARY
                self.inline_label.setStyleSheet(
                    f"color: {self._text_color if self._text_color != theme.TEXT else txt_color}; "
                    f"font-size: 12.5px; background: transparent;"
                )
                self.inline_label.setText(clean)
                self.inline_label.show()

                target_w = max(ACTIVE_WIDTH if active else 250, min(440, single_line_total))
                target_h = ACTIVE_HEIGHT
                target_r = target_h / 2.0
                self._root_layout.setContentsMargins(PAD_H, 6, PAD_H - 4, 6)
            else:
                # Full Dynamic Island expanded transcription card (expands downward from top-center!)
                self._expanded_transcript = True
                self.inline_label.hide()
                self.inline_label.setText("")
                self._divider.show()
                self.transcript_label.setStyleSheet(
                    f"color: {self._text_color}; font-size: 13.5px; background: transparent; padding-top: 2px;"
                )
                self.transcript_label.setText(clean)
                self.transcript_label.show()

                # Dynamically choose card width so short sentences stay compact and long ones use 520px
                fm = QFontMetrics(self.transcript_label.font())
                raw_w = fm.horizontalAdvance(clean) + PAD_H * 2 + 24
                target_w = max(TRANSCRIPT_MIN_WIDTH, min(TRANSCRIPT_MAX_WIDTH, raw_w))
                content_w = target_w - PAD_H * 2
                text_h = fm.boundingRect(0, 0, content_w, 0, Qt.TextWordWrap, clean).height()
                target_h = max(ACTIVE_HEIGHT + 34, min(ACTIVE_HEIGHT + text_h + 26, TRANSCRIPT_MAX_HEIGHT))
                target_r = 20.0
                self._root_layout.setContentsMargins(PAD_H + 2, PAD_V + 2, PAD_H, PAD_V + 4)

        # Gentle Dynamic Island spring overshoot when expanding; clean critically-damped settle when collapsing
        expanding = (target_w > self._w_spring.value + 4) or (target_h > self._h_spring.value + 4)
        damp_w = 0.74 if expanding else 0.94
        damp_h = 0.78 if expanding else 0.95
        resp = 0.30 if expanding else 0.25

        self._w_spring.set_target(target_w, response=resp, damping_ratio=damp_w)
        self._h_spring.set_target(target_h, response=resp, damping_ratio=damp_h)
        self._r_spring.set_target(target_r, response=0.26, damping_ratio=0.94)

        if animate:
            self._start_springs()
        else:
            self._sync_screen_geometry(snap=True)

    # --- Public API called from OverlayMonitor ---

    def set_text(self, text: str, color: str) -> None:
        clean = (text or "").strip()
        status_label = theme.STATUS.get(self._status, ("", ""))[1].lower()
        # Avoid redundant text like "Listening  Listening..." or verbose Ready banners in compact notch
        if clean.lower().rstrip(".… ") == status_label:
            clean = ""
        elif self._status == "idle" and clean.startswith("Ready ("):
            clean = ""

        self._raw_text = clean
        self._text_color = color
        self._recompute_layout(animate=True)

        if self._status == "idle" and (clean or self._auto_hide_idle):
            if not self._hovered:
                self._collapse_timer.start()
        else:
            self._collapse_timer.stop()

    def set_status(self, status: str) -> None:
        prev_status = self._status
        self._status = status
        color_hex, _ = theme.STATUS.get(status, theme.STATUS["idle"])
        self.pill.set_status(status)
        self.visualizer.set_status_color(color_hex)

        if status in ("listening", "agent", "processing"):
            self._collapse_timer.stop()
            # Clear stale idle confirmation text when starting a fresh dictation
            if status in ("listening", "agent") and self._raw_text in ("Dictation Stopped", "Agent Paused", "No speech detected"):
                self._raw_text = ""
            if not self.isVisible() or self.windowOpacity() < 0.5:
                self._do_fade(True)
            else:
                self.ensure_visible()
        elif status == "idle":
            if (self._raw_text or self._auto_hide_idle) and not self._hovered:
                delay = COLLAPSE_DELAY_MS if self._raw_text else (1600 if prev_status == "idle" else 1400)
                self._collapse_timer.start(delay)

        self._recompute_layout(animate=True)

    def apply_settings(self, ui_cfg) -> None:
        theme.set_theme(getattr(ui_cfg, "theme", theme.DEFAULT_THEME_ID))
        self._ui_enabled = ui_cfg.animations
        self._viz_enabled = ui_cfg.visualizer
        self._target_opacity = float(ui_cfg.overlay_opacity)
        prev_auto_hide = self._auto_hide_idle
        self._auto_hide_idle = bool(getattr(ui_cfg, "auto_hide_idle", True))
        if self.isVisible():
            self.setWindowOpacity(self._target_opacity)
        self.settings_btn.setIcon(icons.svg_icon("settings", theme.TEXT_SECONDARY, 13))
        if self._status == "idle":
            if self._auto_hide_idle and not self._raw_text and not self._hovered:
                if prev_auto_hide is False:
                    self._do_fade(False)
                else:
                    self._collapse_timer.start(1800)
            elif not self._auto_hide_idle and not self.isVisible():
                self._do_fade(True)
        self.set_status(self._status)
        self.update()

    def _do_fade(self, show: bool) -> None:
        self._opacity_anim.stop()
        if show:
            self.ensure_visible()
            self._y_spring.snap(-26.0)
            self._y_spring.set_target(0.0, response=0.26, damping_ratio=0.82)
            self._start_springs()
            self._opacity_anim.setStartValue(0.0)
            self._opacity_anim.setEndValue(self._target_opacity)
            self._opacity_anim.start()
        else:
            self._y_spring.set_target(-26.0, response=0.20, damping_ratio=0.96)
            self._start_springs()
            self._opacity_anim.setStartValue(self.windowOpacity())
            self._opacity_anim.setEndValue(0.0)
            self._opacity_anim.start()

    def _on_fade_finished(self) -> None:
        if self.windowOpacity() == 0.0:
            self.hide()
            self.setWindowOpacity(self._target_opacity)
            self._y_spring.snap(0.0)

    def toggle(self) -> None:
        self._do_fade(not self.isVisible() or self.windowOpacity() < 0.5)

    def hide_animated(self) -> None:
        if self.isVisible():
            self._do_fade(False)
