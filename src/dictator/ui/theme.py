"""Curated studio color themes & dynamic design tokens for Dictator.

Three cohesive, non-generic dark studio palettes (each enforces 1 neutral family,
1 locked brand accent, >= 4.5:1 text contrast, and locked corner-radius scale):
  1. studio-amber     — Warm Obsidian + Brushed Studio Amber (default)
  2. braun-vermilion  — Anodized Graphite + Classic REC Vermilion
  3. noir-ivory       — Architectural Noir + Brushed Titanium Ivory
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemePalette:
    id: str
    name: str
    subtitle: str
    bg_canvas: str
    bg_sidebar: str
    bg_surface: str
    bg_elevated: str
    bg_hover: str
    selected_bg: str
    toggle_off: str
    border_subtle: str
    border_strong: str
    text: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_fg: str
    toggle_knob_on: str
    semantic_ok: str
    semantic_warn: str
    semantic_err: str
    code_bg: str
    agent_text: str
    overlay_rgb: tuple[int, int, int]
    overlay_border_rgba: tuple[int, int, int, int]


THEMES: dict[str, ThemePalette] = {
    "studio-amber": ThemePalette(
        id="studio-amber",
        name="Studio Amber",
        subtitle="Warm obsidian & copper",
        bg_canvas="#0E0D0C",
        bg_sidebar="#141311",
        bg_surface="#1B1917",
        bg_elevated="#24211E",
        bg_hover="#2D2925",
        selected_bg="#251D14",
        toggle_off="#302C28",
        border_subtle="rgba(255, 245, 232, 0.08)",
        border_strong="rgba(255, 245, 232, 0.17)",
        text="#F5F2EC",
        text_secondary="#ABA398",
        text_muted="#7A7268",
        accent="#E59A42",
        accent_hover="#F0AE5B",
        accent_fg="#140E07",
        toggle_knob_on="#140E07",
        semantic_ok="#34D399",
        semantic_warn="#F59E0B",
        semantic_err="#F87171",
        code_bg="#131210",
        agent_text="#F3C483",
        overlay_rgb=(22, 20, 18),
        overlay_border_rgba=(255, 245, 232, 30),
    ),
    "braun-vermilion": ThemePalette(
        id="braun-vermilion",
        name="Braun Vermilion",
        subtitle="Anodized graphite & REC red",
        bg_canvas="#0B0B0D",
        bg_sidebar="#121215",
        bg_surface="#19191D",
        bg_elevated="#222228",
        bg_hover="#2B2B33",
        selected_bg="#241716",
        toggle_off="#2C2C35",
        border_subtle="rgba(255, 255, 255, 0.08)",
        border_strong="rgba(255, 255, 255, 0.17)",
        text="#F4F4F6",
        text_secondary="#A1A1AC",
        text_muted="#71717C",
        accent="#F05438",
        accent_hover="#FF6B4F",
        accent_fg="#FFFFFF",
        toggle_knob_on="#FFFFFF",
        semantic_ok="#34D399",
        semantic_warn="#FBBF24",
        semantic_err="#F87171",
        code_bg="#111114",
        agent_text="#FCA594",
        overlay_rgb=(19, 19, 23),
        overlay_border_rgba=(255, 255, 255, 28),
    ),
    "noir-ivory": ThemePalette(
        id="noir-ivory",
        name="Noir Ivory",
        subtitle="Monochrome titanium & mint",
        bg_canvas="#0A0B0E",
        bg_sidebar="#101217",
        bg_surface="#161920",
        bg_elevated="#1F232D",
        bg_hover="#272C39",
        selected_bg="#1E232E",
        toggle_off="#292F3D",
        border_subtle="rgba(241, 245, 249, 0.08)",
        border_strong="rgba(241, 245, 249, 0.17)",
        text="#F8FAFC",
        text_secondary="#94A3B8",
        text_muted="#64748B",
        accent="#E2E8F0",
        accent_hover="#FFFFFF",
        accent_fg="#0A0B0E",
        toggle_knob_on="#0A0B0E",
        semantic_ok="#34D399",
        semantic_warn="#FBBF24",
        semantic_err="#F87171",
        code_bg="#0F1116",
        agent_text="#CBD5E1",
        overlay_rgb=(16, 18, 23),
        overlay_border_rgba=(241, 245, 249, 28),
    ),
}

THEME_ORDER: tuple[str, ...] = ("studio-amber", "braun-vermilion", "noir-ivory")
DEFAULT_THEME_ID = "studio-amber"

_active: ThemePalette = THEMES[DEFAULT_THEME_ID]

# Module-level compatibility aliases (updated whenever set_theme() runs)
TEXT = _active.text
TEXT_SECONDARY = _active.text_secondary
TEXT_MUTED = _active.text_muted
DIM = _active.text_secondary
ACCENT = _active.accent
ACCENT_HOVER = _active.accent_hover
ACCENT_AGENT = _active.agent_text
SEMANTIC_OK = _active.semantic_ok
SEMANTIC_WARN = _active.semantic_warn
SEMANTIC_ERR = _active.semantic_err
CODE_BG = _active.code_bg
BG_RGB = _active.overlay_rgb
BG_ALPHA = 242
BG_ALPHA_LOG = 246
BORDER_RGBA = _active.overlay_border_rgba
RADIUS = 14

STATUS: dict[str, tuple[str, str]] = {}

FONT_STACK = ["Inter", "SF Pro Text", "Segoe UI", "Noto Sans", "DejaVu Sans"]
MONO_STACK = ["JetBrains Mono", "Fira Code", "SF Mono", "Consolas", "DejaVu Sans Mono"]

DUR_FADE = 150
DUR_SLIDE = 180
DUR_PULSE = 1300
DUR_DOTS = 850
DUR_HEIGHT = 140


def _sync_globals() -> None:
    global TEXT, TEXT_SECONDARY, TEXT_MUTED, DIM
    global ACCENT, ACCENT_HOVER, ACCENT_AGENT
    global SEMANTIC_OK, SEMANTIC_WARN, SEMANTIC_ERR
    global CODE_BG, BG_RGB, BORDER_RGBA, STATUS

    t = _active
    TEXT = t.text
    TEXT_SECONDARY = t.text_secondary
    TEXT_MUTED = t.text_muted
    DIM = t.text_secondary
    ACCENT = t.accent
    ACCENT_HOVER = t.accent_hover
    ACCENT_AGENT = t.agent_text
    SEMANTIC_OK = t.semantic_ok
    SEMANTIC_WARN = t.semantic_warn
    SEMANTIC_ERR = t.semantic_err
    CODE_BG = t.code_bg
    BG_RGB = t.overlay_rgb
    BORDER_RGBA = t.overlay_border_rgba
    STATUS = {
        "idle": (t.text_muted, "Ready"),
        "listening": (t.semantic_ok, "Listening"),
        "processing": (t.semantic_warn, "Thinking"),
        "agent": (t.accent, "Agent"),
        "sleep": (t.text_muted, "Paused"),
    }


def get_theme(theme_id: str | None = None) -> ThemePalette:
    if theme_id is None:
        return _active
    return THEMES.get(theme_id, THEMES[DEFAULT_THEME_ID])


def set_theme(theme_id: str) -> ThemePalette:
    global _active
    _active = THEMES.get(theme_id, THEMES[DEFAULT_THEME_ID])
    _sync_globals()
    return _active


def build_settings_stylesheet(palette: ThemePalette | None = None) -> str:
    """Generate the complete Settings Studio QSS from a ThemePalette."""
    t = palette or _active
    return f"""
QWidget {{
    background-color: {t.bg_canvas};
    color: {t.text};
    font-size: 13px;
}}
QLabel {{
    background-color: transparent;
}}
QScrollArea, QScrollArea > QWidget > QWidget {{
    background-color: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px 0;
}}
QScrollBar::handle:vertical {{
    background: {t.bg_hover};
    border-radius: 3px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t.text_muted};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QWidget#SidebarRail {{
    background-color: {t.bg_sidebar};
    border-right: 1px solid {t.border_subtle};
}}
QFrame#FooterBar {{
    background-color: {t.bg_sidebar};
    border-top: 1px solid {t.border_subtle};
}}
QListWidget#Sidebar {{
    background-color: transparent;
    border: none;
    padding: 4px 10px;
    outline: 0;
}}
QListWidget#Sidebar::item {{
    padding: 9px 12px;
    border-radius: 8px;
    margin: 2px 0px;
    color: {t.text_secondary};
    font-weight: 500;
}}
QListWidget#Sidebar::item:hover {{
    background-color: {t.bg_surface};
    color: {t.text};
}}
QListWidget#Sidebar::item:selected {{
    background-color: {t.bg_elevated};
    color: {t.text};
    font-weight: 600;
}}
QFrame#Panel {{
    background-color: {t.bg_surface};
    border: 1px solid {t.border_subtle};
    border-radius: 12px;
}}
QFrame#Divider {{
    background-color: {t.border_subtle};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QFrame#SelectRow {{
    background-color: {t.bg_surface};
    border: 1px solid {t.border_subtle};
    border-radius: 8px;
}}
QFrame#SelectRow:hover {{
    background-color: {t.bg_elevated};
    border-color: {t.border_strong};
}}
QFrame#SelectRow[selected="true"] {{
    background-color: {t.selected_bg};
    border: 1px solid {t.accent};
}}
QFrame#ThemeCard {{
    background-color: {t.bg_surface};
    border: 1px solid {t.border_subtle};
    border-radius: 10px;
}}
QFrame#ThemeCard:hover {{
    background-color: {t.bg_elevated};
    border-color: {t.border_strong};
}}
QFrame#ThemeCard[selected="true"] {{
    background-color: {t.selected_bg};
    border: 1.5px solid {t.accent};
}}
QLabel#PageTitle {{
    font-size: 18px;
    font-weight: 700;
    color: {t.text};
}}
QLabel#PageSubtitle {{
    font-size: 12.5px;
    color: {t.text_secondary};
}}
QLabel#SectionHeading {{
    font-size: 11.5px;
    font-weight: 600;
    color: {t.text_muted};
}}
QLabel#RowTitle {{
    font-size: 13px;
    font-weight: 600;
    color: {t.text};
}}
QLabel#RowSub {{
    font-size: 12px;
    color: {t.text_secondary};
}}
QLabel#Muted {{
    font-size: 12px;
    color: {t.text_muted};
}}
QLabel#MetaTag {{
    background-color: {t.bg_elevated};
    color: {t.text_secondary};
    border: 1px solid {t.border_subtle};
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 500;
}}
QLabel#StatusOk {{
    color: {t.semantic_ok};
    font-size: 12px;
    font-weight: 600;
}}
QLabel#StatusWarn {{
    color: {t.semantic_warn};
    font-size: 12px;
    font-weight: 600;
}}
QLabel#StatusErr {{
    color: {t.semantic_err};
    font-size: 12px;
    font-weight: 600;
}}
QLabel#StatusNeutral {{
    color: {t.text_secondary};
    font-size: 12px;
    font-weight: 500;
}}
QPushButton {{
    background-color: {t.bg_elevated};
    color: {t.text};
    border: 1px solid {t.border_subtle};
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {t.bg_hover};
    border-color: {t.border_strong};
}}
QPushButton:focus {{
    border: 1.5px solid {t.accent};
}}
QPushButton:pressed {{
    background-color: {t.bg_surface};
}}
QPushButton:disabled {{
    color: {t.text_muted};
    background-color: {t.bg_surface};
}}
QPushButton#PrimaryAction {{
    background-color: {t.accent};
    color: {t.accent_fg};
    border: none;
    font-weight: 700;
    padding: 7px 14px;
}}
QPushButton#PrimaryAction:hover {{
    background-color: {t.accent_hover};
}}
QPushButton#Ghost {{
    background-color: transparent;
    color: {t.text_secondary};
    border: none;
    padding: 5px 8px;
    font-weight: 500;
}}
QPushButton#Ghost:hover {{
    color: {t.text};
    background-color: {t.bg_elevated};
}}
QPushButton#Destructive {{
    background-color: transparent;
    color: {t.semantic_err};
    border: 1px solid rgba(248, 113, 113, 0.30);
}}
QPushButton#Destructive:hover {{
    background-color: rgba(248, 113, 113, 0.14);
}}
QPushButton#Keycap {{
    background-color: {t.bg_elevated};
    color: {t.text};
    border: 1px solid {t.border_strong};
    border-bottom: 2px solid {t.border_strong};
    border-radius: 7px;
    padding: 5px 12px;
    font-family: monospace;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#Keycap:hover {{
    background-color: {t.bg_hover};
}}
QPushButton#Keycap[capturing="true"] {{
    background-color: {t.selected_bg};
    border: 1.5px solid {t.accent};
    color: {t.accent};
}}
QComboBox {{
    background-color: {t.bg_elevated};
    border: 1px solid {t.border_subtle};
    border-radius: 8px;
    padding: 6px 11px;
    min-height: 20px;
}}
QComboBox:focus {{
    border-color: {t.accent};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: {t.bg_elevated};
    border: 1px solid {t.border_strong};
    selection-background-color: {t.bg_hover};
}}
QPlainTextEdit {{
    background-color: {t.code_bg};
    border: 1px solid {t.border_subtle};
    border-radius: 8px;
    padding: 8px 10px;
    color: {t.text};
    font-family: monospace;
    font-size: 12px;
}}
QPlainTextEdit:focus {{
    border-color: {t.accent};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {t.toggle_off};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {t.accent};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {t.text};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QProgressBar {{
    background-color: {t.toggle_off};
    border: none;
    border-radius: 3px;
    height: 5px;
}}
QProgressBar::chunk {{
    background-color: {t.accent};
    border-radius: 3px;
}}
"""


def resolve_font(db_families: list[str], stack: list[str], fallback: str) -> str:
    available = set(db_families)
    for fam in stack:
        if fam in available:
            return fam
    return fallback


_sync_globals()
