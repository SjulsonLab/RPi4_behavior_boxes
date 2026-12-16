"""Adapter contracts bridging the legacy Go/NoGo state machine to Pi 5 services.

The Pi 5 VStim suite currently documents KMS natural-image presentation as
validated, while its drifting-grating planner is not connected to the KMS
runner.  This module therefore accepts the suite-backed service implementations
from the deployment application instead of claiming that an unvalidated grating
path is ready for animal sessions.
"""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
import threading

from .stimulus_config import DEFAULT_CONFIG, StimulusConfig


class AsyncAudioOutput:
    """Run the VStim suite's blocking preloaded audio play() off the task thread."""

    def __init__(self, audio_output):
        """Wrap an output with play(str clip_name) and close() methods.

        Return None. The wrapper serializes clips on one worker thread.
        """
        if not callable(getattr(audio_output, "play", None)):
            raise TypeError("audio_output must implement play(clip_name)")
        if not callable(getattr(audio_output, "close", None)):
            raise TypeError("audio_output must implement close()")
        self._audio_output = audio_output
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pi5-audio")
        self._lock = threading.Lock()
        self._closed = False
        self._futures = []

    def play(self, clip_name):
        """Queue one preloaded str clip name and return Future without waiting."""
        with self._lock:
            if self._closed:
                raise RuntimeError("audio output is closed")
            future = self._executor.submit(self._audio_output.play, clip_name)
            self._futures.append(future)
            return future

    def close(self):
        """Wait for queued playback to finish, then close the session audio service.

        Return None. A blocking clip can make this method wait for its duration.
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True
            futures = tuple(self._futures)
        self._executor.shutdown(wait=True, cancel_futures=False)
        playback_error = None
        for future in futures:
            try:
                future.result()
            except BaseException as error:  # Preserve worker failures for the task owner.
                if playback_error is None:
                    playback_error = error
        close_error = None
        try:
            self._audio_output.close()
        except BaseException as error:
            close_error = error
        if playback_error is not None:
            raise RuntimeError(f"audio playback failed: {playback_error}") from playback_error
        if close_error is not None:
            raise RuntimeError(f"audio service close failed: {close_error}") from close_error


class GratingStimulusPort:
    """Legacy ``show_grating`` surface backed by an injected KMS presenter."""

    def __init__(self, spec, presenter):
        self.gratings = [spec]
        self._presenter = presenter

    def show_grating(self, _grating):
        """Ask the injected Pi 5 renderer to present this grating sequence."""
        return self._presenter.present_grating(self.gratings[0])

    def close(self):
        """Stop presentation if supported by the injected renderer."""
        stop = getattr(self._presenter, "stop", None)
        if stop is not None:
            stop()


class AudioCuePort:
    """Legacy ``on``/``off`` surface for a persistent preloaded audio stream."""

    def __init__(self, clip_name, audio_output):
        self.clip_name = clip_name
        self._audio_output = audio_output

    def on(self):
        """Play a clip already loaded by the VStim audio backend."""
        return self._audio_output.play(self.clip_name)

    def off(self):
        """Stop the currently playing cue when the backend supports stopping."""
        stop = getattr(self._audio_output, "stop", None)
        if stop is not None:
            stop()

    def close(self):
        """Audio stream ownership stays with the session-level backend."""
        self.off()


class Pi5BehaviorBox:
    """Expose the small legacy box interface required by Go/NoGo task classes.

    Parameters are suite-owned adapters: ``display`` implements
    ``present_grating(spec)``; ``audio`` implements ``play(clip_name)``; and
    ``pump`` implements ``reward(port, duration, interval, count)``. The owner
    remains responsible for configuring actual Pi 5 GPIO, KMS and audio
    services using its validated rig profile.
    """

    def __init__(
        self,
        pump,
        display,
        audio,
        video,
        stimulus_config=DEFAULT_CONFIG,
    ):
        if not isinstance(stimulus_config, StimulusConfig):
            raise TypeError("stimulus_config must be a StimulusConfig")
        for name, service, methods in (
            ("pump", pump, ("reward",)),
            ("display", display, ("present_grating",)),
            ("audio", audio, ("play",)),
            ("video", video, ("start", "stop")),
        ):
            missing = [method for method in methods if not callable(getattr(service, method, None))]
            if missing:
                raise TypeError(f"{name} service must implement: {', '.join(missing)}")

        self.pump = pump
        self.display = display
        self.treadmill = False
        self.event_list = deque()
        self.visualstim_go = GratingStimulusPort(stimulus_config.go, display)
        self.visualstim_nogo = GratingStimulusPort(stimulus_config.nogo, display)
        self.sound1 = AudioCuePort(stimulus_config.go_audio, audio)
        self.sound2 = AudioCuePort(stimulus_config.nogo_audio, audio)
        self._video = video

    def video_start(self):
        """Start suite-owned camera/session recording when configured."""
        return self._video.start()

    def video_stop(self):
        """Stop suite-owned camera/session recording when configured."""
        return self._video.stop()

    def close(self):
        """Silence cues and close the display sequence during task cleanup."""
        self.sound1.off()
        self.sound2.off()
        self.visualstim_go.close()
        self.visualstim_nogo.close()
