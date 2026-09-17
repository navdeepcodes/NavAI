"""Regression coverage for Mike's background-presence contract.

Mike's onboarding text tells the user, in his own voice: "I stay running in
the background." Before this, that was false — ui/app.py never called
setQuitOnLastWindowClosed(False) and had no tray presence, so clicking the
window's close button tore down the controller, unregistered the global
hotkey, and stopped the IDE bridge. The single most ordinary thing a person
can do to a window silently turned Mike off.

These tests pin the corrected contract from both directions, because only
testing one half would let the opposite bug in:

  closing the window  -> window hides, EVERY service stays alive
  explicitly quitting -> EVERY service is actually torn down, nothing orphaned

Exercises the real MikeWindow against real services (real Carbon hotkey
registration, real IDE bridge socket, real controller/worker threads) — not
mocks of the lifecycle. State is isolated per tests/_isolate.py.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests import _isolate  # noqa: F401 — must run before any brain/config import


def _fresh_window():
    """A real MikeWindow with real services started, wake word disabled.

    Wake word is turned off through the ordinary preference rather than by
    patching, so this stays a real lifecycle: it keeps the test off the
    microphone (and off a permission prompt in CI) while leaving every other
    service — hotkey, IDE bridge, controller threads, Edge, tray — genuinely
    running. Wake-word teardown is covered separately in
    test_wake_word_survives_window_close.
    """
    from config import preferences

    preferences.set_value("wake_word_enabled", False)

    from ui.app import MikeWindow

    return MikeWindow()


def _dispose(window) -> None:
    """Tear down and actually destroy a real top-level window before the
    test that created it returns.

    Reproduced directly: leaving this to Python's own refcounting let 6-8
    real MikeWindow instances (one per test in this file) pile up undeleted
    across the process. Python's cyclic GC eventually swept them in a single
    pass, mid-bytecode, on whatever thread happened to cross the collection
    threshold — and Qt's ~QMainWindow destructor closing a real NSWindow from
    outside Qt's own deferred-delete flow crashed AppKit's window-ordering
    code (SIGTRAP in _NSWMOrderWindow) three runs out of three. Every test
    here now disposes of its window the same way Qt itself expects: hidden,
    explicitly scheduled for deletion, and that deletion actually pumped
    through the event loop before the function returns, so nothing is ever
    left for GC to finalize unpredictably.
    """
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    import shiboken6

    if not getattr(window, "_torn_down", False):
        window._teardown()

    window.hide()
    window.deleteLater()

    app = QApplication.instance()
    if app is not None:
        # deleteLater() only queues a QEvent.DeferredDelete; it needs an
        # actual turn of the event loop to run, and a second pass so
        # anything the first deletion frees (child widgets, animations)
        # is cleared too rather than left for the next GC pass to find.
        # The first pass typically finishes the deletion outright, so
        # `window` itself may already be gone by the second — re-checking
        # validity here isn't optional, it's exactly the same "already
        # deleted" access this whole helper exists to avoid, just aimed at
        # itself instead of app code.
        for _ in range(2):
            if not shiboken6.isValid(window):
                break
            app.sendPostedEvents(window, QEvent.DeferredDelete)
            app.processEvents()


def test_closing_the_window_does_not_quit_mike():
    from PySide6.QtWidgets import QApplication

    from ide import manager as ide_manager

    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    window = _fresh_window()
    try:
        window.show()

        assert window.hotkey._registered, "hotkey should be live before the close"
        assert ide_manager._started, "IDE bridge should be live before the close"

        window.close()

        # The window goes away...
        assert not window.isVisible(), "closing the window should hide it"
        # ...but Mike does not.
        assert not window._torn_down, "closing the window must not tear Mike down"
        assert window.hotkey._registered, "global hotkey must survive a window close"
        assert ide_manager._started, "IDE bridge must survive a window close"
        assert window.tray.isVisible(), "tray presence must survive a window close"
    finally:
        # Not optional cleanup: a window left alive in a failed assertion's
        # traceback is exactly what test_many_windows_do_not_crash_on_garbage_collection
        # exists to prevent — GC sweeping it later, off the main thread, is a
        # real SIGTRAP crash (see that test's docstring), not a hypothetical one.
        _dispose(window)
    print("PASS: closing the window hides it and leaves every service running")


def test_quit_actually_tears_everything_down():
    from PySide6.QtWidgets import QApplication

    from ide import manager as ide_manager

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        window.show()

        # The real quit path, same one the tray's "Quit Mike" and Cmd+Q use.
        window._teardown()

        assert window._torn_down
        assert not window.hotkey._registered, "quit must unregister the global hotkey"
        assert not ide_manager._started, "quit must stop the IDE bridge"
        assert not window.tray.isVisible(), "quit must remove the tray presence"
        assert window.controller._worker is None, "no worker may be left running"
        assert window.controller._thread is None, "no thread may be left running"
        assert not window.controller._retired_threads, "no retired thread may be orphaned"
    finally:
        _dispose(window)
    print("PASS: an explicit quit tears down every service, orphaning nothing")


def test_close_event_refuses_normally_but_accepts_during_a_real_quit():
    """Regression for a bug this file's first version did NOT catch, because
    it called _teardown() directly and so never exercised the real quit path.

    Quitting asks every top-level window to close, and a window that ignores
    that request cancels the quit outright. With closeEvent ignoring
    unconditionally, "Quit Mike" called quit(), quit() asked the window to
    close, the window refused, and the whole termination was silently
    abandoned — aboutToQuit never fired, exec() never returned, and Mike
    could not be quit at all. Verified against the real app: it hung
    indefinitely before the fix and exits cleanly after.

    Both directions matter, so both are pinned here: refuse for an ordinary
    close (that's the whole background-presence feature) and accept during a
    genuine quit (or the app can never exit).
    """
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        ordinary = QCloseEvent()
        window.closeEvent(ordinary)
        assert not ordinary.isAccepted(), "an ordinary close must be refused, so Mike keeps running"

        # What the tray's "Quit Mike" and Cmd+Q actually do first.
        window._quitting = True

        during_quit = QCloseEvent()
        window.closeEvent(during_quit)
        assert during_quit.isAccepted(), (
            "during a real quit the window must accept the close — refusing here "
            "cancels the quit and leaves Mike unquittable"
        )
    finally:
        _dispose(window)
    print("PASS: close is refused normally and accepted during a real quit")


def test_teardown_is_idempotent():
    """aboutToQuit and run()'s post-exec call can both fire; the second must
    be a harmless no-op rather than double-stopping live services."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        window._teardown()
        window._teardown()  # must not raise
        window._teardown()

        assert window._torn_down
    finally:
        _dispose(window)
    print("PASS: teardown is idempotent")


def test_close_then_reopen_restores_a_working_window():
    """Closing is 'put it away', so reopening has to genuinely bring it back
    — including through the same path the tray's "Show Mike" item uses."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        window.show()
        window.close()
        assert not window.isVisible()

        window._show_main_window()

        assert window.isVisible(), "Show Mike must bring the window back"
        assert not window._torn_down, "reopening must not have needed a restart"
        # Reproduced live: the window came back and macOS reported it
        # frontmost, but the input field itself never received keyboard
        # focus — typing right after landed wherever focus actually was
        # before, not in Mike. _animate_in() (the hotkey/wake-word path)
        # already calls this; _show_main_window() has to as well.
        assert window.page.input._field.hasFocus(), (
            "Show Mike must focus the input field, not just raise the window"
        )
    finally:
        _dispose(window)
    print("PASS: close then reopen restores a working window")


def test_global_invocation_still_works_after_the_window_is_closed():
    """The whole point of staying alive: summoning Mike from anywhere has to
    work when his window is gone, which is exactly when it matters most."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        window.show()
        window.close()
        assert not window.isVisible()

        # This is what the Carbon hotkey callback invokes. In the redesigned
        # interaction model the panel *is* the summoned presence, so the hotkey
        # brings the panel itself forward rather than a separate quick-line.
        window._summon()

        assert window.isVisible(), "global invocation must bring Mike forward with the window closed"

        # And it toggles: pressing it again while Mike is up puts him away. The
        # dismiss fades out first, so it completes on the event loop — pump it.
        import time

        from PySide6.QtWidgets import QApplication

        window._summon()
        deadline = time.time() + 1.5
        while window.isVisible() and time.time() < deadline:
            QApplication.instance().processEvents()
            time.sleep(0.01)
        assert not window.isVisible(), "summoning again should dismiss the panel"
    finally:
        _dispose(window)
    print("PASS: global invocation still works with the main window closed")


def test_edge_ambient_presence_wakes_when_the_window_closes():
    """The Edge strip is Mike's ambient 'still here' surface. It sleeps while
    the window is up and must wake when the window goes away — that transition
    is driven by hideEvent, which a close now actually triggers."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        window.show()
        app = QApplication.instance()
        app.processEvents()

        assert not window.edge.isVisible(), "Edge should sleep while the window is up"

        window.close()
        app.processEvents()

        assert window.edge.isVisible(), "Edge must wake when the window closes"
    finally:
        _dispose(window)
    print("PASS: Edge ambient presence wakes when the window closes")


def test_wake_word_survives_window_close_and_stops_on_quit():
    """Covers the one service _fresh_window leaves off, on its own terms:
    started for real, asserted across a close, and asserted stopped by quit."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        window.show()

        if not window.controller._wake.start():
            print("SKIP: wake word unavailable in this environment")
            return

        assert window.controller._wake.is_active

        window.close()
        assert window.controller._wake.is_active, "wake word must survive a window close"

        window._teardown()
        assert not window.controller._wake.is_active, "quit must stop the wake word"
    finally:
        _dispose(window)
    print("PASS: wake word survives a window close and stops on quit")


def test_cmd_q_is_wired_to_actually_quit():
    """Reproduced live against the real running app, twice: Cmd+Q did
    nothing at all — not a hang, not a hide, no log line, process still
    running — while the exact same window was demonstrably receiving real
    keystrokes (typed successfully into the input field moments before each
    attempt). Tried both QShortcut contexts (Qt.WindowShortcut, the default;
    then Qt.ApplicationShortcut) and neither ever fired. Isolated with a
    diagnostic log line in _request_quit(): triggering quit through the
    tray's "Quit Mike" action logged and tore down cleanly on the first
    click, so the quit logic itself was never the problem — only QShortcut's
    activation, which on macOS goes through Qt's notion of "is this
    window/app active" and a Qt.Tool window with no Dock presence evidently
    never satisfies that, independent of actual OS key focus.

    The fix moves both Quit and Ctrl+L off QShortcut entirely, onto the
    window's keyPressEvent override — the same raw delivery path Escape and
    F6 already used successfully. This drives a real QKeyEvent through
    Qt's actual event system (QTest.keyClick), not a direct method call, so
    it exercises the same delivery path a real keystroke does.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        window.show()
        window.page.input.focus()  # matches the live repro: field has real focus

        assert not window._quitting

        # Targeted at the focused QLineEdit, not the window — the field doesn't
        # handle Cmd+Q itself, so this only passes if Qt's normal propagation of
        # an unhandled key event up to the parent window's keyPressEvent still
        # works, which is exactly what the live repro needed to be true.
        QTest.keyClick(window.page.input._field, Qt.Key_Q, Qt.ControlModifier)

        assert window._quitting, (
            "Cmd+Q reached the window but did not trigger _request_quit() — "
            "reproduced live against the real app, see this test's docstring"
        )
    finally:
        _dispose(window)
    print("PASS: Cmd+Q reaches _request_quit() via a real Qt key event")


def test_cmd_q_quit_action_has_the_native_menu_role():
    """The keyPressEvent fix above was necessary but not sufficient.

    Reproduced live against the real running app, even after the
    keyPressEvent fix landed and this exact suite was green: a real Cmd+Q
    keystroke, with keyboard focus verified via a visible probe character
    typed into the field moments before, still did nothing at all — no log
    line, process still running. The window never saw a QKeyEvent for it in
    the first place. On macOS, Cmd+Q is resolved as a native menu
    key-equivalent *before* an unhandled keystroke becomes a QKeyEvent, and
    Qt auto-creates a default "Quit <procname>" application-menu item to
    satisfy that OS convention even with no QMenuBar of our own — there is
    no public way to remove it. Triggering that phantom item through the
    Accessibility API (a direct click, bypassing key-equivalent matching)
    quit cleanly; the identical item, matched via a real keystroke, silently
    failed to dispatch — the same "this Qt.Tool window is never really the
    active app" gap that broke QShortcut, just hitting native menu
    key-equivalent dispatch instead of Qt's own shortcut map.

    The fix hands macOS our own QAction for that role instead of leaving it
    to the phantom default: QAction.QuitRole plus QKeySequence.Quit, added
    to an explicit QMenuBar, wired to _request_quit via the ordinary
    QAction.triggered signal. Verified live afterward: a real Cmd+Q
    keystroke now logs "Quit requested." and tears down cleanly.

    This test cannot reproduce the native key-equivalent dispatch itself
    (that failure mode is OS-level, not something QTest can drive — see the
    docstring above), so it pins the wiring the live fix actually depends
    on: an action with the right role and shortcut exists, is reachable from
    the window's menu bar, and firing it — exactly what a matched
    key-equivalent does — calls _request_quit().
    """
    from PySide6.QtGui import QAction, QKeySequence
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    try:
        # Walking menuBar().actions()[0].menu() instead of the window's own
        # retained reference is not equivalent here: macOS's native menu-bar
        # merging is free to reorganize a QuitRole action out of the QMenu that
        # declared it, and asking a torn-down QMenu for its actions() raises
        # "Internal C++ object already deleted" — reproduced in this exact
        # suite. window._quit_action is the same object Qt was given and the
        # one _configure_shortcuts wired to _request_quit, so it stays valid.
        quit_action = window._quit_action
        assert quit_action.shortcut() == QKeySequence(QKeySequence.Quit), (
            "the retained Quit action's shortcut isn't QKeySequence.Quit — "
            "Cmd+Q's native key-equivalent has nothing but Qt's unreliable "
            "phantom default to resolve to, reproduced live, see this test's "
            "docstring"
        )
        assert quit_action.menuRole() == QAction.QuitRole, (
            "the Quit action isn't marked QuitRole, so macOS/Qt may not treat "
            "it as the app's native Quit item"
        )

        assert not window._quitting
        quit_action.trigger()
        assert window._quitting, (
            "the Quit action's shortcut matches Cmd+Q but triggering it did not "
            "reach _request_quit()"
        )
    finally:
        _dispose(window)
    print("PASS: the native Cmd+Q menu role is wired to _request_quit()")


def test_many_windows_do_not_crash_on_garbage_collection():
    """Direct regression for the crash _dispose() exists to prevent.

    Reproduced 3/3 runs before the fix: create several real MikeWindow
    instances across a process without explicitly deleting each one, and
    Python's cyclic GC — triggered from ordinary bytecode execution, not from
    any thread of Mike's own — eventually swept a batch of them in one pass.
    ~QMainWindow's destructor closes a live NSWindow, and AppKit's window
    ordering code does not tolerate that happening from inside a GC pass
    instead of Qt's own event-loop-driven deferred delete: SIGTRAP in
    _NSWMOrderWindow, process gone, no traceback, no test report — see
    Python-2026-09-16-200459.ips / -200416.ips / -200641.ips. Explicit
    gc.collect() calls here make the timing deterministic instead of hoping
    a real run happens to trigger it, so this fails reliably without the fix
    and passes reliably with it.
    """
    import gc

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)

    for _ in range(8):
        window = _fresh_window()
        try:
            window.show()
        finally:
            _dispose(window)
        del window
        gc.collect()

    print("PASS: creating and disposing of many real windows does not crash")


def test_a_failing_assertion_still_disposes_the_window():
    """Not speculative — reproduced via a real macOS crash report.

    Every test above used to call _dispose(window) as its last line, after
    every assertion. A window that never reaches that line — because an
    assertion above it failed — stays referenced by the test's own failure
    traceback, alive, until something eventually drops that reference.
    Python's cyclic GC did, later, from whatever thread happened to cross
    the collection threshold, and closing a live QSystemTrayIcon /
    NSWindow from there crashed AppKit: SIGTRAP in
    -[NSStatusItem _uninstall], "Must only be used from the main thread"
    (see Python-2026-09-16-232322.ips, captured live during this exact
    suite). The fix moves every _dispose(window) into a finally block; this
    pins that the finally actually runs, using a deliberately-failing body
    so nothing else could have disposed it.
    """
    from PySide6.QtWidgets import QApplication

    import shiboken6

    QApplication.instance() or QApplication(sys.argv)

    window = _fresh_window()
    disposed = False
    try:
        try:
            window.show()
            raise AssertionError("deliberate failure to exercise the finally path")
        finally:
            _dispose(window)
            disposed = True
    except AssertionError:
        pass

    assert disposed, "the finally block guarding _dispose() never ran"
    assert not shiboken6.isValid(window) or window._torn_down, (
        "the window survived a failing assertion instead of being torn down "
        "and disposed — exactly the state that crashed AppKit live"
    )
    print("PASS: a failing assertion still disposes the window")


if __name__ == "__main__":
    test_closing_the_window_does_not_quit_mike()
    test_quit_actually_tears_everything_down()
    test_close_event_refuses_normally_but_accepts_during_a_real_quit()
    test_teardown_is_idempotent()
    test_close_then_reopen_restores_a_working_window()
    test_global_invocation_still_works_after_the_window_is_closed()
    test_edge_ambient_presence_wakes_when_the_window_closes()
    test_wake_word_survives_window_close_and_stops_on_quit()
    test_cmd_q_is_wired_to_actually_quit()
    test_cmd_q_quit_action_has_the_native_menu_role()
    test_many_windows_do_not_crash_on_garbage_collection()
    test_a_failing_assertion_still_disposes_the_window()
    print("\nAll lifecycle regression tests passed.")
