"""Theme: colors, status map, fonts, animation durations."""
from __future__ import annotations

# status -> (accent color, label)
STATUS = {
    "idle": ("#8A8F98", "Idle"),
    "listening": ("#22C55E", "Listening"),
    "processing": ("#FBBF24", "Thinking"),
    "agent": ("#38BDF8", "Agent"),
    "sleep": ("#3F3F46", "Sleeping"),
}

# Backdrop colors
BG_RGB = (18, 18, 26)          # base backdrop
BG_ALPHA = 200                  # of 255, main panel
BG_ALPHA_LOG = 235              # log panel is more opaque
BORDER_RGBA = (255, 255, 255, 26)
RADIUS = 16

TEXT = "#ECECF1"
DIM = "#9CA3AF"
ACCENT_USER = "#FBBF24"         # user bubbles
ACCENT_AGENT = "#7FD3FF"        # agent text
CODE_BG = "#1E293B"

FONT_STACK = ["Inter", "Noto Sans", "DejaVu Sans"]
MONO_STACK = ["JetBrains Mono", "Fira Code", "DejaVu Sans Mono"]

# Animation durations (ms)
DUR_FADE = 180
DUR_SLIDE = 220
DUR_PULSE = 1200
DUR_DOTS = 900
DUR_HEIGHT = 160


def resolve_font(db_families: list[str], stack: list[str], fallback: str) -> str:
    """Pick the first available family from a preference stack."""
    available = set(db_families)
    for fam in stack:
        if fam in available:
            return fam
    return fallback
