"""Go/NoGo stimulus parameters and preloaded audio cue selection for Pi 5.

The grating values are copied from ``visual_stimuli/vstest.py``. Frequencies
retain the legacy RPG units until the Pi 5 KMS renderer adapter is validated.
"""

from dataclasses import dataclass
from math import isfinite


PRELOADED_AUDIO_CLIPS = frozenset({"beep", "buzz", "white_noise"})


@dataclass(frozen=True)
class GratingSpec:
    """A drifting-grating cue in the legacy task's parameter convention."""

    duration_s: float
    angle_deg: float
    spatial_frequency: float
    temporal_frequency_hz: float


@dataclass(frozen=True)
class StimulusConfig:
    """Configurable cue mapping while preserving the existing grating task."""

    go_duration_s: float = 3.0
    go_angle_deg: float = 90.0
    go_spatial_frequency: float = 0.1
    go_temporal_frequency_hz: float = 2.0
    nogo_duration_s: float = 3.0
    nogo_angle_deg: float = 180.0
    nogo_spatial_frequency: float = 0.1
    nogo_temporal_frequency_hz: float = 2.0
    go_audio: str = "buzz"
    nogo_audio: str = "white_noise"

    def __post_init__(self):
        """Validate positive finite timing/frequencies and finite angles in degrees."""
        for name in ("go_duration_s", "nogo_duration_s"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be greater than zero")
        for name in ("go_spatial_frequency", "nogo_spatial_frequency",
                     "go_temporal_frequency_hz", "nogo_temporal_frequency_hz"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be greater than zero")
        for name in ("go_angle_deg", "nogo_angle_deg"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) or not 0 <= value < 360:
                raise ValueError(f"{name} must be in [0, 360)")
        for name in ("go_audio", "nogo_audio"):
            clip = getattr(self, name)
            if clip not in PRELOADED_AUDIO_CLIPS:
                raise ValueError(
                    f"{name} must be one of the preloaded Pi 5 clips: "
                    f"{', '.join(sorted(PRELOADED_AUDIO_CLIPS))}"
                )

    @property
    def go(self) -> GratingSpec:
        """Return the preserved Go grating parameters."""
        return GratingSpec(
            self.go_duration_s, self.go_angle_deg,
            self.go_spatial_frequency, self.go_temporal_frequency_hz,
        )

    @property
    def nogo(self) -> GratingSpec:
        """Return the preserved NoGo grating parameters."""
        return GratingSpec(
            self.nogo_duration_s, self.nogo_angle_deg,
            self.nogo_spatial_frequency, self.nogo_temporal_frequency_hz,
        )


DEFAULT_CONFIG = StimulusConfig()
