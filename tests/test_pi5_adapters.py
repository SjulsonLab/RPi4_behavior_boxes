import unittest
import threading
from unittest.mock import patch

from gonogo_pi5.adapters import AsyncAudioOutput, Pi5BehaviorBox
from gonogo_pi5.stimulus_config import DEFAULT_CONFIG


class FakePump:
    def reward(self, *args):
        return args


class FakeDisplay:
    def __init__(self):
        self.specs = []

    def present_grating(self, spec):
        self.specs.append(spec)


class FakeAudio:
    def __init__(self):
        self.clips = []
        self.stopped = 0

    def play(self, clip_name):
        self.clips.append(clip_name)

    def stop(self):
        self.stopped += 1


class FakeVideo:
    def __init__(self):
        self.started = 0
        self.stopped = 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1


class Pi5BehaviorBoxTests(unittest.TestCase):
    def setUp(self):
        self.display = FakeDisplay()
        self.audio = FakeAudio()
        self.video = FakeVideo()
        self.box = Pi5BehaviorBox(FakePump(), self.display, self.audio, self.video)

    def test_legacy_visual_surface_passes_preserved_go_and_nogo_specs(self):
        self.box.visualstim_go.show_grating(self.box.visualstim_go.gratings[0])
        self.box.visualstim_nogo.show_grating(self.box.visualstim_nogo.gratings[0])

        self.assertEqual(self.display.specs, [DEFAULT_CONFIG.go, DEFAULT_CONFIG.nogo])

    def test_sound_surface_plays_preloaded_clip_and_stops(self):
        self.box.sound1.on()
        self.box.sound1.off()

        self.assertEqual(self.audio.clips, ["buzz"])
        self.assertEqual(self.audio.stopped, 1)

    def test_video_methods_delegate_to_suite_owned_service(self):
        self.box.video_start()
        self.box.video_stop()

        self.assertEqual((self.video.started, self.video.stopped), (1, 1))

    def test_missing_service_method_fails_closed(self):
        with self.assertRaises(TypeError):
            Pi5BehaviorBox(FakePump(), object(), self.audio, self.video)

    def test_preloaded_blocking_audio_play_runs_outside_task_callback(self):
        release = threading.Event()
        started = threading.Event()

        class BlockingAudio:
            def play(self, clip_name):
                started.set()
                release.wait(timeout=2)
                return clip_name

            def close(self):
                pass

        output = AsyncAudioOutput(BlockingAudio())
        try:
            future = output.play("buzz")
            self.assertTrue(started.wait(timeout=1))
            self.assertFalse(future.done())
            self.assertTrue(future.running())
        finally:
            release.set()
            output.close()
        self.assertEqual(future.result(), "buzz")

    def test_async_audio_close_surfaces_playback_failure(self):
        class FailedAudio:
            def play(self, _clip_name):
                raise RuntimeError("speaker disconnected")

            def close(self):
                self.closed = True

        audio = FailedAudio()
        output = AsyncAudioOutput(audio)
        future = output.play("buzz")
        with self.assertRaisesRegex(RuntimeError, "audio playback failed"):
            output.close()
        self.assertTrue(audio.closed)
        self.assertTrue(future.done())


if __name__ == "__main__":
    unittest.main()
