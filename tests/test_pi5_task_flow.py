"""Task state-machine smoke tests using only injected fake services."""

import importlib.util
import unittest
from unittest.mock import patch

from gonogo_pi5.adapters import Pi5BehaviorBox
from gonogo_pi5.stimulus_config import DEFAULT_CONFIG


class FakePump:
    def __init__(self):
        self.rewards = []

    def reward(self, *args):
        self.rewards.append(args)


class FakeDisplay:
    def __init__(self):
        self.specs = []

    def present_grating(self, spec):
        self.specs.append(spec)


class FakeAudio:
    def __init__(self):
        self.clips = []
        self.stopped = 0

    def play(self, clip_name):
        self.clips.append(clip_name)

    def stop(self):
        self.stopped += 1


class FakeVideo:
    def start(self):
        pass

    def stop(self):
        pass


_TASK_DEPENDENCIES = ("numpy", "transitions", "icecream", "colorama")
_MISSING_TASK_DEPENDENCIES = [
    dependency for dependency in _TASK_DEPENDENCIES
    if importlib.util.find_spec(dependency) is None
]

if not _MISSING_TASK_DEPENDENCIES:
    from transitions import State
    from transitions.extensions.states import Timeout

    from go_nogo_firstrule import go_nogo_firstrule
    from go_nogo_reversal import go_nogo_reversal


@unittest.skipIf(
    _MISSING_TASK_DEPENDENCIES,
    "task dependencies unavailable: " + ", ".join(_MISSING_TASK_DEPENDENCIES),
)
class Pi5TaskFlowTests(unittest.TestCase):
    def setUp(self):
        self.display = FakeDisplay()
        self.audio = FakeAudio()
        self.pump = FakePump()
        self.box = Pi5BehaviorBox(self.pump, self.display, self.audio, FakeVideo())
        self.session_info = {
            "lockout_length": 60,
            "normal_iti_length": 60,
            "punishment_iti_length": 60,
            "solenoid_blink_duration": 0.03,
            "vacuum_duration": 0.1,
        }

        # Let tests drive timeout transitions explicitly so no wall-clock timer
        # can race a fake event in the middle of a test.
        timeout_enter = patch.object(
            Timeout,
            "enter",
            lambda state, event_data: State.enter(state, event_data),
        )
        timeout_enter.start()
        self.addCleanup(timeout_enter.stop)

    def _make_task(self, task_class):
        task = task_class(
            name="pi5_fake_task",
            session_info=self.session_info,
            box=self.box,
        )
        task.countdown_trial = lambda _duration: self.box.event_list.append(
            "trial countdown ends"
        )
        task.countdown_iti = lambda _duration: self.box.event_list.append(
            "extra_iti countdown ends"
        )
        return task

    def test_first_rule_go_hit_returns_to_standby_with_fake_services(self):
        task = self._make_task(go_nogo_firstrule)

        task.go_trial_start()
        self.assertEqual(task.state, "vstim_go")
        self.assertEqual(self.display.specs, [DEFAULT_CONFIG.go])
        self.assertEqual(self.audio.clips, ["buzz"])

        task.start_reward_available()
        self.box.event_list.clear()  # Replace the fake countdown with a lick.
        self.box.event_list.append("left_entry")
        task.run_go()

        self.assertEqual(task.state, "temp1")
        self.assertEqual(task.trial_outcome, 1)
        self.assertEqual(self.pump.rewards[0][0], "1")

        task.start_reward_lockout_temp1()
        task.start_vacuum_reward_lockout()
        task.run_go()  # vacuum -> assessment
        task.run_go()  # assessment -> normal ITI
        task.start_extra_iti_normal()
        task.run_go()  # fake ITI completion -> standby

        self.assertEqual(task.state, "standby")
        self.assertFalse(task.trial_running)
        self.assertGreaterEqual(self.audio.stopped, 1)
        self.assertIn("vacuum", [reward[0] for reward in self.pump.rewards])

    def test_reversal_nogo_false_alarm_uses_reversed_cue_and_finishes(self):
        task = self._make_task(go_nogo_reversal)

        task.nogo_trial_start()
        self.assertEqual(task.state, "vstim_nogo")
        self.assertEqual(self.display.specs, [DEFAULT_CONFIG.go])
        self.assertEqual(self.audio.clips, ["buzz"])

        task.start_lick_count()
        self.box.event_list.clear()  # Replace the fake countdown with a lick.
        self.box.event_list.append("left_entry")
        task.run_nogo()

        self.assertEqual(task.state, "temp2")
        self.assertEqual(task.trial_outcome, 4)
        task.start_vacuum_temp2()
        task.run_nogo()  # vacuum -> assessment and stop the active cue
        task.run_nogo()  # false alarm -> punishment ITI
        self.assertEqual(task.state, "punishment_iti")

        task.start_extra_iti_punishment()
        task.run_nogo()  # fake ITI completion -> standby

        self.assertEqual(task.state, "standby")
        self.assertFalse(task.trial_running)
        self.assertGreaterEqual(self.audio.stopped, 1)
        self.assertEqual(self.pump.rewards, [])


if __name__ == "__main__":
    unittest.main()
