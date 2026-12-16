"""Tests for the VStim-backed camera recorder used by Pi 5 bench trials."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from gonogo_pi5.camera import SuiteCameraRecorder


@dataclass(frozen=True)
class Device:
    id: str
    role: str
    device: str
    expected_family: str
    required: bool = True
    backend: str = "rpicam"


@dataclass(frozen=True)
class Identity:
    camera_id: str
    stable_device_identifier: str
    expected_family: str


@dataclass(frozen=True)
class CaptureSpec:
    camera_id: str
    role: str
    stable_device_identifier: str
    required: bool
    backend: str
    command: tuple[str, ...]
    output_extension: str
    requested_width_px: int
    requested_height_px: int
    requested_fps: int
    resolved_camera: object


class FakeSupervisor:
    def __init__(self, specs):
        self.specs = tuple(specs)
        self.started_at = None
        self.stop_calls = 0

    def start(self, session_root):
        self.started_at = session_root

    def stop(self):
        self.stop_calls += 1
        return [SimpleNamespace(as_dict=lambda: {"camera_id": spec.camera_id, "state": "completed"})
                for spec in self.specs]


class FakeCameraApi:
    def __init__(self, *, passed=True):
        self.devices = (
            Device("imx708_noir", "camera_0", "/camera/topology/0", "imx708"),
            Device("imx708_wide_noir", "camera_1", "/camera/topology/1", "imx708"),
        )
        self.passed = passed
        self.supervisors = []
        self.identities = []
        self.specs = []

    def load_config(self, _path):
        return SimpleNamespace(cameras=SimpleNamespace(devices=self.devices))

    @staticmethod
    def CameraIdentity(*args):
        return Identity(*args)

    @staticmethod
    def enumerate_rpicam_cameras():
        return ["camera-a", "camera-b"]

    def resolve_camera_identities(self, identities, enumerated):
        self.identities = tuple(identities)
        self.enumerated = tuple(enumerated)
        resolved = [
            SimpleNamespace(runtime_selector=str(index), topology=item.stable_device_identifier,
                             family=item.expected_family)
            for index, item in enumerate(self.identities)
        ]
        return SimpleNamespace(passed=self.passed, resolved=resolved, as_dict=lambda: {"passed": self.passed})

    def CameraCaptureSpec(self, *args, **kwargs):
        spec = CaptureSpec(*args, **kwargs)
        self.specs.append(spec)
        return spec

    @staticmethod
    def build_rpicam_command(spec, output_path, *, resolved_camera):
        return ("rpicam-vid", resolved_camera.runtime_selector, str(output_path))

    def LocalCameraSupervisor(self, specs):
        supervisor = FakeSupervisor(specs)
        self.supervisors.append(supervisor)
        return supervisor


class Pi5CameraRecorderTests(unittest.TestCase):
    def test_starts_both_stable_id_cameras_and_returns_recording_status(self):
        api = FakeCameraApi()
        with TemporaryDirectory() as temp_dir:
            recorder = SuiteCameraRecorder(
                Path("camera-profile.toml"), Path(temp_dir), api=api, time_ns=lambda: 12345
            )

            recorder.start()
            statuses = recorder.stop()

            self.assertEqual(len(api.identities), 2)
            self.assertEqual([spec.camera_id for spec in api.specs], ["imx708_noir", "imx708_wide_noir"])
            self.assertEqual([spec.requested_fps for spec in api.specs], [30, 30])
            self.assertEqual(api.supervisors[0].started_at, Path(temp_dir) / "gonogo-bench-12345")
            self.assertEqual([status["state"] for status in statuses], ["completed", "completed"])

    def test_identity_mismatch_fails_before_any_camera_process_starts(self):
        api = FakeCameraApi(passed=False)
        with TemporaryDirectory() as temp_dir:
            recorder = SuiteCameraRecorder(Path("camera-profile.toml"), Path(temp_dir), api=api)

            with self.assertRaisesRegex(RuntimeError, "camera identity resolution failed"):
                recorder.start()

            self.assertEqual(api.supervisors, [])


if __name__ == "__main__":
    unittest.main()
