"""Connect the Go/NoGo grating renderer to the installed VStim KMS API."""

import argparse
import json
from pathlib import Path

import numpy as np

from .grating import GratingGeometry, GratingRenderer
from .stimulus_config import DEFAULT_CONFIG


def make_vstim_frame_factory(
    sequence_id,
    frame_type,
    metadata_type,
    *,
    width_px=None,
    height_px=None,
    photodiode=None,
):
    """Build VStim frames from uint8 RGB565 payloads shaped (height, width, 2).

    Inputs are a non-empty sequence ID, VStim-compatible frame and metadata
    constructors, a zero-based integer frame index, and one uint8 RGB565
    payload shaped (height, width, 2). When ``photodiode`` is supplied, width
    and height are required in pixels and the configured patch is encoded into
    the payload to match the metadata state. Returns a VStim frame with packed
    payload bytes.
    """
    if not isinstance(sequence_id, str) or not sequence_id.strip():
        raise ValueError("sequence_id must be a non-empty string")
    if not callable(frame_type) or not callable(metadata_type):
        raise TypeError("frame_type and metadata_type must be callable")
    if photodiode is not None:
        if type(width_px) is not int or type(height_px) is not int:
            raise ValueError("photodiode patch requires integer display dimensions")
        if width_px <= 0 or height_px <= 0:
            raise ValueError("display dimensions must be positive")

    def make_frame(frame_index, rgb565_payload):
        """Convert one uint8 (height,width,2) frame to VStim transport fields."""
        if type(frame_index) is not int or frame_index < 0:
            raise ValueError("frame_index must be a non-negative integer")
        payload = np.asarray(rgb565_payload)
        if payload.dtype != np.uint8 or payload.ndim != 3 or payload.shape[2] != 2:
            raise ValueError("RGB565 payload must be uint8 with shape (height, width, 2)")
        if width_px is not None and height_px is not None and payload.shape[:2] != (
            height_px,
            width_px,
        ):
            raise ValueError("RGB565 payload shape does not match display dimensions")
        photodiode_state = "on" if frame_index == 0 else "off"
        payload_bytes = bytearray(np.ascontiguousarray(payload).tobytes())
        if photodiode is not None:
            _apply_photodiode_patch_rgb565(
                payload_bytes,
                width_px,
                height_px,
                photodiode,
                photodiode_state,
            )
        metadata = metadata_type(
            logical_frame_index=frame_index,
            event_id=f"{sequence_id}:{frame_index}",
            sequence_id=sequence_id,
            asset_key="gonogo:grating",
            photodiode_state=photodiode_state,
            payload_size=len(payload_bytes),
            producer_sequence=frame_index,
        )
        return frame_type(metadata=metadata, payload=bytes(payload_bytes))

    return make_frame


def _apply_photodiode_patch_rgb565(payload, width_px, height_px, patch, state):
    """Write a grayscale patch into one packed RGB565 frame.

    ``payload`` is a mutable row-major RGB565 byte buffer. Dimensions and patch
    size are pixels. ``patch`` supplies corner, size_px, on_value, and
    off_value. The buffer is updated in place and has no return value.
    """
    if patch.corner not in {"top_left", "top_right", "bottom_left", "bottom_right"}:
        raise ValueError(f"unsupported photodiode corner: {patch.corner}")
    if patch.size_px <= 0 or not 0 <= patch.on_value <= 255 or not 0 <= patch.off_value <= 255:
        raise ValueError("invalid photodiode patch")
    size = min(patch.size_px, width_px, height_px)
    x0 = 0 if "left" in patch.corner else width_px - size
    y0 = 0 if "top" in patch.corner else height_px - size
    value = patch.on_value if state == "on" else patch.off_value
    packed = ((value >> 3) << 11) | ((value >> 2) << 5) | (value >> 3)
    pixel = packed.to_bytes(2, byteorder="little")
    for y in range(y0, y0 + size):
        for x in range(x0, x0 + size):
            offset = (y * width_px + x) * 2
            payload[offset : offset + 2] = pixel


def run_display_grating_smoke(config_path, stimulus="go"):
    """Present one three-second grating through VStim KMS, without audio or GPIO.

    ``config_path`` is a VStim TOML rig profile. ``stimulus`` is ``go`` or
    ``nogo``. The function opens the configured stimulus display, streams the
    selected task grating, closes KMS even on failure, and returns a JSON-ready
    record containing display mode and requested/realized grating timing.
    """
    if stimulus not in {"go", "nogo"}:
        raise ValueError("stimulus must be 'go' or 'nogo'")

    try:
        from rpi_vstim.core.config import load_config
        from rpi_vstim.display.kms import KmsDisplayBackend
        from rpi_vstim.display.photodiode import PhotodiodePatch
        from rpi_vstim.display.transport import DisplaySequenceFrame, DisplaySequenceMetadata
    except ImportError as error:
        raise RuntimeError(
            "install the VStim suite into this Python 3.13 environment before the display smoke"
        ) from error

    config = load_config(config_path)
    if config.display.backend != "kms":
        raise ValueError("display grating smoke requires a KMS rig profile")
    if not config.photodiode.enabled:
        raise ValueError("display grating smoke requires the rig profile photodiode patch")
    if config.display.pixel_format != "RGB565":
        raise ValueError("display grating smoke currently supports the RGB565 pixel format")

    display = config.display
    geometry = GratingGeometry(
        display.physical_width_cm,
        display.physical_height_cm,
        display.eye_distance_cm,
    )
    renderer = GratingRenderer(
        display.width_px,
        display.height_px,
        display.refresh_hz,
        geometry,
    )
    spec = DEFAULT_CONFIG.go if stimulus == "go" else DEFAULT_CONFIG.nogo
    sequence_id = f"gonogo-{stimulus}-smoke"
    patch = config.photodiode
    backend = KmsDisplayBackend(
        photodiode=PhotodiodePatch(
            patch.corner,
            patch.size_px,
            patch.on_value,
            patch.off_value,
        )
    )
    backend.open(display)
    try:
        frame_factory = make_vstim_frame_factory(
            sequence_id,
            DisplaySequenceFrame,
            DisplaySequenceMetadata,
            width_px=display.width_px,
            height_px=display.height_px,
            photodiode=PhotodiodePatch(
                patch.corner,
                patch.size_px,
                patch.on_value,
                patch.off_value,
            ),
        )
        frames = (
            frame_factory(index, payload)
            for index, payload in enumerate(renderer.iter_rgb565_frames(spec))
        )
        result = backend.present_sequence(frames)
    finally:
        backend.close()

    description = renderer.describe(spec)
    return {
        "status": "complete",
        "stimulus": stimulus,
        "sequence_id": sequence_id,
        "connector": display.stimulus_connector,
        "mode": f"{display.width_px}x{display.height_px}@{display.refresh_hz:g}Hz",
        "requested_temporal_frequency_hz": description.requested_temporal_frequency_hz,
        "actual_temporal_frequency_hz": description.actual_temporal_frequency_hz,
        "frame_count": result.get("completed_frame_count"),
    }


def main(argv=None):
    """Run a display-only Go/NoGo grating smoke from a VStim config file."""
    parser = argparse.ArgumentParser(
        description="Present one Go/NoGo grating on the configured VStim KMS display."
    )
    parser.add_argument("--config", required=True, type=Path, help="VStim Pi 5 TOML profile")
    parser.add_argument("--stimulus", choices=("go", "nogo"), default="go")
    args = parser.parse_args(argv)
    result = run_display_grating_smoke(args.config, args.stimulus)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
