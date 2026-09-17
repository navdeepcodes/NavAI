from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QEvent, QPropertyAnimation, QEasingCurve, QPoint
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QMenuBar, QSystemTrayIcon

from brain.core_runtime import CoreRuntime

from ide import manager as ide_manager
from logs.logger import logger
from ui.controller.ui_controller import UIController
from ui.instrument.edge import EdgeStrip
from ui.instrument.invoke import InvokeLine
from ui.system.global_hotkey import GlobalHotkey
from ui.panel.home_window import HomeWindow
from ui.panel.mike_panel import MikePanel
from ui.panel import monogram, style
from ui.theme.stylesheet import GLOBAL_STYLESHEET


def _tray_icon() -> QIcon:
    """Mike's monogram, flat and fixed — a menu-bar presence needs a real
    mark, not a dot, and the mark itself is the one thing that doesn't
    change with a user's chosen accent. Drawn in code, like everything else
    Mike draws of himself, rather than shipping a bitmap asset."""
    return monogram.icon(22)


def _optional(what: str, start) -> bool:
    """Start a background service that Mike can live without.

    These are conveniences: an editor bridge, a global hotkey, a tray icon.
    Each already handles the failure it expects — the bridge returns False
    when its port is taken — but an unexpected one propagated out of
    __init__ and stopped the window from opening at all. Losing the hotkey
    is an inconvenience; losing Mike because of the hotkey is not a trade
    worth making, so anything unexpected is logged and stepped over.

    Deliberately not used for the runtime, the controller or the page: those
    are Mike, and a window without them would be a shell pretending to work.
    """
    try:
        return bool(start())
    except Exception:
        logger.exception("Could not start %s; Mike continues without it.", what)
        return False


# Tools tool_registry.py finds by walking the filesystem at runtime
# (pkgutil.iter_modules) rather than by ordinary `import` — which means a
# packaged build can drop one silently: PyInstaller's own
# collect_submodules('tools') was confirmed, by building and inspecting the
# archive, to under-collect tools.browser/ide/system/permissions even though
# calling it directly in a REPL returns the correct list (see Mike.spec for
# the full account). Nothing about that failure raises an exception or logs
# a warning on its own — the tool just isn't there. This is the guard that
# turns a future packaging regression into a loud, obvious startup message
# instead of a capability quietly missing from every session after it ships.
_EXPECTED_TOOLS = {"browser", "email", "filesystem", "ide", "system", "terminal"}


def _check_tool_capabilities(runtime: CoreRuntime) -> None:
    try:
        available = set(runtime._tool_executor.registry.available())
    except Exception:
        logger.exception("Could not verify tool capabilities at startup.")
        return
    missing = _EXPECTED_TOOLS - available
    if missing:
        logger.error(
            "Tool capabilities missing at startup: %s. Mike is running with "
            "reduced ability — this usually means a packaged build dropped "
            "a tools/ subpackage. See Mike.spec.",
            ", ".join(sorted(missing)),
        )


class MikeWindow(QMainWindow):

    def __init__(self):

        super().__init__()

        self.runtime = CoreRuntime()
        _check_tool_capabilities(self.runtime)

        # The settings surface edits real engines, so it is handed the
        # controller's own switches rather than its own copies of state.
        self._settings_hooks = {}
        self.page = MikePanel(self._settings_hooks)
        self.page.open_home_requested.connect(self._open_home)

        # Home: a real window, opened deliberately, never summoned by the
        # hotkey — it holds still while you read or change something, which
        # is exactly what the floating panel is built not to do.
        self.home = HomeWindow(self._settings_hooks)

        self.floating = InvokeLine()

        self.edge = EdgeStrip()

        self.controller = UIController(
            runtime=self.runtime,
            page=self.page,
            floating=self.floating,
            edge=self.edge,
        )

        self._settings_hooks["on_voice_toggle"] = self.controller.set_voice_enabled
        self._settings_hooks["on_wake_toggle"] = self.controller.set_wake_word_enabled
        self._settings_hooks["on_accent_changed"] = self._on_accent_changed
        self._settings_hooks["on_theme_changed"] = self._on_theme_changed

        self.setWindowIcon(monogram.app_icon())
        self.setCentralWidget(self.page)

        self._configure_window()

        self._configure_shortcuts()

        self.floating.expand_requested.connect(self._expand_from_floating)

        self.edge.expand_requested.connect(self._summon)

        # Reachable from any application, not just when Mike has focus.
        self.hotkey = GlobalHotkey(self._summon)
        _optional("the global hotkey", self.hotkey.register)

        # Listen for an editor. Mike works exactly the same if none ever
        # connects, or if the port is already taken.
        _optional("the IDE bridge", ide_manager.start)

        self._build_tray()
        self._torn_down = False
        self._quitting = False

        # Ambient signal: when something happens while the panel is hidden,
        # the tray icon alone isn't enough. A native notification is the
        # macOS-native, unmistakable way to say "Mike needs you" or "Mike
        # finished" without stealing focus from what you were doing.
        self.page.state_changed.connect(self._ambient_signal)

        self.controller.startup()

    _AMBIENT = {
        "needs_user": ("Mike needs you", "There's a decision waiting."),
        "error": ("Mike stopped", "Something needs a look."),
        "done": ("Mike finished", "The task is done."),
    }

    def _ambient_signal(self, state: str) -> None:
        # Only when Mike is out of sight — if the panel is up, the state is
        # already visible on it.
        if state not in self._AMBIENT:
            return
        if self.isVisible() and not self.isMinimized():
            return
        title, body = self._AMBIENT[state]
        try:
            self.tray.showMessage(title, body, _tray_icon(), 4000)
        except Exception:
            logger.debug("Could not post ambient notification.", exc_info=True)

    def _build_tray(self) -> None:
        """
        The one honest signal that Mike is still here after the window
        closes — a menu-bar icon, not a promise in an onboarding sentence.
        """
        # Parented and held on self on purpose: a bare local QMenu is only
        # referenced by the native status item, so Python is free to collect
        # it out from under Qt.
        self._tray_menu = QMenu(self)
        self._tray_menu.addAction("Show Mike", self._show_main_window)
        self._tray_menu.addAction("Open Mike's Home", self._open_home)
        self._tray_menu.addSeparator()
        self._tray_menu.addAction("Quit Mike", self._request_quit)

        self.tray = QSystemTrayIcon(_tray_icon(), self)
        self.tray.setToolTip("Mike")
        self.tray.setContextMenu(self._tray_menu)
        self.tray.show()

    def _show_main_window(self) -> None:
        # Reproduced live: the tray's "Show Mike" brought the window
        # forward and macOS reported it frontmost, but the input field
        # itself never received keyboard focus — typing right after landed
        # wherever focus had actually been before, not in Mike at all.
        # _animate_in() (the hotkey/wake-word summon path) already calls
        # focus() explicitly for exactly this reason; this path just never
        # got the same treatment when it was added.
        self.show()
        self.raise_()
        self.activateWindow()
        self.page.input.focus()

    def _open_home(self) -> None:
        self.home.show()
        self.home.raise_()
        self.home.activateWindow()

    def _on_accent_changed(self) -> None:
        """Flows the new colour to every place that drew the old one into a
        cached pixmap — the live mark and text repaint on their own, but the
        tray icon and Home's own crest were baked at construction time."""
        self.page.restyle()
        self.tray.setIcon(_tray_icon())
        self.home.refresh_accent()

    def _on_theme_changed(self) -> None:
        """The floating panel can re-render itself in place (restyle already
        does that); Home rebuilds outright since most of its content is
        plain QLabels styled once at construction, not QSS that would
        re-cascade on its own."""
        self.page.restyle()
        self.home.rebuild()
        self.tray.setIcon(_tray_icon())

    def _request_quit(self) -> None:
        """
        The only path that actually ends Mike — closing the window no
        longer does this (see closeEvent). Routed through QApplication so
        aboutToQuit fires exactly once regardless of what triggered it.

        _quitting is set first and read by closeEvent: quitting asks every
        top-level window to close, and a window that ignores that request
        cancels the quit outright. Without this flag the close handler below
        would refuse, and "Quit Mike" could never actually quit.
        """
        logger.info("Quit requested.")
        self._quitting = True
        QApplication.instance().quit()

    PANEL_WIDTH = 620

    def _configure_window(self):
        # A summoned presence, not a window you live in: frameless, floating,
        # translucent so the panel's own rounded surface reads as a system
        # layer over whatever you were doing. Tool-window so it stays out of
        # the dock and app switcher -- Mike is reached by the hotkey, not by
        # hunting for a window. Height follows the panel's content; width is
        # fixed at a comfortable reading measure.
        self.setWindowTitle("Mike")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("QMainWindow { background: transparent; }")

        self.setFixedWidth(self.PANEL_WIDTH)
        self.setFixedHeight(self.page.desired_height())

        try:
            screen = QApplication.primaryScreen().availableGeometry()
            self.move(screen.center().x() - self.PANEL_WIDTH // 2, screen.top() + 130)
        except Exception:
            pass

    def _configure_shortcuts(self):
        # QShortcut (both Ctrl+L and the Quit binding this used to live here)
        # never actually fires on this window, at any shortcut context.
        # Reproduced live with a diagnostic log line: Cmd+Q with
        # Qt.WindowShortcut produced nothing, and neither did
        # Qt.ApplicationShortcut — while this same window was demonstrably
        # receiving real keystrokes at the time (typed into the input field
        # moments before each attempt). QShortcut's activation on macOS goes
        # through Qt's notion of "is this window/app active", which a
        # Qt.Tool window with no Dock presence or normal app-menu evidently
        # never satisfies, independent of actual OS key focus. keyPressEvent
        # (below) uses the same raw delivery path proven to work for
        # Escape/F6, so Ctrl+L lives there.
        #
        # Cmd+Q is different: macOS itself (not Qt) reserves that combo for
        # whatever the app's menu bar calls "Quit" and resolves it *before*
        # the keystroke ever becomes a QKeyEvent — even with no QMenuBar of
        # our own, Qt auto-creates a default "Quit Python" item to satisfy
        # that OS convention, and there is no public way to remove it.
        # Reproduced live: that phantom item's own dispatch silently did
        # nothing on a real keystroke (no log line, process still running),
        # while triggering the identical item via a direct Accessibility
        # click worked and shut down cleanly — the same "not really the
        # active app" gap that broke QShortcut, just hitting native menu
        # key-equivalent dispatch instead of Qt's shortcut map this time.
        # Handing macOS our own QAction (QuitRole, QKeySequence.Quit) in an
        # explicit menu bar replaces the phantom item outright, so a matched
        # key-equivalent fires through QAction.triggered — an ordinary,
        # reliable Qt signal — instead of whatever internal path the
        # auto-generated item used.
        # Held on self, same reason as the tray's _tray_menu below: a bare
        # local QMenu is only referenced by the native menu bar, so Python
        # is free to collect it out from under Qt.
        self._menu_bar = QMenuBar(self)
        self.setMenuBar(self._menu_bar)
        self._app_menu = self._menu_bar.addMenu("Mike")
        self._quit_action = QAction("Quit Mike", self)
        self._quit_action.setMenuRole(QAction.QuitRole)
        self._quit_action.setShortcut(QKeySequence.Quit)
        self._quit_action.triggered.connect(self._request_quit)
        self._app_menu.addAction(self._quit_action)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F6:
            self.controller.voice_shortcut_pressed()
            return
        if event.key() == Qt.Key_Escape:
            self.controller.cancel_active()
            return
        # Qt's Ctrl/Cmd swap convention on macOS: Qt.ControlModifier is the
        # physical Command key. QKeySequence.Quit and "Ctrl+L" resolve to the
        # same physical combo (Cmd+Q, Cmd+L) this event would carry.
        if event.modifiers() == Qt.ControlModifier and event.key() == Qt.Key_Q:
            self._request_quit()
            return
        if event.modifiers() == Qt.ControlModifier and event.key() == Qt.Key_L:
            self.page.clear()
            return
        super().keyPressEvent(event)

    def showEvent(self, event):
        # Mike is fully on screen; the ambient tick would be a duplicate.
        super().showEvent(event)
        self.edge.sleep()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.edge.wake()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            if self.isMinimized():
                self.edge.wake()
            else:
                self.edge.sleep()

    def _summon(self) -> None:
        """Global invocation: bring Mike forward, or put him away again.

        The panel *is* the summoned presence -- a compact floating surface that
        the hotkey shows directly, rather than a separate quick-line that then
        expands into a heavier window. One coherent surface, summoned and
        dismissed by the same key, wherever the user is. The ambient edge
        strip remains Mike's "still here" mark while he's away.
        """
        self.edge.dismiss()

        if self.isVisible() and not self.isMinimized():
            self._animate_out()
            return

        self._animate_in()

    def _animate_in(self) -> None:
        """Mike appears — a fast fade and a small rise into place, so it reads
        as a presence arriving rather than a window opening. Short enough
        (~150ms) that it never feels like waiting."""
        try:
            screen = QApplication.primaryScreen().availableGeometry()
            rest_x = screen.center().x() - self.PANEL_WIDTH // 2
            rest_y = screen.top() + 130
        except Exception:
            rest_x, rest_y = self.x(), self.y()

        self.setWindowOpacity(0.0)
        self.move(rest_x, rest_y + 10)
        self.show()
        self.raise_()
        self.activateWindow()
        self.page.input.focus()

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(150)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)

        self._rise = QPropertyAnimation(self, b"pos", self)
        self._rise.setDuration(180)
        self._rise.setStartValue(QPoint(rest_x, rest_y + 10))
        self._rise.setEndValue(QPoint(rest_x, rest_y))
        self._rise.setEasingCurve(QEasingCurve.OutCubic)

        self._fade.start()
        self._rise.start()

    def _animate_out(self) -> None:
        """Mike steps back — a quick fade, then actually hidden."""
        self._fadeout = QPropertyAnimation(self, b"windowOpacity", self)
        self._fadeout.setDuration(110)
        self._fadeout.setStartValue(self.windowOpacity())
        self._fadeout.setEndValue(0.0)
        self._fadeout.setEasingCurve(QEasingCurve.InCubic)
        self._fadeout.finished.connect(self._finish_hide)
        self._fadeout.start()

    def _finish_hide(self) -> None:
        self.hide()
        self.setWindowOpacity(1.0)

    def _expand_from_floating(self) -> None:
        self.floating.dismiss()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        """
        Closing the window is not quitting Mike — it's putting the window
        away. The hotkey, wake word, IDE bridge, and Edge ambient presence
        all keep running, exactly as the onboarding text already promises.
        Real shutdown only ever happens through _request_quit (the tray's
        Quit item, or Cmd+Q), which sets _quitting first — during a genuine
        quit this must accept, or refusing here would cancel the quit and
        leave Mike running with no way to stop him.
        """
        if getattr(self, "_quitting", False):
            event.accept()
            return

        event.ignore()
        self.hide()

    def _teardown(self) -> None:
        """
        The one real shutdown path, reached only via a genuine quit
        (QApplication.aboutToQuit) — never from closing the window. Guarded
        so it only ever runs once regardless of how many quit signals fire.
        """
        if getattr(self, "_torn_down", False):
            return
        self._torn_down = True

        # Stop any in-flight summon/dismiss animations before the window goes,
        # so a property animation can never fire a frame against a window that
        # is being destroyed.
        for name in ("_fade", "_rise", "_fadeout"):
            anim = getattr(self, name, None)
            if anim is not None:
                try:
                    anim.stop()
                except Exception:
                    pass

        # Every breathing/pulse/dial animation in the panel (PresenceMark,
        # the voice dial, the aura, the rail counter, ...) runs on its own
        # recurring QTimer, none of which _teardown() named individually.
        # Reproduced directly: a live timer ticking during shutdown calls
        # .update() on a widget whose ancestor is already mid-deleteLater(),
        # cascades through several nested paintEvent overrides, and crashes
        # with "Internal C++ object already deleted" the moment any one of
        # them touches self.window() or similar. Stopping every QTimer under
        # this window before anything is torn down closes the whole class at
        # once instead of chasing it one animation at a time.
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        for timer in self.findChildren(QTimer):
            try:
                timer.stop()
            except Exception:
                pass

        # stop() only prevents a timer's *next* fire — a timeout it had
        # already posted to the event queue a moment earlier is unaffected
        # and still gets delivered on the next processEvents(). Flushing the
        # queue right here, while every widget is still alive, lets any such
        # already-queued tick run harmlessly now instead of firing later
        # against a tree that deleteLater() has since started tearing down.
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

        self.controller.shutdown()

        # Background processes Mike started (dev servers, watchers) are
        # detached and would outlive the app otherwise — quitting Mike should
        # not leave his servers running with nothing left to manage them.
        try:
            from tools.terminal.actions import shutdown_all
            shutdown_all()
        except Exception:
            logger.exception("Could not stop background processes.")

        ide_manager.stop()
        self.hotkey.unregister()
        self.tray.hide()
        self.edge.close()
        self.floating.close()


def run():

    app = QApplication(sys.argv)

    app.setApplicationName("Mike")

    # Resolve light/dark (or follow the system) before anything reads a
    # colour — every widget built after this point picks up the right one.
    style.init_theme()

    app.setStyleSheet(GLOBAL_STYLESHEET)

    # Mike's whole premise is that he's still there after the window closes
    # (hotkey, wake word, IDE bridge, Edge). Without this, Qt quits the
    # entire app the moment the last window closes — which is exactly the
    # contradiction being fixed here. The tray's "Quit Mike" and Cmd+Q are
    # the only real quit paths now (see MikeWindow._request_quit).
    app.setQuitOnLastWindowClosed(False)

    window = MikeWindow()

    # The one real shutdown path — fires on every genuine quit (tray Quit,
    # Cmd+Q, or any other route to QApplication.quit()) regardless of which
    # one triggered it, and never fires from just closing the window.
    app.aboutToQuit.connect(window._teardown)

    window.show()

    code = app.exec()

    window._teardown()

    # A worker parked in a blocking model request can't be interrupted, so Qt
    # would abort destroying its thread. We're exiting anyway — leave without
    # running C++ destructors rather than crashing on the way out.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":

    run()
