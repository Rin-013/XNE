# XNE roadmap for the Fujifilm X-H1

The first release should help the X-H1 acquire focus faster and keep a
moving subject sharp. Start with one body, firmware version and lens.
Expand only after measuring a repeatable improvement. On-camera execution
and recovery are open feasibility questions. There is no installable build.

## Starting point

- [x] M0 — Run host simulations, train FocusNet and compare classical
  predictors. Keep the [five-sample fit](docs/focus-comparison.md) as a
  baseline. It led on time in focus across seven synthetic scenarios.
- [x] M2 — Run real X-H1 2.15 application code in a separate, locally
  modified FujiMod checkout. The [paired runs](evidence/xh1-lens-drives.json)
  each reached 950 million instructions. S1 triggered five additional
  simulated focus drives. The guest displayed `!AF`. This verifies an
  attempt and a failure. Optical focus and full ROM boot remain unverified.
- [x] Provide local [burst ranking and edge previews](README.md#offline-focus-tools).

## 1. Make autofocus testable end to end (M2)

- [x] Preserve the [replay](docs/xh1-startup-analysis.md#autofocus-replay)
  as a regression test. Verify fixture and update hashes, S1 timing, drive
  counts, pending state and the guest result in paired runs.
- [x] Isolate [lens feedback](evidence/xh1-lens-feedback.json) that
  changes the next drive. The guest echoes the reply to 0x21 request 1
  in the next 0x56. Physical meaning remains unverified.
- [x] Exercise [bounded synthetic travel](docs/xh1-startup-analysis.md#virtual-lens-travel)
  with timed settling, position replies and a rendered contrast target.
  Near, far and frozen all produced `!AF`. Keep the idle control.
- [x] Trace S1 statistics and [test contrast feedback](docs/xh1-startup-analysis.md#statistics-during-af-s).
  A moving contrast peak on 0x1c0 changed the guest indicator to green.
  Drive payloads stayed the same and the image was blurred at indication.
- [x] Test [frame and live position feedback](evidence/xh1-af-position.json)
  during stationary scans. Near and far returned to zero. Frozen, flat
  and unreachable controls showed `!AF`.
- [x] Trace the [offset calculation and position transfers](docs/xh1-startup-analysis.md#where-the-final-offset-comes-from).
  The requested position was already zero before the final subtraction.
  Two shifted targets changed peak timing and both produced `!AF`.
- [x] Isolate the [guest range check](docs/xh1-startup-analysis.md#candidate-position-and-range-check).
  Near and far candidates of 129 and 897 both exceeded a zero upper
  bound. The flat control skipped this comparison.
- [x] Test a [synthetic range](docs/xh1-startup-analysis.md#virtual-lens-range-calibration)
  with guest checks intact. Both starts scanned 0 to 2048, proposed −1
  and returned to zero. The flat control retained its warning.
- [x] Match [five guest samples](evidence/xh1-af-series.json) to the
  rendered scan. Contrast peaked at 992 but all five guest coordinates
  were −1 with the virtual range.
- [x] Trace the [guest position history and correction](evidence/xh1-af-history.json).
  All seven positions reached the rewrite loop. A correction of −993
  changed 992 to −1 at peak contrast with the virtual range.
- [x] Reconcile the [guest scan plan and virtual travel](docs/xh1-startup-analysis.md#firmware-driven-scan).
  A second synthetic limit let the firmware request the full scan.
  Both starts held 95.9% of peak contrast on all 12 green frames.
  Flat, frozen and unreachable scenes showed warnings. Idle stayed idle.
- [x] Compare [scan durations](evidence/xh1-af-cadence.json) on targets
  640, 1024 and 1408. Doubling scan duration resolved the missed target
  and added 19.3% to first-drive-to-settle time on target 1024.
- [x] Demonstrate [guest AF-S lock](docs/xh1-startup-analysis.md#scan-duration-and-sustained-af-s)
  from near and far in the virtual fixture. The rendered crop matched
  the ideal grating throughout 17 green frames. Flat, frozen, unreachable
  and idle controls stayed unconfirmed. Both starts used a forward scan.
- [x] Verify the [guest focus selector](docs/xh1-startup-analysis.md#focus-selector-and-continuous-autofocus)
  and compare AF-C, AF-S and MF. The first moving AF-C trial failed
  to follow the target and matched the flat control's requests.
- [x] Measure [AF-C after acquisition](docs/xh1-startup-analysis.md#af-c-after-acquisition)
  with motion, reversals and occlusion. Record reacquisition, error,
  misses and lens reversals. All moving trials failed to reacquire.
- [x] Exercise [FujiMod disc optics and trace phase tasks](docs/xh1-startup-analysis.md#disc-optics-and-phase-af-tasks).
  Slower scanning restored AF-S. All four phase tasks started without
  observed message loads. Phase detection remains unverified.
- [x] [Reduce simulated light to one eighth](docs/xh1-startup-analysis.md#reduced-scene-light)
  and verify image contrast and guest samples. AF-S held peak contrast.
  AF-C missed 27 of 27 scored frames under both light levels.
- [x] [Check for stale AF-C proposals](docs/evaluation.md#results-on-archived-virtual-scans)
  using archived virtual contrast readings. The check missed motion
  during the final gap and lost to the raw fit at 10% added noise.
- [x] [Separate contrast production from consumption](docs/evaluation.md#how-late-can-a-reversal-be-seen).
  Each archived decision had a newer output without an observed read.
  Its timing still left a gap for late motion.
- [x] [Time synthetic preview delivery](docs/evaluation.md#synthetic-preview-timing).
  A simulated one-eighth-frame delay exposed three more reversals.
  Rejecting extra estimates increased error under disc blur.
- [x] [Test a calibrated two-pattern focus chart](docs/evaluation.md#chart-results)
  against the recorded moving decisions. A baseline consistency check
  caught the simulated contrast mismatch but increased dim-light error.
  The chart needs a known endpoint and cannot follow arbitrary subjects.
- [x] [Check dim observations after simulated lens travel](docs/evaluation.md#travel-changes-the-ranking).
  Black clipping correction improved request-time estimates, but
  moving targets met the three-frame tolerance less often at arrival.
- [x] [Test motion forecasts through arrival](docs/evaluation.md#arrival-forecast-results).
  The trend predictor reduced reversals after stopping. The neural
  model reduced moving error but could suggest motion at rest.
- [x] [Test portable FocusNet at rest](docs/evaluation.md#zero-motion-results).
  The gradual correction improved stationary accuracy but increased
  direction changes after a stop. Keep it opt-in.
- [x] [Compare five and eight readings on slow drift and stops](docs/evaluation.md#longer-history-and-preview-timing-results).
  Eight helped in dim light but missed more stops in normal light.
  One fresher reading improved paired results on the normal-light disc scan.
- [x] [Compare preview jitter and lost frames](docs/evaluation.md#missing-preview-results).
  One newer frame helped on the disc scan. Retaining history across
  gaps improved slow drift but overshot fast stops. Keep resetting.
- [x] [Limit extrapolation and check repeated proposals](docs/evaluation.md#limiting-overshoot-results).
  Checking direction on every decision improved fast stops and reduced
  post-stop reversals against the resetting line. Early turns regressed.
- [x] [Distinguish observed turns from stops](docs/evaluation.md#turn-results).
  Refitting after a turn reduced normal-light error. Clipping checks
  protected stops but prevented all dim-light gains.
- [x] [Compare moving focus paths with fixed positions](docs/evaluation.md#moving-focus-path).
  Ideal motion helped observed turns in normal light. Hidden turns
  still failed and dim stops regressed.
- [x] [Test acceleration, settling and direction changes](docs/evaluation.md#acceleration-and-settling-results).
  Tracking helped visible turns in normal light but missed more stops.
  Hidden turns and slow lens travel remain failure cases.
- [x] [Test fresh frames during simulated travel](docs/evaluation.md#feedback-during-travel-results).
  One revision caught late turns and stops in normal light. Previously
  stopped subjects saw extra reversals. The clipping check blocked dim updates.
- [x] [Check stopped targets against real motion in the simulator](docs/evaluation.md#three-reading-stop-results).
  Three readings protected stops but mistook slow drift for noise.
- [x] [Compare retaining and refitting slow forecasts](docs/evaluation.md#protecting-slow-drift-results).
  Continuing the refit improved drift but caused extra reversals at rest.
- [x] [Hold the slow forecast at arrival](docs/evaluation.md#holding-a-slow-forecast-results).
  This passed the short drift and stop checks. Late changes after the
  final input remain undetected.
- [x] [Test repeated observations and hunting](docs/evaluation.md#repeated-chart-feedback-results).
  Bounded probes recovered focus after turns but sometimes restarted
  searches on a stationary dim chart.
- [x] [Calibrate search restarts](docs/evaluation.md#restart-calibration-results)
  and [test extra readings near focus](docs/evaluation.md#restart-persistence-results).
  Both reduced renewed hunting on a dim Gaussian chart. Both missed
  more recoveries after motion. Keep these strategies experimental.
- [x] [Test frames captured during a virtual probe](docs/evaluation.md#exposure-during-a-probe-results).
  Short exposures helped recovery after a stop. Long exposures led to
  seven wrong-direction corrections. Tracking during turns remained poor.
- [x] Test [large signed corrections](docs/evaluation.md#early-direct-move-results)
  and [earlier tracking feedback](docs/evaluation.md#initial-tracking-handoff-results).
  Early moves reduced error but only 3.1% of normal-light turn frames
  met tolerance at short exposure. Subjects moved past the endpoint.
- [x] [Predict position at arrival](docs/evaluation.md#arrival-prediction-results)
  using delivered frames. Aiming ahead helped on turns but overshot
  after a second reversal. Three dim follow-ups moved away from focus.
- [x] [Confirm continued motion](docs/evaluation.md#confirming-continued-motion-results)
  before forecasting. Three readings blocked the observed wrong-way
  follow-ups but lost a stationary hold. Keep the forecast experimental.
- [x] [Finish capped probe returns](docs/evaluation.md#finishing-a-capped-probe-return-results)
  on fresh agreement. Recovery improved after turns, but all extra
  moves began after the simulated subject stopped.
- [x] [Restart the subject](docs/evaluation.md#recovery-when-the-subject-moves-again-results)
  with signal-dependent noise and fixed column offsets. Extra corrections
  sometimes went the wrong way. [Intermediate images](docs/evaluation.md#checking-the-remaining-direction-results)
  eliminated observed direction errors but missed some dim recoveries.
- [x] [Estimate clipping per chart phase](docs/evaluation.md#brightness-dependent-clipping-results).
  More valid dim readings restored recovery but led to more searches.
- [x] [Compare contrast changes with waiting one frame](docs/evaluation.md#sharp-chart-departure-results).
  All three rules reduced unnecessary searches at rest but missed more
  recoveries in some moving scenes. Keep the existing controller.
- [x] [Shorten ambiguous focus probes](docs/evaluation.md#shorter-probe-results)
  and [check disputed finishing moves](docs/evaluation.md#disputed-finishing-move-results).
  Shorter probes helped after motion resumed but missed more stationary
  recoveries. The extra check missed a wrong finish on a fresh trial.
  Keep both changes experimental.
- [x] [Estimate shared column noise from the two chart stripes](docs/evaluation.md#shared-column-results).
  The optional filter reduced stationary hunting in dim simulations
  with shared offsets. It missed more recoveries on departure. Real
  sensor behavior and performance on natural subjects remain unknown.
- [x] [Test earlier restarts on strong defocus](docs/evaluation.md#early-restart-results).
  The simulated subject stayed sharp more often during motion, with
  more lens travel and wrong returns. Keep both variants experimental.
- [x] [Replay a single correction through release](docs/xh1-startup-analysis.md#single-correction-through-release).
  With the next scan unchanged, all 513 allowed destinations missed
  focus at release. The guest's response to changed feedback is unknown.
- [x] [Check feedback before the next rescan](docs/xh1-startup-analysis.md#feedback-before-the-next-rescan).
  All 20 archived approaches had a fresh contrast read before scanning
  again, including eight within tolerance. The effect of changing the
  feedback remains untested.
- [x] [Check a stationary interval after an approach](docs/evaluation.md#stationary-interval-results).
  In the moving trial the target had stopped. Holding the correction
  added six sharp frames but omitted a guest request. [Finer chart
  detail](docs/evaluation.md#finer-grating-results) improved normal-light
  holds. Slow departures still fooled every rule. Keep the guest path unchanged.
- [x] [Center the approach using calibrated contrast](docs/evaluation.md#centering-results).
  The optional [ARM log fit](docs/embedded-runtime.md#gaussian-peak-on-arm)
  reduced mean error on one moving history and kept the later guest scan.
  Sharp frame count stayed at three. Slow drift results depended on direction,
  and dim departures regressed.
- [x] [Test spatial residuals from a public X-H1 RAF](docs/evaluation.md#spatial-noise-results).
  A sharp neighbor masked departures in the simulated focus test.
  Keep the single-region comparator. Temporal noise remains unmeasured.
- [x] [Check departures against the first accepted crop](docs/evaluation.md#temporal-results).
  Both rules rejected some sharp readings on further tests. In dim
  simulations, [rounding order](docs/evaluation.md#rounding-during-virtual-lens-travel-results)
  changed which restart rule recovered more departures. Keep both
  renderers for comparison until the image path is calibrated.
- [x] [Estimate spatial variance against brightness](docs/evaluation.md#x-h1-spatial-variance-results)
  from one public ISO 800 file. Two assumed grayscale conversions
  gave better stationary results in the dim simulation. Departures
  still frequently failed, even with the lower noise scale.
- [x] [Update a capped return after a confirmed hold](docs/evaluation.md#prior-hold-results).
  The simulated correction recovered 197 extra departures after the
  target stopped. A [late reversal](docs/evaluation.md#late-reversal-results)
  cost 44 sustained recoveries. Keep the correction experimental.
- [x] [Recheck focus as soon as the virtual lens settles](docs/evaluation.md#settled-recheck-results)
  and [test whether a visible turn justifies skipping a move](docs/evaluation.md#retreat-results).
  The combined rule gained 319 simulated recoveries over the local
  controller but missed 17 caught by the simpler recheck. Most
  reversal trials still failed. Keep the default unchanged.
- [x] [Estimate subject motion during a focus probe](docs/evaluation.md#probe-trend-results)
  and [check both parts of the move](docs/evaluation.md#checking-both-parts-of-the-probe-results).
  The stricter rule reduced wrong returns from 1,102 to 912 on short
  exposures. It lost 13 recoveries and increased late reversals. Check
  subsequent probes before adopting any change to the controller.
- [x] [Test shorter returns toward approaching subjects](docs/evaluation.md#approaching-subject-results).
  The full forecast lost recoveries. The [half-period version](docs/evaluation.md#half-period-results)
  helped short exposures but was unreliable with clipped readings.
  [Skipping clipped images](docs/evaluation.md#clipping-check-results)
  gained 74 recoveries and lost two against local. Both losses involved
  fresh searches while already within tolerance. Keep it experimental.
- [x] [Check restart direction during lens movement](docs/evaluation.md#guided-restart-results).
  A 32-unit correction gained five recoveries over the shorter forecast.
  Only five seeds exercised the change. A crossing between images can
  reverse the correct direction without changing any observed pixels.
- [x] [Check feedback during the settling pause](docs/evaluation.md#focus-crossing-results).
  A later crossing remained invisible. A short probe and a fresh
  observation resolved the reflected pair but added reversals. No
  follow-up probe triggered in 19,200 ordinary simulated trials.
  Keep the paired crossings as failure controls.
- [x] [Add a near and far detail check for focus brackets](docs/stacking.md#inspect-a-focus-bracket).
  The Mac can check the observed order against Fujifilm's documented
  direction. On generated sweeps using public X-H1 textures, it found
  both peaks in 60 of 72 trials and left 12 unclear.
- [ ] Test an independently identified 2.15 bracket and controls with
  measured target distances. Establish whether any RAF field tracks lens
  position across repeated scenes, focal lengths and settings.
- [x] [Test simulated paired views on the archived motion schedule](docs/evaluation.md#paired-optical-views-in-the-virtual-lens).
  The host forecast held three moving frames on 13 of 48 outbound
  and 12 of 48 return legs using public textures in normal light.
  Dim generated scenes failed in the initial trial. No guest
  integration or actual X-H1 phase data was available.
- [x] [Test dim paired views with missed frames and column noise](docs/evaluation.md#low-light-results).
  The two-frame check recovered 21/48 occlusions versus 7/48 on
  public textures. It held only three of 64 moving legs on fresh
  generated textures with losses. Keep it experimental.
- [x] [Use the Mac tracker to steer virtual focus](docs/evaluation.md#selecting-a-subject-for-virtual-focus).
  Following the selected detail finished 18/24 simulated stops in focus
  versus 0/24 with the fixed region. Forecasting added turns. Depth
  limits could keep the lens on a look-alike after the subject returned.
- [x] [Test an extra exposure during virtual lens travel](docs/evaluation.md#observing-a-moving-lens).
  Shortening repeat moves removed overshoot on one stop schedule.
  Across four other schedules, the original forecast kept 216/416
  moving frames sharp versus 142 with the extra exposure. Keep the
  original forecast and retain the look-alike and crossing tests.
- [x] [Capture after braking during the settling pause](docs/evaluation.md#capture-after-braking).
  Earlier images gained 35 sharp return frames across 256 fresh trials
  but added 21 reversals. Keep the usual capture timing.
- [x] [Test confirmation before reversing](docs/evaluation.md#confirming-a-virtual-lens-reversal).
  Keeping in-focus pause readings out of velocity estimates recovered
  the dim stop and gained 41 sharp frames on 640 new trials. Confirming
  every small reversal reduced turns but lost nine previous finishes.
  Keep usual timing while look-alikes can still trigger movement.
- [x] [Check recovery behind a look-alike](docs/evaluation.md#reacquiring-a-subject-behind-a-look-alike).
  Estimating background depth raised clean recoveries from 3 to 21
  of 48 public-texture trials on a partial replacement. Genuine returns
  and delayed replacements can have identical observations. A timeout
  restored real returns in simulation but missed longer replacements.
- [ ] Compare the selected subject across independent X-H1 bursts with
  and without cover. Label the intended detail and visible sharpness
  before reviewing automatic picks. Keep these separate from simulated
  paired views and from measurements of lens commands.
- [x] [Replay rendered ISO 6400 noise patterns](docs/evaluation.md#weak-peak-recovery)
  in the Mac virtual lens. A two-frame retry improved recovery after
  cover from 1/32 to 13/32 on fresh textures. It added no continuous
  holds and one reversal. Actual phase sensor noise remains unknown.
- [x] [Test longer idle exposures in virtual AF-C](docs/evaluation.md#continuous-tracking-results).
  With rendered noise the simulated controller held 16/64 moving legs
  versus 5/64. Dropped frames cost a return hold and added reversals.
  X-H1 exposure timing and the assumed noise benefit remain unverified.
- [x] [Test a low-contrast retry at rest](docs/evaluation.md#faint-target-results).
  With rendered noise, 11/16 virtual targets held after stopping versus
  zero without the retry. No faint moving legs held and seven reversal
  runs finished out of tolerance. Keep it optional.
- [x] [Check paired-view advice before 20 archived AF-C rescans](docs/evaluation.md#rescan-observation-results).
  Two consistent readings reduced false focus indications during simulated
  departures from 494 to 20 in 896 trials. Late motion still fooled the
  check. Preserve every guest request.
- [x] [Score both stops on faint AF-C reversals](docs/evaluation.md#faint-return-results).
  Requiring direction evidence at both ends of an extra retry reduced
  missed frames from 2,228 to 2,124 in low-contrast simulations. Two
  stale readings still passed and no moving leg held focus. Keep the
  alternative checks on the Mac.
- [x] [Estimate motion after three faint exposures](docs/evaluation.md#three-frame-motion-results).
  A midpoint forecast held 4 of 64 moving legs and cut moving error
  by 17% against the simulated six-frame retry. It added ten reversals.
  Separate controls at the same speed held zero of 32 legs. Sudden
  stops favored direct corrections. Keep forecasting experimental.
- [x] [Recheck a faint subject during lens travel](docs/evaluation.md#moving-preview-results).
  Extending a short move on fresh evidence finished in focus on 103
  of 448 simulated stops versus 112 for the short move alone. Moving
  holds rose from one to four, still below 24 for the uninterrupted
  midpoint forecast. Leave the preview off by default.
- [ ] Resolve repeated AF-C hunting and test real sensor noise. Repeat the
  tracking measurements with a calibrated lens and sensor model.

## 2. Check deployment feasibility early (M1, M4, M6)

Run this investigation alongside the emulator work. Follow [SAFETY.md](SAFETY.md).
Only offline work is currently authorized.

- [x] Review [documented interfaces, usage restrictions and recovery
  evidence](docs/public-hardware-research.md#x-h1-215-deployment-review)
  for the X-H1. No supported custom execution or rollback path was found.
- [ ] After separate approval, have one owner-operated session confirm
  the installed firmware, lens and lens version. Start with passive
  inventory and documented read-only discovery. Record sanitized sources,
  versions, measurements and confidence in [hardware evidence](evidence/hardware.json).
- [ ] Establish whether there is a supported, reversible way to run
  custom code. Require independently demonstrated recovery for the exact
  model and version before any execution trial. A backup alone is insufficient.
- [ ] If that route cannot be verified, keep on-camera deployment closed.
  Deliver supported features via a Mac companion where feasible. Measure
  preview latency and confirm supported capabilities before promising them.

## 3. Beat stock autofocus (M3)

- [x] Define sustained focus and preregister the [synthetic comparison](docs/evaluation.md#sustained-autofocus-comparison)
  before tuning. The [held-out runs](docs/focus-comparison.md#sustained-tracking-on-held-out-motion)
  exposed a regression on midrange reversals.
- [x] [Retest midrange reversals](docs/focus-comparison.md#learning-from-overshoot)
  after correcting overshoot. Centered motion improved. No predictor
  met the targets across all controls. Keep these tests host-only.
- [x] [Check off-center tracking and hunting at rest](docs/focus-comparison.md#learning-the-motion-center).
  Learning the motion center reduced off-center error and still missed
  the acquisition target. Stationary error increased against a fixed center.
- [ ] Freeze a calibrated optical threshold and matched trial protocol.
  Obtain independent, owner-approved stock traces with ground truth.
  Separate training, tuning and final tests by session.
- [ ] Compare stock, velocity, alpha-beta, five-sample and neural predictors
  on matched trials by lens, light, subject and motion. Retain the best
  classical method if neural performance falls short.
- [ ] Target at least 15% lower median acquisition time and 10% lower
  tracking error against the strongest applicable baseline. Report p95,
  confidence intervals, failure rate, hunting and time in focus. Require
  no regression in p95 acquisition time, failures or hunting.
- [ ] Run the chosen predictor in observation-only mode first. Compare its
  decisions with stock before allowing it to affect the virtual lens.
  Repeat the held-out trials with the integrated emulator build.

## 4. Fit the camera and protect normal shooting (M5, M6)

- [x] [Exercise the portable observer offline](docs/embedded-runtime.md#observation-deadlines).
  Expire late proposals, reject failed work, test manual abort, and replay
  archived virtual scan timing. The observer requires an independent poller.
- [x] [Retain the recorded guest request on faults](docs/embedded-runtime.md#guest-fallback-in-offline-replay).
  Check one decision per request, late answers, confidence, timeout,
  abort, substitution size and spacing in the host replay. A fresh
  proposal can still be wrong after unseen motion.
- [x] [Suspend the fit process during host replay](docs/embedded-runtime.md#isolating-the-contrast-fit).
  The guest kept all 20 recorded requests during a stall. Discard late
  replies and keep the final decision local to the guest path.
- [x] [Link the observation modules without runtime libraries](docs/embedded-runtime.md#freestanding-arm-link).
  The Cortex-A7 test build links without a division helper. Host tests
  verified integer predictions. Camera execution remains unverified.
- [x] [Run the observer and selector together under ARM emulation](docs/embedded-runtime.md#arm-execution-check).
  Strict alignment fixed a fault in the test profile. Both predictors
  preserved synthetic guest positions in all seven fault scenarios.
- [x] [Compute the contrast peak on ARM](docs/embedded-runtime.md#contrast-scans-on-arm).
  Two of 20 archived requests changed in observation-only replay. All
  180 fault cases retained the original position. A reversal after the
  final reading can still make a timely proposal wrong.
- [x] [Estimate virtual focus error from paired views on ARM](docs/embedded-runtime.md#paired-views-on-arm).
  The integer matcher passed the emulated tests. Mac replay preserved
  all four low-light reports. The views and lens scale are synthetic.
- [x] [Stream low-light observations on ARM](docs/embedded-runtime.md#streaming-low-light-observations).
  Check the latest signal before using five earlier rejections. The
  tracker matched Python on 26,284 observations. The test required
  34.3% fewer emulated instructions after changing the inner loop.
- [x] [Run predictive tracking in the ARM simulation](docs/embedded-runtime.md#predictive-tracking-on-arm).
  The controller drove 943 virtual moves in 576 trials, preserving the
  Python scores and the known losses after some direction changes.
- [x] [Interrupt predictive tracking and recover from fresh inputs](docs/embedded-runtime.md#interrupting-predictive-tracking).
  A separate Mac owner retained the fallback at 49 ARM instruction
  stops. The next observation used a fresh worker. Real guest behavior
  after an interruption is still unknown.
- [x] [Reduce timeouts in the ARM tracking simulation](docs/embedded-runtime.md#tracking-instruction-budgets).
  At 700,000 instructions per observation, the SIMD32 matcher recovered
  all 11 lost moves and cut timeouts from 25 to zero in 16 simulations.
  Another 32 simulations also matched the unrestricted decisions.
  Observed stack depth rose from 1,416 to 1,800 bytes.
- [x] [Reuse overlapping phase windows](docs/embedded-runtime.md#reusing-overlapping-phase-windows).
  Across 80 virtual tracking trials the matcher used 13.8% fewer ARM
  instructions with identical unrestricted decisions. On 32 fresh
  trials it cleared the 700,000 cutoff. The tighter 640,000 cutoff
  still lost one observation and exposed regressions in tracking.
- [x] [Measure host recovery after a tracking stall](docs/embedded-runtime.md#host-recovery-after-a-tracking-stall).
  The owner now preserves virtual motion and pose checks across worker
  replacement. A single prebuilt worker cut median Mac recovery from
  319 ms to 3.49 ms in 32 forced stalls per build.
- [x] [Verify completed tracking replies before moving](docs/embedded-runtime.md#checking-completed-tracking-replies).
  A separate Mac process caught all 768 single-bit ARM reply errors.
  Median recovery with verification took 4.57 ms. Both processes share
  the same model and inputs, so they can agree on a wrong decision.
- [x] [Yield to a guest rescan before a tracking move](docs/embedded-runtime.md#giving-a-guest-rescan-priority).
  Recorded mode changes canceled 16 of 20 staged corrections in the
  Mac replay. Four launched too soon. Yielding at the contrast read
  canceled all 20, but may also suppress useful tracking. All nine
  paired runs resumed after a fresh position reply in the stall test.
- [x] [Test later tracking exposures](docs/embedded-runtime.md#offset-results).
  Both offsets caught all 20 immediate rescan signals and preserved all
  20 simulated corrections without a rescan. Three-frame holds on
  higher-contrast moving targets fell from 29 of 64 to four and zero.
  Keep the original timing.
- [x] [Pause briefly on a contrast read](docs/embedded-runtime.md#read-pause-results).
  Timely warnings covered all 20 simulated rescans. Without a scan the
  repeated correction resumed after two fresh views. A read on every
  frame stopped all tracking, so leave this warning off by default.
- [x] [Test motion evidence one frame earlier](docs/embedded-runtime.md#departure-results).
  The early forecast raised moving holds from 29 to 63 of 320 with a
  simulated read and reduced them from 73 to 50 without one. Limiting
  initial travel cleared 42 timing conflicts in a separate speed test
  but increased moving error. Keep the native default.
- [x] [Test recovery after a canceled correction](docs/embedded-runtime.md#refresh-and-recovery-results).
  Shortening the forecast on apparent slowing raised recoveries from
  30 to 171 of 320 when subjects stopped 2.5 periods after departure.
  The same 24 moving holds survived but moving error rose 16.7%.
  Leave the rule experimental.
- [x] [Check blur and sideways motion after a canceled move](docs/embedded-runtime.md#optical-slowdown-results).
  At stop 2.5 the aligned fit recovered 227 of 320 simulated stops
  against 21 for Cap 34. Quarter-pixel drift still cost five moving
  holds in 192 trials. Keep the fit offline and the default unchanged.
- [x] [Clear stale velocity after a silent frame loss](docs/embedded-runtime.md#silent-frame-loss-after-a-focus-move).
  All 1,024 simulated runs matched explicit loss handling, up from 974.
  Reversals fell from 201 to 178 while moving error rose 0.20%.
  All 1,860 delivered ARM observations matched the native reference.
- [ ] Bound storage and execution time for the complete tracking loop,
  including scheduling, input transfer, recovery and the independent owner.
  Actual signal access, calibration and target resources remain unknown.
- [x] [Interrupt the ARM selector during replay](docs/embedded-runtime.md#interrupting-the-arm-selector).
  An independent Mac process kept the guest position at 254 interruption
  points and during two process suspensions. The replay assumes a
  scheduled CPU slice. No such budget has been verified on the X-H1.
- [x] [Check completed ARM results against the recorded scan](docs/embedded-runtime.md#verifying-a-completed-arm-result).
  The Mac watchdog rejected all 320 single-bit position errors and
  preserved both eligible changes. It relies on trusted scan inputs
  and applies before the simulated move begins.
- [x] [Retire stalled work before the next estimate](docs/embedded-runtime.md#recovery-after-a-stalled-focus-estimate).
  Both ARM fits recovered in all 12 timely trials. Eight deadline and
  abort controls kept the recorded destination. The next request came
  from an uninterrupted archive, so guest recovery remains open.
- [x] [Interrupt an approach after launch](docs/embedded-runtime.md#interrupting-a-virtual-lens-move).
  The virtual lens stopped within bounds in 1,548 replays. A new
  synthetic guest request could resume from rest. Neither substituted
  scan recorded what the guest would actually request after a stop.
- [x] [Cancel queued tracking on stale or missing feedback](docs/embedded-runtime.md#interrupting-tracking).
  Limiting a virtual move to the remaining feedback lifetime preserved
  the next archived request in all 12 stalled-poller trials. The slow
  profile had little tracking motion left. Timing came from uninterrupted
  runs and does not establish the guest response to a real interruption.
- [x] [Check short moves against sustained focus and guest timing](docs/evaluation.md#short-tracking-results).
  Waiting for the next preview improved some final frames. It added
  no three-frame holds. Even without a correction the slow model
  missed the next recorded arrival time.
- [x] [Predict drift before the first missed frame](docs/evaluation.md#drift-prediction-results).
  The gentler estimate gained eight sustained holds and lost one on
  the ramp model. Reversals can require a different lens position
  after identical previews. Keep prediction experimental.
- [x] [Check predictions against a later preview](docs/evaluation.md#later-preview-results).
  On ramp, checking for growing blur avoided six losses on reversals.
  Most misses had already happened by the first scored frame.
- [x] [Brake before arrival on a fresh preview](docs/evaluation.md#early-braking-results).
  Forecasting to arrival helped on stops but added no sustained
  holds during continuous motion. Slow reversals regressed.
- [x] [Compare two forecast times before braking](docs/evaluation.md#forecast-time-results).
  Aiming later added four continuing holds on ramp but lost seven
  reversals against arrival. Keep early braking optional.
- [x] [Limit the change in stopping position](docs/evaluation.md#capped-braking-results).
  Capping the adjustment recovered ten reversal holds but lost
  eleven other holds on each fast virtual lens. No guest requests
  were blocked. Keep both braking rules experimental.
- [ ] Verify available compute, memory, image inputs and deadlines.
  Measure worst-case runtime, stack, RAM, power and heat on the intended
  target under separate authorization. Mac and emulator timings cannot
  establish these budgets.
- [ ] Optimize only measured bottlenecks. Check fixed-point accuracy,
  memory bounds and missed deadlines. Preserve shutter responsiveness,
  burst rate, video, stabilization, file integrity and battery behavior.
- [ ] Test automatic return to stock on low confidence, lost input,
  overload, timeout and failure. Exercise watchdog, manual abort, lens
  limits, rate limits and recovery in the emulator. Verify the next
  firmware-driven decision after interruption.
- [ ] After recovery proof and explicit approval, test temporary,
  observation-only execution first. Verify removal and return to stock.
  Physical lens control requires separate approval and calibrated bounds.
  Stop on unexpected behavior. No flashing or persistent changes.
- [ ] Independently reproduce the gain on hardware. Ship only if the
  deployment route is verified, with compatibility checks, a repeatable
  build, opt-in controls, known limitations, rollback instructions and
  a tested stock fallback. Keep firmware, dumps and private captures local.

## 5. Give the X-H1 new capabilities (M7)

- [ ] Improve subject selection and reacquisition for people, eyes,
  animals and birds. Measure missed subjects and unwanted switches.
- [x] [Follow a turning detail](docs/burst.md#matching-a-turning-detail)
  in exported bursts and [test virtual focus](docs/evaluation.md#turning-details-in-virtual-autofocus).
  Rotation matching found 40 sharp picks versus 31 on 40 generated
  bursts. It also triggered more moves toward simulated look-alikes.
  Keep it optional on the Mac.
- [x] [Score sustained detail in numbered bursts](docs/burst.md) on the Mac.
  Test noise and missing frames with synthetic exports. Real performance
  and a calibrated optical threshold remain open.
- [x] [Review X-H1 RAF previews directly](docs/burst.md#x-h1-raf-previews).
  Tested two public files reporting 1.01 and 30 private files reporting
  2.15. Full-resolution focus accuracy remains unverified.
- [x] [Compare paired camera JPEGs and RAF previews](docs/burst.md#paired-x-h1-files).
  Recorded locations agreed within two preview pixels per axis.
  Tracking picked the same frame in five of six short sequences.
  These were single-frame AF-S exposures without independent labels.
- [x] [Start tracking at the recorded RAF point](docs/burst.md#recorded-focus-point).
  Both public files contain the point but lack EXIF subject distance.
  The X-T2 distance hypothesis yielded no usable X-H1 measurement.
  Signed focus error and physical lens response remain unknown.
- [x] Test [low-light ranking and edge previews](docs/burst.md#low-light-frame-selection)
  on held-out synthetic JPEG bursts. Noise correction improved selection
  when noise varied, with additional processing time on the Mac.
- [x] [Follow a selected detail across a moving burst](docs/burst.md#following-a-moving-detail)
  on the Mac. Synthetic JPEGs exposed missed rotations and switches
  to a look-alike moving along a parallel path.
- [x] [Check for brief subject switches](docs/burst.md#checking-a-steady-path)
  in exported bursts. The optional motion check reduced wrong picks
  on offset paths but excluded sharp frames during genuine sidesteps.
- [x] [Reacquire a selected detail after missed frames](docs/burst.md#reacquiring-a-detail-after-a-gap).
  The wider search found 39 of 40 clean returns on the first frame
  back. A lone identical replacement could win, so keep it opt-in.
- [x] [Review subject identity on the Mac](docs/burst.md#visual-burst-review).
  Draw the original box, inspect matches after gaps, exclude false picks
  and correct the tracker from a chosen frame. Verified on generated
  exports only. Manual corrections are assisted results.
- [x] [Collect labels before comparing automatic picks](docs/burst.md#check-picks-before-ranking).
  The Mac reviewer compares fixed and moving crops on one burst.
  Generated fixtures verified label handling, including uncertain picks.
  No independent X-H1 measurements have been collected.
- [x] [Check returns after cover](docs/burst.md#first-visible-frame-after-cover)
  on selected files. Both trackers matched all 40 first frames back in
  the parallel copy test, yet followed the replacement in every burst.
  Sharing each decoded image cut comparison time on eight large test
  JPEGs from 3.22 to 1.33 seconds without changing picks.
- [x] [Pick near a chosen moment](docs/burst.md#picking-an-action-moment)
  in exported bursts and highlight brief path changes. The warning
  caught look-alikes but also flagged genuine sidesteps in generated JPEGs.
- [ ] Test low-light tracking on real moving subjects. Check keeper rate,
  missed edges and processing delay on independently labeled X-H1 exports.
  Report fixed framing separately.
- [x] Add [offline focus stacking](docs/stacking.md) for exported brackets.
  Measure detail, alignment, ghosting and resource use on synthetic inputs.
- [x] [Denoise same-focus bursts](docs/stacking.md#burst-denoising) on the Mac.
  Static error dropped on all 32 generated bursts. Faint motion and
  fixed column noise remain limitations.
- [x] [Test handheld denoising](docs/stacking.md#handheld-denoising) on
  six X-H1 2.15 bursts. One complete burst passed alignment. Flat areas
  showed less high-frequency variation. Fine detail needs independent review.
- [x] [Develop a full-resolution RAF on macOS](README.md#develop-an-x-h1-raf-into-a-16-bit-tiff-on-your-mac).
  Verified 16-bit Display P3 TIFF export on two public samples and one
  private 2.15 file.
- [x] [Denoise X-H1 RAFs in 16-bit color](docs/stacking.md#denoise-a-raw-burst-in-16-bit-color)
  on the Mac. One four-frame 2.15 burst showed lower variation in smooth
  regions. Fine detail and faint motion still need independent review.
- [x] Test single-RAF highlight compression on two public X-H1 files
  reporting firmware 1.01. With `--highlights`, brightness in areas
  clipped by default tracked a darker rendering of the same exposure.
  See [Mac RAW export](README.md#develop-an-x-h1-raf-into-a-16-bit-tiff-on-your-mac).
  Check the look on 2.15 files separately.
- [x] Export one RAF or denoise a group with exposure and highlight
  controls in Burst Review. Fixed [unnecessary shifts on identical inputs](docs/stacking.md#checking-for-shifts-on-identical-input).
  The two public samples passed the zero-motion check. Highlight
  compression on independently moving 2.15 captures remains untested.
- [x] [Preview TIFF exposure and clipping](docs/burst.md#checking-tiff-exposure)
  before export on the Mac. Both public X-H1 samples matched saved
  TIFFs with and without highlight compression. Three cached 2.15
  TIFFs passed the clipping check. The preview covers one frame.
- [ ] Test exposure assistance, denoising, bracketed HDR and focus stacking on
  existing captures. Check fine detail, motion artifacts and processing cost.
- [ ] Evaluate automated bracketing and stabilization only if the required
  interfaces and safety limits are verified. Pixel shift remains speculative.

Release features individually. For each one state where it runs, which
body and lens combinations were tested, the measured benefit, failure
cases and how to revert. Keep a feature on the Mac if it exceeds the
camera's budget.
