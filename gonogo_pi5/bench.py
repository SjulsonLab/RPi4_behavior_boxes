"""One-trial bench runner with simulated lick input and non-actuating outputs."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from .adapters import AsyncAudioOutput, Pi5BehaviorBox
from .camera import SuiteCameraRecorder
from .stimulus_config import DEFAULT_CONFIG


class BenchPump:
    """Record legacy pump requests without opening or driving GPIO hardware."""

    def __init__(self):
        self.requests: list[tuple[str, float, float, int]] = []
        self.hardware_accessed = False

    def reward(self, port, duration, interval, count):
        self.requests.append((port, duration, interval, count))


class BenchVideo:
    """Satisfy the task video interface without starting a camera."""

    def start(self):
        return None

    def stop(self):
        return None


def run_single_trial(
    task_class,
    box,
    session_info,
    *,
    stimulus,
    simulate_left_lick=False,
    timeout_s=45.0,
    poll_interval_s=0.01,
    monotonic=time.monotonic,
    sleep=time.sleep,
):
    """Run one injected task trial and always invoke its cleanup path.

    The caller supplies a ``box`` whose pump must be a ``BenchPump``. A
    simulated left lick is inserted during the response window when requested;
    no physical lick input or output is opened by this function.
    """
    if stimulus not in {"go", "nogo"}:
        raise ValueError("stimulus must be 'go' or 'nogo'")
    if not isinstance(getattr(box, "pump", None), BenchPump):
        raise TypeError("bench trials require BenchPump; physical output drivers are not allowed")
    if timeout_s <= 0 or poll_interval_s < 0:
        raise ValueError("timeout_s must be positive and poll_interval_s non-negative")

    task = task_class(name=f"pi5_bench_{stimulus}", session_info=session_info, box=box)
    started = False
    lick_sent = False
    response_state = "reward_available" if stimulus == "go" else "lick_count"
    run = task.run_go if stimulus == "go" else task.run_nogo
    try:
        start_session = getattr(task, "start_session", None)
        if callable(start_session):
            start_session()
        started = True
        getattr(task, "go_trial_start" if stimulus == "go" else "nogo_trial_start")()
        deadline = monotonic() + timeout_s
        while task.state != "standby":
            if monotonic() >= deadline:
                raise TimeoutError(f"{stimulus} bench trial did not return to standby")
            if simulate_left_lick and not lick_sent and task.state == response_state:
                box.event_list.append("left_entry")
                lick_sent = True
            run()
            if poll_interval_s:
                sleep(poll_interval_s)
        return {
            "status": "complete",
            "stimulus": stimulus,
            "simulated_left_lick": lick_sent,
            "trial_outcome": task.trial_outcome,
            "final_state": task.state,
            "pump_requests": list(box.pump.requests),
        }
    finally:
        cleanup = getattr(task, "end_session", None) if started else None
        if callable(cleanup):
            cleanup()
        else:
            emergency_stop = getattr(task, "emergency_stop_all_cues", None)
            if callable(emergency_stop):
                emergency_stop()


def _session_info():
    """Use short inter-trial durations for this single bench trial only."""
    return {
        "lockout_length": 2.0,
        "normal_iti_length": 0.5,
        "punishment_iti_length": 0.5,
        "solenoid_blink_duration": 0.03,
        "vacuum_duration": 0.1,
    }


def run_hardware_bench_trial(
    *,
    display_config_path,
    audio_config_path,
    stimulus="go",
    task_rule="first-rule",
    simulate_left_lick=False,
    record_cameras=False,
    camera_config_path=None,
    camera_output_root=Path("/tmp/rpi-gonogo-camera-bench"),
):
    """Run one physical display/audio trial with simulated input and no GPIO.

    The VStim suite owns KMS display and preloaded audio. Pump calls are
    captured by ``BenchPump``. When requested, cameras record to a unique
    non-experimental bench directory through the VStim camera supervisor.
    The rig profile is read only for camera identities; no natural images are
    loaded or presented.
    """
    try:
        from rpi_vstim.audio import SoundDeviceAudio, load_pilot_clips
        from rpi_vstim.core.config import load_config
        from rpi_vstim.protocols.audio_pilot import ASSET_ROOT
    except ImportError as error:
        raise RuntimeError(
            "install rpi_vstim_suite into the Pi 5 task environment before this bench run"
        ) from error

    from .vstim_display import SuiteKmsGratingService

    if task_rule == "first-rule":
        from go_nogo_firstrule import go_nogo_firstrule as task_class
    elif task_rule == "reversal":
        from go_nogo_reversal import go_nogo_reversal as task_class
    else:
        raise ValueError("task_rule must be 'first-rule' or 'reversal'")

    display_config = load_config(display_config_path)
    audio_config = load_config(audio_config_path)
    device_name_match = audio_config.protocol.parameters.get("device_name_match", "")
    gains_db = audio_config.protocol.parameters.get("gains_db")
    if not isinstance(gains_db, dict):
        raise ValueError("audio config must define [protocol.parameters.gains_db]")
    clips = load_pilot_clips(ASSET_ROOT)
    audio_backend = SoundDeviceAudio(device_name_match)
    audio_output = None
    display = None
    box = None
    camera_recorder = None
    try:
        audio_backend.prepare(clips, gains_db)
        audio_output = AsyncAudioOutput(audio_backend)
        display = SuiteKmsGratingService(display_config)
        video = BenchVideo()
        if record_cameras:
            camera_recorder = SuiteCameraRecorder(
                camera_config_path or display_config_path,
                camera_output_root,
            )
            video = camera_recorder
        box = Pi5BehaviorBox(
            pump=BenchPump(),
            display=display,
            audio=audio_output,
            video=video,
            stimulus_config=DEFAULT_CONFIG,
        )
        result = run_single_trial(
            task_class,
            box,
            _session_info(),
            stimulus=stimulus,
            simulate_left_lick=simulate_left_lick,
        )
        # Wait for the fixed-length grating and sound before checking their
        # completion diagnostics. All close operations are safe to repeat.
        box.close()
        display.stop()
        audio_output.close()
        diagnostics = audio_backend.diagnostics()
        result["audio"] = diagnostics
        result["display"] = display.last_result()
        if camera_recorder is not None:
            result["cameras"] = camera_recorder.statuses
            result["camera_session_root"] = str(camera_recorder.session_root)
            failed_required_camera = any(
                camera.get("required", True)
                and (
                    str(camera.get("state", "")).lower() != "completed"
                    or camera.get("exit_status") != 0
                    or camera.get("verification_state") != "recorded"
                )
                for camera in camera_recorder.statuses
            )
            result["camera_recording_status"] = "failed" if failed_required_camera else "complete"
        if diagnostics["missed_requests"] or diagnostics["callback_status_errors"]:
            raise RuntimeError(f"audio diagnostics reported an error: {diagnostics}")
        return result
    finally:
        try:
            if box is not None:
                box.close()
        finally:
            try:
                if display is not None:
                    display.stop()
            finally:
                if audio_output is not None:
                    audio_output.close()
                else:
                    audio_backend.close()


def main(argv=None):
    """Run exactly one Go or NoGo bench trial using physical stimulus devices."""
    parser = argparse.ArgumentParser(
        description="Run one Pi 5 bench trial; lick is simulated and reward/vacuum never drive GPIO."
    )
    parser.add_argument("--display-config", required=True, type=Path)
    parser.add_argument("--audio-config", required=True, type=Path)
    parser.add_argument("--stimulus", choices=("go", "nogo"), default="go")
    parser.add_argument("--task-rule", choices=("first-rule", "reversal"), default="first-rule")
    parser.add_argument(
        "--simulate-left-lick",
        action="store_true",
        help="insert one synthetic left lick during the task response window",
    )
    parser.add_argument(
        "--record-cameras",
        action="store_true",
        help="record configured cameras using the VStim profile; no natural images are used",
    )
    parser.add_argument(
        "--camera-config",
        type=Path,
        help="VStim rig profile with camera identities (defaults to --display-config)",
    )
    parser.add_argument(
        "--camera-output-root",
        type=Path,
        default=Path("/tmp/rpi-gonogo-camera-bench"),
        help="directory for disposable camera bench recordings",
    )
    args = parser.parse_args(argv)
    result = run_hardware_bench_trial(
        display_config_path=args.display_config.expanduser(),
        audio_config_path=args.audio_config.expanduser(),
        stimulus=args.stimulus,
        task_rule=args.task_rule,
        simulate_left_lick=args.simulate_left_lick,
        record_cameras=args.record_cameras,
        camera_config_path=args.camera_config.expanduser() if args.camera_config else None,
        camera_output_root=args.camera_output_root.expanduser(),
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result.get("camera_recording_status") == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
