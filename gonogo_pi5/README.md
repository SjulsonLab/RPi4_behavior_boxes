# Go/NoGo Pi 5 compatibility layer

**Status: pre-bench software; not ready for animal sessions.** The Pi 4
checkout and task branch remain unchanged.

## Preserved stimuli

The task retains 3 second drifting gratings: Go at 90 degrees and NoGo at 180
degrees, each at 0.1 cycles/degree and requested 2 Hz. Audio mapping is confirmed
as Go=`buzz` and NoGo=`white_noise`, loaded from the Pi 5 VStim suite.

`GratingRenderer` uses the legacy integer pixel shift rule and lazily produces
RGB565 frames. Because the integer shift may quantize the requested drift rate,
`describe()` reports the realized rate and frame count for the session record.
`KmsGratingPresenter` submits one frame at a time. Its injected frame factory
must build the `DisplaySequenceFrame` type from the exact installed VStim suite
version; do not guess its event and photodiode metadata fields.

## Runtime boundaries

`Pi5BehaviorBox` injects display, audio, reward and video services into the
existing task classes. Wrap the suite's blocking audio `play()` service in
`AsyncAudioOutput` so a 3 second clip does not block a task state transition.
`MonitorServer` provides a separate Unix JSON v1 process endpoint for status,
start, stop and abort. Monitor requests do not own trial timing or scientific
data; those remain task-owned.

`ProcessTaskRuntime` owns monitor lifecycle callbacks and writes the latest
session state atomically to a JSON artifact. Those callbacks still need to be
composed with the lab's full task runner and validated hardware services.

Wrap the real pump with `SafetyGatedPump` and an `OutputSafetyConfig` before
passing it to `Pi5BehaviorBox`. Missing pin, active logic level, or explicit
bench approval blocks the reward/vacuum call. This gate does not initialize
GPIO or choose any wire mapping. The legacy task asks for six short reward
pulses. The lab must confirm the pulse pattern against Pi 5 hardware, pin
assignment, polarity and delivered volume before approving the config. Camera
recording and session data paths also require a rig-specific service adapter.

## Setup and checks

Python is constrained to 3.13.x to match the tested Pi 5 runtime. In the branch
checkout, install task dependencies with `uv sync` and run:

```sh
uv run pytest -q
uv run python -m compileall -q gonogo_pi5 go_nogo_firstrule.py go_nogo_reversal.py
```

See [TESTING.md](TESTING.md) for adding the local VStim suite checkout to this
same Python environment.

The renderer, KMS sequence submission and monitor protocol still need bench
measurement on the Pi 5. Configure its actual display geometry and check frame
continuity, visual onset, audio level/onset, lick inputs, reward volume and
shutdown behavior before any animal run.
