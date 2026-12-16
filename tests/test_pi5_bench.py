"""Bench-run helpers must log outputs and complete a bounded task trial."""

import unittest

from gonogo_pi5.bench import BenchPump, run_single_trial


class FakeBox:
    def __init__(self):
        self.pump = BenchPump()
        self.treadmill = False
        self.event_list = []
        self.closed = False
        self.video_started = False
        self.video_stopped = False

    def video_start(self):
        self.video_started = True

    def video_stop(self):
        self.video_stopped = True

    def close(self):
        self.closed = True


class FakeTask:
    def __init__(self, **kwargs):
        self.box = kwargs["box"]
        self.state = "standby"
        self.trial_outcome = 0
        self.trial_running = False
        self.steps = 0
        self.ended = False

    def start_session(self):
        self.box.video_start()

    def go_trial_start(self):
        self.state = "reward_available"
        self.trial_running = True

    def run_go(self):
        self.steps += 1
        if self.box.event_list and self.box.event_list.pop(0) == "left_entry":
            self.box.pump.reward("1", 0.03, 0.01, 6)
            self.trial_outcome = 1
        else:
            self.trial_outcome = 2
        self.state = "standby"
        self.trial_running = False

    def end_session(self):
        self.box.video_stop()
        self.box.close()
        self.ended = True

    def emergency_stop_all_cues(self):
        self.box.close()


class Pi5BenchTests(unittest.TestCase):
    def test_bench_pump_records_without_actuating(self):
        pump = BenchPump()

        pump.reward("1", 0.03, 0.01, 6)
        pump.reward("vacuum", 0.1, 0.1, 1)

        self.assertEqual(
            pump.requests,
            [("1", 0.03, 0.01, 6), ("vacuum", 0.1, 0.1, 1)],
        )
        self.assertFalse(pump.hardware_accessed)

    def test_single_trial_starts_and_cleans_up_task(self):
        box = FakeBox()

        result = run_single_trial(
            FakeTask,
            box,
            {"lockout_length": 1, "normal_iti_length": 1, "punishment_iti_length": 1},
            stimulus="go",
            timeout_s=1,
            poll_interval_s=0,
        )

        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["stimulus"], "go")
        self.assertEqual(result["trial_outcome"], 2)
        self.assertEqual(result["pump_requests"], [])
        self.assertTrue(box.video_started)
        self.assertTrue(box.video_stopped)
        self.assertTrue(box.closed)

    def test_single_trial_rejects_unknown_stimulus_before_start(self):
        box = FakeBox()

        with self.assertRaises(ValueError):
            run_single_trial(FakeTask, box, {}, stimulus="unexpected")

        self.assertFalse(box.video_started)

    def test_simulated_lick_is_logged_without_opening_gpio(self):
        box = FakeBox()

        result = run_single_trial(
            FakeTask,
            box,
            {},
            stimulus="go",
            simulate_left_lick=True,
            timeout_s=1,
            poll_interval_s=0,
        )

        self.assertTrue(result["simulated_left_lick"])
        self.assertEqual(result["trial_outcome"], 1)
        self.assertEqual(result["pump_requests"], [("1", 0.03, 0.01, 6)])
        self.assertFalse(box.pump.hardware_accessed)


if __name__ == "__main__":
    unittest.main()
