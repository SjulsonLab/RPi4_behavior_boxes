# Pi 5 Go/NoGo staged test plan

This branch is isolated from the working Pi 4 checkout. Its fake-service tests
do not access GPIO, a display, speakers, or a camera. A display-only grating
smoke is available. It does not launch the task or access other hardware. The
full task still needs its Pi 5 launcher, audio device, lick inputs, and
session/camera services before an animal session.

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
python -m pip install "setuptools>=68"
python -m pip install --no-build-isolation -e ~/rpi_vstim_suite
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

## 5. Run the display-only Go/NoGo grating smoke

Install the VStim suite into the task environment as described above. The
profile previously passed configuration validation and the KMS display probe.
Run one three-second grating directly through the suite's KMS sequence API:

```sh
python -m gonogo_pi5.vstim_display \
  --config ~/rpi_vstim_suite/config/rigs/pi5_natural_image_demo.example.toml \
  --stimulus go
```

Use `--stimulus nogo` for the 180-degree NoGo grating. This display-only smoke
uses the VStim version-matched frame metadata and photodiode pixels, opens the
stimulus display, and does not start audio, GPIO, cameras, or the task state
machine. It should complete 179 frames at the example 59.82 Hz mode. Measure
actual visual onset and grating direction on the bench before relying on it.

The full task runner still requires integration with the approved VStim
services. A physical audio pilot also requires a detected USB audio adapter and
speaker. Exercise lick inputs, reward outputs, camera/session binding, and
emergency cleanup only after the launcher and service wiring are ready.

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
