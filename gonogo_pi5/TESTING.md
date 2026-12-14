# Pi 5 Go/NoGo staged test plan

This branch is isolated from the working Pi 4 checkout. Its fake-service tests
do not access GPIO, a display, speakers, or a camera. It is not yet ready for an
animal session: final display geometry, the KMS frame factory, GPIO polarity,
reward calibration, camera/session binding, and the launch profile still need
rig-owner confirmation and bench validation.

## 1. Keep the Pi 4 checkout untouched

Use the separate Pi 5 test clone already created by the lab. From that clone:

```sh
git fetch origin
git switch pi5-gonogo
git pull --ff-only
git status --short --branch
```

The existing Pi 4 clone stays on its current branch. Check that the reported
branch is `pi5-gonogo` before continuing.

## 2. Confirm Python and prepare the environment

The verified lab image reported Python 3.13.5. Check the selected interpreter:

```sh
python3 --version
python3.13 --version
```

Install `uv` using the lab's approved method, then create the task environment:

```sh
uv sync
```

If using the separate VStim suite checkout for the concrete KMS/audio services,
install that checkout into this same environment using its local path (on the
lab Pi, this is normally `~/rpi_vstim_suite`):

```sh
uv pip install --python .venv/bin/python -e ~/rpi_vstim_suite
```

Do not mix Python environments: the Go/NoGo runner, its task dependencies, and
the imported VStim service modules must use the same Python 3.13 environment.

## 3. Run fake and numerical checks

```sh
uv run pytest -q
uv run python -m unittest tests.test_pi5_adapters tests.test_stimulus_config -v
uv run python -m compileall -q gonogo_pi5 go_nogo_firstrule.py go_nogo_reversal.py
```

The tests cover preserved grating specifications, lazy frame generation and
frame count, asynchronous audio calls, output interlocks, runtime state files,
monitor request IDs/lifecycle, and fake Go/NoGo trials. No real outputs should
activate during these checks.

## 4. Validate the VStim suite separately

In its own documented setup, run the suite doctor and simulated audio pilot.
Confirm the output device and that `buzz` and `white_noise` are preloaded. The
Go/NoGo code must use those preloaded clips; it must not read audio from an SD
card. Then verify the display connector and mode with the suite tools.

## 5. Bind the suite services and configure the real rig

Before opening the task on the rig, supply a version-matched
`DisplaySequenceFrame` factory for `KmsGratingPresenter`, the approved screen
width/height/viewing distance, and session-owned KMS/audio services. Confirm
frame count, actual realized drift rate, visual orientation, and frame
continuity on the Pi. The current 59.82 Hz example predicts 179 frames and about
1.93 Hz for the default 2 Hz request under the example geometry; measure using
the actual viewing distance and screen.

Have the hardware owner confirm the exact GPIO map and active levels. Keep the
reward and vacuum disabled until that is recorded. Then verify lick inputs,
reward pulse timing/volume, vacuum behavior, audio level/onset, camera timing,
and emergency cleanup on a no-animal bench. The legacy task requests six short
reward pulses; check that against the Pi 5 driver before connecting it.

## 6. Exercise the monitor process protocol

Run the fake-backed Unix JSON v1 tests. Verify `status`, `start`, `stop`, and
`abort`, response `request_id` echoing, terminal state persistence, and cleanup
callbacks. The monitor is observational; it must not drive trial timing or
rewrite scientific session records. The task-specific process launcher must
compose `ProcessTaskRuntime` with the approved session runner and service
factories before the GUI can launch a real task.

Only proceed to an animal session after the lab accepts the display/audio
measurements, GPIO wiring/polarity, reward calibration, session records, and
monitor integration.
