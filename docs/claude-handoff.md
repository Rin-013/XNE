# XNE handoff for Claude

**Project work is paused at the owner's request.** Resume only when the
owner asks. The next autofocus task is to detect paired views captured
at different times, even when both images appear valid.

## Goal and limits

Improve autofocus and computational photography on the Fujifilm X-H1.
The owner reports firmware 2.15 and wants a safe return to stock if
anything goes wrong. The project has no verified on-camera deployment
or rollback path and no dependable installation date.

Read [SAFETY.md](../SAFETY.md) first, then [AGENTS.md](../AGENTS.md),
[ROADMAP.md](../ROADMAP.md) and [the deployment review](public-hardware-research.md#x-h1-215-deployment-review).
Work offline on XNE code and existing sanitized evidence. No camera
connection, commands, lens actuation, installation, SD boot or flashing.
Further proprietary firmware analysis is on hold pending resolution of
the usage restrictions recorded in the review. Keep firmware, dumps,
identifiers, photos, derived image files and local logs out of Git and
external services. Keep the repair warning in the README and SAFETY.md.

## Use the existing Mac checkout

- MacBook Air M2, 16 GB, native arm64 macOS. Use the project `.venv`.
  The last recorded environment used Python 3.13.7 and Apple Clang 21.
- [XNE](https://github.com/Rin-013/XNE), branch `bootstrap/xne`,
  [PR 1](https://github.com/Rin-013/XNE/pull/1). Inspect status before
  updating anything. The existing Mac checkout includes ignored test
  fixtures and logs that are unavailable in a fresh clone.
- [FujiMod](https://github.com/justjake/fujimod) is a separate sibling
  checkout at `../fujimod`, HEAD `f10731754c03ee7ddfe2aa751c7b8d1907c86b92`.
  Treat its local emulator changes as valuable. Keep repositories separate.
- For background see [desktop handoff](desktop-handoff.md),
  [emulator bring-up](emulator-bringup.md), [emulator frontier](../evidence/emulator-frontier.json)
  and [workstream ownership](swarm.md). The older PowerShell instructions
  are background for this Mac session. The removable photos drive can stay out.

## What the evidence establishes

- Actual X-H1 2.15 application code issued lens requests in the local
  emulator. With simulated optics and travel, [guest AF-S](xh1-startup-analysis.md#scan-duration-and-sustained-af-s)
  held the ideal grating for 17 green frames from near and far. Flat,
  frozen, unreachable and idle controls stayed unconfirmed. The archived
  [AF-C motion runs](xh1-startup-analysis.md#af-c-after-acquisition) failed
  to reacquire. Full ROM boot and physical calibration remain open.
- XNE's predictor runs separately in offline C, Python and ARM tests.
  The split-pupil inputs and timing are simulated. In `0c06b90` and
  `18cdab2`, [silent loss handling](embedded-runtime.md#silent-frame-loss-after-a-focus-move)
  matched explicit loss in 1,024 runs. Reversals fell from 201 to 178,
  moving error rose 0.20%, and 1,860 ARM observations matched native C.
- [Burst Review](../README.md#offline-focus-tools) works on the Mac.
  Commits `1388cfe` and `56baa9f` added RAW exposure and clipping preview.
  No evidence yet shows XNE beating stock AF on a physical camera.

## Incomplete paired images

Two frames with complementary missing regions could combine into a false
±103-unit move. The edit requires horizontal detail in both halves of
both pupil images before combining observations. A damaged pair clears
retry history. The Python reference also checks lens position before
trying the two-frame estimate. A legitimate short-to-long exposure
transition at the same position must still work.

- Implementation: `runtime/phase.c`, `runtime/phase.h`,
  `tools/check_xh1_pupil.py`, `tools/check_xh1_pursuit.py`.
- Tests include `tests/arm_phase_stream.c`, `tests/test_xh1_dim.py`,
  `tests/test_xh1_faint.py` and `tests/test_xh1_residuals.py`.
- Local evidence in ignored `artifacts/af-pair/`: `before.log` showed
  56 moves each way. `after.log` showed 112 abstentions. The 20 focused
  tests in `smoke.log` passed. Build and link logs exist. The generated
  and cached-noise CSVs both matched the preceding `artifacts/af-gap/`
  reports byte for byte, 1,280 rows each. The ARM stream and pursuit
  checks completed under Unicorn and passed native sanitizer checks.

## Reproducing the checks on the original Mac

Run from the existing checkout. Review the diff and local scripts first.
The scripts below are ignored Mac-specific helpers, available only in
this workspace. They write logs under `artifacts/af-pair/`.

```sh
git status -sb
git diff --check
git diff -- runtime tools tests
.venv/bin/python -m unittest tests.test_phase tests.test_xh1_dim tests.test_xh1_faint -v
sh artifacts/af-pair/check.sh
sh artifacts/af-pair/native.sh
sh artifacts/af-pair/build.sh
sh artifacts/af-pair/compile.sh
sh artifacts/af-pair/pair.sh
sh artifacts/af-pair/arm.sh
```

Check each exit status. The full check runs discovery and seed 42
benchmarks with and without the existing FocusNet weights. The native
suite covers the public RAF and desktop tests. The ARM scripts exercise
XNE alone and require local Unicorn JIT support. Check both successful
completion and rejection of a deliberately truncated run. Retain raw
logs locally. Document negative findings and commit verified changes
in small local commits with explicit file paths.

**Next unresolved fault.** Two individually valid pupil images taken
one frame apart can mimic true defocus during lateral motion. Consider
independent source timestamps or frame IDs for each pupil before the
watchdog dispatches either worker. Test stale left, stale right, late
delivery and fresh identical pixels. Preserve the guest fallback on a
mismatch. No physical source of such timestamps has been established.

## What would change the deployment decision

Require independent evidence on the exact X-H1 and 2.15 of reversible
temporary execution and restoration to known stock behavior after a
failure. [FujiMod's X-H1 page](https://fujimod.com/bodies/x-h1/) recorded
no development progress at the last check. Its [general recovery guide](https://fujimod.com/recovery/)
does not establish X-H1 recovery. [Fujifilm's troubleshooting guide](https://fujifilm-dsc.com/en-int/manual/error_message_recovery/)
describes same-version or older files as no upgrade and directs some
failures to service. A settings backup or a copy of 2.15 is insufficient.

Any hardware session needs separate owner approval. Before control
integration, verify real inputs and timing, resource limits, calibrated
lens bounds, watchdog and fallback. Compare stock and candidate AF on
independent matched trials under the roadmap criteria. Keep the best
classical predictor if neural methods lose. Continue useful Mac features
while on-camera feasibility remains open.
