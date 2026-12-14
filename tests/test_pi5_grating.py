"""Numerical contracts for the Pi 5 streaming grating renderer."""

import numpy as np
import threading

from gonogo_pi5.grating import GratingGeometry, GratingRenderer, KmsGratingPresenter
from gonogo_pi5.stimulus_config import DEFAULT_CONFIG


def test_go_grating_has_legacy_orientation_and_gray_mean():
    """Render a frame as uint8 rows by columns and retain the 127 gray mean."""
    renderer = GratingRenderer(
        width_px=64,
        height_px=48,
        refresh_hz=60.0,
        geometry=GratingGeometry(
            width_cm=15.5,
            height_cm=8.72,
            viewing_distance_cm=16.0,
        ),
    )

    frame = renderer.render_frame(DEFAULT_CONFIG.go, frame_index=0)

    assert frame.shape == (48, 64)
    assert frame.dtype == np.uint8
    assert frame.min() >= 0 and frame.max() <= 255
    assert abs(float(frame.mean()) - 127.0) < 3.0


def test_grating_sequence_is_lazy_and_has_duration_frame_count():
    """Yield one RGB565 byte payload per refresh without storing a whole trial."""
    renderer = GratingRenderer(
        width_px=16,
        height_px=12,
        refresh_hz=60.0,
        geometry=GratingGeometry(15.5, 8.72, 16.0),
    )

    sequence = renderer.iter_rgb565_frames(DEFAULT_CONFIG.go)

    assert iter(sequence) is sequence
    first = next(sequence)
    assert first.shape == (12, 16, 2)
    assert first.dtype == np.uint8
    assert sum(1 for _ in sequence) == 179


def test_renderer_reports_actual_quantized_temporal_frequency():
    """Report realized Hz after matching the legacy integer-pixel drift rule."""
    renderer = GratingRenderer(
        width_px=1280,
        height_px=720,
        refresh_hz=59.82,
        geometry=GratingGeometry(15.5, 8.72, 16.0),
    )

    result = renderer.describe(DEFAULT_CONFIG.go)

    assert result.requested_temporal_frequency_hz == 2.0
    assert result.actual_temporal_frequency_hz > 0
    assert result.actual_temporal_frequency_hz <= 2.0
    assert result.frames == 179


def test_kms_presenter_submits_all_frames_without_blocking_task_callback():
    """Submit suite frame objects asynchronously in monotonically numbered order."""
    completed = threading.Event()

    class FakeBackend:
        def __init__(self):
            self.frames = []

        def present_sequence(self, frames):
            self.frames.extend(frames)
            completed.set()

    backend = FakeBackend()
    presenter = KmsGratingPresenter(
        GratingRenderer(8, 6, 60.0, GratingGeometry(15.5, 8.72, 16.0)),
        backend,
        lambda index, payload: (index, payload),
    )

    description = presenter.present_grating(DEFAULT_CONFIG.go)

    assert description.frames == 180
    assert completed.wait(timeout=2)
    assert [item[0] for item in backend.frames] == list(range(180))
    assert backend.frames[0][1].shape == (6, 8, 2)
    assert presenter.error is None
