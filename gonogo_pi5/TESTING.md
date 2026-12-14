# Pi 5 Go/NoGo WIP test sequence

This branch is a work in progress. The first checks exercise only the adapter
contracts. They do not prove that the Go/NoGo task, KMS gratings, reward path,
or rig-monitor controls work on a Pi 5. Do not use this branch for animal
sessions.

## 1. Check out the branch without disturbing the Pi 4 checkout

Use a separate clone or Git worktree on the Pi 5. Keep the existing Pi 4
checkout on its current branch.

```sh
git fetch origin
git switch --track origin/pi5-gonogo
```

If the branch already exists locally, switch to it instead of creating a second
tracking branch.

## 2. Confirm the Python target

The VStim suite documents Python `>=3.13,<3.14`. Once connected to the Pi, check
the interpreter selected by the task environment:

```sh
python3 --version
python3.13 --version
```

The Go/NoGo repository does not yet declare Python or pin its dependencies. Do
not assume that a successful run under another interpreter proves the 3.13.5
runtime is ready. Add and review a reproducible environment before relying on
this branch.

## 3. Run repository checks on the development machine

From the repository root, in the project environment:

```sh
python -m unittest discover -s tests -v
python -m compileall -q gonogo_pi5 go_nogo_firstrule.py go_nogo_reversal.py
```

The adapter unit tests use fake display, audio, reward, and video services. They
must not access GPIO, play physical audio, or open a display.

## 4. Smoke-test task construction with fake services

After the task dependencies are installed, construct both first-rule and
reversal task objects with a `Pi5BehaviorBox` backed entirely by fakes. Verify
that both begin in `standby`, and exercise Go and NoGo transitions while
recording fake display/audio/reward calls. Confirm trial-state timings and data
against the existing Pi 4 behavior before connecting physical services.

This test is not yet automated in this WIP. The first attempted smoke check in
the current development environment could not import the task classes because
`transitions` is not installed there.

## 5. Validate VStim suite services independently on the Pi 5

Follow the VStim suite's own setup and rig profile. Start with its diagnostics
and simulated audio pilot; do not start the Go/NoGo task yet. Confirm the suite
loads the preloaded `beep`, `buzz`, and `white_noise` clips and that the selected
USB output is the intended device.

## 6. Add and test the missing hardware bindings

Before connecting this task to the rig, implement and fake-test concrete service
adapters for:

- the Pi 5 KMS grating presenter, including the preserved angle, spatial and
temporal frequency, duration, gray level, and display geometry;
- lick inputs and reward outputs using the assigned Pi 5 GPIO profile;
- camera/session recording, if used by this rig;
- the runner's session data and shutdown behavior.

The VStim suite currently documents its drifting-grating planner as not yet
connected to the KMS display runner. This is a hard blocker for visual
validation: do not substitute natural images or assume the Pi 4 `.dat` files
work on the Pi 5.

## 7. Check monitor compatibility in simulation

Add the process-side `unix_json_v1` control socket expected by
`rpi_rig_monitor`. In simulation, verify status, start, stop, abort, request ID
echoing, and clean terminal-state reporting. Keep monitor telemetry observational
and verify that it cannot change trial timing or scientific logs.

## 8. Run bench checks before animal-facing calibration

With an operator present and no animal connected, validate each output and
input against the approved rig wiring and profile. Measure visual and acoustic
onset, audio level at the subject position, lick detection, reward volume, and
camera timestamps. Confirm the actual Go/NoGo audio mapping with the experimenter;
the current `buzz`/`white_noise` defaults are provisional. Do not proceed to
animal sessions until the team accepts these measurements and the task/monitor
integration results.
