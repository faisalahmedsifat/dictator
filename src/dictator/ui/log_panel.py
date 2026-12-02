"""Agent Log Panel: crisp native Qt message feed (no broken QTextBrowser CSS or accent-bar slop)."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme
from .markdown import to_html

PANEL_W = 540
PANEL_H = 440
MAX_MESSAGES = 80


class _MessageBubble(QFrame):
    """Clean, native Qt card for a single user or agent message (zero CSS side-bar hacks)."""

    def __init__(self, role: str, content: str, parent=None) -> None:
        super().__init__(parent)
        is_user = role == "user"
        bg = "#1D1E26" if is_user else "#14161D"
        border = "rgba(255, 255, 255, 0.10)" if is_user else "rgba(59, 130, 246, 0.25)"
        self.setStyleSheet(
            f"""
            QFrame {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            """
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(5)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        who = QLabel("You" if is_user else "Claude")
        who_color = theme.TEXT_SECONDARY if is_user else theme.ACCENT_AGENT
        who.setStyleSheet(
            f"color: {who_color}; font-size: 11.5px; font-weight: 700; border: none; background: transparent;"
        )
        top.addWidget(who)
        top.addStretch(1)

        if not is_user:
            copy_btn = QPushButton("Copy")
            copy_btn.setCursor(Qt.PointingHandCursor)
            copy_btn.setStyleSheet(
                """
                QPushButton {
                    background: transparent;
                    color: #71717A;
                    border: none;
                    font-size: 11px;
                    padding: 2px 6px;
                }
                QPushButton:hover {
                    color: #F4F4F5;
                    background: rgba(255, 255, 255, 0.08);
                    border-radius: 4px;
                }
                """
            )
            copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(content))
            top.addWidget(copy_btn)
        lay.addLayout(top)

        body = QLabel()
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13px; border: none; background: transparent;"
        )
        if is_user:
            body.setTextFormat(Qt.PlainText)
            body.setText(content)
        else:
            body.setTextFormat(Qt.RichText)
            body.setText(
                f"<style>"
                f"p {{ margin: 3px 0; }} ul {{ margin: 4px 0 4px 14px; }} li {{ margin: 2px 0; }}"
                f"code {{ background-color: {theme.CODE_BG}; color: #93C5FD; padding: 1px 4px; font-family: monospace; }}"
                f"pre {{ background-color: {theme.CODE_BG}; color: #E4E4E7; padding: 8px; font-family: monospace; margin: 6px 0; }}"
                f"</style>{to_html(content)}"
            )
        lay.addWidget(body)


class LogOverlayPanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Dictator Agent Log")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._bg = QColor(*theme.BG_RGB, theme.BG_ALPHA_LOG)
        self._messages: list[QWidget] = []
        self._stream_label: QLabel | None = None

        # --- Header ---
        header = QLabel("Agent Activity")
        header.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13.5px; font-weight: 700; background: transparent;"
        )
        hint = QLabel("Ctrl+Alt+Enter")
        hint.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 11px; background: transparent;"
        )

        clear_btn = QPushButton("Clear")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setStyleSheet(
            """
            QPushButton {
                background: transparent; color: #A1A1AA; border: none;
                font-size: 11.5px; padding: 3px 8px; border-radius: 6px;
            }
            QPushButton:hover { background: rgba(255,255,255,0.08); color: #F4F4F5; }
            """
        )
        clear_btn.clicked.connect(self.clear_history)

        close_btn = QPushButton("Hide")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(clear_btn.styleSheet())
        close_btn.clicked.connect(self.hide_animated)

        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 4)
        hdr_row.setSpacing(6)
        hdr_row.addWidget(header)
        hdr_row.addWidget(hint)
        hdr_row.addStretch(1)
        hdr_row.addWidget(clear_btn)
        hdr_row.addWidget(close_btn)

        # --- Scrollable message stack ---
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet(
            """
            QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
            QScrollBar:vertical { background: transparent; width: 6px; }
            QScrollBar::handle:vertical { background: #27272F; border-radius: 3px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            """
        )

        self._feed_host = QWidget()
        self._feed_layout = QVBoxLayout(self._feed_host)
        self._feed_layout.setContentsMargins(0, 4, 4, 4)
        self._feed_layout.setSpacing(10)

        self._empty_lbl = QLabel("Press F10 and speak a command to interact with the agent.")
        self._empty_lbl.setWordWrap(True)
        self._empty_lbl.setAlignment(Qt.AlignCenter)
        self._empty_lbl.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12.5px; padding: 32px 16px; background: transparent;"
        )
        self._feed_layout.addWidget(self._empty_lbl)
        self._feed_layout.addStretch(1)
        self._scroll.setWidget(self._feed_host)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)
        layout.addLayout(hdr_row)
        layout.addWidget(self._scroll, 1)

        # --- Geometry (top-right) ---
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen:
            self._x = screen.right() - PANEL_W - 28
            self._y = screen.top() + 36
        else:
            self._x, self._y = 100, 40
        self.setGeometry(self._x, self._y, PANEL_W, PANEL_H)

        # --- Animations ---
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

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.get_theme()
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        p.fillPath(path, QBrush(QColor(*pal.overlay_rgb, theme.BG_ALPHA_LOG)))
        p.setPen(QPen(QColor(*pal.overlay_border_rgba), 1.0))
        p.drawPath(path)

    def _add_widget(self, w: QWidget) -> None:
        self._empty_lbl.hide()
        # Insert right before trailing stretch
        self._feed_layout.insertWidget(self._feed_layout.count() - 1, w)
        self._messages.append(w)
        while len(self._messages) > MAX_MESSAGES:
            old = self._messages.pop(0)
            old.hide()
            old.setParent(None)
            old.deleteLater()
        sb = self._scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def append_user(self, text: str) -> None:
        self._stream_label = None
        self._add_widget(_MessageBubble("user", text))

    def append_agent(self, text: str) -> None:
        self._stream_label = None
        self._add_widget(_MessageBubble("agent", text))

    def append_stream_line(self, line: str) -> None:
        if self._stream_label is None:
            lbl = QLabel(line)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(
                f"color: {theme.TEXT_MUTED}; font-family: monospace; font-size: 11.5px; "
                f"background: transparent; padding: 2px 4px;"
            )
            self._stream_label = lbl
            self._add_widget(lbl)
        else:
            prev = self._stream_label.text()
            lines = (prev + "\n" + line).splitlines()[-12:]
            self._stream_label.setText("\n".join(lines))
        sb = self._scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def clear_history(self) -> None:
        for w in self._messages:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self._messages.clear()
        self._stream_label = None
        self._empty_lbl.show()

    def _on_slide(self, off) -> None:
        self._slide_offset = int(off)
        self.move(self._x + self._slide_offset, self._y)

    def _do_fade(self, show: bool) -> None:
        self._opacity_anim.stop()
        self._slide_anim.stop()
        if show:
            self.show()
            self._slide_anim.setStartValue(16.0)
            self._slide_anim.setEndValue(0.0)
            self._slide_anim.start()
            self._opacity_anim.setStartValue(0.0)
            self._opacity_anim.setEndValue(1.0)
            self._opacity_anim.start()
        else:
            self._slide_anim.setStartValue(float(self._slide_offset))
            self._slide_anim.setEndValue(16.0)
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

    def show_animated(self) -> None:
        if not self.isVisible():
            self._do_fade(True)
