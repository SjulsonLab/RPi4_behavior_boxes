# Go/NoGo Pi 5 compatibility layer

**Status: WIP; not ready for animal sessions.** See [TESTING.md](TESTING.md) for the staged validation plan.

This package begins a Pi 5 port while retaining the current Go/NoGo task logic
and drifting gratings. It does not import or modify the Pi 4 GPIO backend when
an injected box is supplied. The original `go_nogo` branch remains the working
Pi 4 version; this work lives on `pi5-gonogo`.

## Preserved cues

Defaults match `visual_stimuli/vstest.py`:

| Cue | Duration | Angle | Spatial frequency | Temporal frequency |
|---|---:|---:|---:|---:|
| Go | 3 s | 90° | 0.1 | 2 Hz |
| NoGo | 3 s | 180° | 0.1 | 2 Hz |

`StimulusConfig` lets the deployment set cue names and timings. The initial
mapping is Go=`buzz`, NoGo=`white_noise`, using the clip names in the VStim
suite. Confirm this mapping and calibrate sound level/onset against the existing
rig before using it with animals. The `beep` clip is available as an alternative.

## Adapter boundary

`Pi5BehaviorBox` accepts four deployment-owned services:

- `display.present_grating(spec)` bridges grating specifications to the Pi 5
  display stack;
- `audio.play(clip_name)` uses the already-preloaded persistent audio stream;
- `pump.reward(port, duration, interval, count)` drives the existing reward
  calls;
- `video.start()` and `video.stop()` own camera/session recording.

This is intentionally a dependency-injection seam. It does not claim to provide
an untested Pi 5 renderer, GPIO map, reward calibration, or camera setup. Supply
service implementations from the Pi 5 rig configuration, then pass the box to
`go_nogo_firstrule(..., box=box)` or `go_nogo_reversal(..., box=box)`. The legacy
Pi 4 backend is imported only when those classes are constructed without a box.

## Current validation status

The VStim suite documents Pi 5 KMS natural-image presentation and preloaded USB
audio, but says its drifting-grating planner is not yet connected to the current
KMS runner. Therefore this adapter boundary is not ready for animal-facing use
until the Pi 5 grating presenter is implemented and visually/timing calibrated.
The Go/NoGo control loop, task logging and monitor process protocol also still
need a Pi 5 session runner. No live hardware was available for this port.

Use the monitor's documented `unix_json_v1` owner socket for process lifecycle
and status when adding that runner. Keep the trial state machine as the owner of
stimulus timing and trial data; monitor telemetry must remain observational.
