"""Mike's live presence — the same monogram drawn everywhere else (the tray,
the app icon, Home's header), animated. One identity, not a second creature
invented for the header: the letterform itself breathes, sharpens, and
signals — it never turns into a different shape to show a different state.

    idle        a slow breath in opacity — present, not demanding attention
    listening   full opacity, holds steady
    thinking    a quicker breath — working on it
    working     the same quicker breath
    speaking    breath synced faster, roughly to a speaking cadence
    needs you   full opacity, coloured — the one state that's allowed colour
    done/error  a brief solid colour, then back to idle

No blades, no spin, no glow filter — a flat stroke whose only variable is
how present it looks right now.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from ui.panel import monogram, style

_MOVING = {"listening", "thinking", "working", "responding", "speaking"}


class PresenceMark(QWidget):
    def __init__(self, diameter: int = 32, parent=None) -> None:
        super().__init__(parent)
        self._d = diameter
        self.setFixedSize(diameter, diameter)
        self._state = "idle"
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._glow = 0.7   # eased opacity, 0..1

    def set_state(self, state: str) -> None:
        if state == self._state:
            return
        self._state = state
        self._retime()
        self.update()

    def _retime(self) -> None:
        if not self.isVisible():
            self._timer.stop()
            return
        if self._state in _MOVING or self._state == "idle":
            self._timer.start(1000 // 24)
        else:
            # needs_user / done / error settle once, then hold.
            self._timer.start(1000 // 24)
            QTimer.singleShot(450, self._timer.stop)

    def showEvent(self, e):
        super().showEvent(e); self._retime()

    def hideEvent(self, e):
        super().hideEvent(e); self._timer.stop()

    def _target_glow(self) -> float:
        s = self._state
        if s == "listening":
            return 1.0
        if s == "thinking" or s == "working":
            return 0.55 + 0.45 * (0.5 + 0.5 * math.sin(self._t * 3.4))
        if s in ("responding", "speaking"):
            return 0.55 + 0.45 * (0.5 + 0.5 * math.sin(self._t * 5.4))
        if s == "needs_user":
            return 1.0
        if s in ("done", "error"):
            return 1.0
        return 0.5 + 0.28 * (0.5 + 0.5 * math.sin(self._t * 1.5))   # idle

    def _tick(self) -> None:
        self._t += 1 / 24
        self._glow += (self._target_glow() - self._glow) * 0.25
        self.update()

    def _colour(self) -> QColor:
        if self._state == "needs_user":
            return QColor(style.WARN)
        if self._state == "error":
            return QColor(style.STOP)
        if self._state == "done":
            return QColor(style.GOOD)
        return QColor(style.INK)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        colour = self._colour()
        colour.setAlphaF(max(0.0, min(1.0, self._glow)))
        monogram.draw_mark(p, float(self._d), colour)
