import unittest
import math

from gonogo_pi5.stimulus_config import DEFAULT_CONFIG, StimulusConfig


class StimulusConfigTests(unittest.TestCase):
    def test_default_gratings_preserve_current_go_and_nogo_parameters(self):
        config = DEFAULT_CONFIG

        self.assertEqual(config.go.duration_s, 3)
        self.assertEqual(config.go.angle_deg, 90)
        self.assertEqual(config.go.spatial_frequency, 0.1)
        self.assertEqual(config.go.temporal_frequency_hz, 2)
        self.assertEqual(config.nogo.duration_s, 3)
        self.assertEqual(config.nogo.angle_deg, 180)
        self.assertEqual(config.nogo.spatial_frequency, 0.1)
        self.assertEqual(config.nogo.temporal_frequency_hz, 2)

    def test_default_audio_cues_use_preloaded_suite_clip_names(self):
        config = DEFAULT_CONFIG

        self.assertEqual(config.go_audio, "buzz")
        self.assertEqual(config.nogo_audio, "white_noise")

    def test_rejects_unknown_preloaded_audio_clip(self):
        with self.assertRaises(ValueError):
            StimulusConfig(go_audio="natural_images")

    def test_rejects_non_positive_duration(self):
        with self.assertRaises(ValueError):
            StimulusConfig(go_duration_s=0)

    def test_rejects_non_finite_timing_and_frequency_values(self):
        for field in (
            "go_duration_s",
            "go_spatial_frequency",
            "go_temporal_frequency_hz",
        ):
            for value in (math.nan, math.inf):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        StimulusConfig(**{field: value})


if __name__ == "__main__":
    unittest.main()
