"""One-trial bench runner with simulated lick input and non-actuating outputs."""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Mapping, Sequence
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


BENCH_SESSION_MATRIX = (
    {"stimulus": "go", "simulate_left_lick": True},
    {"stimulus": "go", "simulate_left_lick": False},
    {"stimulus": "nogo", "simulate_left_lick": False},
    {"stimulus": "nogo", "simulate_left_lick": True},
)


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


def run_bench_session(
    task_class,
    box,
    session_info,
    trial_sequence,
    *,
    timeout_s=45.0,
    poll_interval_s=0.01,
    monotonic=time.monotonic,
    sleep=time.sleep,
    on_trial_complete: Callable | None = None,
):
    """Run an ordered, bounded diagnostic session through one task instance.

    Inputs: ``task_class`` is a Go/NoGo state-machine class; ``box`` must use
    ``BenchPump``; ``session_info`` is the legacy task parameter mapping;
    ``trial_sequence`` is a non-empty sequence of mappings with ``stimulus``
    (``go`` or ``nogo``) and boolean ``simulate_left_lick`` fields. Durations
    and timeout values are seconds. ``on_trial_complete`` optionally receives
    ``(task, trial_result_dict)`` for per-trial diagnostics. Returns a JSON-like
    mapping with ordered trial outcomes and intercepted pump calls. The display
    service's ``stop()`` waits for the fixed-duration grating to finish after
    each trial and before the next trial starts. Session start/stop hooks run
    once around the whole sequence; no GPIO is opened.
    """
    if not isinstance(getattr(box, "pump", None), BenchPump):
        raise TypeError("bench sessions require BenchPump; physical output drivers are not allowed")
    display_stop = getattr(getattr(box, "display", None), "stop", None)
    if not callable(display_stop):
        raise TypeError("bench sessions require a display service implementing stop()")
    if timeout_s <= 0 or poll_interval_s < 0:
        raise ValueError("timeout_s must be positive and poll_interval_s non-negative")
    if not isinstance(trial_sequence, Sequence) or isinstance(trial_sequence, (str, bytes)):
        raise TypeError("trial_sequence must be a non-empty sequence of trial mappings")
    trials = tuple(trial_sequence)
    if not trials:
        raise ValueError("trial_sequence must not be empty")
    for index, trial in enumerate(trials):
        if not isinstance(trial, Mapping):
            raise TypeError(f"trial {index} must be a mapping")
        if trial.get("stimulus") not in {"go", "nogo"}:
            raise ValueError(f"trial {index} stimulus must be 'go' or 'nogo'")
        if type(trial.get("simulate_left_lick", False)) is not bool:
            raise ValueError(f"trial {index} simulate_left_lick must be boolean")

    task = task_class(name="pi5_bench_session", session_info=session_info, box=box)
    started = False
    records = []
    try:
        start_session = getattr(task, "start_session", None)
        if callable(start_session):
            start_session()
        started = True

        for index, trial in enumerate(trials):
            if task.state != "standby":
                raise RuntimeError(f"trial {index} began while task state was {task.state!r}")
            stimulus = trial["stimulus"]
            simulate_left_lick = trial.get("simulate_left_lick", False)
            response_state = "reward_available" if stimulus == "go" else "lick_count"
            start_method = "go_trial_start" if stimulus == "go" else "nogo_trial_start"
            run_method = "run_go" if stimulus == "go" else "run_nogo"
            pump_request_start = len(box.pump.requests)
            getattr(task, start_method)()
            lick_sent = False
            deadline = monotonic() + timeout_s
            while task.state != "standby":
                if monotonic() >= deadline:
                    raise TimeoutError(f"trial {index} ({stimulus}) did not return to standby")
                if simulate_left_lick and not lick_sent and task.state == response_state:
                    box.event_list.append("left_entry")
                    lick_sent = True
                getattr(task, run_method)()
                if poll_interval_s:
                    sleep(poll_interval_s)
            display_stop()
            result = {
                "trial_index": index,
                "stimulus": stimulus,
                "simulated_left_lick": lick_sent,
                "trial_outcome": task.trial_outcome,
                "final_state": task.state,
                "pump_requests": list(box.pump.requests[pump_request_start:]),
            }
            if on_trial_complete is not None:
                on_trial_complete(task, result)
            records.append(result)
        return {
            "status": "complete",
            "trial_count": len(records),
            "trials": records,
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


def _load_task_class(task_rule):
    """Load one supported legacy task state machine by its public rule name."""
    if task_rule == "first-rule":
        from go_nogo_firstrule import go_nogo_firstrule

        return go_nogo_firstrule
    if task_rule == "reversal":
        from go_nogo_reversal import go_nogo_reversal

        return go_nogo_reversal
    raise ValueError("task_rule must be 'first-rule' or 'reversal'")


def _prepare_hardware_bench(display_config_path, audio_config_path):
    """Prepare the suite-backed display/audio services without opening GPIO."""
    try:
        from rpi_vstim.audio import SoundDeviceAudio, load_pilot_clips
        from rpi_vstim.core.config import load_config
        from rpi_vstim.protocols.audio_pilot import ASSET_ROOT
    except ImportError as error:
        raise RuntimeError(
            "install rpi_vstim_suite into the Pi 5 task environment before this bench run"
        ) from error

    from .vstim_display import SuiteKmsGratingService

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
    try:
        audio_backend.prepare(clips, gains_db)
        audio_output = AsyncAudioOutput(audio_backend)
        display = SuiteKmsGratingService(display_config)
        return audio_backend, audio_output, display
    except Exception:
        try:
            if display is not None:
                display.stop()
        finally:
            if audio_output is not None:
                audio_output.close()
            else:
                audio_backend.close()
        raise


def _camera_recording_failed(statuses):
    """Return whether any required camera failed lifecycle or MP4 checks."""
    return any(
        camera.get("required", True)
        and (
            str(camera.get("state", "")).lower() != "completed"
            or camera.get("exit_status") != 0
            or camera.get("verification_state") != "recorded"
        )
        for camera in statuses
    )


def run_hardware_bench_session(
    *,
    display_config_path,
    audio_config_path,
    trial_sequence,
    task_rule="first-rule",
    record_cameras=False,
    camera_config_path=None,
    camera_output_root=Path("/tmp/rpi-gonogo-camera-bench"),
):
    """Run an ordered diagnostic task session using real stimuli, no GPIO.

    Inputs: VStim display/audio config Paths, a non-empty ordered trial
    sequence accepted by ``run_bench_session``, a task-rule string, and
    optional camera config/output Paths. Returns per-trial outcomes, display
    metadata, aggregate audio diagnostics and intercepted pump requests. The
    optional camera service starts once for the sequence. This is a bounded
    no-animal diagnostic, not the laboratory's randomized scientific runner.
    """
    task_class = _load_task_class(task_rule)
    audio_backend, audio_output, display = _prepare_hardware_bench(
        display_config_path, audio_config_path
    )
    box = None
    camera_recorder = None
    try:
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

        def capture_trial_display(_task, trial_result):
            trial_result["display"] = display.last_result()

        result = run_bench_session(
            task_class,
            box,
            _session_info(),
            trial_sequence,
            on_trial_complete=capture_trial_display,
        )
        # Close only after every queued stimulus and camera has finished.
        box.close()
        display.stop()
        audio_output.close()
        diagnostics = audio_backend.diagnostics()
        result["audio"] = diagnostics
        result["display"] = [trial.get("display") for trial in result["trials"]]
        if camera_recorder is not None:
            result["cameras"] = camera_recorder.statuses
            result["camera_session_root"] = str(camera_recorder.session_root)
            result["camera_recording_status"] = (
                "failed" if _camera_recording_failed(camera_recorder.statuses) else "complete"
            )
        if diagnostics["missed_requests"] or diagnostics["callback_status_errors"]:
            raise RuntimeError(f"audio diagnostics reported an error: {diagnostics}")
        return result
    finally:
        try:
            if box is not None:
                box.close()
        finally:
            try:
                display.stop()
            finally:
                audio_output.close()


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
    """Run one real display/audio trial with simulated input and no GPIO.

    Inputs are the rig config Paths and one Go/NoGo stimulus; optional lick
    simulation and camera options mirror ``run_hardware_bench_session``.
    Returns the historical single-trial result mapping for API compatibility.
    """
    sequence = ({"stimulus": stimulus, "simulate_left_lick": simulate_left_lick},)
    session_result = run_hardware_bench_session(
        display_config_path=display_config_path,
        audio_config_path=audio_config_path,
        trial_sequence=sequence,
        task_rule=task_rule,
        record_cameras=record_cameras,
        camera_config_path=camera_config_path,
        camera_output_root=camera_output_root,
    )
    trial = session_result["trials"][0]
    result = {
        **trial,
        "status": session_result["status"],
        "audio": session_result["audio"],
        "display": trial["display"],
    }
    for key in ("cameras", "camera_session_root", "camera_recording_status"):
        if key in session_result:
            result[key] = session_result[key]
    return result


def main(argv=None):
    """Run one bench trial or the fixed four-outcome diagnostic sequence."""
    parser = argparse.ArgumentParser(
        description=(
            "Run a Pi 5 bench trial or bounded session matrix. Licks are simulated "
            "and reward/vacuum never drive GPIO."
        )
    )
    parser.add_argument("--display-config", required=True, type=Path)
    parser.add_argument("--audio-config", required=True, type=Path)
    parser.add_argument("--stimulus", choices=("go", "nogo"), default="go")
    parser.add_argument("--task-rule", choices=("first-rule", "reversal"), default="first-rule")
    parser.add_argument(
        "--session-matrix",
        action="store_true",
        help="run Go hit/miss and NoGo correct-reject/false-alarm in one task session",
    )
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
    if args.session_matrix:
        if args.task_rule != "first-rule":
            parser.error("--session-matrix currently covers the first-rule task only")
        result = run_hardware_bench_session(
            display_config_path=args.display_config.expanduser(),
            audio_config_path=args.audio_config.expanduser(),
            trial_sequence=BENCH_SESSION_MATRIX,
            task_rule=args.task_rule,
            record_cameras=args.record_cameras,
            camera_config_path=args.camera_config.expanduser() if args.camera_config else None,
            camera_output_root=args.camera_output_root.expanduser(),
        )
    else:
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
