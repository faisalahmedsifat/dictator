"""Unified design tokens for Dictator (single neutral zinc family, single brand accent, locked radius scale).

Color discipline:
  - Neutral surface ladder (cool zinc): #09090B -> #111114 -> #16161A -> #1F1F26
  - Single locked brand accent: #3B82F6 (hover #60A5FA) for selection, focus, sliders, switches
  - Semantic status only: Emerald #22C55E (live/listening/ok), Amber #F59E0B (thinking/warn), Red #EF4444 (error/clipping)
  - Radius scale: 12px panels, 8px controls/rows, 999px capsules/toggles
"""
from __future__ import annotations

# --- Neutral Zinc Surface Ladder ---
BG_CANVAS = "#09090B"
BG_SIDEBAR = "#101014"
BG_SURFACE = "#15151A"
BG_ELEVATED = "#1C1C23"
BG_HOVER = "#23232C"

BORDER_SUBTLE = "rgba(255, 255, 255, 0.08)"
BORDER_STRONG = "rgba(255, 255, 255, 0.16)"

# --- Text Hierarchy (all >= 4.5:1 on dark surfaces) ---
TEXT = "#F4F4F5"
TEXT_SECONDARY = "#A1A1AA"
TEXT_MUTED = "#71717A"
DIM = TEXT_SECONDARY  # compatibility alias

# --- Single Locked Accent + Semantic Status ---
ACCENT = "#3B82F6"
ACCENT_HOVER = "#60A5FA"
ACCENT_SOFT = "rgba(59, 130, 246, 0.14)"

SEMANTIC_OK = "#22C55E"
SEMANTIC_WARN = "#F59E0B"
SEMANTIC_ERR = "#EF4444"

ACCENT_USER = "#F4F4F5"
ACCENT_AGENT = "#93C5FD"
CODE_BG = "#111116"

# status -> (semantic dot color, label)
STATUS = {
    "idle": ("#71717A", "Ready"),
    "listening": (SEMANTIC_OK, "Listening"),
    "processing": (SEMANTIC_WARN, "Thinking"),
    "agent": (ACCENT, "Agent"),
    "sleep": ("#52525B", "Paused"),
}

# Overlay capsule backdrop
BG_RGB = (16, 16, 20)
BG_ALPHA = 240
BG_ALPHA_LOG = 246
BORDER_RGBA = (255, 255, 255, 28)
RADIUS = 14

# --- Typography ---
FONT_STACK = ["Inter", "SF Pro Text", "Segoe UI", "Noto Sans", "DejaVu Sans"]
MONO_STACK = ["JetBrains Mono", "Fira Code", "SF Mono", "Consolas", "DejaVu Sans Mono"]

# --- Motion (snappy Operate-mode timings < 220 ms) ---
DUR_FADE = 150
DUR_SLIDE = 180
DUR_PULSE = 1300
DUR_DOTS = 850
DUR_HEIGHT = 140


def resolve_font(db_families: list[str], stack: list[str], fallback: str) -> str:
    available = set(db_families)
    for fam in stack:
        if fam in available:
            return fam
    return fallback
