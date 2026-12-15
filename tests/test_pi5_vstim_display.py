"""Tests for translating rendered gratings into the VStim frame contract."""

from types import SimpleNamespace

import numpy as np
import pytest
from gonogo_pi5.vstim_display import make_vstim_frame_factory


class FakeMetadata:
    """Capture VStim metadata constructor fields for contract tests."""

    def __init__(self, **values):
        self.__dict__.update(values)


class FakeFrame:
    """Capture a display frame and its packed payload."""

    def __init__(self, metadata, payload):
        self.metadata = metadata
        self.payload = payload


def test_frame_factory_builds_versioned_vstim_metadata_and_rgb565_bytes():
    """Preserve frame identity, photodiode onset and contiguous RGB565 bytes."""
    factory = make_vstim_frame_factory(
        sequence_id="gonogo-go",
        frame_type=FakeFrame,
        metadata_type=FakeMetadata,
    )
    payload = np.arange(12, dtype=np.uint8).reshape(2, 3, 2)

    frame = factory(0, payload)

    assert frame.metadata.logical_frame_index == 0
    assert frame.metadata.event_id == "gonogo-go:0"
    assert frame.metadata.sequence_id == "gonogo-go"
    assert frame.metadata.asset_key == "gonogo:grating"
    assert frame.metadata.photodiode_state == "on"
    assert frame.metadata.payload_size == 12
    assert frame.metadata.producer_sequence == 0
    assert frame.payload == payload.tobytes()


def test_frame_factory_turns_photodiode_off_after_first_frame():
    """Use the first frame only for the photodiode onset pulse."""
    factory = make_vstim_frame_factory(
        sequence_id="gonogo-nogo",
        frame_type=FakeFrame,
        metadata_type=FakeMetadata,
    )
    payload = np.zeros((2, 3, 2), dtype=np.uint8)

    frame = factory(1, payload)

    assert frame.metadata.photodiode_state == "off"
    assert frame.metadata.producer_sequence == 1


@pytest.mark.parametrize(
    ("frame_index", "expected_pixel"),
    [(0, b"\xff\xff"), (1, b"\x00\x00")],
)
def test_frame_factory_encodes_photodiode_state_in_rgb565_payload(frame_index, expected_pixel):
    """Keep the patch pixels consistent with the state sent in stream metadata."""
    factory = make_vstim_frame_factory(
        sequence_id="gonogo-go",
        frame_type=FakeFrame,
        metadata_type=FakeMetadata,
        width_px=3,
        height_px=2,
        photodiode=SimpleNamespace(
            corner="bottom_right", size_px=1, on_value=255, off_value=0
        ),
    )
    payload = np.full((2, 3, 2), 127, dtype=np.uint8)

    frame = factory(frame_index, payload)

    assert frame.metadata.photodiode_state == ("on" if frame_index == 0 else "off")
    assert frame.payload[-2:] == expected_pixel
    assert frame.payload[:2] == payload[0, 0].tobytes()


@pytest.mark.parametrize(
    "payload",
    [
        np.zeros((2, 3), dtype=np.uint8),
        np.zeros((2, 3, 3), dtype=np.uint8),
        np.zeros((2, 3, 2), dtype=np.uint16),
    ],
)
def test_frame_factory_rejects_payloads_outside_rgb565_contract(payload):
    """Require uint8 payloads with rows, columns and two packed color bytes."""
    factory = make_vstim_frame_factory(
        sequence_id="gonogo-go",
        frame_type=FakeFrame,
        metadata_type=FakeMetadata,
    )

    with pytest.raises(ValueError):
        factory(0, payload)
