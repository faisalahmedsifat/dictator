"""Log overlay panel: top-right agent chat log with markdown bubbles."""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTextBrowser, QVBoxLayout, QWidget

from . import theme
from .markdown import to_html, stream_line_to_html

PANEL_W = 700
PANEL_H = 500
MAX_BLOCKS = 800

CSS = f"""
.msg {{ margin: 2px 0; }}
.msg .who {{ font-weight: bold; font-size: 13px; }}
.msg.user {{ background: #3A2E10; border-left: 3px solid {theme.ACCENT_USER};
            border-radius: 10px; padding: 8px 12px; margin: 4px 60px 8px 0; }}
.msg.user .who {{ color: {theme.ACCENT_USER}; }}
.msg.agent {{ background: #10314A; border-left: 3px solid {theme.ACCENT_AGENT};
            border-radius: 10px; padding: 8px 12px; margin: 4px 0 8px 60px; }}
.msg.agent .who {{ color: {theme.ACCENT_AGENT}; }}
.stream {{ color: {theme.DIM}; font-family: monospace; font-size: 12px; margin: 1px 0; }}
p {{ margin: 4px 0; }}
h3, h4, h5 {{ margin: 8px 0 4px 0; color: {theme.TEXT}; }}
ul {{ margin: 4px 0 4px 12px; }}
li {{ margin: 1px 0; }}
code {{ background: {theme.CODE_BG}; border-radius: 4px; padding: 1px 4px;
       font-family: monospace; color: #FFAB70; }}
pre {{ background: {theme.CODE_BG}; border-radius: 8px; padding: 10px;
      font-family: monospace; color: #FFAB70; margin: 6px 0; }}
hr {{ border: none; border-top: 1px solid #444466; }}
body {{ color: {theme.TEXT}; }}
"""


class LogOverlayPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Dictator Log")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._bg = QColor(*theme.BG_RGB, theme.BG_ALPHA_LOG)

        header = QLabel("Agent Log")
        header.setStyleSheet(
            f"color: {theme.DIM}; font-size: 13px; font-weight: bold; border: none;"
        )
        hint = QLabel("Ctrl+Alt+Enter")
        hint.setStyleSheet(f"color: {theme.DIM}; font-size: 11px; border: none;")
        header_row = QHBoxLayout()
        header_row.addWidget(header)
        header_row.addStretch(1)
        header_row.addWidget(hint)

        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(False)
        self.browser.setFrameShape(QTextBrowser.NoFrame)
        self.browser.setStyleSheet(f"""
            QTextBrowser {{ background: transparent; border: none; color: {theme.TEXT};
                          font-size: 14px; }}
        """)
        self.browser.document().setDefaultStyleSheet(CSS)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(6)
        layout.addLayout(header_row)
        layout.addWidget(self.browser, 1)

        # --- geometry (top-right) ---
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen:
            self._x = screen.right() - PANEL_W - 40
            self._y = 40
        else:
            self._x, self._y = 100, 40
        self.setGeometry(self._x, self._y, PANEL_W, PANEL_H)

        # --- animations ---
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

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), theme.RADIUS, theme.RADIUS)
        p.fillPath(path, QBrush(self._bg))
        p.setPen(QPen(QColor(*theme.BORDER_RGBA), 1))
        p.drawPath(path)

    # --- content ---

    def _append_html(self, html: str):
        sb = self.browser.verticalScrollBar()
        self.browser.append(html)
        self._trim_history()
        sb.setValue(sb.maximum())

    def _trim_history(self):
        doc = self.browser.document()
        if doc.blockCount() > MAX_BLOCKS:
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.Start)
            # Remove enough blocks to get back under the cap
            excess = doc.blockCount() - MAX_BLOCKS
            for _ in range(excess):
                cursor.movePosition(QTextCursor.NextBlock, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()

    def append_user(self, text: str):
        self._append_html(
            f'<div class="msg user"><span class="who">You</span><br>{html_escape(text)}</div>'
        )

    def append_agent(self, text: str):
        self._append_html(
            f'<div class="msg agent"><span class="who">Claude</span><br>{to_html(text)}</div>'
        )

    def append_stream_line(self, line: str):
        self._append_html(stream_line_to_html(line))

    # --- show/hide with fade + slide from right ---

    def _on_slide(self, off):
        self._slide_offset = int(off)
        self.move(self._x + self._slide_offset, self._y)

    def _do_fade(self, show: bool):
        self._opacity_anim.stop()
        self._slide_anim.stop()
        if show:
            self.show()
            self._slide_anim.setStartValue(-30.0)
            self._slide_anim.setEndValue(0.0)
            self._slide_anim.start()
            self._opacity_anim.setStartValue(0.0)
            self._opacity_anim.setEndValue(1.0)
            self._opacity_anim.start()
        else:
            self._slide_anim.setStartValue(float(self._slide_offset))
            self._slide_anim.setEndValue(-30.0)
            self._slide_anim.start()
            self._opacity_anim.setStartValue(self.windowOpacity())
            self._opacity_anim.setEndValue(0.0)
            self._opacity_anim.start()

    def _on_fade_finished(self):
        if self.windowOpacity() == 0.0:
            self.hide()
            self.setWindowOpacity(1.0)

    def toggle(self):
        self._do_fade(not self.isVisible() or self.windowOpacity() < 0.5)

    def hide_animated(self):
        if self.isVisible():
            self._do_fade(False)

    def show_animated(self):
        if not self.isVisible():
            self._do_fade(True)


def html_escape(text: str) -> str:
    import html as _html
    return _html.escape(text)
