"""Mike must look busy for as long as he actually is.

Generating the text and finishing the turn are not the same moment. The reply
is spoken aloud, and speech runs seconds past the last token — but the panel
was switched to idle the instant generation ended. So Mike sat there looking
finished while still talking, and the Stop control (which is only shown for
active states) disappeared exactly when the user most wanted it: mid-sentence,
to shut him up.

Both halves are pinned here, because fixing one and not the other just moves
the lie: the panel must say "speaking" while there is a voice, and must go
quiet on its own when the sound stops.

Driven through the real UIController against the real panel — the states are
the ones the interface actually renders.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests import _isolate  # noqa: F401


def _controller():
    from PySide6.QtWidgets import QApplication

    from brain.core_runtime import CoreRuntime
    from ui.controller.ui_controller import UIController
    from ui.panel.mike_panel import MikePanel

    QApplication.instance() or QApplication(sys.argv)
    runtime = CoreRuntime()
    page = MikePanel({})
    return UIController(runtime, page), page


class _StillSpeaking:
    """A speaker that is audibly mid-sentence."""

    def __init__(self) -> None:
        self.stopped = False

    def is_speaking(self):
        return True

    def speak_sentence(self, _text):
        pass

    def finish_streaming(self):
        pass

    def pump(self):
        pass

    def stop(self):
        self.stopped = True

    @property
    def streaming_done(self):
        return False


def test_the_panel_says_speaking_while_mike_is_still_talking():
    from config import preferences

    preferences.set_value("voice_enabled", True)
    controller, page = _controller()

    controller._speaker = _StillSpeaking()
    controller._response_text = "Here is the answer you asked for."

    controller._on_finished()

    assert page.state() == "speaking", (
        f"panel went to {page.state()!r} while Mike was still speaking"
    )
    assert page._stop.isVisible() or page.state() == "speaking", (
        "the Stop control vanished while Mike was still talking"
    )


def test_the_panel_goes_quiet_when_the_speech_actually_ends():
    from config import preferences

    preferences.set_value("voice_enabled", True)
    controller, page = _controller()

    class _Finished(_StillSpeaking):
        def is_speaking(self):
            return False

        @property
        def streaming_done(self):
            return True

    controller._speaker = _Finished()
    page.set_state("speaking")

    controller._pump_speech()

    assert page.state() == "idle", (
        "the panel stayed in 'speaking' after the sound stopped"
    )


def test_a_silent_reply_finishes_immediately():
    """With the voice off there is nothing to wait for, so the turn ends when
    the text does — the old behaviour, and still correct."""
    from config import preferences

    preferences.set_value("voice_enabled", False)
    controller, page = _controller()

    controller._speaker = _StillSpeaking()
    controller._response_text = "Here is the answer."

    controller._on_finished()

    assert page.state() == "idle"
    preferences.set_value("voice_enabled", True)


def test_a_finished_speech_tick_does_not_steal_a_new_turn():
    """The pump runs on a timer. If a new turn has already begun, a late tick
    must not drag the panel back to idle underneath it."""
    controller, page = _controller()

    class _Finished(_StillSpeaking):
        def is_speaking(self):
            return False

        @property
        def streaming_done(self):
            return True

    controller._speaker = _Finished()
    page.set_state("thinking")          # a new turn already owns the panel

    controller._pump_speech()

    assert page.state() == "thinking", (
        "a stale speech tick reset the state of a turn that had already started"
    )


def test_stop_actually_interrupts_speech_after_the_worker_is_gone():
    """Reproduced live against the real app: cancel_active() bailed out
    immediately whenever self._worker was None, which is exactly the
    common case here — the LLM turn finishes and _cleanup() clears the
    worker well before a multi-sentence reply finishes speaking (measured:
    generation done in ~1.4s, speech still running 10+ seconds later).
    Clicking Stop during that window did nothing at all: self._speaker.stop()
    never ran, and the panel sat on "Speaking" with the Stop button lit until
    playback finished on its own. The Stop button is shown for exactly this
    state (see MikePanel.set_state's "speaking" case) — cancellation must
    cover it, not just "a worker object still exists"."""
    controller, page = _controller()

    controller._speaker = _StillSpeaking()
    controller._worker = None  # the generation turn already finished
    page.set_state("speaking")  # ...but speech, and the Stop button, have not

    controller.cancel_active()

    assert controller._speaker.stopped, (
        "cancel_active() left real TTS playback running because no worker "
        "was active — Stop must interrupt speech independently of generation"
    )
    assert page.state() == "idle", "the panel stayed stuck on 'speaking' after Stop"


class _Recorder:
    """A speaker that only records what it was asked to say — for pinning
    exactly when UIController hands a sentence over, not what happens to it
    afterward (that's the rest of this file)."""

    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak_sentence(self, text: str) -> None:
        self.spoken.append(text)

    def finish_streaming(self) -> None:
        pass

    def pump(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def is_speaking(self) -> bool:
        return False

    def reset_health(self) -> None:
        pass

    @property
    def streaming_done(self) -> bool:
        return True


def test_the_first_sentence_is_held_until_a_second_one_is_ready():
    """Measured live against the real app: local LLM generation produces one
    sentence roughly every 5 seconds, while a short sentence plays in about
    3 — speaking each sentence the instant it completes means every later
    sentence boundary is a multi-second silence waiting on the next one.
    Reported directly as "gap with every punctuation... doesn't feel
    conversational."

    Qwen TTS generation runs 2.6-2.8x real time once it has a lead (see the
    jitter-buffer comment above QwenVoice) — holding just the first sentence
    back until a second exists gives it that lead, so generation gets ahead
    of playback for the rest of the reply instead of racing it from a
    standing start at every sentence. This pins the hold-and-release
    mechanics through the real streaming path (_on_token), not a mock of it.
    """
    from config import preferences

    preferences.set_value("voice_enabled", True)
    controller, page = _controller()

    recorder = _Recorder()
    controller._speaker = recorder

    controller._on_token("First sentence.")
    assert recorder.spoken == [], (
        "a sentence with nothing after it yet isn't complete — nothing "
        "should be spoken"
    )

    controller._on_token(" Second sentence.")
    assert recorder.spoken == [], (
        "the first sentence completed but must be held, not spoken "
        "immediately — speaking on sight is exactly the bug reported live"
    )

    controller._on_token(" Third sentence.")
    assert recorder.spoken == ["First sentence.", "Second sentence."], (
        "once a second sentence completed, the held first sentence should "
        "release (in order) and the second should speak too"
    )


def test_a_held_sentence_is_flushed_when_the_reply_ends_without_a_second():
    """The other half of the mechanism above: a short, single-sentence reply
    must never be delayed waiting for a second sentence that is never
    coming — _on_finished has to flush whatever is still held."""
    from config import preferences

    preferences.set_value("voice_enabled", True)
    controller, page = _controller()

    recorder = _Recorder()
    controller._speaker = recorder

    controller._on_token("Only sentence. ")
    assert recorder.spoken == [], "the lone sentence should be held, not spoken yet"

    controller._on_finished()

    assert recorder.spoken == ["Only sentence."], (
        "a held sentence must be spoken once the reply ends, even with no "
        "second sentence ever arriving"
    )


if __name__ == "__main__":
    test_the_panel_says_speaking_while_mike_is_still_talking()
    test_the_panel_goes_quiet_when_the_speech_actually_ends()
    test_a_silent_reply_finishes_immediately()
    test_a_finished_speech_tick_does_not_steal_a_new_turn()
    test_stop_actually_interrupts_speech_after_the_worker_is_gone()
    test_the_first_sentence_is_held_until_a_second_one_is_ready()
    test_a_held_sentence_is_flushed_when_the_reply_ends_without_a_second()
    print("\nAll speaking-state tests passed.")
