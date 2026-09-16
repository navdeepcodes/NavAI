"""Voice input manager: record → transcribe → emit text."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal, QTimer

from logs.logger import logger
from voice.recorder import PushToTalkRecorder


class VoiceInputManager(QObject):
    """Manages the voice input lifecycle.

    States: idle → recording → transcribing → idle
    Polls recorder for auto-stop (silence/max duration) via QTimer.
    """

    state_changed = Signal(str)  # idle | recording | transcribing
    transcription_ready = Signal(str)
    auto_stopped = Signal()
    error = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._recorder = PushToTalkRecorder()
        self._state = "idle"
        self._poll_timer = QTimer()
        self._poll_timer.setInterval(100)
        self._poll_timer.timeout.connect(self._check_auto_stop)

    @property
    def state(self) -> str:
        return self._state

    def toggle(self) -> None:
        if self._state == "idle":
            self._start_recording()
        elif self._state == "recording":
            self._stop_and_transcribe()

    def start_recording(self) -> None:
        if self._state == "idle":
            self._start_recording()

    def stop_recording(self) -> None:
        if self._state == "recording":
            self._stop_and_transcribe()

    def _start_recording(self) -> None:
        if not self._recorder.start():
            self.error.emit(
                "Could not access the microphone. "
                "Check microphone permission in System Settings → "
                "Privacy & Security → Microphone."
            )
            return

        self._state = "recording"
        self.state_changed.emit("recording")
        self._poll_timer.start()

    def _check_auto_stop(self) -> None:
        if self._state != "recording":
            self._poll_timer.stop()
            return
        if self._recorder.should_auto_stop:
            self._poll_timer.stop()
            logger.info("Auto-stop triggered (silence or max duration)")
            self.auto_stopped.emit()
            self._stop_and_transcribe()

    def _stop_and_transcribe(self) -> None:
        self._poll_timer.stop()
        audio_path = self._recorder.stop()

        if audio_path is None:
            self._state = "idle"
            self.state_changed.emit("idle")
            self.error.emit("No speech detected. Try speaking louder.")
            return

        self._state = "transcribing"
        self.state_changed.emit("transcribing")

        from voice.recognizer import RecognizerUnavailable, get_recognizer

        try:
            recognizer = get_recognizer()
        except RecognizerUnavailable as exc:
            self._on_transcription_error(str(exc))
            return

        recognizer.transcribe_async(
            audio_path,
            on_done=self._on_transcription_done,
            on_error=self._on_transcription_error,
        )

    def _on_transcription_done(self, text: str) -> None:
        self._state = "idle"
        self.state_changed.emit("idle")

        if text:
            self.transcription_ready.emit(text)
        else:
            self.error.emit("Couldn't understand the speech. Try again.")

    def _on_transcription_error(self, message: str) -> None:
        self._state = "idle"
        self.state_changed.emit("idle")
        self.error.emit(f"Transcription failed: {message}")

    def shutdown(self) -> None:
        """Stop everything that could still fire after the app starts
        tearing down — a real, live hazard: _poll_timer has no Qt parent
        (constructed as plain QTimer(), not QTimer(self)), so app.py's
        teardown sweep of self.findChildren(QTimer) never reaches it, and
        UIController.shutdown() stopped every other voice service but never
        called into this one. A recording left running at quit keeps polling
        every 100ms during the app's own shutdown sequence, and an auto-stop
        firing in that window would call into _stop_and_transcribe() — which
        starts a *new* recognizer thread — while the rest of Mike is already
        going down.

        Deliberately calls recorder.stop() and returns, rather than
        _stop_and_transcribe(): shutdown discards whatever was being said,
        it doesn't transcribe it.
        """
        self._poll_timer.stop()
        if self._state == "recording":
            self._recorder.stop()
        self._state = "idle"
