"""The visual system for Mike's surface. Small on purpose.

One ground, one ink, one accent, a handful of tones between them, and two
type sizes that matter. Everything Mike shows is built from these, so the
product reads as one considered thing rather than an assembly of components.

Monochrome by default, deliberately: colour is the thing every AI-assistant
UI reaches for to feel "alive" — a warm accent glowing on a dark field — and
it's exactly what reads as templated the moment you've seen it twice. Mike's
presence comes from precision (flat fills, square corners, no blur) rather
than from a colour doing the work. The one accent that exists is neutral
(near-white) by default; colour is reserved for the two things it actually
needs to mean something — a real failure, and a destructive confirmation —
never for decoration.
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont

# ── Two palettes, one shape. Every name below exists in both; switching
# theme reassigns these module-level names in place (see _apply) rather than
# threading a "dark or light" argument through every call site — everything
# in ui/panel already reads style.GROUND etc. fresh at paint/build time, so
# reassigning here is enough to make a running window re-theme itself once
# it repaints.
_DARK = {
    "GROUND": "#151517", "GROUND_RAISED": "#1C1C1F", "GROUND_SUNK": "#0E0E10",
    "HAIRLINE": "#28282B",
    "INK": "#EDEDED", "INK_SOFT": "#B4B4B4", "INK_MUTE": "#7A7A7A", "INK_FAINT": "#48484A",
    "GOOD": "#6FA36A", "WARN": "#B4B4B4", "STOP": "#C4523A",
}
_LIGHT = {
    "GROUND": "#F3F3F2", "GROUND_RAISED": "#FFFFFF", "GROUND_SUNK": "#E7E7E5",
    "HAIRLINE": "#DCDCDA",
    "INK": "#1C1C1E", "INK_SOFT": "#48484A", "INK_MUTE": "#7C7C7E", "INK_FAINT": "#AFAFAD",
    "GOOD": "#3F8A3B", "WARN": "#5A5A5C", "STOP": "#B23B24",
}

# ── Ground, ink and the two semantic colours — set by init_theme()/set_theme()
# below, present here only so static analysis and a cold import see real
# values before either has run.
GROUND = _DARK["GROUND"]; GROUND_RAISED = _DARK["GROUND_RAISED"]; GROUND_SUNK = _DARK["GROUND_SUNK"]
HAIRLINE = _DARK["HAIRLINE"]
INK = _DARK["INK"]; INK_SOFT = _DARK["INK_SOFT"]; INK_MUTE = _DARK["INK_MUTE"]; INK_FAINT = _DARK["INK_FAINT"]
GOOD = _DARK["GOOD"]; WARN = _DARK["WARN"]; STOP = _DARK["STOP"]

_current = "dark"

# ── The accent: neutral by default — the mark, the primary button, the
# running-step dot are all just ink-on-ground in whichever theme is active.
# Read from preferences everywhere, so a user who wants a colour can still
# choose one, but nothing here reaches for colour to look finished.
_ACCENT_PRESETS = {
    "amber":  "#C98A3E",
    "coral":  "#C4664E",
    "sky":    "#4C8FC4",
    "sage":   "#79A468",
}


def accent() -> str:
    """Mike's colour. The user's if they've chosen one, the current theme's
    ink otherwise — "mono" isn't a fixed hex, it's however ink reads right now."""
    try:
        from config import preferences

        chosen = str(preferences.get("accent", "") or "").strip().lower()
        if chosen in _ACCENT_PRESETS:
            return _ACCENT_PRESETS[chosen]
        if chosen.startswith("#") and len(chosen) in (4, 7):
            return chosen
    except Exception:
        pass
    return INK


def accent_presets() -> dict[str, str]:
    presets = {"mono": INK}
    presets.update(_ACCENT_PRESETS)
    return presets


# ── Theme ────────────────────────────────────────────────────────────────

def _apply(palette: dict[str, str]) -> None:
    globals().update(palette)


def _detect_system_theme() -> str:
    try:
        import subprocess
        out = subprocess.run(
            ["defaults", "read", "-g", "AppleInterfaceStyle"],
            capture_output=True, text=True, timeout=1,
        )
        return "dark" if "dark" in out.stdout.strip().lower() else "light"
    except Exception:
        return "dark"


def theme_preference() -> str:
    """What's stored: "light", "dark", or "system" (the default)."""
    try:
        from config import preferences
        return str(preferences.get("theme", "system") or "system").lower()
    except Exception:
        return "system"


def current_theme() -> str:
    """What's actually showing right now — "system" already resolved."""
    return _current


def set_theme(preference: str) -> None:
    """preference: "light", "dark", or "system". Persists, then repaints the
    module's own palette in place — callers still need to ask their widgets
    to repaint (see MikePanel.restyle / HomeWindow.rebuild), this only
    changes what the *next* paint will read."""
    global _current
    resolved = _detect_system_theme() if preference == "system" else preference
    _current = "light" if resolved == "light" else "dark"
    _apply(_LIGHT if _current == "light" else _DARK)
    try:
        from config import preferences
        preferences.set_value("theme", preference)
    except Exception:
        pass


def init_theme() -> None:
    """Called once at startup, before any widget is built."""
    set_theme(theme_preference())


def qaccent() -> QColor:
    return QColor(accent())


def contrast_on(hex_colour: str) -> str:
    """Near-black or near-white, whichever reads on top of `hex_colour` —
    for text/icons drawn on a filled button or dot. accent() moves between
    a near-white (mono, dark theme), a near-black (mono, light theme) and
    four fixed mid-tones, so the label on top of it can't be a single
    hardcoded colour without going illegible in half of those combinations.
    """
    c = QColor(hex_colour)
    luminance = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
    return "#111113" if luminance > 0.5 else "#F5F5F5"


# ── Type. Two families, each doing one job. Structural chrome (labels,
#    buttons, hints — label() below) stays system sans: small, quiet, never
#    competing for attention. What Mike actually says, and what you type
#    back, is set in a serif (voice() below) — the reading material gets a
#    typeface built for reading, the same split a real editorial product
#    would make rather than running everything through one UI font.
#
#    Not Anthropic's own brand serif — that's a licensed commercial face
#    (Tiempos, from Commercial Type) this app has no rights to embed. New
#    York is Apple's own equivalent: a system-shipped text serif designed
#    to sit alongside SF the way Tiempos sits alongside Styrene, so the
#    pairing does the same job without redistributing something unlicensed.
_UI = ".AppleSystemUIFont"
_MONO = "SF Mono, Menlo, monospace"
_SERIF_CANDIDATES = ("New York", "Georgia", "Iowan Old Style", "Times New Roman")

_serif_cached: str | None = None


def _serif_family() -> str:
    global _serif_cached
    if _serif_cached is None:
        from PySide6.QtGui import QFontDatabase
        available = set(QFontDatabase.families())
        _serif_cached = next((n for n in _SERIF_CANDIDATES if n in available), "Georgia")
    return _serif_cached


def voice(size: int = 15) -> QFont:
    """What Mike says, and what you type — the reading size, in serif."""
    f = QFont(_serif_family(), size)
    f.setWeight(QFont.Weight.Normal)
    return f


def label(size: int = 11, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
    f = QFont(_UI, size)
    f.setWeight(weight)
    return f


def mono_family() -> str:
    return _MONO


def ui_family() -> str:
    return "-apple-system, BlinkMacSystemFont, 'SF Pro Text', sans-serif"


def serif_family() -> str:
    """CSS font-family string for rich-text HTML — the same face voice()
    gives QLineEdit/QLabel, quoted for use inside a font-family: value."""
    name = _serif_family()
    return f"'{name}', Georgia, 'Times New Roman', serif"
