"""Check reference V3 focus controls across preview/recording and warm-up."""

from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from task_protocol.mmn_task import acquisition_worker as worker


@pytest.fixture
def v3_camera(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    calls = []
    instances = []

    class Camera:
        camera_controls = {
            'AfMode': (0, 2, 0), 'LensPosition': (0.0, 32.0, 1.0),
            'AeExposureMode': (0, 2, 0), 'AeEnable': (False, True, True),
            'AwbEnable': (False, True, True),
        }

        def __init__(self, camera_num=0):
            instances.append(self)

        def create_video_configuration(self, main, controls):
            self.values = dict(controls)
            return {'main': main, 'controls': controls}

        def configure(self, config):
            calls.append(('configure', clock.now))

        def start_preview(self, *args, **kwargs):
            calls.append(('preview', clock.now))

        def frame(self):
            self.pre_callback(SimpleNamespace(get_metadata=lambda: {
                'SensorTimestamp': 1000000000, 'FrameDuration': 33333,
                'LensPosition': self.values.get('LensPosition'),
            }))

        def start(self):
            calls.append(('start', clock.now))
            self.frame()

        def start_recording(self, encoder, output):
            calls.append(('record', clock.now))
            output.path.write_bytes(b'h264')
            self.frame()

        def set_controls(self, controls):
            calls.append(('lock_exposure', clock.now))
            assert controls == {'AeEnable': False, 'AwbEnable': False}

        def stop(self):
            calls.append(('stop', clock.now))

        def stop_recording(self):
            calls.append(('stop_recording', clock.now))

        def stop_preview(self):
            calls.append(('stop_preview', clock.now))

        def close(self):
            calls.append(('close', clock.now))

    monkeypatch.setitem(sys.modules, 'picamera2', SimpleNamespace(
        Picamera2=Camera, Preview=SimpleNamespace(DRM='drm', QT='qt', QTGL='qtgl'),
    ))
    monkeypatch.setitem(sys.modules, 'libcamera', SimpleNamespace(controls=SimpleNamespace(
        AfModeEnum=SimpleNamespace(Manual=0), AeExposureModeEnum=SimpleNamespace(Normal=0),
    )))
    monkeypatch.setitem(sys.modules, 'picamera2.encoders', SimpleNamespace(H264Encoder=lambda bitrate: object()))
    monkeypatch.setitem(sys.modules, 'picamera2.outputs', SimpleNamespace(
        FileOutput=lambda filename: SimpleNamespace(path=Path(filename)),
    ))
    monkeypatch.setattr(worker, 'time', SimpleNamespace(
        monotonic=lambda: clock.now, time=lambda: 1700000000 + clock.now,
    ))
    return Camera, clock, calls, instances


@pytest.mark.parametrize('preview_only, overrides, expected_lens', [
    (True, {}, 32.0), (False, {}, 32.0),
    (True, {'preview_lens_position': 18.0}, 18.0),
    (False, {'lens_position': 22.0}, 22.0),
])
def test_manual_focus_applies_before_start_and_readiness_follows_warmup(
    v3_camera, monkeypatch, tmp_path, preview_only, overrides, expected_lens
):
    _, clock, calls, instances = v3_camera
    stop = Event()

    def wait(seconds=None):
        if seconds is not None and not stop.is_set():
            clock.now += seconds
        return stop.is_set()

    monkeypatch.setattr(stop, 'wait', wait)
    ready_info = []

    def ready(info):
        calls.append(('ready', clock.now))
        assert clock.now >= 2
        assert info['focus_mode'] == 'manual'
        assert info['lens_position'] == expected_lens
        assert info['actual_lens_position'] == expected_lens
        ready_info.append(info)
        stop.set()

    config = {'backend': 'picamera2', 'output_dir': str(tmp_path), 'preview_backend': 'drm', **overrides}
    operation = worker.preview_camera if preview_only else worker.record_camera
    result = operation(config, stop, ready)
    assert ready_info
    assert instances[0].values['AfMode'] == 0
    assert instances[0].values['LensPosition'] == expected_lens
    assert result['lens_position'] == expected_lens
    assert result['actual_lens_position'] == expected_lens
    names = [call[0] for call in calls]
    assert names[0] == 'configure' and names[-1] == 'close'
    if preview_only:
        assert 'record' not in names
        assert 'lock_exposure' not in names
        assert not list(tmp_path.iterdir())
    else:
        assert instances[0].values['AeExposureMode'] == 0
        assert names.index('record') < names.index('lock_exposure') < names.index('ready')
        assert (tmp_path / 'video.h264').stat().st_size > 0


@pytest.mark.parametrize('value', [-1, 33, float('nan'), float('inf')])
def test_invalid_focus_does_not_start_camera(v3_camera, value):
    Camera, _, calls, _ = v3_camera
    with pytest.raises(ValueError, match='lens_position'):
        worker._configure_picamera2(Camera(), {'lens_position': value})
    assert not calls


def test_fixed_focus_camera_does_not_receive_autofocus_controls(v3_camera):
    Camera, _, _, _ = v3_camera
    camera = Camera()
    camera.camera_controls = {}
    result = worker._configure_picamera2(camera, {})
    assert result['lens_position'] is None
    assert camera.values == {'FrameRate': 30}
    with pytest.raises(ValueError, match='fixed-focus'):
        worker._configure_picamera2(camera, {'lens_position': 32})
    worker._configure_picamera2(camera, {'lens_position': None})
    assert camera.values == {'FrameRate': 30}


def test_exposure_lock_can_be_disabled(v3_camera):
    Camera, _, calls, _ = v3_camera
    worker._lock_picamera2_exposure(Camera(), {'lock_exposure_after_warmup': False})
    assert calls == []


@pytest.mark.parametrize('seconds', [-1, float('nan'), float('inf')])
def test_invalid_warmup_is_rejected(seconds):
    with pytest.raises(ValueError, match='camera_warmup_s'):
        worker._camera_warmup_seconds({'camera_warmup_s': seconds})
