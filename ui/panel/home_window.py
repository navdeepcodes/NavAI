"""Home — the one place everything about Mike is set, not summoned.

The floating panel is a moment: ask, get an answer, it recedes. Some things
don't belong in a moment — your voice, your colour, what Mike remembers,
whether he's allowed to keep talking to you. Those live here, in an
ordinary window with an ordinary title bar, because a real window is the
honest shape for something you come back to and leave open, not a popover
bolted onto a command palette.

Real controls only: every toggle here calls the same hook the old inline
settings drawer called (UIController.set_voice_enabled /
set_wake_word_enabled), and the memory list reads and deletes from the same
SQLite table the model itself reads from. Nothing here is a mockup of a
setting Mike doesn't actually have.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from ui.panel import monogram, style


class Toggle(QWidget):
    """An on/off switch — the control the inline drawer never had, for the
    two settings (voice, wake word) that were real the whole time."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._checked = checked
        self.setFixedSize(40, 24)
        self.setCursor(Qt.PointingHandCursor)

    def is_checked(self) -> bool:
        return self._checked

    def set_checked(self, on: bool, *, silent: bool = False) -> None:
        if on == self._checked:
            return
        self._checked = on
        self.update()
        if not silent:
            self.toggled.emit(on)

    def mousePressEvent(self, _e) -> None:
        self.set_checked(not self._checked)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        track = QColor(style.accent()) if self._checked else QColor(style.HAIRLINE)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(0, 3, 40, 18, 9, 9)
        knob_x = 20.5 if self._checked else 2.5
        knob_colour = QColor(style.contrast_on(style.accent())) if self._checked else QColor(style.INK_SOFT)
        p.setBrush(knob_colour)
        p.drawEllipse(int(knob_x), 4, 16, 16)


class _Swatch(QPushButton):
    def __init__(self, name: str, colour: str, on_pick) -> None:
        super().__init__()
        self._name = name
        self.setFixedSize(26, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(name.capitalize())
        self.setStyleSheet("background:transparent;border:none;")
        self._colour = colour
        self._selected = False
        self.clicked.connect(lambda: on_pick(name))

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._colour))
        p.drawEllipse(5, 5, 16, 16)
        if self._selected:
            from PySide6.QtGui import QPen
            pen = QPen(QColor(style.INK))
            pen.setWidthF(1.6)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(2, 2, 22, 22)


class _MemoryRow(QFrame):
    forgotten = Signal(int)

    def __init__(self, memory: dict, parent=None) -> None:
        super().__init__(parent)
        self._id = memory.get("id")
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 9, 0, 9)
        col.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(10)
        text = QLabel(self._trim(str(memory.get("content", ""))))
        text.setWordWrap(True)
        text.setFont(style.voice(13))
        text.setStyleSheet(f"color:{style.INK_SOFT};background:transparent;")
        top.addWidget(text, 1)

        forget = QPushButton("Forget")
        forget.setStyleSheet(_linklike_css())
        forget.setCursor(Qt.PointingHandCursor)
        forget.clicked.connect(lambda: self.forgotten.emit(self._id))
        top.addWidget(forget, 0, Qt.AlignTop)
        col.addLayout(top)

        when = _relative_time(memory.get("updated_at") or memory.get("created_at") or 0)
        if when:
            when_lbl = QLabel(when)
            when_lbl.setFont(style.voice(11))
            when_lbl.setStyleSheet(f"color:{style.INK_FAINT}; background:transparent;")
            col.addWidget(when_lbl)

        self.setStyleSheet(f"QFrame {{ border-bottom: 1px solid {style.HAIRLINE}; }}")

    @staticmethod
    def _trim(text: str, limit: int = 140) -> str:
        text = " ".join(text.split())
        return text if len(text) <= limit else text[: limit - 1] + "…"


def _relative_time(ts: float) -> str:
    """'Learned Sep 16' rather than a raw timestamp — matches the honesty
    rule everywhere else in this window: no field dump, a sentence a person
    would actually say."""
    if not ts:
        return ""
    import datetime as _dt
    import time as _time

    delta = _time.time() - ts
    if delta < 60:
        return "Learned just now"
    if delta < 3600:
        minutes = int(delta // 60)
        return f"Learned {minutes} minute{'s' if minutes != 1 else ''} ago"
    if delta < 86400:
        hours = int(delta // 3600)
        return f"Learned {hours} hour{'s' if hours != 1 else ''} ago"
    if delta < 86400 * 7:
        days = int(delta // 86400)
        return f"Learned {days} day{'s' if days != 1 else ''} ago"
    return "Learned " + _dt.datetime.fromtimestamp(ts).strftime("%b %-d")


_CATEGORY_LABELS = {
    "preference": "PREFERENCES",
    "person": "PEOPLE",
    "project": "PROJECTS",
    "location": "PLACES",
    "workflow": "WORKFLOW",
    "fact": "OTHER",
}


class HomeWindow(QWidget):
    """A real, ordinary top-level window — Mike's control center."""

    def __init__(self, hooks: dict | None = None, parent=None) -> None:
        super().__init__(parent, Qt.Window)
        self._hooks = hooks or {}
        self.setWindowTitle("Mike")
        self.setWindowIcon(monogram.app_icon())
        self.resize(440, 660)
        self.setMinimumSize(380, 460)
        self.setStyleSheet(_stylesheet())
        self._build()

    def rebuild(self) -> None:
        """Called when the theme flips — every colour in this window is
        baked into a stylesheet string or rich text at construction time,
        so the honest way to re-theme it is to throw the content away and
        build it again against the now-current palette, rather than chase
        every label individually."""
        old = self.layout()
        if old is not None:
            while old.count():
                item = old.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()
            # A widget can't be handed a second top-level layout while it
            # still owns one — parking the old layout on a throwaway widget
            # detaches it from self so _build() can install a fresh one.
            QWidget().setLayout(old)
        self.setStyleSheet(_stylesheet())
        self._build()

    # ── construction ──────────────────────────────────────
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._header())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background:transparent; border:none;")

        body = QWidget()
        body.setStyleSheet("background:transparent;")
        self._col = QVBoxLayout(body)
        self._col.setContentsMargins(28, 4, 28, 28)
        self._col.setSpacing(0)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self._build_sections()

    def _header(self) -> QWidget:
        head = QWidget()
        head.setStyleSheet(f"background:{style.GROUND_RAISED}; border-bottom:1px solid {style.HAIRLINE};")
        row = QHBoxLayout(head)
        row.setContentsMargins(26, 22, 26, 20)
        row.setSpacing(14)

        self._mark_lbl = QLabel()
        self._mark_lbl.setPixmap(monogram.pixmap(40))
        row.addWidget(self._mark_lbl, 0, Qt.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(2)
        title = QLabel("Mike")
        title.setFont(style.label(18))
        title.setStyleSheet(f"color:{style.INK}; background:transparent;")
        col.addWidget(title)
        sub = QLabel("Local-first. Always on this Mac.")
        sub.setFont(style.label(11, QFont.Weight.Normal))
        sub.setStyleSheet(f"color:{style.INK_MUTE}; background:transparent;")
        col.addWidget(sub)
        row.addLayout(col, 1)
        return head

    def _build_sections(self) -> None:
        self._section_title("APPEARANCE")
        self._appearance_row()
        self._divider()

        self._section_title("VOICE")
        self._voice_rows()
        self._divider()

        self._section_title("MODEL")
        self._body_text(self._model_line())
        self._divider()

        self._section_title("MEMORY")
        self._memory_section()
        self._divider()

        self._section_title("PRIVACY")
        self._body_text(
            "Everything Mike does stays on this Mac. No account, no cloud, "
            "nothing sent anywhere."
        )
        self._col.addStretch(1)

    # ── layout helpers ─────────────────────────────────────
    def _section_title(self, text: str) -> None:
        self._col.addSpacing(22)
        lbl = QLabel(text)
        lbl.setFont(style.label(10))
        lbl.setStyleSheet(f"color:{style.INK_FAINT}; letter-spacing:1.5px; background:transparent;")
        self._col.addWidget(lbl)
        self._col.addSpacing(10)

    def _divider(self) -> None:
        pass  # section spacing alone carries the separation; see module note

    def _body_text(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setFont(style.voice(13))
        lbl.setStyleSheet(f"color:{style.INK_SOFT}; background:transparent;")
        self._col.addWidget(lbl)
        return lbl

    # ── appearance ─────────────────────────────────────────
    def _appearance_row(self) -> None:
        self._mini_label("Theme")
        self._col.addSpacing(6)
        self._theme_row()
        self._col.addSpacing(16)

        self._mini_label("Accent")
        self._col.addSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)
        current = self._current_accent_name()
        self._swatches: list[_Swatch] = []
        for name, colour in style.accent_presets().items():
            sw = _Swatch(name, colour, self._pick_accent)
            sw.set_selected(name == current)
            self._swatches.append(sw)
            row.addWidget(sw)
        row.addStretch(1)
        holder = QWidget()
        holder.setStyleSheet("background:transparent;")
        holder.setLayout(row)
        self._col.addWidget(holder)

    def _mini_label(self, text: str) -> None:
        lbl = QLabel(text)
        lbl.setFont(style.voice(12))
        lbl.setStyleSheet(f"color:{style.INK_MUTE}; background:transparent;")
        self._col.addWidget(lbl)

    def _theme_row(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        current = style.theme_preference()
        self._theme_buttons: list[QPushButton] = []
        for key, label in (("system", "System"), ("light", "Light"), ("dark", "Dark")):
            btn = QPushButton(label)
            btn.setCursor(Qt.PointingHandCursor)
            # Styled directly on the button rather than via an #objectName
            # rule in the window's stylesheet: a QPushButton several
            # "background:transparent"-styled wrapper widgets deep does not
            # reliably pick up an ancestor stylesheet's ID-selector rules in
            # Qt — confirmed by hand, not a guess — so a control that has to
            # look filled-in (unlike the plain labels around it) gets its
            # own complete, self-sufficient stylesheet instead.
            btn.setStyleSheet(_theme_button_css(key == current))
            btn.clicked.connect(lambda _=False, k=key: self._pick_theme(k))
            self._theme_buttons.append(btn)
            row.addWidget(btn)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        self._col.addWidget(holder)

    def _pick_theme(self, preference: str) -> None:
        style.set_theme(preference)
        cb = self._hooks.get("on_theme_changed")
        if cb:
            cb()
        else:
            self.rebuild()

    def _current_accent_name(self) -> str:
        try:
            from config import preferences
            return str(preferences.get("accent", "mono") or "mono").lower()
        except Exception:
            return "mono"

    def _pick_accent(self, name: str) -> None:
        try:
            from config import preferences
            preferences.set_value("accent", name)
        except Exception:
            pass
        for sw in self._swatches:
            sw.set_selected(sw._name == name)
        cb = self._hooks.get("on_accent_changed")
        if cb:
            cb()

    # ── voice ──────────────────────────────────────────────
    def _voice_rows(self) -> None:
        from config import preferences

        self._body_text(self._voice_line())
        self._col.addSpacing(10)

        self._col.addWidget(self._toggle_row(
            "Voice replies", "voice_enabled",
            bool(preferences.get("voice_enabled", True)),
            self._hooks.get("on_voice_toggle"),
        ))
        self._col.addSpacing(6)
        self._col.addWidget(self._toggle_row(
            "Wake word", "wake_word_enabled",
            bool(preferences.get("wake_word_enabled", True)),
            self._hooks.get("on_wake_toggle"),
        ))

    def _toggle_row(self, label: str, pref_key: str, initial: bool, hook) -> QWidget:
        holder = QWidget()
        holder.setStyleSheet("background:transparent;")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(label)
        lbl.setFont(style.voice(13))
        lbl.setStyleSheet(f"color:{style.INK}; background:transparent;")
        row.addWidget(lbl, 1)
        tog = Toggle(initial)

        def on_toggled(on: bool) -> None:
            try:
                from config import preferences
                preferences.set_value(pref_key, on)
            except Exception:
                pass
            if hook:
                hook(on)

        tog.toggled.connect(on_toggled)
        row.addWidget(tog, 0, Qt.AlignRight)
        return holder

    def _voice_line(self) -> str:
        try:
            from config import preferences
            p = str(preferences.get("voice_provider", "native")).lower()
            if p == "qwen":
                speaker = str(preferences.get("voice_qwen_speaker", "Ryan"))
                return f"{speaker} — a natural neural voice, running locally."
        except Exception:
            pass
        return "Samantha — the built-in system voice. Always available."

    def _model_line(self) -> str:
        try:
            from config.ollama import OLLAMA_CHAT_MODEL
            return f"Recommended for this Mac. Running {OLLAMA_CHAT_MODEL}, entirely on-device."
        except Exception:
            return "Running a local model, entirely on-device."

    # ── memory ─────────────────────────────────────────────
    def _memory_section(self) -> None:
        top = QHBoxLayout()
        self._memory_count_lbl = QLabel("")
        self._memory_count_lbl.setWordWrap(True)
        self._memory_count_lbl.setFont(style.voice(13))
        self._memory_count_lbl.setStyleSheet(f"color:{style.INK_SOFT}; background:transparent;")
        top.addWidget(self._memory_count_lbl, 1)
        forget_all = QPushButton("Forget all")
        forget_all.setStyleSheet(_linklike_css())
        forget_all.setCursor(Qt.PointingHandCursor)
        forget_all.clicked.connect(self._forget_all)
        top.addWidget(forget_all, 0)
        top_holder = QWidget()
        top_holder.setStyleSheet("background:transparent;")
        top_holder.setLayout(top)
        self._col.addWidget(top_holder)
        self._col.addSpacing(4)

        self._memory_list_holder = QVBoxLayout()
        self._memory_list_holder.setSpacing(0)
        list_widget = QWidget()
        list_widget.setStyleSheet("background:transparent;")
        list_widget.setLayout(self._memory_list_holder)
        self._col.addWidget(list_widget)

        self._reload_memory()

    def _reload_memory(self) -> None:
        while self._memory_list_holder.count():
            item = self._memory_list_holder.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        try:
            from brain import memory_store
            memories = memory_store.all_memories(limit=50)
        except Exception:
            memories = []

        if not memories:
            self._memory_count_lbl.setText("Nothing kept yet. Mike remembers only what's worth keeping.")
            return

        self._memory_count_lbl.setText(
            f"{len(memories)} thing{'s' if len(memories) != 1 else ''} kept."
        )

        # Grouped by category rather than one flat list — the taxonomy
        # already exists in memory_store.VALID_CATEGORIES and is, per the
        # product blueprint, "the exact shape a Memory UI needs and doesn't
        # require inventing anything." Groups keep the newest-first order
        # within themselves; only categories that actually have something
        # in them get a header.
        by_category: dict[str, list[dict]] = {}
        for m in memories[:40]:
            by_category.setdefault(m.get("category", "fact"), []).append(m)

        first = True
        for key, label in _CATEGORY_LABELS.items():
            group = by_category.pop(key, None)
            if not group:
                continue
            self._memory_category_header(label, first)
            first = False
            for m in group:
                row = _MemoryRow(m)
                row.forgotten.connect(self._forget_one)
                self._memory_list_holder.addWidget(row)
        # Any category not in the known taxonomy (shouldn't happen — remember()
        # rejects unknown ones — but a flat list must never silently drop rows).
        for key, group in by_category.items():
            self._memory_category_header(key.upper(), first)
            first = False
            for m in group:
                row = _MemoryRow(m)
                row.forgotten.connect(self._forget_one)
                self._memory_list_holder.addWidget(row)

    def _memory_category_header(self, label: str, first: bool) -> None:
        if not first:
            spacer = QLabel("")
            spacer.setFixedHeight(10)
            spacer.setStyleSheet("background:transparent;")
            self._memory_list_holder.addWidget(spacer)
        lbl = QLabel(label)
        lbl.setFont(style.label(9))
        lbl.setStyleSheet(f"color:{style.INK_FAINT}; letter-spacing:1.2px; background:transparent;")
        self._memory_list_holder.addWidget(lbl)

    def _forget_one(self, memory_id: int) -> None:
        try:
            from brain import memory_store
            memory_store.forget(memory_id=memory_id)
        except Exception:
            pass
        self._reload_memory()

    def _forget_all(self) -> None:
        try:
            from brain import memory_store
            memory_store.forget(query="everything")
        except Exception:
            pass
        self._reload_memory()

    # ── lifecycle ──────────────────────────────────────────
    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._reload_memory()

    def refresh_accent(self) -> None:
        # The mark itself is fixed monochrome — the brand, not a canvas for
        # personalisation — everything else that reads the accent is a
        # custom-painted widget (Toggle) that just needs asking to repaint.
        self.update()


def _stylesheet() -> str:
    return f"""
    QWidget {{ background: {style.GROUND}; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 2px; }}
    QScrollBar::handle:vertical {{
        background: {style.INK_FAINT}; border-radius: 4px; min-height: 28px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


def _linklike_css() -> str:
    # Set directly on each button rather than via #objectName — see the
    # note in _theme_row about ID-selector rules not reliably reaching
    # through nested "background:transparent" wrapper widgets.
    return f"""
    QPushButton {{
        background: transparent; color: {style.INK_MUTE};
        border: none; font-size: 12.5px; padding: 2px 4px;
    }}
    QPushButton:hover {{ color: {style.STOP}; }}
    """


def _theme_button_css(selected: bool) -> str:
    if selected:
        return f"""
        QPushButton {{
            background: {style.INK}; color: {style.contrast_on(style.INK)};
            border: 1px solid {style.INK}; border-radius: 7px;
            padding: 5px 14px; font-size: 12.5px; font-weight: 600;
        }}
        """
    return f"""
    QPushButton {{
        background: transparent; color: {style.INK_SOFT};
        border: 1px solid {style.HAIRLINE}; border-radius: 7px;
        padding: 5px 14px; font-size: 12.5px;
    }}
    QPushButton:hover {{ color: {style.INK}; border-color: {style.INK_MUTE}; }}
    """
