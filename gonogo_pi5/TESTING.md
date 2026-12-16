# Pi 5 Go/NoGo staged test plan

This branch is isolated from the working Pi 4 checkout. Its fake-service tests
do not access GPIO, a display, speakers, or a camera. A one-trial bench runner
can use the real display and speakers while simulating lick input and keeping
reward/vacuum requests non-actuating. Animal sessions still require physical
lick inputs, approved output wiring, session/camera services, and monitor
integration.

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

## 6. Run one task trial on the rig without an animal

This bench run opens the real KMS display and preloaded USB audio device. It
does not open GPIO, activate reward or vacuum, or create an experimental
session. Pump requests are logged in the JSON result. Without
`--simulate-left-lick`, Go should finish as a miss and NoGo as a correct
reject. The synthetic lick option exercises the response branch and logs any
would-be reward request without actuating it.

```sh
uv run python -m gonogo_pi5.bench \
  --display-config ~/rpi_vstim_suite/config/rigs/pi5_natural_image_demo.example.toml \
  --audio-config ~/rpi_vstim_suite/config/rigs/pi5_audio_pilot.example.toml \
  --stimulus go
```

Repeat with `--stimulus nogo`. To exercise the synthetic lick branch, add
`--simulate-left-lick` to either command. Confirm the displayed grating,
audible cue, completion status, and output request log. Stop with Ctrl+C if
the display or sound does not behave as expected.

### Add both cameras to the no-animal bench run

The rig profile also contains stable camera topology identities.
`--record-cameras` reads those identities only; it does not load natural-image
assets or run a natural-image protocol. Camera capture starts before the
Go/NoGo trial and stops during task cleanup. Each MP4 and the VStim camera
manifest are written below a unique directory in
`/tmp/rpi-gonogo-camera-bench` by default. This is disposable bench output,
not an experimental session or a destination for animal recordings.

```sh
uv run python -m gonogo_pi5.bench \
  --display-config ~/rpi_vstim_suite/config/rigs/pi5_natural_image_demo.example.toml \
  --audio-config ~/rpi_vstim_suite/config/rigs/pi5_audio_pilot.example.toml \
  --stimulus go \
  --record-cameras
```

The JSON result lists resolved identities, recording paths, and post-stop
verification state. A missing required camera or failed MP4 verification
produces `camera_recording_status: failed` and a nonzero exit status. SSH
preview is not requested, so the command records without opening preview
windows.

### Run all four outcomes in one bounded smoke session

This runs the actual first-rule task state machine across four ordered trials
with one session start/stop and one continuous camera recording. Licks are
simulated, while reward and vacuum remain intercepted by `BenchPump`.

```sh
uv run python -m gonogo_pi5.bench \
  --display-config ~/rpi_vstim_suite/config/rigs/pi5_natural_image_demo.example.toml \
  --audio-config ~/rpi_vstim_suite/config/rigs/pi5_audio_pilot.example.toml \
  --session-matrix \
  --record-cameras
```

The expected trial outcomes are `1, 2, 3, 4` in order. This confirms repeated
task-state and camera lifecycle handling, but does not invoke the original
randomized session schedule or create scientific session data.

## 7. Exercise the monitor process protocol

Run the fake-backed Unix JSON v1 tests. Verify `status`, `start`, `stop`, and
`abort`, response `request_id` echoing, terminal state persistence, and cleanup
callbacks. The monitor is observational; it must not drive trial timing or
rewrite scientific session records. The task-specific process launcher must
compose `ProcessTaskRuntime` with the approved session runner and service
factories before the GUI can launch a real task.

Only proceed to an animal session after the lab accepts the display/audio
measurements, physical lick inputs, GPIO wiring/polarity, reward calibration,
session records, and monitor integration.
