"""A stranger's first launch with no Ollama, or the model not pulled yet.

brain/diagnostics.py already builds the right, specific sentence for this
("Ollama doesn't seem to be running...", "...isn't pulled yet, run `ollama
pull X`") but it only ever ran reactively, after a first message failed —
so a stranger's actual first experience was: type something, wait out a
timeout, then get told what to fix. This pins the earlier, cheaper version:
Mike checks once, off the main thread, right at launch, and says so on the
resting page before the user has typed anything at all.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests import _isolate  # noqa: F401


def _panel():
    from PySide6.QtWidgets import QApplication

    from ui.panel.mike_panel import MikePanel

    QApplication.instance() or QApplication(sys.argv)
    return MikePanel({})


def _pump(app, seconds: float = 2.0) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)


def test_an_unreachable_brain_replaces_the_resting_text(monkeypatch):
    from PySide6.QtWidgets import QApplication

    import brain.diagnostics as diagnostics

    monkeypatch.setattr(diagnostics, "check_brain", lambda: {
        "reachable": False, "model_pulled": False,
        "detail": "Ollama doesn't seem to be running. Open it, or run "
                   "`ollama serve` in a terminal, then try again.",
    })

    panel = _panel()
    _pump(QApplication.instance())

    assert "ollama serve" in panel._resting._raw, (
        "the resting page must show the specific fix, not stay on the "
        "generic greeting, when Mike can't actually reach a brain"
    )


def test_a_healthy_brain_leaves_the_greeting_alone():
    from PySide6.QtWidgets import QApplication

    import brain.diagnostics as diagnostics

    original_text = None

    def _healthy():
        return {"reachable": True, "model_pulled": True, "detail": ""}

    import pytest
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(diagnostics, "check_brain", _healthy)
    try:
        panel = _panel()
        original_text = panel._resting._raw
        _pump(QApplication.instance())
        assert panel._resting._raw == original_text, (
            "a working brain must never touch the resting text"
        )
    finally:
        monkeypatch.undo()


def test_a_setup_problem_never_interrupts_an_answer_already_in_progress(monkeypatch):
    """The check runs in the background and can land at any time — including
    after the user has already started talking to Mike. It must never yank
    a real reply out from under them."""
    from PySide6.QtWidgets import QApplication

    import brain.diagnostics as diagnostics

    monkeypatch.setattr(diagnostics, "check_brain", lambda: {
        "reachable": False, "model_pulled": False,
        "detail": "run `ollama pull qwen3.5:9b`",
    })

    panel = _panel()
    panel._drop_resting()
    panel.add_user_message("hello")
    panel.begin_mike_stream()
    panel._stream.append_text("Hi there")

    # Fire the signal directly rather than waiting on the real thread — the
    # race being pinned is "signal arrives late", not "thread is slow".
    panel._setup_issue_found.emit("run `ollama pull qwen3.5:9b`")
    _pump(QApplication.instance(), seconds=0.3)

    assert panel._stream._raw == "Hi there", (
        "a background setup check must never overwrite a reply in progress"
    )


if __name__ == "__main__":
    import pytest as _pytest

    raise SystemExit(_pytest.main([__file__, "-v"]))
