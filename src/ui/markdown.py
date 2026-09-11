"""Markdown subset -> HTML for the log panel.

Covers exactly what the old Tk renderer handled: fenced code blocks,
#/##/### headings, bullets, inline **bold** and `code`, --- separators.
Everything is HTML-escaped first, so agent output can never inject markup.
"""
from __future__ import annotations

import html
import re


def _inline(text: str) -> str:
    """Convert inline bold and code in already-escaped text."""
    # **bold** (escape handled before, so asterisks are literal)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    # `code`
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return text


def to_html(text: str) -> str:
    out: list[str] = []
    in_code = False
    code_lines: list[str] = []
    bullets_open = False

    def close_bullets():
        nonlocal bullets_open
        if bullets_open:
            out.append("</ul>")
            bullets_open = False

    for line in text.split("\n"):
        stripped = line.strip()

        if stripped.startswith("```"):
            if in_code:
                out.append("<pre>" + "\n".join(code_lines) + "</pre>")
                code_lines = []
                in_code = False
            else:
                close_bullets()
                in_code = True
            continue

        if in_code:
            code_lines.append(html.escape(line))
            continue

        if not stripped:
            close_bullets()
            continue

        if stripped in ("---", "==="):
            close_bullets()
            out.append("<hr>")
        elif stripped.startswith("### "):
            close_bullets()
            out.append(f"<h5>{_inline(html.escape(stripped[4:]))}</h5>")
        elif stripped.startswith("## "):
            close_bullets()
            out.append(f"<h4>{_inline(html.escape(stripped[3:]))}</h4>")
        elif stripped.startswith("# "):
            close_bullets()
            out.append(f"<h3>{_inline(html.escape(stripped[2:]))}</h3>")
        elif stripped.startswith(("- ", "* ", "• ")):
            if not bullets_open:
                out.append("<ul>")
                bullets_open = True
            out.append(f"<li>{_inline(html.escape(stripped[2:]))}</li>")
        else:
            close_bullets()
            out.append(f"<p>{_inline(html.escape(stripped))}</p>")

    if in_code and code_lines:
        out.append("<pre>" + "\n".join(code_lines) + "</pre>")
    close_bullets()
    return "\n".join(out)


def stream_line_to_html(line: str) -> str:
    """A single streamed plain-text line (agent.py update_log path)."""
    return f'<div class="stream">{html.escape(line)}</div>'
