"""Mike's mark: a monogram, not a mascot.

One letterform, drawn once, used everywhere — the tray, the app icon, the
window, Home's header. No creature, no metaphor to maintain, no second
identity competing with it. Flat two-tone, sharp corners, no glow: legible
as a piece of software, not an illustration.

The M is a single continuous stroke (left upright, down to a shallow
midpoint, up, right upright) rather than four separate letter strokes —
it reads cleanly at 16px, where four thinner strokes would just blur
together.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from ui.panel import style

# Proportions of the M itself, in a 0-100 square — independent of whether
# it's drawn on a filled chip (icon) or bare on the panel (live mark).
_LEFT_X = 27.0
_RIGHT_X = 73.0
_TOP_Y = 32.0
_BOTTOM_Y = 68.0
_MID_Y = 57.0
_MID_X = 50.0


def stroke_path(size: float) -> QPainterPath:
    s = size / 100.0
    path = QPainterPath(QPointF(_LEFT_X * s, _BOTTOM_Y * s))
    path.lineTo(_LEFT_X * s, _TOP_Y * s)
    path.lineTo(_MID_X * s, _MID_Y * s)
    path.lineTo(_RIGHT_X * s, _TOP_Y * s)
    path.lineTo(_RIGHT_X * s, _BOTTOM_Y * s)
    return path


def draw_mark(p: QPainter, size: float, colour: QColor, weight: float | None = None) -> None:
    """The bare glyph — no chip, no fill. What the live panel and Home's
    header draw directly onto their own already-dark surface."""
    pen = QPen(colour)
    pen.setWidthF(weight if weight is not None else size * 0.082)
    pen.setCapStyle(Qt.SquareCap)
    pen.setJoinStyle(Qt.MiterJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(stroke_path(size))


def pixmap(size: int = 256, fg: str | None = None, bg: str | None = None, chip: bool = True) -> QPixmap:
    """A square pixmap. `chip=True` paints the rounded-square tile (for the
    tray/app icon, which needs a bounded shape); `chip=False` draws the bare
    stroke on a transparent field (for reuse inside an already-styled
    widget)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    if chip:
        chip_colour = QColor(bg or style.INK)
        radius = size * 0.22
        p.setPen(Qt.NoPen)
        p.setBrush(chip_colour)
        p.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)
        mark_colour = QColor(fg or style.GROUND)
    else:
        mark_colour = QColor(fg or style.INK)

    draw_mark(p, float(size), mark_colour)
    p.end()
    return pm


def icon(size: int = 256, fg: str | None = None, bg: str | None = None) -> QIcon:
    return QIcon(pixmap(size, fg, bg))


def app_icon() -> QIcon:
    """A multi-resolution icon for the window/Dock — flat, two-tone, the
    same tile at every size rather than a bitmap stretched to fit."""
    ic = QIcon()
    for s in (16, 32, 64, 128, 256, 512):
        ic.addPixmap(pixmap(s))
    return ic
