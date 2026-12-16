"""Tests for the bounded multi-trial Pi 5 smoke-session orchestration."""

from gonogo_pi5.bench import BenchPump, run_bench_session


class FakeVideoBox:
    def __init__(self):
        self.pump = BenchPump()
        self.event_list = []
        self.display = FakeDisplay()
        self.video_starts = 0
        self.video_stops = 0

    def video_start(self):
        self.video_starts += 1

    def video_stop(self):
        self.video_stops += 1


class FakeDisplay:
    def __init__(self):
        self.stop_count = 0

    def stop(self):
        self.stop_count += 1


class FakeSessionTask:
    def __init__(self, **kwargs):
        self.box = kwargs["box"]
        self.state = "standby"
        self.trial_outcome = 0
        self.trial_starts = 0
        self.session_starts = 0
        self.session_ends = 0

    def start_session(self):
        self.session_starts += 1
        self.box.video_start()

    def go_trial_start(self):
        assert self.box.display.stop_count == self.trial_starts
        self.trial_starts += 1
        self.state = "reward_available"

    def nogo_trial_start(self):
        assert self.box.display.stop_count == self.trial_starts
        self.trial_starts += 1
        self.state = "lick_count"

    def run_go(self):
        if self.box.event_list:
            self.box.event_list.pop(0)
            self.box.pump.reward("1", 0.03, 0.01, 6)
            self.box.pump.reward("vacuum", 0.1, 0.1, 1)
            self.trial_outcome = 1
        else:
            self.trial_outcome = 2
        self.state = "standby"

    def run_nogo(self):
        if self.box.event_list:
            self.box.event_list.pop(0)
            self.trial_outcome = 4
        else:
            self.trial_outcome = 3
        self.state = "standby"

    def end_session(self):
        self.session_ends += 1
        self.box.video_stop()

    def emergency_stop_all_cues(self):
        return None


def test_smoke_session_runs_all_outcomes_with_one_session_lifecycle():
    box = FakeVideoBox()
    trial_sequence = (
        {"stimulus": "go", "simulate_left_lick": True},
        {"stimulus": "go", "simulate_left_lick": False},
        {"stimulus": "nogo", "simulate_left_lick": False},
        {"stimulus": "nogo", "simulate_left_lick": True},
    )

    result = run_bench_session(
        FakeSessionTask,
        box,
        {},
        trial_sequence,
        timeout_s=1,
        poll_interval_s=0,
    )

    assert result["status"] == "complete"
    assert [trial["trial_outcome"] for trial in result["trials"]] == [1, 2, 3, 4]
    assert [trial["stimulus"] for trial in result["trials"]] == ["go", "go", "nogo", "nogo"]
    assert [trial["simulated_left_lick"] for trial in result["trials"]] == [True, False, False, True]
    assert box.video_starts == 1
    assert box.video_stops == 1
    assert box.display.stop_count == 4
    assert result["pump_requests"] == [("1", 0.03, 0.01, 6), ("vacuum", 0.1, 0.1, 1)]
    assert box.pump.hardware_accessed is False


def test_invalid_session_plan_is_rejected_before_session_start():
    box = FakeVideoBox()

    try:
        run_bench_session(FakeSessionTask, box, {}, [{"stimulus": "other"}])
    except ValueError as error:
        assert "stimulus" in str(error)
    else:
        raise AssertionError("invalid smoke session was accepted")

    assert box.video_starts == 0


def test_trial_timeout_runs_session_cleanup():
    box = FakeVideoBox()

    class StuckTask(FakeSessionTask):
        def run_go(self):
            return None

    clock = iter((0.0, 0.6, 1.2))
    try:
        run_bench_session(
            StuckTask,
            box,
            {},
            [{"stimulus": "go", "simulate_left_lick": False}],
            timeout_s=0.5,
            poll_interval_s=0,
            monotonic=lambda: next(clock),
        )
    except TimeoutError:
        pass
    else:
        raise AssertionError("stuck trial did not time out")

    assert box.video_starts == 1
    assert box.video_stops == 1


def test_session_matrix_cli_dispatches_fixed_four_outcome_sequence(monkeypatch, capsys):
    from gonogo_pi5 import bench

    captured = {}

    def fake_session(**kwargs):
        captured.update(kwargs)
        return {"status": "complete", "trial_count": 4, "trials": []}

    monkeypatch.setattr(bench, "run_hardware_bench_session", fake_session)
    exit_code = bench.main(
        [
            "--display-config", "display.toml",
            "--audio-config", "audio.toml",
            "--session-matrix",
            "--record-cameras",
        ]
    )

    assert exit_code == 0
    assert [
        (trial["stimulus"], trial["simulate_left_lick"])
        for trial in captured["trial_sequence"]
    ] == [("go", True), ("go", False), ("nogo", False), ("nogo", True)]
    assert captured["record_cameras"] is True
    assert '"trial_count": 4' in capsys.readouterr().out
