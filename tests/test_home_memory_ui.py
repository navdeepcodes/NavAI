"""The Memory room: HomeWindow's memory section, against the real store.

Mike's memory engine (brain/memory_store.py) has been real and wired to the
model for a long time — remember/recall/forget all work. What was missing,
per the product blueprint, was a person being able to see what Mike knows
without going through a database. This file exists so that room doesn't
regress silently: it drives the real HomeWindow widget against the real
(test-isolated) SQLite store, not a mock of either.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests import _isolate  # noqa: F401


def _window():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    from ui.panel.home_window import HomeWindow

    return HomeWindow({})


def test_the_empty_state_is_honest_not_a_blank_list():
    from brain import memory_store

    memory_store.forget(query="everything")
    window = _window()
    assert "Nothing kept yet" in window._memory_count_lbl.text()
    assert window._memory_list_holder.count() == 0


def test_remembered_things_show_up_grouped_by_category():
    from brain import memory_store

    memory_store.forget(query="everything")
    memory_store.remember("Prefers dark mode", category="preference")
    memory_store.remember("Works on a project called Mike", category="project")

    window = _window()
    assert "2 things kept" in window._memory_count_lbl.text()

    headers = [
        window._memory_list_holder.itemAt(i).widget().text()
        for i in range(window._memory_list_holder.count())
        if hasattr(window._memory_list_holder.itemAt(i).widget(), "text")
        and window._memory_list_holder.itemAt(i).widget().text().isupper()
    ]
    assert "PREFERENCES" in headers, "grouping must give each category its own header"
    assert "PROJECTS" in headers


def test_forgetting_one_updates_the_list_without_a_restart():
    from brain import memory_store

    memory_store.forget(query="everything")
    memory_store.remember("Lives in Bangalore", category="location")
    memory_store.remember("Has a dog named Max", category="fact")

    window = _window()
    assert "2 things kept" in window._memory_count_lbl.text()

    all_ids = [m["id"] for m in memory_store.all_memories()]
    window._forget_one(all_ids[0])

    assert "1 thing kept" in window._memory_count_lbl.text(), (
        "the count must reflect the deletion immediately, not after reopening"
    )
    remaining = memory_store.all_memories()
    assert len(remaining) == 1
    assert remaining[0]["id"] != all_ids[0]


def test_forget_all_actually_empties_it():
    from brain import memory_store

    memory_store.forget(query="everything")
    memory_store.remember("Something Mike learned", category="fact")
    memory_store.remember("Something else Mike learned", category="preference")

    window = _window()
    window._forget_all()

    assert "Nothing kept yet" in window._memory_count_lbl.text()
    assert memory_store.all_memories() == []


def test_showing_the_window_refreshes_the_list():
    """A memory learned while Home was already open (mid-conversation) must
    appear the next time the window is actually shown — reload happens in
    showEvent, not only at construction."""
    from brain import memory_store

    memory_store.forget(query="everything")
    window = _window()
    assert "Nothing kept yet" in window._memory_count_lbl.text()

    memory_store.remember("Learned mid-session", category="fact")
    window.showEvent(__import__("PySide6.QtGui", fromlist=["QShowEvent"]).QShowEvent())

    assert "1 thing kept" in window._memory_count_lbl.text()


if __name__ == "__main__":
    test_the_empty_state_is_honest_not_a_blank_list()
    test_remembered_things_show_up_grouped_by_category()
    test_forgetting_one_updates_the_list_without_a_restart()
    test_forget_all_actually_empties_it()
    test_showing_the_window_refreshes_the_list()
    print("\nAll Memory UI tests passed.")
