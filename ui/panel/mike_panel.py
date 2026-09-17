"""Mike's surface: a summoned presence, exactly as large as the moment needs.

Not a window you live in. At rest it is a single input line with a quiet mark
of presence beside it. Ask something and it grows downward — your line, Mike's
reply, and, when Mike is actually doing work, an inline ledger of what he is
doing and whether it is going well. When it needs you, it says so, clearly and
unmistakably. Then it recedes.

This class implements exactly the contract UIController already calls
(add_user_message, begin_mike_stream, add_action_card, set_state, the input /
conversation / confirm / activity sub-objects and their signals), so the whole
engine underneath — brain, tools, voice, safety — is untouched. The redesign
lives entirely in how Mike presents himself.
"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt, QObject, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QKeyEvent
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from ui.panel import markdown_lite, style
from ui.panel.mark import PresenceMark

STATE_WORD = {
    "idle": "", "listening": "Listening", "thinking": "Thinking",
    "working": "Working", "responding": "Responding", "speaking": "Speaking",
    "needs_user": "Needs you", "error": "Stopped", "done": "Done",
}


# ══ voice affordance ═══════════════════════════════════════

class _Voice(QWidget):
    clicked_voice = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(26, 26)
        self.setCursor(Qt.PointingHandCursor)
        self._state = "idle"

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def mousePressEvent(self, _e) -> None:
        self.clicked_voice.emit()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        listening = self._state in ("listening",)
        colour = style.qaccent() if listening else QColor(style.INK_MUTE)
        # stroke-only, matching _Attach's weight — a filled capsule read as a
        # heavier, bolder mark than the outlined document beside it, so the
        # pair looked mismatched rather than like one icon set.
        pen = QPen(colour)
        pen.setWidthF(1.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(10, 5, 6, 11, 3, 3)
        p.drawArc(7, 6, 12, 13, 200 * 16, 140 * 16)
        p.drawLine(13, 19, 13, 21)


# ══ attach — a real file, handed to a real tool ═════════════

class _Attach(QWidget):
    """A file picker, not an upload — nothing here talks to a server. Picking
    a file writes its path into the input line, in the open, so what Mike
    receives is exactly what you see: text he can act on with the read/write
    and vision tools he already has, not a hidden attachment channel."""

    picked = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(20, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Attach a file")

    def mousePressEvent(self, _e) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Attach a file to hand to Mike")
        if path:
            self.picked.emit(path)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(style.INK_MUTE))
        pen.setWidthF(1.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        # a page with a folded corner — a file, not an ambiguous squiggle
        body = QPainterPath()
        body.moveTo(6.5, 5.0)
        body.lineTo(11.5, 5.0)
        body.lineTo(14.5, 8.0)
        body.lineTo(14.5, 19.0)
        body.quadTo(14.5, 20.0, 13.5, 20.0)
        body.lineTo(7.5, 20.0)
        body.quadTo(6.5, 20.0, 6.5, 19.0)
        body.lineTo(6.5, 6.0)
        p.drawPath(body)
        fold = QPainterPath()
        fold.moveTo(11.5, 5.0)
        fold.lineTo(11.5, 7.0)
        fold.quadTo(11.5, 8.0, 12.5, 8.0)
        fold.lineTo(14.5, 8.0)
        p.drawPath(fold)


# ══ input bar — the anchor ═════════════════════════════════

class _Field(QLineEdit):
    def __init__(self, on_submit, parent=None) -> None:
        super().__init__(parent)
        self._on_submit = on_submit

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._on_submit()
            return
        super().keyPressEvent(e)


class _InputBar(QFrame):
    submitted = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("inputBar")
        row = QHBoxLayout(self)
        # right margin clear of the frame's own 15px border-radius — at 16
        # the hint label's corner still brushed the curve; needs real
        # headroom, not just >radius, since the label's own height eats
        # into the flat band a 15px-radius, ~35px-tall pill leaves.
        row.setContentsMargins(16, 11, 22, 11)
        row.setSpacing(10)

        self.attach = _Attach()
        self.attach.picked.connect(self._on_file_picked)
        row.addWidget(self.attach, 0, Qt.AlignVCenter)

        self.voice = _Voice()
        row.addWidget(self.voice, 0, Qt.AlignVCenter)

        self._field = _Field(self._emit)
        self._field.setPlaceholderText("Ask Mike, or hold to talk")
        self._field.setFont(style.voice(14))
        self._field.setFrame(False)
        self._field.setStyleSheet(
            f"QLineEdit{{background:transparent;border:none;color:{style.INK};"
            f"selection-background-color:{style.accent()};}}"
            f"QLineEdit::placeholder{{color:{style.INK_MUTE};}}"
        )
        row.addWidget(self._field, 1)

        self._hint = QLabel("⌘⇧Space")
        self._hint.setFont(style.label(10))
        self._hint.setStyleSheet(f"color:{style.INK_FAINT};background:transparent;")
        row.addWidget(self._hint, 0, Qt.AlignVCenter)

    def _emit(self) -> None:
        text = self._field.text().strip()
        if text:
            self._field.clear()
            self.submitted.emit(text)

    def _on_file_picked(self, path: str) -> None:
        current = self._field.text()
        mention = f"[{path}] "
        self._field.setText(mention + current if current else mention)
        self._field.setFocus()
        self._field.setCursorPosition(len(mention))

    def set_enabled(self, enabled: bool) -> None:
        self._field.setEnabled(enabled)
        self._field.setPlaceholderText(
            "Ask Mike, or hold to talk" if enabled else "Mike is working…")

    def focus(self) -> None:
        self._field.setFocus()

    def set_listening(self, on: bool) -> None:
        self._field.setPlaceholderText("Listening…" if on else "Ask Mike, or hold to talk")


# ══ streamed reply ═════════════════════════════════════════

class _Turn(QLabel):
    """A block of text — yours (quiet) or Mike's (primary)."""

    def __init__(self, text: str, who: str, parent=None) -> None:
        super().__init__(parent)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._who = who
        self._raw = text
        self._render()

    def _render(self) -> None:
        # Mike's speech is the hero: larger, warm-bright, generous line. Your
        # prompt is the quiet context that produced it — smaller, muted, marked
        # with a single accent tick. The contrast is the hierarchy; you scan
        # Mike's answers and the questions recede.
        if self._who == "mike":
            colour, size, lh, prefix = style.INK, 16, 164, ""
            # Mike's answers are the ones that carry real markdown — lists,
            # code, emphasis — so only this side pays for parsing it.
            body = markdown_lite.render(self._raw)
        else:
            colour, size, lh = style.INK_MUTE, 13, 150
            prefix = f'<span style="color:{style.accent()};">›</span>&nbsp;&nbsp;'
            body = escape(self._raw).replace(chr(10), "<br>")
        self.setTextFormat(Qt.RichText)
        # The conversation itself reads in serif — Mike's actual voice, and
        # yours; code spans inside a reply stay on their own mono family
        # (set directly by markdown_lite), which is the deliberate exception.
        self.setText(
            f'<div style="color:{colour};font-family:{style.serif_family()};'
            f'font-size:{size}px;line-height:{lh}%;letter-spacing:0.1px;">{prefix}'
            f'{body}</div>'
        )

    def append_text(self, chunk: str) -> None:
        self._raw += chunk
        self._render()

    def set_text(self, text: str) -> None:
        self._raw = text
        self._render()


# ══ activity ledger ════════════════════════════════════════

class _Ledger(QFrame):
    """What Mike is doing, as a short list with honest, living status marks.

    The step in flight isn't a static bullet — its mark breathes, so the panel
    reads as "Mike is doing something" rather than "a list that stopped
    updating." Completed steps settle to a quiet tick; a failure is a clear
    mark, not a colour the user has to decode. The pulse animates only while a
    step is actually running, and stops the moment the work is done.
    """

    _DONE = style.GOOD
    _FAILED = style.STOP

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ledger")
        col = QVBoxLayout(self)
        col.setContentsMargins(15, 13, 15, 13)
        col.setSpacing(0)
        self._body = QLabel()
        self._body.setWordWrap(True)
        col.addWidget(self._body)
        self._rows: list[tuple[str, str]] = []
        self._pulse = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._beat)

    def add_row(self, text: str) -> int:
        self._rows.append((text, "running"))
        self._sync_timer()
        self._render()
        return len(self._rows) - 1

    def set_status(self, index: int, status: str) -> None:
        if 0 <= index < len(self._rows):
            self._rows[index] = (self._rows[index][0], status)
            self._sync_timer()
            self._render()

    def _sync_timer(self) -> None:
        running = any(s == "running" for _, s in self._rows)
        if running and not self._timer.isActive():
            self._timer.start(1000 // 20)
        elif not running and self._timer.isActive():
            self._timer.stop()

    def _beat(self) -> None:
        import math
        self._pulse = 0.5 + 0.5 * math.sin(self._pulse_t())
        self._render()

    def _pulse_t(self) -> float:
        self._phase = getattr(self, "_phase", 0.0) + 0.16
        return self._phase * 3.0

    def _running_alpha(self) -> int:
        return int(150 + 105 * self._pulse)

    def _render(self) -> None:
        acc = style.qaccent()
        rows = []
        for text, status in self._rows:
            if status == "done":
                mark = f'<span style="color:{self._DONE};">✓</span>'
                tcol = style.INK_SOFT
            elif status == "failed":
                mark = f'<span style="color:{self._FAILED};">✕</span>'
                tcol = style.INK_SOFT
            else:
                a = self._running_alpha()
                mark = (f'<span style="color:rgba({acc.red()},{acc.green()},'
                        f'{acc.blue()},{a/255:.2f});">●</span>')
                tcol = style.INK
            rows.append(
                '<tr>'
                '<td style="font-size:11px;padding:3px 12px 3px 0;'
                'vertical-align:top;">' + mark + '</td>'
                f'<td style="color:{tcol};font-family:{style.ui_family()};'
                'font-size:13.5px;line-height:152%;padding:2px 0;">'
                + escape(text) + '</td></tr>'
            )
        self._body.setTextFormat(Qt.RichText)
        self._body.setText(
            '<table style="border-collapse:collapse;">' + "".join(rows) + '</table>')


class _ActionHandle:
    def __init__(self, ledger: _Ledger, index: int, text: str) -> None:
        self._ledger = ledger
        self._index = index
        self._label = _PlainText(text)

    def mark_done(self, success: bool = True) -> None:
        self._ledger.set_status(self._index, "done" if success else "failed")


class _PlainText:
    def __init__(self, text: str) -> None:
        self._t = text

    def text(self) -> str:
        return self._t


# ══ confirmation — a first-class, trustworthy moment ═══════

class _Confirm(QFrame):
    approved = Signal()
    denied = Signal()
    visibility_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("confirm")
        self.hide()

        # A callout, not an alert box: a coloured bar marks the edge instead
        # of a full outline running around the whole card — the same signal,
        # read as a flag rather than a warning dialog boxed in on all sides.
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._flag = QFrame()
        self._flag.setObjectName("confirmFlag")
        self._flag.setFixedWidth(4)
        outer.addWidget(self._flag)

        body_wrap = QWidget()
        body_wrap.setStyleSheet("background:transparent;")
        col = QVBoxLayout(body_wrap)
        col.setContentsMargins(16, 15, 17, 15)
        col.setSpacing(11)
        outer.addWidget(body_wrap, 1)

        head = QHBoxLayout(); head.setSpacing(9)
        self._dot = QLabel("●")
        self._dot.setStyleSheet(f"color:{style.WARN};background:transparent;font-size:9px;")
        head.addWidget(self._dot, 0, Qt.AlignVCenter)
        self._head = QLabel("MIKE WANTS TO")
        self._head.setFont(style.label(10))
        self._head.setStyleSheet(
            f"color:{style.WARN};background:transparent;letter-spacing:1.6px;")
        head.addWidget(self._head, 1, Qt.AlignVCenter)
        col.addLayout(head)

        self._body = QLabel()
        self._body.setWordWrap(True)
        self._body.setFont(style.voice(15))
        self._body.setStyleSheet(f"color:{style.INK};background:transparent;")
        col.addWidget(self._body)

        # a distinct consequence line — shown only when the action is
        # irreversible, so "you can't take this back" is impossible to miss.
        self._consequence = QLabel()
        self._consequence.setWordWrap(True)
        self._consequence.setFont(style.label(11, __import__("PySide6").QtGui.QFont.Weight.Normal))
        self._consequence.setStyleSheet(f"color:{style.STOP};background:transparent;")
        self._consequence.hide()
        col.addWidget(self._consequence)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self._deny = QPushButton("Don't")
        self._deny.setObjectName("deny")
        self._deny.setCursor(Qt.PointingHandCursor)
        self._deny.clicked.connect(self.denied.emit)
        buttons.addWidget(self._deny)
        self._allow = QPushButton("Go ahead")
        self._allow.setObjectName("allow")
        self._allow.setCursor(Qt.PointingHandCursor)
        self._allow.clicked.connect(self.approved.emit)
        buttons.addWidget(self._allow)
        col.addLayout(buttons)

    # keywords that make an action irreversible / weightier — used ONLY to
    # shape how clearly the panel warns, never to decide anything. The real
    # gate is in the engine; this just makes sure a delete never looks like a
    # casual amber button.
    _DESTRUCTIVE = ("delete", "remove", "erase", "overwrite", "permanent",
                    "can't be undone", "cannot be undone", "irreversible")
    _VERB = {"delete": "Delete", "remove": "Remove", "send": "Send",
             "email": "Send", "overwrite": "Overwrite", "move": "Move"}

    def ask(self, description: str) -> None:
        lower = description.lower()
        destructive = any(k in lower for k in self._DESTRUCTIVE)

        verb = "Go ahead"
        for key, label in self._VERB.items():
            if key in lower:
                verb = label
                break

        # the irreversibility clause moves to its own red line, so strip it
        # from the body rather than saying it twice.
        body = description
        for clause in ("This can't be undone.", "This cannot be undone.",
                       "This can't be undone", "This cannot be undone",
                       "This is permanent.", "This is permanent"):
            body = body.replace(clause, "").replace("  ", " ").strip(" —-.")
        if body and not body.endswith((".", "?", "!")):
            body += "."

        self._head.setText("MIKE WANTS TO" if verb != "Go ahead" else "MIKE NEEDS YOU")
        self._body.setText(body)
        self._allow.setText(verb)
        # destructive → the affirmative is red and deliberate, not inviting.
        self._allow.setObjectName("allow_danger" if destructive else "allow")
        self._allow.style().unpolish(self._allow); self._allow.style().polish(self._allow)

        if destructive:
            self._consequence.setText("This can't be undone.")
            self._consequence.show()
        else:
            self._consequence.hide()

        # a matching accent on the block's edge
        self._flag.setProperty("danger", destructive)
        self._flag.style().unpolish(self._flag); self._flag.style().polish(self._flag)

        self.show()
        self.visibility_changed.emit()

    def hide(self) -> None:  # noqa: A003 - matches the controller contract
        super().hide()
        self.visibility_changed.emit()


# ══ thin façades the controller connects signals to ═══════

class _ConversationFacade(QObject):
    suggestion_clicked = Signal(str)

    def __init__(self, scroll: QScrollArea) -> None:
        super().__init__()
        self._scroll = scroll

    def scroll_to_bottom(self) -> None:
        bar = self._scroll.verticalScrollBar()

        def _apply() -> None:
            # Deferred to the next event-loop tick so layout has settled
            # before reading maximum(). If the panel is torn down in that
            # gap — closing the window mid-stream, or quitting while a reply
            # is still arriving — the C++ QScrollBar is already gone by the
            # time this runs; shiboken6 raises RuntimeError on any access to
            # it rather than leaving a dangling pointer. Reproduced directly
            # via tests/test_lifecycle.py's window-disposal regression.
            import shiboken6
            if shiboken6.isValid(bar):
                bar.setValue(bar.maximum())

        QTimer.singleShot(0, _apply)


class _ActivityFacade(QObject):
    stop_requested = Signal()



# ══ the panel ══════════════════════════════════════════════

class MikePanel(QWidget):
    #: Emitted whenever Mike's state changes, so the window can give an
    #: ambient signal (a menu-bar notification) when something happens while
    #: the panel is hidden.
    state_changed = Signal(str)
    #: The "⋯" button asked for Home — Mike's own settings/memory/voice
    #: window, not a drawer bolted onto this floating panel.
    open_home_requested = Signal()
    #: A background setup check (Ollama reachable, model pulled) finished
    #: and found a real problem — carries the exact, actionable sentence
    #: brain.diagnostics already builds, e.g. "run `ollama pull qwen3.5:9b`".
    _setup_issue_found = Signal(str)

    def __init__(self, settings_hooks: dict | None = None) -> None:
        super().__init__()
        self._hooks = settings_hooks or {}
        self._state = "idle"
        self._stream: _Turn | None = None
        self._ledger: _Ledger | None = None
        self._thinking: QWidget | None = None
        self._build()
        self.set_state("idle")
        self._setup_issue_found.connect(self._show_setup_issue)
        self._check_setup_async()

    def _check_setup_async(self) -> None:
        """Whether Mike can actually talk to a brain right now — Ollama
        reachable, the model pulled — checked once, off the main thread, so
        a stranger's first launch tells them what to fix instead of their
        first message silently timing out against a backend that was never
        there. brain.diagnostics.check_brain() already does the real check
        and writes the human sentence; this just gets it off the UI thread,
        since the check itself makes a real network call.
        """
        import threading

        def _run() -> None:
            try:
                from brain.diagnostics import check_brain
                result = check_brain()
            except Exception:
                return
            if not result.get("reachable") or not result.get("model_pulled"):
                self._setup_issue_found.emit(result.get("detail", ""))

        threading.Thread(target=_run, daemon=True).start()

    def _show_setup_issue(self, detail: str) -> None:
        if not detail or self._stream is not None or self._ledger is not None:
            # A reply is already in progress — the user found out some
            # other way (a failed send) and _humanize_error covers that
            # path already. Don't yank the resting text out from under
            # something actually happening.
            return
        resting = getattr(self, "_resting", None)
        if resting is None:
            return
        resting.set_text(
            "Before we talk — Mike needs a couple of things set up first.\n\n"
            + detail
        )
        QTimer.singleShot(0, self._fit)

    # ── construction ──────────────────────────────────────
    SHADOW = 20   # room around the body for its drop shadow

    def _build(self) -> None:
        self.setAttribute(Qt.WA_StyledBackground, False)
        # translucent so only what the panel paints (shadow + body) shows; the
        # window behind it is translucent too, so the shadow composites over
        # the real desktop rather than a widget fill.
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        outer = QVBoxLayout(self)
        # margins leave room for the painted shadow so the panel lifts off the
        # desktop instead of sitting flat on it — lighter at the top edge
        # because the light comes from above.
        outer.setContentsMargins(self.SHADOW, self.SHADOW - 6, self.SHADOW, self.SHADOW)
        outer.setSpacing(0)

        # header: presence + state word, only as tall as it needs
        header = QWidget()
        hb = QHBoxLayout(header)
        hb.setContentsMargins(20, 15, 15, 9)
        hb.setSpacing(12)
        self.mark = PresenceMark(32)
        hb.addWidget(self.mark, 0, Qt.AlignVCenter)
        self._state_lbl = QLabel("")
        self._state_lbl.setFont(style.label(11))
        self._state_lbl.setStyleSheet(
            f"color:{style.INK_MUTE};background:transparent;letter-spacing:1.2px;")
        hb.addWidget(self._state_lbl, 1, Qt.AlignVCenter)
        self._stop = QPushButton("Stop")
        self._stop.setObjectName("stop")
        self._stop.setCursor(Qt.PointingHandCursor)
        self._stop.hide()
        self.activity = _ActivityFacade()
        self._stop.clicked.connect(self.activity.stop_requested.emit)
        hb.addWidget(self._stop, 0, Qt.AlignVCenter)

        self._menu_btn = QPushButton("⋯")
        self._menu_btn.setObjectName("menu")
        self._menu_btn.setCursor(Qt.PointingHandCursor)
        self._menu_btn.setFixedSize(28, 24)
        self._menu_btn.clicked.connect(self.open_home_requested.emit)
        hb.addWidget(self._menu_btn, 0, Qt.AlignVCenter)
        outer.addWidget(header)

        # stage: the scrollable conversation + activity. Height follows content
        # up to a cap, then scrolls -- so a short exchange is a short panel and
        # only a long one grows, which is what keeps Mike from ever being a big
        # empty canvas.
        self._scroll = QScrollArea()
        self._scroll.setObjectName("stage")
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setSizeAdjustPolicy(QScrollArea.AdjustToContents)
        stage = QWidget()
        stage.setStyleSheet("background:transparent;")
        self._stage = QVBoxLayout(stage)
        self._stage.setContentsMargins(18, 4, 18, 8)
        self._stage.setSpacing(14)
        self._stage.addStretch(1)
        self._scroll.setWidget(stage)
        outer.addWidget(self._scroll, 1)

        self.conversation = _ConversationFacade(self._scroll)

        # confirmation slot (inline, above the input)
        self.confirm = _Confirm()
        self.confirm.visibility_changed.connect(lambda: QTimer.singleShot(0, self._fit))
        wrap = QVBoxLayout()
        wrap.setContentsMargins(14, 0, 14, 6)
        wrap.addWidget(self.confirm)
        outer.addLayout(wrap)

        # input: the anchor, always present
        self.input = _InputBar()
        pad = QVBoxLayout()
        pad.setContentsMargins(14, 4, 14, 14)
        pad.addWidget(self.input)
        outer.addLayout(pad)

        self.setStyleSheet(_build_stylesheet())
        self._show_resting()

    def restyle(self) -> None:
        """Re-apply styles so a changed accent, or a changed theme, flows
        through the whole panel live. The chrome is QSS, so re-setting the
        stylesheet is enough for that; the mark and mic icon read colour
        fresh on every paint. What isn't automatic is text already baked
        into rich-text HTML — every turn on the stage rendered its colours
        into a string the moment it appeared, so each one is asked to render
        itself again against whatever the palette now is."""
        self.setStyleSheet(_build_stylesheet())
        self.mark.update()
        self.input.voice.update()
        for i in range(self._stage.count()):
            w = self._stage.itemAt(i).widget()
            if w is not None and hasattr(w, "_render"):
                w._render()
        self.update()

    # ── resting composition ───────────────────────────────
    _INTRO = (
        "I'm Mike. I live on this Mac — not in a browser tab — and I stay here "
        "in the background. I can read and write files, run commands, use your "
        "browser and see your screen when you ask; anything that changes "
        "something, I check with you first. Nothing leaves this machine.\n\n"
        "Ask me anything below, or press ⌘⇧Space to talk from anywhere."
    )

    def _show_resting(self) -> None:
        from config import preferences

        first_run = not bool(preferences.get("onboarding_complete", False))
        text = self._INTRO if first_run else self._greeting()
        self._resting = _Turn(text, "mike")
        self._resting.setStyleSheet("padding-top:2px;")
        self._insert(self._resting)
        if first_run:
            preferences.set_value("onboarding_complete", True)

    def _greeting(self) -> str:
        from datetime import datetime
        h = datetime.now().hour
        part = ("Good morning." if 5 <= h < 12 else "Good afternoon."
                if 12 <= h < 17 else "Good evening." if 17 <= h < 22 else "Still here.")
        return f"{part}  Ask me anything, or press ⌘⇧Space to talk."

    def _drop_resting(self) -> None:
        r = getattr(self, "_resting", None)
        if r is not None:
            r.hide()
            self._stage.removeWidget(r)
            r.deleteLater()
            self._resting = None

    # ── sizing: the panel is as tall as its content, up to a cap ──────
    CAP_HEIGHT = 520
    HEADER_H = 52
    INPUT_H = 66

    STAGE_H_MARGIN = 36   # 18 left + 18 right
    SCROLLBAR_ALLOW = 12

    def _content_height(self) -> int:
        """The real height of the stage content at the panel's actual width.

        A word-wrapping QLabel reports a sizeHint that assumes a much narrower
        line than it will actually get, so summing sizeHints over-provisions
        the panel and leaves a dead band above the input -- the exact empty
        space the design must not have. Measuring each row with
        heightForWidth() at the true content width gives the height the text
        will really occupy.
        """
        stage = self._scroll.widget()
        if stage is None:
            return 0
        lay = stage.layout()
        margins = lay.contentsMargins()
        panel_w = self.width() if self.width() > 100 else 620
        width = panel_w - 2 * self.SHADOW - self.STAGE_H_MARGIN - self.SCROLLBAR_ALLOW
        total = margins.top() + margins.bottom()
        counted = 0
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if w is None:
                continue
            if w.hasHeightForWidth():
                h = w.heightForWidth(width)
            else:
                h = w.sizeHint().height()
            total += max(0, h)
            counted += 1
        total += lay.spacing() * max(0, counted - 1)
        return total

    def desired_height(self) -> int:
        conf = 0
        if self.confirm.isVisible():
            conf = self.confirm.sizeHint().height() + 12
        chrome = (self.SHADOW - 6) + self.SHADOW   # top + bottom shadow room
        stage_room = self.CAP_HEIGHT - self.HEADER_H - self.INPUT_H - conf - chrome
        content = self._content_height()
        return (chrome + self.HEADER_H + min(content, max(56, stage_room))
                + conf + self.INPUT_H)

    def _fit(self) -> None:
        """Ask the top-level window to match the content height.

        Reached two ways: deferred (QTimer.singleShot(0, self._fit), which
        PySide6 already skips automatically if this panel is gone by then)
        and synchronously from paintEvent, which has no such protection —
        Qt can still be mid-repaint on a widget whose top-level window has
        started tearing down (window.deleteLater() cascades through children
        in an order Qt controls, not this code). self.window() walking up
        into that ancestor is what actually raised "already deleted";
        nothing here is worth doing once that's true.
        """
        import shiboken6
        if not shiboken6.isValid(self):
            return
        try:
            win = self.window()
            if win is not None and win is not self and shiboken6.isValid(win):
                h = self.desired_height()
                win.setFixedHeight(h)
        except RuntimeError:
            pass

    # ── column helpers ────────────────────────────────────
    def _insert(self, widget: QWidget) -> None:
        self._stage.insertWidget(self._stage.count() - 1, widget)
        self.conversation.scroll_to_bottom()
        QTimer.singleShot(0, self._fit)

    # ── controller contract ───────────────────────────────
    def add_user_message(self, text: str) -> None:
        self._drop_resting()
        self._insert(_Turn(text, "you"))
        self._ledger = None

    def begin_mike_stream(self):
        self._drop_resting()
        self._stream = _Turn("", "mike")
        self._insert(self._stream)
        return self._stream

    def add_mike_message(self, text: str) -> None:
        self._drop_resting()
        self._insert(_Turn(text, "mike"))

    def add_action_card(self, text: str):
        self._drop_resting()
        if self._ledger is None:
            self._ledger = _Ledger()
            self._insert(self._ledger)
        index = self._ledger.add_row(text)
        self.set_state("working")
        return _ActionHandle(self._ledger, index, text)

    def show_thinking(self) -> None:
        self.hide_thinking()
        self._drop_resting()
        self._thinking = _Turn("Thinking…", "mike")
        self._thinking.setStyleSheet(f"color:{style.INK_MUTE};")
        self._insert(self._thinking)

    def hide_thinking(self) -> None:
        if self._thinking is not None:
            self._thinking.hide()
            self._stage.removeWidget(self._thinking)
            self._thinking.deleteLater()
            self._thinking = None

    def update_thinking_elapsed(self, seconds: float) -> None:
        """A tool call that's all structured output — no prose, no partial
        file content — gives the model nothing to stream, so a genuinely
        slow local turn (a few minutes, writing a whole file in one call) and
        a stuck one look identical: a static "Thinking…" for as long as
        either lasts. Below ~6s this would just flicker on ordinary turns, so
        it only kicks in once a wait is actually long enough to look wrong."""
        if self._thinking is None or seconds < 6:
            return
        self._thinking.set_text(f"Thinking… still working ({int(seconds)}s)")

    def set_state(self, state: str) -> None:
        self._state = state
        self.mark.set_state(state)
        self.input.voice.set_state(state)
        self._state_lbl.setText(STATE_WORD.get(state, "").upper())
        self._stop.setVisible(state in ("thinking", "working", "responding", "speaking"))
        self.input.set_listening(state == "listening")
        self.state_changed.emit(state)

    def state(self) -> str:
        return self._state

    def window(self):  # noqa: A003
        return super().window()

    def clear(self) -> None:
        while self._stage.count() > 1:
            item = self._stage.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._resting = None
        self._stream = None
        self._ledger = None
        self._show_resting()
        self.set_state("idle")

    # ── the floating, warm-dark material ──────────────────
    def paintEvent(self, _e) -> None:
        from PySide6.QtGui import QLinearGradient, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        m = self.SHADOW
        radius = 18.0
        bx, by = m, m - 6
        bw, bh = self.width() - 2 * m, self.height() - (m - 6) - m

        # soft drop shadow — several expanding rounded rects, fading out and
        # offset downward, an inexpensive blur that makes the panel float.
        for i in range(m, 0, -2):
            a = int(4 + 40 * (1 - i / m) ** 2.2)
            sh = QPainterPath()
            sh.addRoundedRect(bx - i, by - i + 5, bw + 2 * i, bh + 2 * i,
                              radius + i, radius + i)
            p.fillPath(sh, QColor(0, 0, 0, a))

        body = QPainterPath()
        body.addRoundedRect(bx, by, bw, bh, radius, radius)

        # lit from above: a barely-there vertical gradient, top a touch lighter
        grad = QLinearGradient(0, by, 0, by + bh)
        top = QColor(style.GROUND_RAISED)
        grad.setColorAt(0.0, top)
        grad.setColorAt(0.16, QColor(style.GROUND))
        grad.setColorAt(1.0, QColor(style.GROUND_SUNK))
        p.fillPath(body, grad)

        # a 1px highlight along the very top edge — the lit rim
        p.setClipPath(body)
        hi = QPen(QColor(255, 255, 255, 16)); hi.setWidthF(1.2)
        p.setPen(hi); p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(bx + 0.6, by + 0.6, bw - 1.2, bh - 1.2, radius, radius)
        p.setClipping(False)

        # the outer hairline, keeping the edge crisp against any desktop
        border = QPen(QColor(style.HAIRLINE)); border.setWidthF(1.0)
        p.setPen(border); p.setBrush(Qt.NoBrush)
        p.drawPath(body)


def _build_stylesheet() -> str:
    return f"""
QScrollArea#stage, QScrollArea#settings {{ background: transparent; border: none; }}
QPushButton#menu {{
    background: transparent; color: {style.INK_MUTE};
    border: none; font-size: 16px; padding: 0 2px;
}}
QPushButton#menu:hover {{ color: {style.INK}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{
    background: {style.INK_FAINT}; border-radius: 4px; min-height: 28px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}

QFrame#inputBar {{
    background: {style.GROUND_RAISED};
    border: 1px solid rgba(255,255,255,18);
    border-radius: 15px;
}}
QFrame#ledger {{
    background: {style.GROUND_SUNK};
    border: none;
    border-radius: 14px;
}}
QFrame#confirm {{
    background: {style.GROUND_RAISED};
    border: none;
    border-radius: 14px;
}}
QFrame#confirmFlag {{
    background: {style.WARN};
    border-top-left-radius: 14px;
    border-bottom-left-radius: 14px;
}}
QFrame#confirmFlag[danger="true"] {{
    background: {style.STOP};
}}
QPushButton#allow_danger {{
    background: transparent; color: {style.STOP};
    border: 1px solid {style.STOP}; border-radius: 9px;
    padding: 7px 18px; font-size: 13px; font-weight: 600;
}}
QPushButton#allow_danger:hover {{
    background: {style.STOP}; color: {style.contrast_on(style.STOP)};
}}
QPushButton#stop {{
    background: transparent; color: {style.INK_MUTE};
    border: 1px solid rgba(255,255,255,18); border-radius: 9px;
    padding: 4px 12px; font-size: 11px;
}}
QPushButton#stop:hover {{ color: {style.STOP}; border-color: {style.STOP}; }}
QPushButton#allow {{
    background: {style.accent()}; color: {style.contrast_on(style.accent())};
    border: none; border-radius: 9px; padding: 7px 18px;
    font-size: 13px; font-weight: 600;
}}
QPushButton#deny {{
    background: transparent; color: {style.INK_SOFT};
    border: 1px solid rgba(255,255,255,18); border-radius: 9px;
    padding: 7px 16px; font-size: 13px;
}}
QPushButton#deny:hover {{ color: {style.INK}; border-color: {style.INK_MUTE}; }}
"""
