"""VStim suite camera recording adapter for bounded Pi 5 bench trials."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import time


class SuiteCameraRecorder:
    """Record cameras configured in a VStim rig profile for one bench trial.

    ``config_path`` is a VStim rig TOML file containing ``[cameras]`` entries.
    ``output_root`` is a caller-selected directory for non-experimental bench
    recordings. Each start creates a unique ``gonogo-bench-<time_ns>`` child.
    The adapter records MP4 at 640x480 pixels and 30 frames per second.
    """

    def __init__(self, config_path: Path, output_root: Path, *, api=None, time_ns=time.time_ns):
        """Create a recorder without importing VStim or probing camera devices.

        Inputs: ``config_path`` and ``output_root`` are pathlib Paths; ``api``
        is an optional object exposing the public VStim camera/config functions
        (used for tests); ``time_ns`` returns an integer unique-session stamp.
        Returns: None. No hardware or filesystem access occurs here.
        """
        self.config_path = Path(config_path)
        self.output_root = Path(output_root)
        self._api = api
        self._time_ns = time_ns
        self._supervisor = None
        self.session_root: Path | None = None
        self.statuses: list[dict] = []

    def start(self) -> None:
        """Resolve configured camera identities and start all required cameras.

        Inputs: none. Returns None after each configured camera process has
        started. Raises RuntimeError for unavailable VStim APIs or unresolved
        identities, and propagates camera startup failures. Uses stable device
        topology from the profile; it never assumes camera index ordering.
        """
        if self._supervisor is not None:
            raise RuntimeError("camera recorder is already started")
        api = self._api or self._load_api()
        config = api.load_config(self.config_path)
        devices = tuple(config.cameras.devices)
        if not devices:
            raise RuntimeError("camera profile has no configured devices")

        identities = tuple(
            api.CameraIdentity(device.id, device.device, device.expected_family)
            for device in devices
        )
        report = api.resolve_camera_identities(identities, api.enumerate_rpicam_cameras())
        if not report.passed or len(report.resolved) != len(devices):
            raise RuntimeError(f"camera identity resolution failed: {report.as_dict()}")

        self.session_root = self.output_root / f"gonogo-bench-{self._time_ns()}"
        if self.session_root.exists():
            raise FileExistsError(f"camera bench output already exists: {self.session_root}")

        specs = []
        for device, resolved_camera in zip(devices, report.resolved, strict=True):
            base = api.CameraCaptureSpec(
                device.id,
                device.role,
                device.device,
                device.required,
                device.backend,
                (),
                output_extension="mp4",
                requested_width_px=640,
                requested_height_px=480,
                requested_fps=30,
                resolved_camera=resolved_camera,
            )
            output_path = self.session_root / "camera" / device.id / "capture.mp4"
            specs.append(
                replace(
                    base,
                    command=api.build_rpicam_command(
                        base, output_path, resolved_camera=resolved_camera
                    ),
                )
            )
        self._supervisor = api.LocalCameraSupervisor(specs)
        self._supervisor.start(self.session_root)

    def stop(self) -> list[dict]:
        """Stop camera processes and return JSON-compatible status records.

        Inputs: none. Returns a list of camera status dictionaries containing
        lifecycle, verification, and output-path fields. Repeated calls return
        the latest statuses without attempting another stop.
        """
        if self._supervisor is None:
            return self.statuses
        self.statuses = [status.as_dict() for status in self._supervisor.stop()]
        self._supervisor = None
        return self.statuses

    @staticmethod
    def _load_api():
        """Load the exact public VStim camera APIs only when recording is used.

        Inputs: none. Returns an API namespace. Raises RuntimeError with setup
        guidance when the installed VStim suite lacks the required interfaces.
        """
        try:
            from rpi_vstim.camera import (
                CameraCaptureSpec,
                CameraIdentity,
                LocalCameraSupervisor,
                build_rpicam_command,
                enumerate_rpicam_cameras,
                resolve_camera_identities,
            )
            from rpi_vstim.core.config import load_config
        except ImportError as error:
            raise RuntimeError(
                "install a VStim suite version that provides local camera supervision"
            ) from error
        from types import SimpleNamespace

        return SimpleNamespace(
            CameraCaptureSpec=CameraCaptureSpec,
            CameraIdentity=CameraIdentity,
            LocalCameraSupervisor=LocalCameraSupervisor,
            build_rpicam_command=build_rpicam_command,
            enumerate_rpicam_cameras=enumerate_rpicam_cameras,
            resolve_camera_identities=resolve_camera_identities,
            load_config=load_config,
        )
