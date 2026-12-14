"""Generate legacy-compatible drifting gratings as bounded frame streams."""

from dataclasses import dataclass
from math import atan, degrees, pi
import threading
from typing import Iterator

import numpy as np

from .stimulus_config import GratingSpec


@dataclass(frozen=True)
class GratingGeometry:
    """Physical display dimensions and viewing distance, all measured in cm.

    Width determines cycles per pixel to preserve the legacy horizontal-FOV
    convention. Height is retained to validate and record the active display.
    """

    width_cm: float
    height_cm: float
    viewing_distance_cm: float

    def __post_init__(self):
        """Reject non-finite or non-positive physical dimensions."""
        values = (self.width_cm, self.height_cm, self.viewing_distance_cm)
        if any(not np.isfinite(value) or value <= 0 for value in values):
            raise ValueError("display dimensions and viewing distance must be positive")


@dataclass(frozen=True)
class GratingDescription:
    """Grating metadata: Hz, px, frames and horizontal visual angle in degrees."""

    requested_temporal_frequency_hz: float
    actual_temporal_frequency_hz: float
    wavelength_px: float
    shift_px_per_frame: int
    frames: int
    horizontal_visual_angle_deg: float


class GratingRenderer:
    """Render legacy sine gratings as lazy uint8 and RGB565 frames.

    The display coordinate convention is rows by columns. Spatial frequency is
    cycles per degree. RGB565 payload bytes use little endian channel packing.
    """

    def __init__(self, width_px, height_px, refresh_hz, geometry):
        """Create renderer for integer pixels, refresh Hz and physical cm geometry.

        Returns None. Rendered array axes are (height_px, width_px).
        """
        if int(width_px) != width_px or int(height_px) != height_px:
            raise ValueError("pixel dimensions must be integers")
        if width_px <= 0 or height_px <= 0 or refresh_hz <= 0:
            raise ValueError("pixel dimensions and refresh rate must be positive")
        if not isinstance(geometry, GratingGeometry):
            raise TypeError("geometry must be a GratingGeometry")
        self.width_px = int(width_px)
        self.height_px = int(height_px)
        self.refresh_hz = float(refresh_hz)
        self.geometry = geometry
        self._x, self._y = np.meshgrid(
            np.arange(self.width_px, dtype=np.float32),
            np.arange(self.height_px, dtype=np.float32),
        )

    def describe(self, spec):
        """Describe a GratingSpec using cycles/degree and seconds.

        Returns GratingDescription with requested/realized drift in Hz,
        wavelength in px, integer shift in px/frame, frame count, and horizontal
        visual angle in degrees.
        """
        horizontal_angle = 2 * degrees(
            atan(self.geometry.width_cm / (2 * self.geometry.viewing_distance_cm))
        )
        wavelength = self.width_px / (horizontal_angle * spec.spatial_frequency)
        shift = max(1, int(wavelength * spec.temporal_frequency_hz / self.refresh_hz))
        frames = int(self.refresh_hz * spec.duration_s)
        actual_tf = shift * self.refresh_hz / wavelength
        return GratingDescription(
            spec.temporal_frequency_hz,
            actual_tf,
            wavelength,
            shift,
            frames,
            horizontal_angle,
        )

    def render_frame(self, spec, frame_index):
        """Render one GratingSpec frame at a zero-based integer frame index.

        Return uint8 luminance values with shape (height_px, width_px) and
        intensity range [0,255].
        """
        if frame_index < 0:
            raise ValueError("frame_index must be non-negative")
        description = self.describe(spec)
        # RPG convention: 90 degrees drifts vertically; 180 degrees horizontally.
        angle = spec.angle_deg % 360
        if angle == 90:
            coordinate = self._y + description.shift_px_per_frame * frame_index
        elif angle == 180:
            coordinate = self._x + description.shift_px_per_frame * frame_index
        elif angle == 0:
            coordinate = -self._x + description.shift_px_per_frame * frame_index
        else:
            radians = (180 - angle) * pi / 180
            coordinate = (
                self._x * np.cos(radians)
                + self._y * np.sin(radians)
                + description.shift_px_per_frame * frame_index
            )
        values = 127.0 + 127.0 * np.sin(2 * pi * coordinate / description.wavelength_px)
        return np.clip(values, 0, 255).astype(np.uint8)

    def iter_rgb565_frames(self, spec) -> Iterator[np.ndarray]:
        """Yield one RGB565 frame payload per display refresh for a GratingSpec.

        Each yielded frame is uint8 with shape (height_px, width_px, 2); the last
        axis stores low then high byte. The iterator holds only the current
        frame payload in addition to renderer coordinate arrays.
        """
        description = self.describe(spec)
        for frame_index in range(description.frames):
            gray = self.render_frame(spec, frame_index).astype(np.uint16)
            red = (gray >> 3) & 0x1F
            green = (gray >> 2) & 0x3F
            blue = (gray >> 3) & 0x1F
            packed = (red << 11) | (green << 5) | blue
            yield np.stack((packed & 0xFF, packed >> 8), axis=-1).astype(np.uint8)


class KmsGratingPresenter:
    """Adapt renderer frames to an injected VStim KMS sequence backend.

    ``frame_factory(index, rgb565)`` must return the suite version's
    DisplaySequenceFrame. The callback contract is intentional because that
    constructor carries release-specific event and photodiode metadata.
    """

    def __init__(self, renderer, backend, frame_factory, sequence_id="gonogo", stop_callback=None):
        """Store renderer, KMS backend and frame factory.

        The backend must implement ``present_sequence(iterable)``. The factory
        accepts an integer frame index and uint8 (H,W,2) RGB565 payload and
        returns the installed suite's frame object. Optional stop_callback
        takes no args and requests backend cancellation. Returns None.
        """
        if not callable(getattr(backend, "present_sequence", None)):
            raise TypeError("backend must implement present_sequence(frames)")
        if not callable(frame_factory):
            raise TypeError("frame_factory must be callable")
        self.renderer = renderer
        self.backend = backend
        self.frame_factory = frame_factory
        self.sequence_id = str(sequence_id)
        self.stop_callback = stop_callback
        self._last_description = None
        self._thread = None
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._error = None

    def present_grating(self, spec):
        """Submit a GratingSpec asynchronously and return realized timing metadata.

        Return GratingDescription; the backend controls the display schedule.
        """
        self._last_description = self.renderer.describe(spec)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("a grating sequence is already active")
            self._cancel.clear()
            self._error = None
            frames = (
                self.frame_factory(index, payload)
                for index, payload in enumerate(self.renderer.iter_rgb565_frames(spec))
                if not self._cancel.is_set()
            )
            self._thread = threading.Thread(
                target=self._present,
                args=(frames,),
                name=f"pi5-grating-{self.sequence_id}",
                daemon=True,
            )
            self._thread.start()
        return self._last_description

    def _present(self, frames):
        """Run the synchronous suite sequence backend on the worker thread."""
        try:
            self.backend.present_sequence(frames)
        except Exception as error:
            self._error = error

    @property
    def error(self):
        """Return any exception raised by the background KMS sequence call."""
        return self._error

    def stop(self):
        """Request sequence stop, then join the worker for at most five seconds.

        Return None; raise TimeoutError if the backend worker remains active.
        """
        self._cancel.set()
        if self.stop_callback is not None:
            self.stop_callback()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5.0)
            if thread.is_alive():
                raise TimeoutError("KMS grating presenter did not stop within five seconds")

    @property
    def last_description(self):
        """Expose realized Hz and frame count for audit logging."""
        return self._last_description
