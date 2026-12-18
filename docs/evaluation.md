# Evaluation contract

The simulator is synthetic and one-dimensional. It is not a model of stock Fujifilm AF. The observation is normalized focus position, not actual phase pixels or subject tracking. Results cannot establish real camera speed.

Run `python -m xne.stress --seed 2000 --episodes 40` for seven scenarios. Optional `--model artifacts/focusnet.pt` adds the trained predictor. Training seeds 10000–10159 are excluded. Default training distribution is nominal; stress scenarios test shifts in noise, motion, stale observations, lens lag and measurement bias. A held-last observation does not reproduce real PDAF dropout.

Compare with reactive, velocity and stateful alpha-beta filter (fixed baseline parameters, reset each episode). Record seed, model SHA-256, software commit, compiler, dependencies, per-scenario metrics and raw output. Report failure rate alongside conditional acquisition latency; a lucky first in-focus frame is not sustained acquisition. In-focus fraction is an additional tracking metric. No retuning on final held-out data.

Before claiming real improvements, define sustained acquisition and matched lens, AF settings, subject, illumination, latency, error and power measurements. Collect independently annotated ground truth and use paired repeated trials. Report confidence intervals, p95/p99 latency, failure rate and movement/hunting. A model that loses to the best baseline stays experimental.

## AF-C rescan proposal check

This exploratory check uses previously inspected synthetic scans. Freeze the
following rule before adding noise. Fit the existing quadratic only to
completed pairs available before the approach command. Require the last
reported position to equal the commanded scan endpoint. Assume the virtual
lens stays there until the next command. Require that frame and at least
two consecutive later contrast readings, all positive. Reject a spread
above 10% of the maximum or a last frame older than ten frame periods.
Reject incomplete sample pairs. These bounds are simulator assumptions.

Compare the original fit, checked fit and unchanged guest destination on
all eight rescan runs and three delayed disc runs. Score absolute destination
error at the request tick in virtual lens units. Count proposals, count
those worse than the guest, and substitute the guest for abstentions in
the overall mean. Preserve per-run results. Use the same observations for
both fits. Perturb each score independently by Gaussian relative noise
with standard deviations 1%, 5% and 10%, rounded to nonnegative integers,
seeds 53000–53099 per level. Keep guest decisions and timing fixed. Include
a separate reversal after the last observation as a blind-interval control.
This tests sensitivity of a proposal, without measuring closed-loop tracking.

### Results on archived virtual scans

Run `python -m tools.compare_xh1_observer` from the checkout. The
[reduced inputs](../evidence/xh1-af-observer.json) contain virtual
position and score pairs, eligible later scores, the request tick,
guest destination and synthetic target. An empty later list means no
eligible sequence. The first 14 rows reproduce the original
[rescan decisions](../evidence/xh1-af-rescan.json). The remaining six
use the delayed fixed, moving and reversing disc simulations. The
comparison requires only Python. The first run used Darwin 27.2.0
arm64 and Python 3.13.7, following the plan in commit `f72fe83`.

| Relative noise | Decisions | Raw proposed / worse | Checked proposed / worse | Raw mean error | Checked mean error |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0% | 20 | 8 / 2 | 3 / 0 | 162.250 | 162.050 |
| 1% | 2,000 | 819 / 226 | 300 / 0 | 163.450 | 162.008 |
| 5% | 2,000 | 807 / 266 | 200 / 0 | 173.529 | 170.906 |
| 10% | 2,000 | 826 / 304 | 69 / 0 | 178.772 | 184.179 |

Guest mean error was 189.800 throughout. The repeated perturbations
share the same 20 decisions and include repeated scene histories.
They provide no independent validation or calibrated sensor noise.

Both visible reversals changed contrast at the endpoint. The check
rejected both stale fits. It also gave up three helpful estimates
because the slower scans ended short of the virtual endpoint. At
10% noise the checked fit lost to the raw fit on overall mean error.

**Blind interval.** The last usable score in both ordinary and delayed
moving trials preceded the second decision by over eight frame periods.
Keeping the observations unchanged and moving the target back from
1408 to 1024 during that gap fooled both fits. Their mean error was
420.5 versus 132 for the recorded guest destinations. This is a
counterfactual control with fixed requests. A safe decision needs
newer information or abstention. Keep both estimates observation-only.

## Sustained autofocus comparison

Freeze this protocol before tuning a new host predictor. Use the seven
existing synthetic stress scenarios with paired 180-tick episodes. Reserve
54000–54099 for development and 55000–55249 for a single final comparison
after freezing the predictor. Keep the existing FocusNet checkpoint
(`feda99dfe388d9df20aaa3c2cb2033d507157f3e30a8ca65196316363a9fcfc2`,
trained on 10000–10159) and the reactive, velocity, alpha-beta and
five-sample policies fixed. Reset predictor state each episode. Only
current and previous observations and the command horizon are inputs.

- Confirm acquisition at the **third consecutive tick** within 0.025
  of the independent target. Start counting at the first tick a command
  can arrive. Measure elapsed ticks from episode start (tick zero).
  A miss breaks the streak. A run ending without confirmation fails.
- Report median, p95 and p99 confirmation times among successes and the
  failure fraction over all episodes. Keep first-hit latency separate.
  Report mean absolute error and fraction in focus over all ticks, total
  lens travel and direction changes per episode. Count each reversal of
  actual nonzero travel, including after a pause, as a hunting proxy.
  A reversal can also represent necessary tracking.
- Compare with the five-sample fit, the previous leader on time in focus
  across all seven scenarios. Report all other baselines too. For each
  scenario estimate 95% percentile intervals for the difference in
  median confirmation time and mean tracking error by resampling paired
  episodes 2,000 times with replacement (seed 56000). Keep failures in
  the resampling unit and exclude them only from conditional latencies.
- Check for at least 15% lower median confirmation time and 10% lower
  mean error, with no worse p95, failure rate or reversals. A result
  confined to one scenario cannot justify replacing the baseline for
  all conditions. No retuning on these final seeds.

Real stock comparisons remain separate. Before collecting any data,
fix a lens, firmware versions, AF settings, light levels, scripted motion,
time window, frame cadence and an independently calibrated optical
sharpness threshold per setup. Match and randomize trial pairs within
each session. Use three consecutive sharp frames after the AF trigger,
time to the third exposure, and a fixed timeout including missed trials.
Missing frames break the streak. Split training, tuning and test sessions
before analysis. Resample paired sessions for uncertainty. Reversals
require calibrated travel measurements. Do not substitute simulation
ticks or the green indicator for measured acquisition.

### Frozen turn predictor and additional control

Development on seeds 54000–54099 suggested that combining incoming
and outgoing motion in one line fit was especially costly. For the
final test freeze a seven-observation fit that mirrors past samples
at a detected edge turn (within 0.045 of a boundary, incoming speed
above 0.01), limits speed to 0.065, ignores command changes of at
most 0.012 and coasts for up to two exact repeats inside the bounds.
These assumptions reflect the synthetic generator. They have no
calibrated physical meaning.

Include a separate midrange control with the same final seeds, nominal
noise and lens. Use a sinusoid with center 0.5, amplitude 0.3, random
phase and period uniform from 32 to 64 ticks. This tests transfer to
reversals without a hard boundary. Report it separately from the seven
original scenarios. The paired intervals compare this frozen predictor
with the five-sample method.

### Reversal follow-up

The previous midrange result motivates a separate test. Leave the original
data and predictors frozen. Use seeds 57000–57099 for development. Reserve
58000–58249 for a single paired comparison after the follow-up code is
committed. Retain the sustained metrics, bootstrap procedure and model
checkpoint above. The predictor has access only to present and earlier
measurements and the configured delay. It cannot see the motion generator,
a ground-truth turn flag, noise settings or target positions.

The primary question is whether the new predictor reduces tracking error
on midrange turns without sacrificing acquisition. Compare with velocity
(previously lowest midrange error), the five-sample fit (previously fastest
median confirmation there) and the edge-turn fit (previously lowest error
in the seven original scenarios). Report error, latency, failures and
reversals separately. Keep the original improvement and regression
criteria. Retain all six prior predictors including FocusNet.

Test the seven existing scenarios plus midrange motion. Include two
additional controls with nominal lens settings. Add noise of standard
deviation 0.05 and 15% held observations to the sinusoid for one. For the
other, alternate between random near and far positions inside the range
using a smooth half cosine per leg, with a new duration and distance each
time. Reserve this irregular control for the final comparison. Check error
over the first six ticks beginning at each interior reversal in each of
the three controls. Identify reversals from consecutive target increments
with opposite signs, score only complete windows and average per episode.
Turn labels are for scoring only. No synthetic result establishes a stock
camera improvement.

Freeze the follow-up as a one-coefficient correction to `TurnVelocity`.
Regress its forecast error against the three-reading mean displacement
from 0.5 at forecast time. Update only at the configured delay. Discount
older evidence by 0.97 per update, use ridge penalty 0.01, clamp the gain
to [0, 0.6] and use a 0.018 command deadband when correcting. Skip repeated
interior readings and reset correction after three repeats or a delay
change. A clipped reading at 0 or 1 cannot be classified as held.

The irregular control alternates between [0.12, 0.37] and [0.63, 0.88]
over 18–35 ticks per leg. Because the chosen predictor assumes a midpoint
of 0.5, add one final transfer control before testing. Shift the sinusoid
to 0.29 with amplitude 0.18 so it never crosses 0.5. Score the same
six-tick windows. No tuning on either of these two controls.

### Off-center tracking

The previous off-center control exposed a dependence on the midpoint
of the simulated range. Test whether estimating the correction relative
to recent observations improves tracking and keeps lens reversals low.
Develop on seeds 59000–59099. Reserve 60000–60249 for one paired test
after freezing the code. Keep the existing predictors and checkpoint
unchanged. Use the same causal inputs, metrics, 2,000 paired bootstrap
draws and improvement criteria as in the sustained comparison.

The primary control is the existing sinusoid centered on 0.29. Compare
with FocusNet (previously the lowest mean error) and AdaptiveTurn
(previously the fewest reversals). Include the previous 11 scenarios.
Add two withheld checks for generalization. Mirror the offset sinusoid
about 0.5 and, separately, have the subject stop at its current position
after 90 ticks of off-center motion. Measure mean error and actual lens
reversals in the final 60 stationary ticks after a 30-tick settling
allowance. Stop timing, motion center and target truth are never inputs.
A win on a periodic motion alone does not justify general use.

Freeze the local correction using exponentially weighted means of the
three-sample position and the forecast residual, both at their matching
forecast times. Center the regression on those means. Discount earlier
evidence by 0.98, retain ridge penalty 0.01 and the [0, 0.6] gain limit.
Scale the mean residual term by the smaller of one and four times the
gain. Use a 0.020 command deadband when correcting. The mirror control
inverts observations as well as targets. Both sides start from 0.5 and
the mirrored run adds no independent episodes. In the stop control hold
the last moving position from tick 90 and continue sampling new noise.

### Contrast produced after the last read

One newer synthetic contrast output was found in each of the 20 archived
decision windows. Treat it as privileged simulator evidence. Do not infer
that firmware consumed it or that a camera exposes the same signal.

Freeze this exploratory check before running counterfactuals. Start with
the existing checked peak, retain its original timestamp and permit the
newer observation only to veto a suggestion. Require the same simulated
endpoint, positive contrast, a sample strictly before the decision and
the existing 10% stability limit across all endpoint readings. Missing
or inconsistent evidence means abstain. Report the new observation's
age separately from the fit's age.

For the second moving decisions under Gaussian and disc blur, start a
synthetic retreat 0 through 8 whole frames after the last read frame,
at 48 virtual units per frame for at most eight frames. Hold all earlier
observations, timing and guest requests fixed. Score against the changed
target at the request. Report retained estimates, estimates worse than
the recorded guest destination and mean absolute error with guest fallback.
Also keep the stationary endpoint after motion as a no-change control.
The synthetic trajectory is used to render the extra observation and
to score results, never to decide whether to keep an estimate.

### How late can a reversal be seen?

Run `python -m tools.check_xh1_contrast_age` at commit `086b0bd`.
The original replay used Python 3.13.7 on Darwin 27.2.0 arm64.
It needs only the reduced synthetic observations in this checkout.

All 20 saved windows contained exactly one [extra contrast output](../evidence/xh1-af-contrast-output.csv)
after the [last frame read](../evidence/xh1-af-observer-timing.csv)
and before the approach decision. No matching read of that output
appeared in the saved observations. Its age at the request was
2.065–2.384 simulated frame periods, compared with 8.129–16.065 for
the last frame read. This distinction matters for any freshness check.
The virtual producer's record does not establish firmware consumption,
a preview timestamp or host access on a physical X-H1.

The extra output changed **none of the 20 recorded decisions** in
the offline comparison. The original check had already rejected both
visible reversals. The same three proposals survived. Their older
timestamps still apply, so all three still expire at an eight-frame
deadline. No proposal was sent back to the virtual lens.

#### Reversal timing controls

For each of the two moving scans, the virtual lens remained at 2048 for
nine consecutive render ticks beginning with the last frame read. The
extra contrast output came six periods later. Simulate nine retreats per
scan beginning at offsets 0–8. Compare that timing with two idealized
alternatives that compute a contrast score on every rendered frame.
Only scores available strictly before the decision can veto the fit.

| Last observation used for the check | Reversals rejected / 18 | Retained estimates worse than guest | Gaussian mean error | Disc mean error |
|---|---:|---:|---:|---:|
| Recorded guest request alone | — | — | 120.67 | 195.78 |
| Original checked fit | 0 | 13 | 234.00 | 245.22 |
| Extra output at recorded timing | 12 | 2 | 130.00 | 116.78 |
| Every frame, one period of delay | 14 | 1 | 116.22 | 132.44 |
| Every frame, zero delay | 16 | 0 | 113.11 | 158.78 |

Errors are in simulated lens units at the original request time,
substituting the guest destination when the fit abstains. This table
isolates the veto before applying a runtime deadline. The unmodified
moving controls kept both estimates. The 18 cases reuse two histories
and provide no independent performance estimate. Some reversals leave
the original estimate closer than the guest destination. Rejecting
such an estimate increased the disc error even with a fresher sample.

In the last two frames before the decision, an idealized new sample
can still miss motion that starts at or after its capture. The final
render preceded the decision by only 254,119 ticks (0.318 periods) in
the Gaussian case and 67,744 ticks (0.085 periods) in the disc case.
Neither figure measures a physical camera deadline.

The central 64 × 48 grating in the four saved preview sequences visibly
differed in contrast between moving and reversing trials. For example,
the luminance standard deviation on Gaussian frame 146 was 11.7 versus
0.5. On disc frame 147 it was 9.5 versus 1.2. The saved PNGs lack
per-frame capture or delivery timestamps. File numbers cannot prove
availability before a decision. A future replay needs synchronized
capture, delivery and decision times before testing preview feedback.

### Synthetic preview timing

Run `python -m tools.check_xh1_preview` to replay the
[Gaussian](../evidence/xh1-af-preview-gaussian.txt) and
[disc](../evidence/xh1-af-preview-disc.txt) controls without firmware.
These are new synthetic display tests. They cannot recover the missing
timestamps of the earlier PNGs. No firmware ran in these tests.

In the private FujiMod test fixture, `render` records the virtual tick,
video buffer, lens position and eight expected grayscale levels for one
grating period. `display` records the tick when bank 0 accepts the frame,
video buffer, display sequence and observed levels. The full 64 × 48
center must repeat that period exactly after compositing. A mismatch,
an overlay obscuring the grating or an unknown source invalidates the
trace. The check assumes a complete ordered stream of draws and displays.
Scanning the same buffer again cannot refresh a draw. The last two disc
draws both produced sequence 8 despite being one frame apart.

The test held position 2048 and moved the target from 1408 to 1024 in
eight steps. The test harness supplied a delay of 100,000 virtual ticks
between drawing each grating and calling the display. That delay is an
input. It measures neither host delivery latency nor guest access.

For the two archived moving decisions above, shift the start of each
synthetic retreat by 0–8 periods as before. Keep the extra-output
check. For draws newer than that output and displayed strictly before
the decision, reject a fit if peak-to-peak contrast changes by more
than 10% of the larger value relative to the initial grating.
Never refresh the estimate. Simulate up to two more periods of delay.

| Total delay in periods | Reversals rejected / 18 | Retained estimates worse than guest | Gaussian mean error | Disc mean error |
|---|---:|---:|---:|---:|
| 0.125 | 15 | 0 | 113.11 | 132.44 |
| 1.125 | 13 | 1 | 116.22 | 116.78 |
| 2.125 | 12 | 2 | 130.00 | 116.78 |

At 0.125 periods the final preview beat the Gaussian deadline but missed
the disc deadline. In the disc case the extra veto discarded an estimate
closer to the target than the guest request. Keep this diagnostic offline.
These two replay histories cannot establish improved tracking or AF lock.

The separate local FujiMod checkout uses base `f10731754c03ee7ddfe2aa751c7b8d1907c86b92`
plus the private X-H1 fixture. The incremental `synthetic-preview` patch
has SHA-256 `f88fc60f2c01eed0bfe51ad0f0e0adb5f8b15585c2f302676d6ce34128bf3994`.
Native test commands, environment and logs stay in the ignored
`artifacts/preview-timing/` directory. XNE retains only synthetic events
and the independent replay.

## Focus distance from a virtual chart

Freeze this experiment before evaluating it. At the simulated 2048 end
stop, all in-range targets lie on one side of the lens position. Test
whether a second, coarser stripe pattern resolves ambiguity in the
existing eight-pixel grating. This requires a known chart, geometry,
exposure response and blur calibration. It cannot estimate distance to
an arbitrary subject. It creates a separate observation and never
extends the lifetime of the previous fit.

- Compare periods 8 and 32 separately and together. Use two adjacent
  64 × 24 grayscale regions. Estimate sinusoidal amplitude divided by
  mean brightness, independent of stripe phase. Match against nominal
  simulator response every 16 virtual units over the full range. Accept
  matches within 0.02 per band, abstaining on no match or a candidate
  span over 128 units. Report the midpoint. Require a complete preview
  delivered strictly before the decision, no older than 1.5 periods.
- Reuse both moving decision times and their archived scan histories.
  Vary the trajectory only after the last read. Use development seeds
  65000–65049 and reserve 66000–66249 for validation. For each seed
  draw a uniform onset in the first eight periods and a speed of 16–64
  units per period, with total travel capped at 384. Test both directions
  and stationary controls. Randomize stripe phase. Use 8-bit grayscale
  with independent Gaussian noise of standard deviation 4 at full light
  and 12 at quarter light. Include a separate loss of 20% of chart
  contrast at full light as a calibration mismatch. Hold display lag at
  100,000 ticks. These levels are assumptions.
- Compare request-time mean and p95 absolute error, abstention and
  estimates worse than the archived guest destination. Fall back to
  that destination when abstaining. Include the original checked fit
  and preview veto. Evaluate each blur and light condition separately.
  Keep target, onset, speed and direction out of the estimator. Require
  lower mean error than both legacy methods without increasing p95
  before preferring the proposed method in a condition. The repeated
  histories cannot establish time to lock, tracking gains or stock AF.

### Chart results

The two patterns together beat the checked fit and the preview veto
on mean error without increasing p95 in all six normal-light cases,
two of six dim cases and **none of six contrast mismatch cases**.
Do not use this estimator on arbitrary images or assume a calibrated
lens. The test only covers a known target at one end of simulated travel.

| Normal light | Checked fit MAE | Veto MAE | Both bands MAE | Both bands p95 | Worse than recorded destination / 250 |
|---|---:|---:|---:|---:|---:|
| Gaussian retreat | 195.55 | 83.92 | 13.52 | 26.89 | 25 |
| Gaussian advance | 144.10 | 292.60 | 15.06 | 26.89 | 0 |
| Disc retreat | 207.67 | 165.44 | 44.03 | 72.00 | 23 |
| Disc advance | 119.74 | 366.70 | 44.22 | 72.46 | 0 |

Errors use virtual lens units. Positive travel increases target position.
Both stationary controls had zero error at normal light. Under dim
Gaussian advance, the fine band alone averaged 19.19. Requiring both
bands gave 271.36 because 214/250 trials fell back to the recorded
destination. Reducing chart contrast by 20% was worse in a different
way. In Gaussian retreat the observer accepted 71/250 estimates and
**all 71** were worse than the guest. This is a calibration failure
even though both bands matched the same candidate range.

The [full results](../evidence/xh1-chart-results.csv) include nearest-rank
p95, abstentions and worse estimates. The same 250 seeds were reused
across 18 conditions. These are paired sensitivity tests on two
histories. The final available frame was eight periods after the
baseline for Gaussian and seven for disc, so comparisons across blur
families also change the observation age. The veto uses phase-bin
averages from the noisy fine band and an ideal noiseless nominal
extra statistic, unaffected by the lighting perturbation. The chart
estimator receives the blur family and assumes the endpoint held.
Neither estimator sees the simulated target trajectory.

### Reproducing the chart test

Run the following from commit `15c1821` with NumPy available. The
[protocol](#focus-distance-from-a-virtual-chart) was frozen in
`d86d7da`. Before validation, review caught and corrected an onset
origin error. Use the read tick, 61,992 or 64,150 ticks after capture,
to start the motion schedule.

```sh
python -m unittest discover -s tests -p test_xh1_chart.py -v
python -m tools.check_xh1_chart --validation
```

The [calibration](../evidence/xh1-chart.csv) comes from 258 native
synthetic scanouts in the separate FujiMod checkout described above.
The additional local test patch has SHA-256
`2f1c0da678fc6b1d0faafd8bbe04bccc850980b9119efb21123330f264ab67ea`.
No firmware ran. Both modulation values at each distance were
independently reproduced to seven decimal places from the analytical
blur model with 8-bit rounding. Validation generates new pixels in
Python from that same optical model, including brightness scaling before
video conversion and independent noise afterward. The replay used
Python 3.13.7, NumPy 2.5.5, Rust 1.101.0 nightly and Darwin 27.2.0 arm64.
A separate NumPy calculation checked every reported summary against the
4,500 local trial records in `artifacts/chart/`.

### Checking calibration before motion

For a follow-up on new seeds 67000–67249, retain the same noise,
simulated motion, decisions and scoring. Before accepting a two-band
estimate, apply the same chart lookup to the baseline image from the
last read frame. Require that the lookup resolve and agree with the
existing checked scan peak to within 64 virtual units, half the allowed
candidate span. Use this old measurement only to check calibration,
never to extend freshness. Otherwise abstain and use the recorded
destination for scoring. Compare accepted estimates worse than guest,
abstentions, mean error and p95 with and without this rule. Test whether
the rule eliminates harmful estimates in every mismatch group without
sacrificing normal-light accuracy. Count any remaining failures.

### Calibration check results

Run `python -m tools.check_xh1_chart --guard` at `a9514d2` to reproduce
the [paired results](../evidence/xh1-chart-guard.csv). The check was
specified in `ae5e6b6`. Each condition combines 250 seeds, two blur
models and three directions including the stationary control.

| Condition | Estimates before → after / 1,500 | Estimates worse than recorded destination before → after |
|---|---:|---:|
| Normal | 1,499 → 1,499 | 36 → 36 |
| Quarter brightness | 806 → 273 | 35 → 10 |
| 20% contrast loss | 228 → 0 | 99 → 0 |

The agreement check left every normal-light decision unchanged.
It rejected all estimates under the tested mismatch, including 129
that were equal to or better than the recorded destination. It cannot
detect a calibration change that begins after the reference frame.

**Do not enable this rule as a general fallback.** Mean error rose in
all six dim groups. Under disc blur and positive motion it rose from
217.76 to 436.15 units. Abstaining more often reduced the count of
harmful estimates but gave up frequent improvements. The old crop can
only disqualify a new estimate. No output is sent to a lens.

All 4,500 paired records were checked for unchanged or suppressed
estimates. The local trial CSV has SHA-256
`3c8f43119003577c4ebc8bbca8cd6f44ac61718e14b5c664a8f67ed2285b1673`.
Both chart commands reproduced the committed summaries byte for byte.

### Dim chart protocol

At a defocus of 640 the noisy quarter-brightness Gaussian control
lost 0.032 of coarse modulation on average. Its usual match tolerance
is 0.02. Of 100 generated crops (seeds 68000–68099, random phase,
two independent noise regions), 63 had no calibration match. About
6.8% of coarse pixels landed at zero. Test whether correcting the
bias from black clipping and fitting the nearest pair of modulation
values can recover usable observations.

Keep the existing endpoint, capture deadline, phase, noise, motion,
reference agreement and guest fallback rules. Use seeds 68000–68099 for
development and 69000–69249 for a fresh paired test. Include normal,
quarter-brightness and contrast mismatch groups as before. Also test
20% contrast loss in dim light, and a change to that lower contrast
only *after* a correctly calibrated dim reference. The estimator can
use pixel values, the checked peak, blur family, timing and position.
It cannot use the generator's exposure, noise, contrast or motion.

Compare the original two-band lookup, its guarded version, a
noise-tolerant fit without black correction, and the corrected fit.
Keep the clean lookup for images without appreciable clipping. Report
MAE, nearest-rank p95, abstentions and accepted estimates worse than
the archived destination in each group. Prefer the new method for
further virtual study only if it lowers mean error in all six dim
groups against the guarded version without increasing p95, preserves
normal results and accepts no more harmful estimates under sustained
contrast mismatch. Separately report failures after contrast changes.
None of these repeated virtual decisions measures stock performance.

### Dim chart results

With at least 16 black pixels in the 3,072-pixel crop, estimate noise
from the within-phase variance of the brighter stripe bins. Recover the
mean before black clipping in each bin with three iterations of the
censored Gaussian mean equation. This assumes independent Gaussian
noise and ignores white clipping. The nearest-only control skips the
mean correction. Both compare the two responses by Euclidean distance.
Reject a distance above 0.06 or a second match within 0.01 of the best
more than 128 units away. Retain the reference agreement check and
deadline. Reject a noise estimate above 60% of mean intensity.
A flat gray control exposed a separate error in the original lookup.
Its zero contrast could match a minimum of both disc responses and
produce position 184. Both two-band paths now abstain when neither
modulation reaches 0.06. These thresholds are simulator choices.

| Quarter brightness | Original guarded MAE | Nearest only MAE | Corrected MAE | Guarded → corrected p95 |
|---|---:|---:|---:|---:|
| Gaussian retreat | 80.47 | 42.49 | 43.14 | 254.00 → 100.23 |
| Gaussian advance | 290.96 | 65.99 | 19.50 | 514.00 → 42.35 |
| Gaussian still | 115.43 | 31.11 | 15.50 | 130.00 → 32.00 |
| Disc retreat | 191.77 | 178.53 | 84.56 | 370.42 → 297.89 |
| Disc advance | 447.40 | 407.38 | 125.06 | 778.00 → 584.53 |
| Disc still | 293.29 | 279.74 | 78.18 | 394.00 → 394.00 |

Normal-light decisions remained identical. All three guarded methods
abstained on every sustained mismatch. The corrected fit passed the
specified comparison against the original guard, but lost narrowly
to nearest-only on Gaussian retreat. It also made many more proposals
in dim light (1,377 versus 256 of 1,500). Of these, 107 were worse
than the guest destination versus 18 previously. A smaller average
error does not guarantee fewer bad decisions.

**A later change of contrast still fooled the fit.** With correct
contrast at the reference frame and a 20% loss afterward, the
corrected fit proposed 552 estimates, 164 worse than the guest,
versus 58 and 12 with the original guard. Keep this offline.
The check cannot tell a change in the target pattern from defocus.

Reproduce the [7,500 paired trials](../evidence/xh1-chart-noise.csv)
with `python -m tools.check_xh1_chart --noise` at `7155e0b` using the
same Python and NumPy versions as above. See protocol `8dcf25d`.
The local per-trial CSV SHA-256 is
`07e507af6543574652ef68872183904d2a96e8c736cdd42dbe747f34e16e8c13`.
An independent aggregation reproduced all 120 summary rows.

### Scoring after simulated travel

Reuse the same 7,500 decisions for a timing sensitivity check without
changing proposals. Assume one uninterrupted approach from 2048 to
each candidate, beginning at the archived request and lasting the
fixture's 2,880,000 ticks. The synthetic target continues at its drawn
speed until total displacement reaches 384, then holds. Score absolute
error at arrival and the fraction of trials within 32 virtual units at
each of the first three consecutive render ticks at or after arrival.
The three-frame count requires all three in tolerance. Compare the
archived destination, guarded estimate and corrected estimate with the
same fallback. Include the number of proposals worse than the archived
destination at arrival. Check observation eligibility at request
separately. This hypothetical single drive cannot establish a guest
AF indication or repeated tracking.

### Noisy blank controls

A second review found that noise alone could exceed the fixed
0.06 modulation floor. With a valid disc reference and no stripes
in the new crop, 18/1,000 synthetic flat trials at brightness 21
and 2/1,000 at 25 yielded false estimates. These were darker than
the original test. Generate 3,072 independent normal samples with
standard deviation 12 using NumPy default_rng for each seed, round
and clip to 0–255.

In the noise-aware path, require one harmonic to exceed five estimated
standard deviations of a Fourier component. For sums over N pixels this
uses the independent-noise approximation sigma × sqrt(N/2), with a scale
adjustment for bin means. Clipping and correlated noise can violate
this approximation. The change rejected all flat crops in both models
at brightness 21, 25 and 32 for seeds 0–999 and 70000–70999.
The original dim chart comparison reproduced byte for byte.

### Travel changes the ranking

Run `python -m tools.check_xh1_chart --settle` for the
[arrival results](../evidence/xh1-chart-arrival.csv) on seeds
69000–69249. The same decisions were checked against the original
trial records. None of the proposed destinations was sent to a guest
or a physical lens. Times and distances are simulator inputs.

| Dim motion | Recorded destination MAE at arrival | Corrected MAE at request → arrival | Three renders within 32, recorded → corrected / 250 |
|---|---:|---:|---:|
| Gaussian retreat | 155.45 | 43.14 → 152.60 | 10 → 18 |
| Gaussian advance | 412.55 | 19.50 → 129.55 | 0 → 17 |
| Disc retreat | 117.22 | 84.56 → 164.58 | 86 → 19 |
| Disc advance | 670.78 | 125.06 → 233.59 | 0 → 10 |

In disc retreat, the recorded destination was closer at arrival in
147 of 250 trials. The corrected observation was already 1.15 frame
periods old at the request, then travel took 3.6 periods. The target
continued moving. Only 64 of the 1,000 dim moving trials met the
three-render condition with the correction versus 96 for the recorded
destination. With stationary targets the corresponding counts were
408 and zero out of 500. These are hypothetical tolerance counts and
cannot establish sustained autofocus. Test a motion forecast over the
full remaining interval before considering any control integration.

The separate native FujiMod test exercised its travel interpolator
from 2048 to every integer destination 0–2048 at both request times.
It checked monotone travel, arrival and the three subsequent render
positions. The incremental test patch SHA-256 is
`f8dbca9440581af22ab61e537ca8b5f48fc6053ad91f2c12bd4c6e157592a6a0`.
No firmware ran. A second calculation checked all 90 summary rows
against the original forecasts and those native times. Replaying
the 3,429 nonempty corrected estimates through the C observer with
assumed full confidence, completion at decision and a 1.5-period age
limit returned all at request and none at expiry. This checks the
deadline logic only. Neither actual inference completion time nor
optical validity is established by that test.

## Predicting arrival from consecutive chart previews

Use development seeds 71000–71049. Reserve seeds 72000–72249 for
one paired comparison after freezing the predictor. Keep the archived
Gaussian and disc decisions, corrected two-band chart, 100,000-tick
delivery lag, 2,880,000-tick drive, onset after the recorded read,
16–64 units per period and normal and dim noise. Test both directions.
Render the missing intermediate previews at each virtual period with a
separate random stream. They are simulated observations, not recovered
guest samples. Use the original random draws at the reference and the
last two preview times. The virtual endpoint stays at 2048 until the
hypothetical request.

- Compare the archived destination and latest corrected estimate with
  the existing five-sample linear predictor, alpha-beta filter, frozen
  FocusNet and a robust trend forecast. Use the same estimate stream.
  Only accept captures delivered strictly before the decision. Reset
  history on missing or rejected input. Use the archived destination
  on abstention. Predict from the last capture through the decision
  plus the assumed travel duration. The request tick and target
  trajectory are for scoring only.
- Repeat the earlier capped motion and stationary control. Also stop or
  reverse motion at the fifth render period after the reference, drawing
  onset over the first two periods for these early changes. Include a
  stop and reversal exactly at the decision using the same observations
  as the original motion. Retain the 384-unit displacement limit. Also
  check the previous dim contrast loss after the reference.
- Report mean and nearest-rank p95 error at arrival and three consecutive
  frames within 32 virtual units. Count cases where any single integer
  destination could satisfy all three. For the early stop, independently
  keep the lens at the endpoint and continue making observation-only
  forecasts for 12 more periods. Count changes of direction among
  successive nonzero proposal changes, breaking on missing input. Report
  coverage and mean error at rest as well. This is a hunting proxy.
- Require better mean error and more three-frame successes on the
  original moving cases at each light level than both latest-only and
  recorded destinations. Check p95, stopped error, reversals, coverage
  and regressions on the other controls before recommending a method.
  Never interpret this comparison as a test on physical equipment.

### Forecast implementation

The [arrival trend](../xne/sim.py) uses up to five consecutive estimates.
It compares the median of pairwise slopes with the last two increments.
Project the five-point line only if the slopes agree in sign and both
exceed 0.006 of travel per period in magnitude, inclusive. Switch to the
last three samples when they show a consistent new direction or speed.
This requires a recent slope above 0.010 in magnitude, a midpoint error
below 40% of that slope's magnitude and either a sign change or a
magnitude above 1.3 times the median slope. Otherwise, when motion
is uncertain, use the median of up to three recent positions.
Hold changes within 0.008 of travel. These are development choices.
Shortening the forecast reduced accuracy on moving controls. The
chosen version uses the full horizon.

At each decision the chart model can use all estimated positions
through the last timely preview. The intervening six synthetic draws
use an independent NumPy generator seeded with [episode seed, 1].
The original stream supplies the reference, index 7 and, when timely,
index 8. This preserves the earlier corrected estimate in the original
motion trials. The forecast horizons are 3.918 and 4.685 periods,
including observation age at the decision. Neither predictor receives
the direction, onset, displacement cap, change schedule or actual
request time. The frozen FocusNet checkpoint was trained at horizon
3, so it is extrapolating. Positions are normalized by 2048.

The early stop and reversal occur five periods after the reference.
On reversal the target retraces its path at the same speed, bounded by
the displacement cap in either direction. The future-change controls
share every input and prediction with the original motion until the
decision. The stopped-track measures use only the next 12 forecasts,
exclude the transition from the original decision and report error
only on accepted forecasts. The lens never moves in that control.

### Arrival forecast results

**No preregistered predictor passed both lighting conditions.** On moving trials
the trend forecast improved the three-frame count over the recorded
destination in normal light but missed it by two in dim light.
Float FocusNet showed the opposite pattern. All forecasts had lower
mean arrival error than the latest observation under both lights.
The comparison includes fallback to the recorded destination after
a missing observation. Keep the methods experimental.

| Original motion, 1,000 trials per light | Normal MAE / p95 | Normal three frames | Dim MAE / p95 | Dim three frames |
|---|---:|---:|---:|---:|
| Recorded destination | 340.70 / 778.00 | 109 | 340.70 / 778.00 | 109 |
| Latest chart estimate | 138.71 / 249.78 | 70 | 160.68 / 281.54 | 88 |
| Five-point line | 96.43 / 239.64 | 115 | 132.32 / 313.50 | 100 |
| Alpha-beta | 99.25 / 230.11 | 65 | 129.98 / 283.90 | 86 |
| Arrival trend | 96.64 / 264.68 | 143 | 143.49 / 341.10 | 107 |
| FocusNet | 80.41 / 206.06 | 107 | 125.12 / 319.82 | 131 |
| Fixed-point FocusNet | 80.68 / 203.90 | 111 | 125.26 / 317.82 | 126 |

Each light reuses the same 250 seeds across two directions and two
blur models. Only 750 trials per light admitted any single integer
destination within 32 units of all three targets. The count includes
subjects that stopped at the displacement cap. The portable network
cleared the two numerical thresholds on these moving trials, but this
post hoc check missed the broader stability requirements. Its p95
in dim light was worse than using the latest observation.

In an exploratory paired bootstrap, the trend's normal-light gain
over latest-only was 7.3 percentage points (95% interval 2.5 to 11.8).
Against the recorded destination the gain was 3.4 points (0.0 to 6.6).
In dim light FocusNet gained 2.2 points against the recorded destination
(0.1 to 4.3). Resample 250 seed indices with replacement 2,000 times
using NumPy default_rng(73000), keeping the four cases per seed
together. Use the 2.5th and 97.5th percentiles of the paired mean
difference. These intervals do not cover model or calibration error.

**Stops and turns matter.** On early stops in normal light the trend
held all 1,000 cases. It averaged 0.006 proposal reversals over the
next 12 observations, versus 1.584 for latest-only. Both accepted all
12,000 observations. In dim light each accepted 11,163. The trend
reduced reversals from 4.717 to 1.391 but increased stopped error
from 24.33 to 33.10 units. In normal light it cut mean error on early
reversals from 178.87 to 62.74, but held only 30 of 1,000 cases.
On a reversal at decision, the same predictor increased mean error
from 124.42 to 242.03. No method could see the change in advance.

**Check the portable model at rest.** A constant estimate of 1408
at the longer horizon produced 1442 in floating point and 1445 in
fixed point. Both exceed the 32-unit tolerance. For normal-light
early stops the float and fixed methods held 879 and 811 trials
respectively. The fixed-point version gained two and lost 70.
Exact integer parity alone cannot establish useful focus behavior.

### Reproducing arrival forecasts

Use the [paired summaries](../evidence/xh1-af-forecast.csv) and
the frozen checkpoint from the sustained autofocus comparison.
Run from the repository root with the virtual environment active.

```sh
python -m tools.check_xh1_forecast --validation --model artifacts/focusnet.pt
```

Without the checkpoint, omit `--model` to run only the classical
methods and recorded destinations. Without `--validation` the tool
uses development seeds. NumPy generates pixels. PyTorch is required
only for loading and comparing neural models.

The protocol is in `147dfa0`, the forecast in `fd4303d` and the
additional integer replay in `5b4bd39`. The latter reused all 12,000
cases and preserved the earlier forecasts exactly. On Darwin 27.2.0
arm64 with Python 3.13.7, NumPy 2.5.5 and PyTorch 2.15.0, the native
C kernel agreed with the Q12 Python reference on 116,842 input vectors,
including intermediate frames and stopped controls. The C check used
the [existing exported header](embedded-runtime.md#build-and-measurement).
A separate aggregation verified all 336 summary rows, including the
integer feasibility check and the equal forecasts for hidden changes.
Local per-trial records have SHA-256
`64687d84b91bf6392daef24e0869e27c7e4586656ef9b3deec2bf53877aa2f2f`.
These are observation-only simulations. The recorded requests are
fixed comparators, not new stock measurements. No firmware ran.

### Zero-motion trial design

Keep the existing weights and raw portable predictor. Add an opt-in
correction to the Q12 result using only the two observed increments.
Scale the predicted displacement from the latest observation by
min(1, absolute net change over two periods / 64 Q12 units). The
ramp ends at 32 virtual units, the existing synthetic tolerance.
Round signed displacement to nearest with halves away from zero.
This guarantees no predicted motion for three identical observations
and also for a return to the same position over two intervals.
A separate control replaces the result only when both increments
are exactly zero. A missing frame must still reset all history.

Run the arrival comparison again with development seeds 74000–74049
and validation seeds 75000–75249. Add a slow drift of 2–12 units
per period in both directions, with onset in the first two periods.
Test stationary identity at every Q12 position at the two archived
horizons. Require parity between native C and the integer reference.
Compare the two corrections with raw fixed-point inference, the latest
sample, classical predictors and the original floating-point network.
Report the same three-frame, arrival error, coverage and stop metrics.
Pool both directions and blur models per lighting condition. Resample
matched seeds together for uncertainty estimates.

For a candidate to replace the raw method in the simulator, require
lower stationary mean error in both lighting conditions without more
reversals after a stop, reduced coverage, higher moving mean or p95
error, or fewer moving three-frame successes in either light. Report
slow motion and hidden changes separately. Measure the extra compute
cost on the host. This is an observation-only check on the virtual
chart. Repeated values can also mean stale input, so the deadline
and freshness checks remain necessary.

### Zero-motion results

**Keep the correction opt-in.** It fixed the constant-input bias
and improved stationary accuracy. It also made more direction changes
after a stop. Neither method passed the replacement criteria.

The [complete comparison](../evidence/xh1-af-motion.csv) contains
14,000 synthetic cases and nine methods. The table counts trials
within 32 virtual units on all three renders after arrival. Each
stationary group has 500 cases. Other groups have 1,000 each.

| Motion | Light | Raw fixed | Exact hold | Gradual correction | Latest observation |
|---|---|---:|---:|---:|---:|
| Still | Normal | 258 | 491 | 500 | 500 |
| Still | Dim | 169 | 182 | 249 | 406 |
| Stops early | Normal | 780 | 894 | 992 | 1,000 |
| Stops early | Dim | 368 | 389 | 479 | 677 |
| Original motion | Normal | 134 | 135 | 134 | 74 |
| Original motion | Dim | 133 | 133 | 133 | 83 |
| Slow drift | Normal | 396 | 413 | 457 | 307 |
| Slow drift | Dim | 242 | 235 | 212 | 246 |

The gradual correction cut stationary mean absolute error from 34.31
to 0.28 in normal light and from 89.17 to 79.43 in dim light. However,
after early stops, mean direction changes over the next 12 proposals
rose from 2.088 to 2.330 in normal light and 5.015 to 5.150 in dim
light. Coverage stayed at 12,000 and 10,993 respectively out of 12,000.
The classical trend estimator averaged 0.006 and 1.420 changes. These
are proposal changes while observing a fixed endpoint, not lens travel.

On original motion in normal light, raw, exact and gradual mean
errors were 78.11, 78.09 and 78.81. Their p95 errors were 210.00,
216.93 and 217.96. The gradual-minus-raw mean difference was +0.70
units (paired 95% interval +0.45 to +0.96). In dim light it was
+0.05 (−0.51 to +0.58). This used 2,000 bootstrap draws of 250 seeds
with NumPy default_rng(76000), grouped as in the arrival comparison.
The gradual method missed one early-reversal success in dim light
and gained two on hidden dim reversals, where only four trials
succeeded. A reversal after the final observation remains invisible.

The strongest slow-drift methods were classical. The five-point
line achieved 894 successes in normal light and alpha-beta achieved
410 in dim light. A single correction based on the last two changes
cannot reliably distinguish a noisy stop from slow drift.

Reproduce at commit `f9f05d7` with the existing CPU checkpoint and
the same environment as the arrival forecasts.

```sh
python -m tools.check_xh1_forecast --motion --validation --model artifacts/focusnet.pt
```

The first slow-drift generator mistakenly stopped the target at
period five. Independent review caught this during validation. The
corrected run kept the predictor and seeds unchanged, checked for
continued motion across all three renders and reproduced all 12,000
unaffected trials byte for byte. Only corrected results appear above.
A separate calculation verified all 504 summary rows. A second run
of the command above reproduced the CSV byte for byte. The local
per-trial JSONL SHA-256 is
`af82a6d046a325e88b97ff7a235fde83b8821f6d8891d26f65023d32395fefcb`.

### Longer history and preview timing trial design

On development seeds 77000–77049, an eight-point line improved slow
drift but overshot after stops. Exploratory rules switching between
a long line and the trend estimator did not consistently preserve
both. Isolate the effect of history length using the existing line
fit with only its window changed from five to eight. Keep the original
classical and neural controls. Add a matched slow stop at frame five,
with identical onset, speed, noise and direction to the continued
slow drift. Follow both stop types with 12 no-drive observations.
Check the coverage and error of accepted proposals as well as overall
error with fallback. Count paired successes where one method holds
both the continuing and stopped cases within 32 units on all three
frames in their respective trials.

The Gaussian scan supplies nine estimates and the disc scan eight at
100,000 ticks of synthetic preview delay. Repeat with 50,000 ticks.
Only the disc scan gains a frame, captured 67,744 ticks before the
decision. Recompute the prediction horizon from its age. Keep noise
at shared ticks, decision, hypothetical travel and scoring ticks fixed.
Score added stop observations over the same absolute 12 ticks at both
delays. No extra observation may influence the original proposal if
it arrives at or after the decision.

Freeze validation seeds 78000–78249. Pool by light and report the
paired delay comparison on disc alone. Use paired bootstrap intervals
as above with seed 79000. Require improved slow-drift and paired
success counts against both the five-point line and alpha-beta under
both lights, with no loss in stop success, moving mean or p95 error,
coverage or post-stop stability, before preferring a longer window.
Check turns, hidden changes and calibration shift separately. Faster
delivery is hypothetical. These trials measure virtual proposals only.

### Longer history and preview timing results

**Keep the five-reading baseline.** In dim light the eight-reading
line held 110 more slow drifts than the five-reading line. In normal
light it missed 204 more slow stops. A long history can still contain
strong evidence for movement after the subject has stopped.

At [100,000 ticks](../evidence/xh1-af-history-100000.csv) each row below
covers 1,000 pairs. A success requires three consecutive renders within
32 virtual units of one destination. The “Both” column counts pairs where predictions
succeeded separately on the continuing and stopped paths. Each path
uses only observations available at its own decision.

| Light | Method | Slow drift | Slow stop | Both | Mean reversals after slow stop | Stopped MAE |
|---|---|---:|---:|---:|---:|---:|
| Normal | Five readings | 883 | 884 | 781 | 2.647 | 6.17 |
| Normal | Eight readings | 890 | 680 | 633 | 2.391 | 6.71 |
| Normal | Alpha-beta | 840 | 940 | 804 | 2.513 | 6.38 |
| Normal | Trend | 135 | 1,000 | 135 | 0.000 | 8.87 |
| Normal | Fixed FocusNet | 418 | 370 | 159 | 2.488 | 35.24 |
| Dim | Five readings | 341 | 463 | 213 | 4.806 | 37.17 |
| Dim | Eight readings | 451 | 586 | 275 | 4.490 | 24.70 |
| Dim | Alpha-beta | 384 | 557 | 244 | 5.211 | 30.15 |
| Dim | Trend | 188 | 731 | 152 | 1.531 | 28.66 |
| Dim | Fixed FocusNet | 237 | 287 | 117 | 5.358 | 59.66 |

The eight-minus-five difference in paired successes was −14.8 percentage
points in normal light (95% interval −17.9 to −11.8) and +6.2 in dim
light (+2.9 to +9.5). Against alpha-beta the dim difference was +3.1
points (−0.3 to +6.6). Stopped MAE covers accepted estimates in the next
12 observations, 12,000 in normal light and 11,167 in dim light. At
decision, 928 dim drifts and 930 dim stops had estimates. On dim drift,
eight readings reduced mean error from 41.54 to 27.20 on accepted
proposals and from 66.62 to 53.31 including the recorded fallback.

The longer line also raised ordinary moving mean error from 86.45 to
112.40 in normal light and 125.81 to 141.89 in dim light. Its p95 rose
from 227.52 to 247.40 in normal light and fell from 311.00 to 304.52
in dim light. On the faster normal-light stop it held only 1 of 1,000
positions. The trend method held 999. Fewer changes of direction alone
cannot establish successful tracking.

**One more reading helped on the disc scan.** At [50,000 ticks](../evidence/xh1-af-history-50000.csv)
the five-reading line held both paths in 432 of 500 normal-light pairs,
up from 329 (+20.6 points, 95% interval +16.8 to +24.8). In dim light
the count rose from 68 to 85 (+3.4 points, −1.4 to +8.4). All Gaussian
outputs were identical. The extra disc reading also cut normal-light
mean error on early reversals from 217.84 to 76.36. No such trial held
three frames at either delay. Hidden reversals increased mean error
from 213.91 to 243.87. With a contrast shift in dim light, mean error
rose from 325.67 to 330.40. These scans cannot establish an achievable
camera latency or a general benefit from faster delivery.

Reproduce with implementation `13ed966` and the prior CPU checkpoint.

```sh
for lag in 100000 50000
do
  python -m tools.check_xh1_forecast --validation --motion --model artifacts/focusnet.pt --history-lag "$lag" > "artifacts/history-$lag.csv"
  cmp "artifacts/history-$lag.csv" "evidence/xh1-af-history-$lag.csv"
done
```

Omit both `--motion` and `--model` for classical methods only.
On Darwin 27.2.0 arm64 with Python 3.13.7, NumPy 2.5.5 and PyTorch
2.15.0, a separate aggregation verified all 1,280 rows. Portable C and
Python agreed on the raw and corrected integer forecasts for 174,362
inputs at the original delay and 179,822 at the shorter delay. Each
run used the same 16,000 synthetic cases. The CLI reproduced both CSV
files and the previous zero-motion validation byte for byte. Trial
logs stay local.

### Missing preview trial design

Keep both chart histories, target generation, decision, request and
travel ticks fixed. Use development seeds 80000–80049 and validation
seeds 81000–81249. Score normal and dim light, moving, early stop,
early and hidden reversals, slow drift and its matched stop. Reuse
each episode's nine generated estimates for these delivery schedules.

* Fixed delay of 100,000 ticks.
* Independent uniform integer delays from 25,000 through 125,000 ticks.
* The same delays with a 10% independent chance of losing each
  transmission after the initial calibration reference.

Generate delays with NumPy default_rng([seed, 2]) and losses with
default_rng([seed, 3]). Share both across scenes and directions.
The observer can only see deliveries strictly before the decision.
Abstain if the latest delivery is invalid or the capture is at least
1.5 periods old. A lost transmission conveys no information. A
delivered invalid reading clears all history. Recompute the horizon
from the latest delivered capture. No held samples or future arrivals.

Compare the five-point line reset after gaps with a fit over the
last five capture slots retaining their actual spacing. Require a
valid newest estimate and use the existing reflected simulation bounds.
Include latest-only, alpha-beta, trend, fixed FocusNet and the recorded
destination. Apply the previous fallback and three-render criteria.
Keep coverage, mean, p95, paired slow successes and the fraction worse
than the recorded destination. Evaluate ordinary motion and stops
separately. Prefer bridging losses only if it improves paired slow
success in both lights without losses in stop success, moving mean
or p95 error or coverage. Report timing effects on the disc scan
separately, with paired bootstrap intervals as above using seed 82000.
Replay the portable fit through the observation deadline checks.
These are hypothetical deliveries on the host. No lens actuation.

### Missing preview results

**Reset after a gap by default.** The five-slot fit improved normal-light
slow motion but retained movement from before a fast stop. It failed
the stop criterion in both lights. The portable fit remains an offline
experiment.

The [delivery results](../evidence/xh1-af-delivery.csv) cover 12,000
synthetic cases on three schedules each. The table uses jitter with
10% loss after calibration. Each light has 1,000 pairs of slow trials
and 1,000 separate faster stops. A pair succeeds when both the moving
and stopped paths independently pass the three-render check. Moving
error includes the recorded destination for missing proposals.

| Method | Normal pairs | Dim pairs | Normal fast stops | Dim fast stops | Moving MAE / p95 normal | Moving MAE / p95 dim |
|---|---:|---:|---:|---:|---:|---:|
| Latest only | 339 | 219 | 956 | 639 | 150.42 / 264.64 | 176.48 / 514.00 |
| Five readings, reset | 706 | 204 | 465 | 334 | 95.71 / 249.82 | 143.31 / 521.79 |
| Five slots, preserve spacing | 778 | 213 | 312 | 291 | 95.12 / 251.64 | 137.01 / 514.00 |
| Alpha-beta | 675 | 261 | 419 | 382 | 109.87 / 252.27 | 143.19 / 514.00 |
| Trend | 212 | 175 | 956 | 603 | 107.19 / 280.64 | 153.58 / 514.00 |
| Fixed FocusNet | 151 | 121 | 766 | 380 | 97.49 / 247.67 | 141.12 / 514.00 |

Bridging losses improved paired success by 7.2 percentage points
in normal light (paired 95% interval +4.9 to +9.8). In dim light the
difference was +0.9 points (−1.0 to +3.0). Coverage matched. Normal
moving trials produced 956 estimates and dim moving trials 874.
After a hidden reversal, neither line held a single normal-light case.
The spaced fit was worse than the recorded destination in 416 of
those cases, compared with 403 for the resetting fit.

**Faster delivery was fragile.** In 500 normal-light disc pairs, the
resetting line passed 350 at constant delay and 390 with jitter
(+8.0 points, +4.8 to +11.0). The ninth capture arrived in time in
230 of the 500 pairs. With jitter and loss, 206 received it and 40
had no fresh input. Success fell to 323 (−5.4 points against constant,
−10.4 to −0.4). Dim disc counts were 61, 79 and 74 respectively.
Gaussian results were unchanged by jitter alone. Both fits agreed on
every trial without transport gaps.

Run from the checkout with the same environment and checkpoint as
the longer history trials. Omit the model for classical methods only.

```sh
python -m tools.check_xh1_delivery --validation --model artifacts/focusnet.pt > artifacts/delivery.csv
cmp artifacts/delivery.csv evidence/xh1-af-delivery.csv
```

The protocol is in `4bc5bd7` and implementation in `ea4a51e`. A second
run reproduced the CSV byte for byte. Independent calculations checked
all 504 rows, the timing masks and matched seeds. The previous 100,000
tick history comparison also reproduced exactly. The raw local JSONL
SHA-256 is `cba960be1b7751453e36b7eebc2486fd98ec8d581ceae06a759dc16f694112c5`.
See the [portable replay](embedded-runtime.md#five-slot-observer-replay).
These simulations assume evenly spaced captures and a known decision
deadline. Neither camera timing nor stock AF performance was measured.

### Limiting overshoot trial design

Development seeds 83000–83049 exposed a tradeoff. A fixed cap after
a gap suppressed fast movement and left errors on uninterrupted stops.
Freeze this alternative before running seeds 84000–84249. Use the
five-slot fit on the same simulated chart. Allow the full forecast
when the last two observed changes and the extrapolation all have
the same nonzero sign. Otherwise hold the newest reading if the
observed span is at most 8 virtual units. In other cases limit the
distance from the newest reading to 16 if the latest two readings
are equal and 24 otherwise. The thresholds come from development
trials and chart resolution. They are uncalibrated on hardware.

Compare applying this rule only across interior transport gaps and
applying it at every decision. Use the jitter and 10% loss schedule,
the resetting and spaced fits, latest, alpha-beta, trend and fixed
FocusNet. Retain moving, slow, matched slow stop, fast stop, early
and hidden reversal cases. Add fast stops at capture four and six
around the usual capture five. Use identical target onset, speed
and pixel noise across the three stop times. Vary no decision or
travel timing. Keep the recorded destination for first-decision
fallback only.

Poll the same stream 12 more times at one-period intervals after
each initial stop decision. Keep the lens at the endpoint. Recompute
from the delivered prefix on each poll. Preserve capture timestamps,
including when no new reading arrived. Count repeats and coverage,
within-tolerance proposals out of all 12 polls, accepted mean error
and proposal reversals within the 12 polls. Missing output breaks
the direction history. Compare by light, pooling the two blur models
and signs. Resample matched seeds as above with seed 85000.

Require more paired slow successes than the resetting fit in each
light, more successes on the usual fast stop, no worse moving mean
or p95 error, and no regression in subsequent error, reversal count,
within-tolerance count or coverage on any stop. Report shifted stops
and reversals separately. These are checks on proposed positions.
No controller is driving a lens.

### Limiting overshoot results

**The limit passed the planned stop checks against the resetting line.
Keep it experimental.** In normal light it held only one early reversal
out of 1,000. FocusNet held 41. The trend estimator made fewer changes
of direction after stopping, and the latest observation alone held more
of the main stops. These results do not establish a single best tracker.

The [comparison](../evidence/xh1-af-stops.csv) uses 16,000 synthetic
trials under jitter and loss. Each entry below gives normal / dim
success counts out of 1,000 per light. A stop requires a destination
within 32 units throughout three renders. Pairs require success on
both a slow drift and its matching stop. The recorded destination
replaces an unavailable first proposal.

| Predictor | Stop at frame 4 | Frame 5 | Frame 6 | Slow pairs | Early reversal |
|---|---:|---:|---:|---:|---:|
| Latest observation | 967 / 658 | 967 / 632 | 966 / 648 | 304 / 188 | 0 / 0 |
| Reset on gaps | 824 / 445 | 453 / 314 | 243 / 221 | 684 / 179 | 17 / 13 |
| Preserve spacing | 787 / 439 | 280 / 279 | 24 / 142 | 794 / 196 | 2 / 13 |
| Limit only across gaps | 840 / 474 | 453 / 346 | 229 / 243 | 780 / 204 | 2 / 12 |
| Limit at every decision | 962 / 556 | 925 / 550 | 879 / 526 | 713 / 205 | 1 / 9 |
| Alpha-beta | 647 / 473 | 431 / 379 | 298 / 307 | 646 / 210 | 0 / 5 |
| Trend | 967 / 647 | 967 / 603 | 796 / 533 | 182 / 159 | 17 / 9 |
| Fixed FocusNet | 681 / 341 | 771 / 371 | 693 / 366 | 150 / 101 | 41 / 16 |

Against reset, applying the limit at every decision gained 47.2 percentage
points on the main stop in normal light (paired 95% interval +42.1 to
+52.4) and 23.6 in dim light (+19.8 to +27.5). For slow pairs the gains
were 2.9 points (−1.0 to +7.0) and 2.6 (+0.3 to +5.1). On continuing
slow motion alone the normal-light count fell from 738 to 720.

In a follow-up check, count overshoot when the proposed position lies
more than 32 units past the target along its original direction. On
frame-five stops, excluding fallback, the limit cut overshoots from
505 to 42 among 966 normal proposals and 394 to 184 among 876 dim
proposals. Undershoots fell from 9 to 0 and 170 to 144 respectively.
The gap-only rule left 514 and 400 overshoots.

Across the 12 subsequent polls on the main stop, mean direction changes
fell from 1.774 to 1.279 in normal light and 3.922 to 3.716 in dim
light. Accepted mean error fell from 7.65 to 5.74 and 51.00 to 33.09.
Within-tolerance counts rose from 11,225 to 11,565 and 5,346 to 6,483
out of 12,000. Coverage stayed at 11,608 and 10,474. Of these, 1,978
and 1,695 repeated the previous capture. Each poll recomputes the
forecast from the available history at the new horizon. These counts
measure suggestions while the virtual lens remains at the endpoint.
They cannot establish how much a moving lens would hunt.

On ordinary motion, mean / p95 arrival error moved from 95.13 / 248.00
to 92.00 / 248.00 in normal light and 146.65 / 550.25 to 146.50 / 537.01
in dim light. On early normal-light reversals the success rate fell by
1.6 points (−2.8 to −0.6). On reversals hidden until the decision the
limited line succeeded zero times in normal light and twice in dim
light. No predictor had access to the change before the decision.

Use protocol `e4a6b69` and code `b9c119e` with the previous environment
and checkpoint.

```sh
python -m tools.check_xh1_delivery --validation --stops --model artifacts/focusnet.pt > artifacts/stops.csv
cmp artifacts/stops.csv evidence/xh1-af-stops.csv
```

A separate calculation checked all 288 rows, including the simulated
arrival masks, repeated inputs and shifted endpoints. A second run
reproduced the new CSV and the prior delivery CSV byte for byte. The local
per-trial log has SHA-256
`b9d5b8bde0fd1f19f0f607fc44a0c942729967728183bad422b10b1f8a37cf78`.

### Turn trial design

On development seeds 86000–86049 a new line through the most recent
direction change lowered arrival error on turn trials. It also reacted
to noise on dim stops. Test two versions against the limited line.
Require two or more consecutive changes in the new direction of at
least 16 virtual units per period. The preceding change must be at
least as large in the opposite direction (the same 16-unit minimum).
Use the longest such final run and retain its starting point. Preserve
capture spacing across losses. If the pattern is absent, use the
limited line. The second version also falls back to the limited line
if any valid input in the five slots used the chart's black clipping
correction (at least 16 zero pixels). This is a chart heuristic. Do
not give the predictor the simulated light, direction or turn time.

Use validation seeds 87000–87249 with the previous jitter, transport
loss and all stop controls. Add reversals at frames four and six.
Compare each to its matched stop. The frame-five reversal remains
primary. Run each predictor with the original horizon and with one
extra period of lead. Keep scoring at the original arrival and the
same three renders. Include the feasible count, arrival mean and p95,
three-frame successes, post-stop stability, coverage and how often a
proposal changes from the limited line. Verify that hidden turns give
identical proposals to continuing motion. Resample matched seeds as
above with seed 88000.

Prefer a turn rule at a given horizon only if it improves both primary
turn mean error and three-frame success in both lights, without losing
stop successes, increasing post-stop error or reversals, reducing
coverage or increasing moving mean or p95 error. Assess the shifted
turns separately. A favorable comparison against a single baseline
does not establish superiority to fixed FocusNet or the trend estimator.

### Turn results

**Keep the turn fit experimental.** Using the readings since the
observed turn reduced normal-light mean arrival error from 126.63 to
48.54 virtual units. In dim light noise triggered the same rule after
a stop. Rejecting refits on clipped inputs protected the stops but
also removed every dim-light improvement. Neither version met the
criteria in both lights.

**A fixed destination limits the test.** Of the 1,000 primary turns
per light, only 296 allowed any single integer position within 32 units
of the target for all three renders. Even choosing the true arrival
position rounded to the nearest unit would have held **zero**. The
target often kept moving between arrival and the third render. The
feasibility check uses the intersection of the three tolerance intervals
and is only a scoring diagnostic.

Each entry below gives mean error at arrival and the count held for
all three renders on frame-five turns. Both [arrival forecasts](../evidence/xh1-af-turn-0.csv)
and [one extra period of lead](../evidence/xh1-af-turn-1.csv) use the
same observations, destination range, travel time and scoring frames.
The recorded destination substitutes for the 38 unavailable normal and
114 unavailable dim proposals.

| Predictor | Normal, arrival | Normal, extra lead | Dim, arrival | Dim, extra lead |
|---|---:|---:|---:|---:|
| Limited line | 126.63 / 1 | 113.40 / 9 | 153.12 / 5 | 145.96 / 4 |
| Turn fit | 48.54 / 26 | 67.51 / 63 | 129.32 / 9 | 142.28 / 6 |
| Turn fit with clipping check | 48.54 / 26 | 67.51 / 63 | 153.12 / 5 | 145.96 / 4 |
| Trend | 86.12 / 17 | 89.14 / 20 | 147.65 / 9 | 151.84 / 5 |
| Fixed FocusNet | 81.86 / 35 | 83.40 / 40 | 121.24 / 12 | 122.44 / 12 |

With extra lead, the turn fit gained 5.4 percentage points against
the limited line in normal light (paired 95% interval +3.5 to +7.4)
and 2.3 against fixed FocusNet (+0.4 to +4.3). The gain against the
limited line in dim light was 0.2 points (−0.3 to +0.7). Normal-light
arrival p95 was 226.47 with the turn fit at either horizon, compared
with 304.61 for the limited line. The extra lead increased ordinary
moving mean error for the normal-light turn fit from 100.92 to 110.10.

The turn fit changed 710 normal and 396 dim primary turn proposals at
the arrival horizon. On normal stops at frames four, five and six it
changed no first or subsequent proposals. It preserved 925 frame-five
successes. On dim frame-five stops it changed 78 first proposals and
832 of the next 12,000. Success fell from 561 to 528 and mean subsequent
error rose from 33.61 to 42.42. The clipping check restored the original
dim results. It lost one normal slow-drift success versus the limited line.

On shifted normal turns with extra lead the turn fit held 113 of
378 feasible at frame four and 30 of 294 at frame six. All methods
gave identical proposals on hidden turns and their continuing-motion
counterparts before the decision. The guarded fit held zero hidden
turns in normal light and one in dim light at either horizon.

Reproduce with protocol `bd77297`, implementation `c00471d`, the same
CPU checkpoint and the preceding environment.

```sh
for lead in 0 1
do
  python -m tools.check_xh1_delivery --validation --turn-lead "$lead" --model artifacts/focusnet.pt > "artifacts/turn-$lead.csv"
  cmp "artifacts/turn-$lead.csv" "evidence/xh1-af-turn-$lead.csv"
done
```

Each horizon used the same 20,000 simulated trials. A second run
reproduced both files and the earlier stop comparison byte for byte.
A separate aggregation verified
all 880 summary rows, paired inputs, motion after each turn, deadlines
and follow-up polls. The local trial logs have SHA-256 digests
`30ef2af7e06896a40c28c4e3f35f3336a69e90a84c04bac38acdb7c3d5130a21`
and `5118297759ce234db11f8576ad8499800dfd3f29a82f04d4d9de8759e05410a3`
in order of increasing lead. These are offline predictions on a
calibrated chart at a stationary endpoint. No firmware was run.

### Moving focus path

**Exploratory analysis on the same turn cases.** In normal light the
turn fit with the clipping check held 655 of 1,000 primary reversals
with a moving path. Holding the arrival forecast succeeded 26 times
and holding the forecast one period ahead succeeded 63 times. This
exceeds the 296-case fixed-position ceiling because the scoring
positions can now differ. No new observation arrives during the path.

The [path replay](../tools/check_xh1_path.py) forms a proposed velocity
from the difference between the two forecasts at the original decision.
Start at the arrival estimate when the virtual travel ends. Limit
velocity to ±32 or ±64 virtual units per period and position to 0–2048.
Round at each of the three original render times, including the
fractional delay before the first render. If either forecast is absent,
keep the recorded destination throughout. The comparison assumes
instant changes of velocity, no additional latency and exact following.
The rates are hypothetical. Neither FujiMod nor an X-H1 executed a path.

Each cell counts successful three-render holds out of 1,000 with the
clipping check. The [full results](../evidence/xh1-af-path.csv) include
seven predictors, mean absolute error over all three renders and total
travel from the first render to the third, averaged across trials.
Gains and losses use holding the arrival forecast as the baseline.

| Light and motion | Arrival | One period ahead | Rate 32 | Rate 64 |
|---|---:|---:|---:|---:|
| Normal, ordinary motion | 99 | 109 | 208 | 194 |
| Normal, turn at frame four | 32 | 113 | 631 | 748 |
| Normal, turn at frame five | 26 | 63 | 418 | 655 |
| Normal, turn at frame six | 20 | 30 | 252 | 409 |
| Normal, hidden turn | 0 | 0 | 0 | 0 |
| Normal, fast stop | 925 | 925 | 925 | 925 |
| Normal, slow stop | 947 | 946 | 937 | 937 |
| Dim, ordinary motion | 74 | 61 | 74 | 72 |
| Dim, turn at frame five | 5 | 4 | 33 | 41 |
| Dim, hidden turn | 1 | 1 | 1 | 1 |
| Dim, fast stop | 561 | 557 | 547 | 547 |
| Dim, slow stop | 569 | 546 | 524 | 524 |

At rate 64 the primary normal-light turn gained 59.2 percentage
points over the one-period hold (95% paired interval +54.8 to +63.3,
same bootstrap with seed 89000). Mean frame error fell from 70.64
to 56.26. The trend predictor held 275 and fixed FocusNet 58 at
that rate. The normal hidden-turn error rose from 313.27 to 316.07.
In dim light removing the clipping check improved primary turn
success from 41 to 140 but reduced fast stops from 547 to 516.
No moving path is enabled by default.

Reproduce at `5d9f4a1` with the preceding environment and checkpoint.

```sh
python -m tools.check_xh1_path --model artifacts/focusnet.pt > artifacts/path.csv
cmp artifacts/path.csv evidence/xh1-af-path.csv
```

An independent calculation from the two archived forecast logs
verified all 560 rows and checked the rate bounds. This is a
post hoc comparison. Test on new episodes with acceleration and
settling constraints before interpreting the gains as usable tracking.

### Acceleration and settling trial design

Freeze the next comparison before generating validation data. Use
development seeds 90000–90049 and validation seeds 91000–91249.
Keep the two archived scan timings, lighting conditions, jitter and
loss schedules, forecast methods and ten motions from the path test.
Add a matched turn and stop with the change uniformly between capture
four and six using NumPy default_rng([seed, 4]). Keep predictions and
all three scoring ticks fixed across lens profiles. Include missed
destinations in scoring even if travel has not finished.

Begin at rest at 2048. Use the [virtual cubic approach](xh1-startup-analysis.md#virtual-lens-travel)
for at least 3.6 periods, lengthening it to respect peak speed and
acceleration. A 768-unit cubic move in 3.6 periods peaks at 320 units
per period and about 356 units per period squared. Use caps of 320
and 360 with either zero or a quarter-period pause. Stress with caps
of 240 and 180 and a half-period pause. These are synthetic sensitivity
checks without physical calibration. The pause is a minimum rest
between approach and tracking. It does not model optical vibration.

Compare holding either forecast with tracking at up to 32 or 64 units
per period. Start from zero velocity after the pause and accelerate
to the requested rate. Reserve stopping distance and brake by the
virtual limits. Begin braking no later than three periods into tracking.
Test one alternative at rate 64 that offsets the approach endpoint by
the requested velocity times the pause plus half the ramp duration.
Use no future measurements. Preserve the recorded fallback under the
same constraints. Check ideal motion separately on the same cases.

Primary comparison is the turn fit with clipping check on frame-five
turns, 64-unit tracking versus both holds with the quarter-period pause.
Require more three-frame successes and lower mean frame error than both
holds in each light without losing successes on either the frame-five
or slow stops. Report losses as well as gains, p95 frame error, travel,
reversals and unfinished approaches. Resample paired seeds together
as above with seed 92000. Report off-grid changes, hidden turns and
the other predictors separately. Keep paths offline.

### Acceleration and settling results

**Keep moving paths experimental.** Tracking helped when the turn was
visible in normal light. It lost successful stops in both lights and
had higher mean error on dim turns than holding one period ahead.
It failed the criteria set in [the trial design](#acceleration-and-settling-trial-design).

Each cell counts trials within 32 virtual units on all three frames
out of 1,000. These are synthetic results using the turn fit with
the clipping check and a quarter-period pause. The two holds use
the same approach constraints as the tracking paths.

| Light and motion | Arrival | One period ahead | Rate 32 | Rate 64 | Compensated 64 |
|---|---:|---:|---:|---:|---:|
| Normal, frame-five turn | 25 | 75 | 389 | 599 | 644 |
| Normal, turn between frames four and six | 15 | 31 | 174 | 261 | 321 |
| Normal, hidden turn | 0 | 0 | 0 | 0 | 0 |
| Normal, fast stop | 893 | 893 | 891 | 891 | 891 |
| Normal, slow stop | 951 | 946 | 934 | 934 | 929 |
| Dim, frame-five turn | 5 | 4 | 30 | 40 | 45 |
| Dim, turn between frames four and six | 8 | 10 | 42 | 54 | 62 |
| Dim, hidden turn | 2 | 2 | 3 | 3 | 3 |
| Dim, fast stop | 567 | 559 | 549 | 549 | 548 |
| Dim, slow stop | 562 | 534 | 513 | 513 | 509 |

On normal frame-five turns, rate 64 gained 580 and lost six against
arrival. It gained 524 and lost none against the one-period hold.
The paired differences in percentage points were +57.4 (95% interval
+53.5 to +61.5) and +52.4 (+48.4 to +56.4). Mean absolute frame
error fell from 80.50 and 65.26 to 55.34, while p95 stayed at 276.19.
Mean travel rose from 653.79 at arrival to 713.84. The lens reversed
458 times across these trials. It was still approaching on the first
render in 149 trials. The ideal path held 658, the ramp without a
pause held 656 and the slow profile held only 55 with 991 late approaches.

In dim light the corresponding gains were 35 and 36 with no losses,
or +3.5 points (+2.3 to +4.8) and +3.6 (+2.4 to +4.9). Mean error
was 169.33 against 178.47 and 168.93. At rate 64 the trend predictor
held 248 normal and 86 dim turns, fixed FocusNet held 52 and 25,
and the turn fit without a clipping check held 599 and 148.
No predictor sees a new frame during the drive. The hidden turns
produced identical proposals to continuing motion.

The [full results](../evidence/xh1-af-travel.csv) cover 24,000 trials.
Gains and losses compare with arrival within each profile. The
[simulator](../tools/xh1_travel.py) sums unsigned travel from request
through the third render. A reversal counts only once tracking in
the opposite direction has started. Position is rounded only for
scoring. The p95 uses nearest rank across all 3,000 frame errors per
row. Intervals use 2,000 paired draws of 250 seeds with replacement
from NumPy default_rng(92000), keeping both directions and blur models
together. All motion limits are assumptions. This experiment measures
neither firmware AF lock nor real lens performance.

Reproduce with code at `fcbe6fc` on macOS arm64, Python 3.13.7,
NumPy 2.5.5, PyTorch 2.15.0 and the preceding local checkpoint.

```sh
python -m tools.check_xh1_travel --validation --model artifacts/focusnet.pt > artifacts/travel.csv
cmp artifacts/travel.csv evidence/xh1-af-travel.csv
```

Two runs matched byte for byte. A separate NumPy calculation integrated
acceleration from the local forecast log and verified all 3,192 rows.
Log SHA-256 is `c4237f4a8fbe9ade7ec04026e05845b33e2e5f030116bfe69e4ad2067ab233cd`.

### Feedback during travel trial design

Use the same two virtual scans, lighting, directions and frame loss
as the acceleration trial. Freeze development seeds 93000–93049 and
validation seeds 94000–94249. Compare the clipping-checked turn fit
at rate 64 and a quarter-period pause against one revision after two
new frames. Keep the nominal arrival and all three render times fixed.
Use moving, slow, frame-five and off-grid stops and turns, slow stops,
and a stop or reversal at the initial decision. Include a reversal
after the revision as a blind control. Matched late changes must share
the initial path. The blind control must also share the revised path.

Render frames nine and ten at their actual simulated lens positions,
using the original chart phases. Assume instantaneous exposures and
known positions. Give each frame the same jitter and loss model as
the earlier inputs. Evaluate once at frame ten plus 0.2 periods.
Keep the original path on a missing initial forecast, missing, stale
or invalid new input, or ambiguous sign. Resolve unsigned defocus
only with the synthetic scene bounds (1024–1792), allowing 32 units
of measurement error, and a maximum target speed of 64 per period.
These assumptions require separate verification for any real subject.

Compare using every valid pair with revising only on unclipped pairs
that disagree with the original forecast. Treat a change of at most
12 units as stationary. Include a control that runs the same motion
planner on the original destination and velocity. Respect speed and
acceleration through the transition, preserve position and velocity,
brake before reversing, and retain the pause. Count late arrivals.

Primary test is the selective revision against the unchanged path
on late turns and late stops. Require more three-frame holds and
lower mean frame error on both without fewer holds on moving or
previously stopped targets or more reversals after a stop, in each
light. Report gains, losses, p95, travel and reversals through the
third render. Resample paired seeds as before with seed 95000. One
revision cannot demonstrate sustained tracking or rule out hunting.

### Feedback during travel results

**Two fresh frames rescued 465 of 1,000 late turns in normal light.**
The selective correction also lost focus on previously stopped targets
and made no revisions in dim light. It failed the prespecified criteria.
The [complete results](../evidence/xh1-af-feedback.csv) include 20,000
synthetic trials, with 1,000 per light and motion.

| Light and motion | Original holds | Selective holds | All valid pairs | Selective gains / losses |
|---|---:|---:|---:|---:|
| Normal, late turn | 0 | 465 | 465 | 465 / 0 |
| Normal, late stop | 190 | 646 | 652 | 465 / 9 |
| Normal, continuing | 164 | 352 | 369 | 203 / 15 |
| Normal, already stopped | 896 | 840 | 840 | 24 / 80 |
| Normal, slow stop | 934 | 912 | 912 | 8 / 30 |
| Normal, turn after revision | 12 | 9 | 9 | 2 / 5 |
| Dim, late turn | 2 | 2 | 211 | 0 / 0 |
| Dim, late stop | 264 | 264 | 305 | 0 / 0 |
| Dim, already stopped | 562 | 562 | 374 | 0 / 0 |
| Dim, slow stop | 554 | 554 | 391 | 0 / 0 |

Selective gains on normal late turns and stops were 46.5 percentage
points (95% paired interval +42.2 to +50.7) and 45.6 (+41.0 to +50.2).
Mean absolute frame error fell from 279.58 to 82.71 and from 108.77
to 40.59 respectively. Using the same faster approach on the same
cases with unchanged forecasts gave zero and 190 holds. Fresh images
account for the gains. Late stops saw fewer lens reversals (410 to
176), but previously stopped subjects saw more (14 to 60). In dim
light accepting every valid pair nearly doubled reversals on previously
stopped subjects (95 to 182). Turns after the second observation
were invisible. All their paths matched continuing motion exactly.

The [feedback rule](../tools/xh1_feedback.py) fits a line through two
estimates, caps its rate at 64 and projects only the time remaining
to nominal arrival. Selective updates require a change over 32 units
in destination or over 16 in rate, with fewer than 16 black pixels
in each crop. The revised path accelerates toward the lower stop,
cruises if needed and brakes to rest. If the proposed destination
is too close it brakes immediately. Tracking starts a quarter period
after the later of rest and nominal arrival. The trial assumes exact
lens telemetry and no exposure blur. The 32-unit margin for sign
selection is hypothetical. The chart and subject range are known.
This has no connection to a camera or running guest.

Reproduce with code at `a61c133`, Python 3.13.7 and NumPy 2.5.5
on Darwin 27.2.0 arm64.

```sh
python -m tools.check_xh1_feedback --validation > artifacts/feedback.csv
cmp artifacts/feedback.csv evidence/xh1-af-feedback.csv
```

Two runs matched. A separate calculation integrated the logged
acceleration changes and checked all 100 rows, paired initial paths
and blind controls. Local log SHA-256 is
`08459dfba8529edc640a0e35218602a31fe5fe9db1f5dfbbb233f0c228108b07`.

### Three-reading stop test design

Development on feedback seeds 93000–93049 suggested that two readings
alone exaggerate motion at rest. Include the last estimate available
at the original decision as a third point. If all three span at most
24 units, or 64 with clipping on either fresh crop, aim for the median
and stop. Otherwise use the two-frame correction. Also test requiring
two changes of the same sign with the last change at least half the
span threshold. If confirmation fails, stop at the mean of the fresh
readings if within the threshold of each other, otherwise keep the
original path. Preserve missing and ambiguous input behavior.

Use validation seeds 96000–96249, the same timings, lights and motions,
and add a stationary subject. Compare both variants with the unchanged
path, all valid pairs and selective updates. The direction-confirmed
variant is primary. Require more three-frame holds and fewer reversals
on frame-five stops and slow stops than the unchanged and all-pairs
paths. Check these separately by light. Require improvement over the
unchanged path on late turns and late stops without losing holds on
continuing motion, slow motion or stationary subjects. Keep the blind
control. Report paired intervals using seed 97000. Check the original
feedback table for reproducibility after changing the replay.

### Three-reading stop results

**Confirming direction helped stopped subjects but hurt slow drift.**
The rule met the stop criteria in both lights. It failed the overall
comparison by losing 230 holds on slow motion in normal light. Keep
it experimental. The [full comparison](../evidence/xh1-af-consensus.csv)
uses 1,000 trials per moving case and 500 per stationary case. Stationary
subjects have no direction, so each seed contributes only two scans.

| Light and motion | Original holds | All pairs | Median | Confirmed | Reversals, original → confirmed |
|---|---:|---:|---:|---:|---:|
| Normal, frame-five stop | 913 | 864 | 940 | 953 | 24 → 8 |
| Normal, slow stop | 950 | 926 | 965 | 968 | 107 → 24 |
| Normal, slow drift | 761 | 611 | 531 | 531 | 225 → 85 |
| Normal, late stop | 187 | 643 | 689 | 711 | 411 → 104 |
| Normal, late turn | 0 | 432 | 398 | 282 | 411 → 408 |
| Dim, frame-five stop | 548 | 393 | 692 | 752 | 109 → 28 |
| Dim, slow stop | 539 | 421 | 746 | 788 | 223 → 49 |
| Dim, slow drift | 364 | 279 | 361 | 397 | 204 → 49 |
| Dim, late stop | 265 | 314 | 580 | 646 | 288 → 60 |
| Dim, late turn | 0 | 216 | 95 | 56 | 288 → 127 |

Frame-five stop gains over the original path were 4.0 percentage points
in normal light (95% paired interval +2.7 to +5.4) and 20.4 in dim
light (+17.3 to +23.5). Slow stop gains were 1.8 (+1.0 to +2.7)
and 24.9 (+21.5 to +28.5). The same planner without new estimates
held 927 and 557 frame-five stops. Stationary holds stayed at 484/500
in normal light and rose from 280 to 403 in dim light.

On normal slow drift the confirmed rule gained 36 and lost 266 against
the original (net −23.0 points, interval −27.5 to −18.5). In at least
248 lost cases the revised rate was zero. The two fresh readings can
appear stationary even while a subject steadily moves. The extra
direction requirement also missed more late turns than using all pairs.
No claim of sustained tracking follows from a single correction.

Reproduce with code at `e46e06b` in the same environment.

```sh
python -m tools.check_xh1_feedback --stops --validation > artifacts/consensus.csv
cmp artifacts/consensus.csv evidence/xh1-af-consensus.csv
```

Both runs matched and the preceding feedback table reproduced exactly.
A second calculation verified all 176 rows and the matched blind
paths. Local log SHA-256 is
`50ef74bcff4d01c797f2dacdad2b55c48e64289f736db706faf585920b4abca2`.

### Protecting slow drift trial design

Test two ways to avoid an unnecessary stop on unclipped inputs. Leave
the confirmed correction unchanged on missing or clipped pairs and
whenever it already proposes motion. First, retain the original path
if its forecast velocity is nonzero and at most 16 units per period
in magnitude and the line through its nominal destination fits both
fresh readings within 16 units. Second, fit a line to eligible slots
six through ten when the confirmed rule would stop. Use at least
four readings. Require at least 16 units of fitted displacement,
speed at most 16 and maximum residual at most 12. Project from the
fitted line to nominal arrival, preserving the existing braking check.
The fit must respect lost slots and only use pre-drive observations
available at the original decision. A failed measurement resets history.

Repeat the preceding motions with validation seeds 98000–98249 and
paired intervals using seed 99000. Treat the five-slot fit as primary.
Require more normal slow-drift holds and lower mean error than the
confirmed and original paths. Require at least the original hold count
and no more reversals than the original on stopped and stationary
subjects in both lights. Report any losses against the confirmed method,
even if the original path was worse. Keep both options experimental.

### Protecting slow drift results

Refitting five slots helped slow drift but caused too many reversals
after normal-light stops. **Neither alternative passed.** In 1,000
normal slow trials, the original path held 771, the confirmed rule
579, preserving a consistent forecast 731, and refitting 887. The
refit gained 147 and lost 31 against the original, a net gain of
11.6 percentage points (95% paired interval +8.7 to +14.7). It gained
308 and lost none against the confirmed rule (+30.8 points, +26.1 to
+35.9). Mean frame error fell from 23.73 on the original and 31.21
on the confirmed path to 19.83. P95 fell from 50.62 and 52.35 to 39.37.

On normal frame-five stops the refit held 945 against 905 originally,
but reversals increased from 20 to 30. Off-grid stops also saw ten
extra reversals. Normal late stops fell from 722 with confirmation to
589 with the refit, losing 133 with no gains. Both alternatives left
dim results unchanged. See the [full comparison](../evidence/xh1-af-drift.csv).

Reproduce at `9324af0` using the preceding environment.

```sh
python -m tools.check_xh1_feedback --drift --validation > artifacts/drift.csv
cmp artifacts/drift.csv evidence/xh1-af-drift.csv
```

Two runs matched and the earlier stop table reproduced exactly.
A separate integration verified 220 rows. Local log SHA-256 is
`40bc661b24786ec80c9ad39e03ed5a088d422adf8368beeb2148a45b123485a8`.

### Holding a slow forecast trial design

In an exploratory replay, 463 of the 471 normal slow cases changed
by refitting still succeeded when the virtual lens stopped at the
refitted destination. A slower target can remain within tolerance
without restarting the lens. Test this on fresh seeds 100000–100249.
Keep the same design and criteria as the slow drift trial with
paired intervals using seed 101000. Where the refit overrides a stop,
aim for the forecast at nominal arrival and hold there. Also compare
holding the position forecast one period earlier to reduce overshoot.
Leave every other path untouched. Compare each with the confirmed
rule and the moving refit as well as the original path. The hold
at nominal arrival is primary. Record late-stop regressions separately.

### Holding a slow forecast results

**Keep the nominal hold as a candidate for longer offline trials.**
It met the slow-drift and stop criteria for one correction. When
the slow fit changed a proposed stop, holding its arrival position
cost six normal slow successes compared with continuing to move,
but removed 228 reversals. These are virtual chart results. The
original path is a simulated forecast without feedback, not stock AF.

The [complete results](../evidence/xh1-af-hold.csv) cover 21,000 fresh
trials. Each row below has 1,000 trials. A hold requires three
consecutive renders within 32 units. Reversals count a change in
lens direction through the third render.

| Light and motion | Original holds | Confirmed | Moving refit | Nominal hold | Reversals, original → hold |
|---|---:|---:|---:|---:|---:|
| Normal, slow drift | 757 | 537 | 858 | 852 | 211 → 78 |
| Normal, frame-five stop | 890 | 934 | 930 | 934 | 18 → 4 |
| Normal, slow stop | 932 | 945 | 945 | 945 | 101 → 24 |
| Normal, off-grid stop | 887 | 931 | 927 | 931 | 23 → 5 |
| Normal, late stop | 193 | 697 | 611 | 679 | 404 → 102 |
| Normal, late turn | 0 | 302 | 302 | 302 | 404 → 407 |
| Dim, slow drift | 311 | 381 | 381 | 381 | 176 → 51 |
| Dim, frame-five stop | 530 | 723 | 723 | 723 | 104 → 26 |
| Dim, late stop | 256 | 622 | 622 | 622 | 276 → 57 |
| Dim, late turn | 2 | 48 | 48 | 48 | 276 → 117 |

On normal slow drift, the nominal hold gained 133 and lost 38
against the original, a 9.5 percentage point gain (95% paired interval
+6.6 to +12.5). Against confirmation it gained 315 and lost none
(+31.5 points, +27.1 to +35.9). Mean absolute frame error fell
from 30.27 on the original and 37.37 on confirmation to 27.81.
P95 fell from 64.52 and 61.04 to 57.32. Stationary holds rose from
473 to 474 out of 500 in normal light and from 271 to 394 in dim
light. Corresponding reversals fell from one to zero and 101 to 24.
The dim results came from the three-reading rule. Clipping prevented
the slow override there.

**Limits.** Normal late stops lost 18 holds against confirmation.
The earlier destination recovered those 18 but lost 90 normal slow
holds against the nominal destination. On a turn after the last input,
normal holds fell from 24 to 11 against the original. Continuing
and turning subjects received identical paths until the end of scoring.
A single correction cannot recover from later unexpected changes.
Test repeated updates and longer sequences before judging hunting.

Reproduce at `f55d26c` on Darwin 27.2.0 arm64 with Python 3.13.7
and NumPy 2.5.5.

```sh
python -m tools.check_xh1_feedback --hold --validation > artifacts/hold.csv
cmp artifacts/hold.csv evidence/xh1-af-hold.csv
```

Two runs matched, the previous drift results reproduced and a second
integration verified all 264 rows and matched blind paths. Local
log SHA-256 is
`f5eea3c0ffab27deb6eaad30110f2f383b552f0f7cd13b96232c5e3b6926bcd3`.

### Repeated chart feedback trial design

Start with the nominal hold study. Preserve frames 12–14, including
late approaches. Extend scoring through frame 35. A turn at frame 11
is primary. Pair it with continuing motion, slow drift and a stationary
subject. Freeze each target at frame 20. Some continuing targets may
reach the chart limits earlier. Never give the controller the stop time,
direction or underlying position. Keep the previous blur models,
direction pairing, lighting and delivery schedules. Use development
seeds 102000–102019 and validation seeds 103000–103099. Each stationary
seed runs once per blur model. Give all paths identical pixel noise at
each capture even when their positions differ.

Compare the single correction with repeated feedback using only
unambiguous range estimates, and with a bounded probe to resolve
ambiguous signs. Test both immediate and two-reading triggers. The
two-reading probe is primary. Never interrupt a move. Require a fresh
crop taken after the lens has rested for a quarter period, including
after the original tracking segment. Permit a new decision 0.2 periods
after each capture starting at frame 14. Limit subsequent moves to 256
virtual units, with the same speed and acceleration caps. Score all
frames including those during travel or missing delivery. Use complete
loss and flat crops as negative controls.

Measure fraction within 32 units and absolute error on frames 15–19
and 20–35 separately. Confirm reacquisition on the third consecutive
in-tolerance render from frame 20. Report failures through frame 35,
median and p95 confirmation delay among successes, late holds on all
eight frames 28–35, travel and actual direction changes across pauses.
Count even a single probe return as a reversal. Compare paired seeds
with 2,000 bootstrap draws using seed 104000. Require higher late hold
rate and lower post-stop error on turns than the single correction
and the range-only alternative in both lights. Check for any additional
late reversals or loss of stationary holds relative to a single correction.
Treat all lens limits, scene bounds and thresholds as synthetic.

### Repeated chart feedback results

**Repeated observations recovered focus after previously invisible
turns, but searches sometimes continued after focus had recovered.**
The two-reading rule missed the stability criteria. Keep it offline.

The [replay](../tools/check_xh1_loop.py) polls at 0.2 periods after
each exposure. Each [new drive](../tools/xh1_loop.py) starts and ends
at rest with symmetric acceleration and braking. Changes in direction
count across pauses. A valid defocus distance above 32 units (64
on clipped crops) triggers the immediate rule. The guarded and
range-only rules require two consecutive such readings. If the chart
bounds allow only one sign, move up to 256 units toward that estimate.
If both signs fit, the range-only rule abstains. The other rules
probe 160 units toward the chart center. After settling, choose the
sign requiring the smaller target displacement from either prior
candidate, with a margin over 32. Reject implausible jumps and expire
the comparison after three periods. The smaller shift is a hypothesis
that can fail during motion.

Each turn row has 400 trials. A failure means no three-frame run
within 32 units from frame 20 through 35. A late hold requires all
eight frames 28–35 within tolerance. Delay counts periods from frame
20 to the third good frame among successes. Some subjects may have
reached the simulated travel limit earlier. Reversals here count
only extra motion starting in frames 28–34, including probe returns.

| Light and rule | In tolerance on 15–19 | Post-stop mean error | Failures | Median / p95 delay | Late holds | Late reversals |
|---|---:|---:|---:|---:|---:|---:|
| Normal, single | 0% | 483.60 | 400 | — | 0 | 0 |
| Normal, range only | 0.20% | 164.85 | 327 | 5 / 11 | 69 | 0 |
| Normal, immediate | 4.25% | 59.21 | 25 | 5 / 14 | 322 | 115 |
| Normal, guarded | 2.40% | 92.15 | 71 | 7 / 13 | 261 | 141 |
| Dim, single | 1.60% | 435.16 | 400 | — | 0 | 0 |
| Dim, range only | 1.90% | 168.73 | 340 | 5 / 12 | 53 | 0 |
| Dim, immediate | 13.00% | 74.56 | 107 | 6 / 14 | 152 | 408 |
| Dim, guarded | 6.15% | 96.27 | 161 | 6 / 14 | 159 | 198 |

Guarded late holds gained 48.0 percentage points over range alone
in normal light (95% paired interval +40.75 to +55.5) and 26.5 in
dim light (+20.25 to +32.75). The [full table](../evidence/xh1-af-loop.csv)
includes continuing, slow and stationary controls. Guarded stationary
holds went from 191 to 200 of 200 in normal light and from 168 to
164 of 200 in dim light, with 39 late reversals in the latter.

Exploratory breakdown of the dim stationary cases found that 95
of 100 runs in each blur model had a three-frame hold in frames
20–27. Of those, 28 Gaussian and zero disc runs missed the final
eight-frame hold. Aggregate late reversals can reflect either
continued searching or renewed motion after an earlier hold.

Reproduce at `b791a94` with the preceding environment.

```sh
python -m tools.check_xh1_loop --validation > artifacts/loop.csv
cmp artifacts/loop.csv evidence/xh1-af-loop.csv
```

Two runs matched. A separate integration verified 11,200 trajectories,
delivery timing, the initial three frames, bounds and all 32 result
rows. The single-correction table reproduced unchanged. Complete loss,
late deliveries and flat crops triggered no additional moves in unit
tests. Local log SHA-256 is
`038aab80f3978f9d7ff47fc697267273b1fe58932680355fd2c1f87ff74b279a`.

### Calibrating search restarts

Generate a separate near-focus chart calibration on seeds 105000–105127.
For each blur model, render both lighting conditions at distances
0, 8, 16, 24 and 32 with randomized phases and fresh noise. Group
valid defocus estimates by model and by whether at least 16 pixels
are black. Use the nearest-rank 99th percentile as the restart floor,
with the previous threshold as a minimum. Freeze it before validation.
Use only the crop and blur calibration to select a threshold. Preserve
the original rules while completing a probe. Compare a two-reading
trigger with the same trigger allowing one reading over twice the
new floor to start a move.

Repeat the previous design on seeds 106000–106099. Report by model
as well as by lighting. Include matched stationary controls with a
20% chart contrast reduction from frame 14 onward. Count renewed
late reversals following a three-frame success in frames 20–27.
The calibrated two-reading trigger is primary. Require fewer renewed
reversals and more late holds on the dim stationary Gaussian chart
than the previous guarded rule, without fewer late holds or more
failures on turns in either light. Check for regressions with changed
contrast separately. Use paired intervals with seed 107000.

### Restart calibration results

**A higher fixed threshold hides genuine motion.** On the dim
stationary Gaussian chart the calibrated rule raised eight-frame holds
from 66 to 97 out of 100, a gain of 31 points (95% paired interval
+22 to +41). Renewed reversals fell from 32 to zero. Among dim Gaussian
turns the number of trials without a three-frame recovery increased
from 78 to 107 out of 200. The rule failed the turn criterion.

The [near-focus calibration](../evidence/xh1-af-restart-calibration.csv)
gave Gaussian thresholds of 40 on unclipped and 112 on clipped crops.
The disc thresholds stayed at 32 and 64. The [replay table](../evidence/xh1-af-restart.csv)
reports each blur separately. Each cell below gives final eight-frame
holds and failures to achieve any post-stop three-frame hold. A brief
recovery can still precede later loss of focus.

| Gaussian case | Trials | Guarded | Calibrated | Fast |
|---|---:|---:|---:|---:|
| Normal turn | 200 | 136 / 24 | 132 / 40 | 143 / 44 |
| Dim turn | 200 | 61 / 78 | 78 / 107 | 91 / 101 |
| Normal drift | 200 | 186 / 13 | 127 / 66 | 127 / 66 |
| Dim drift | 200 | 92 / 41 | 44 / 150 | 44 / 150 |
| Dim stationary | 100 | 66 / 2 | 97 / 3 | 97 / 3 |

The calibrated and guarded disc paths matched exactly. With a 20%
contrast loss, dim stationary disc holds fell from 85 to 64 of 100
for both rules. The dim Gaussian calibrated result fell from 97 to
94. Neither rule establishes robustness to arbitrary subjects.

Reproduce at `8022c9d` with the preceding environment.

```sh
python -m tools.calibrate_xh1_restart > artifacts/calibration.csv
cmp artifacts/calibration.csv evidence/xh1-af-restart-calibration.csv
python -m tools.check_xh1_loop --restart --validation > artifacts/restart.csv
cmp artifacts/restart.csv evidence/xh1-af-restart.csv
```

Both runs and the earlier loop results matched. Separate integration
verified 12,800 paths and 80 rows. Local log SHA-256 is
`f26ec66257cb356e3ff3b5c367f64792f48425240f70acf05ae109dae9c7ef36`.

### Restart persistence trial design

Keep the original two-reading trigger for acquisition. Only on clipped
inputs where calibration raised the floor, remember a measured distance
at most 32 for four frame periods. During that window require three
consecutive distances above the old floor instead of two, unless the
newest exceeds the calibrated floor. Reset this memory on a move.
Dropouts and invalid readings break the consecutive run. Test a variant
that also allows an immediate move above twice the calibrated floor.
No actual target positions, motion labels or stop times enter the rule.

Use the same controls with seeds 108000–108099 and paired intervals
using seed 109000. The three-reading variant is primary. Compare
against the original guarded rule on the dim Gaussian chart. Require
more stationary late holds and fewer renewed reversals, without more
turn or drift failures or fewer late holds on either motion. Check the
other three model and lighting combinations for identical primary paths.

### Restart persistence results

**Leave persistence off by default.** Waiting for an extra reading
protected some near-focus subjects. It also increased failures to
recover after both a turn and slow drift. The primary variant failed
the criteria set above. The disc paths and normal Gaussian paths
matched the previous guarded rule exactly.

These [results](../evidence/xh1-af-persistence.csv) cover the dim
Gaussian model. Each entry gives final eight-frame holds followed by
failures to get three consecutive good frames after the stop. A trial
can briefly recover without holding through the end.

| Motion | Trials | Guarded | Fixed floor | Persistence | Rapid |
|---|---:|---:|---:|---:|---:|
| Stationary | 100 | 63 / 3 | 95 / 5 | 78 / 4 | 78 / 4 |
| Stationary, reduced contrast | 100 | 93 / 7 | 93 / 7 | 93 / 7 | 93 / 7 |
| Turn | 200 | 69 / 72 | 87 / 106 | 78 / 77 | 85 / 74 |
| Slow drift | 200 | 103 / 31 | 46 / 146 | 103 / 47 | 103 / 47 |
| Continuing | 200 | 84 / 61 | 75 / 119 | 91 / 68 | 91 / 68 |

Stationary holds gained 16 and lost one against the guarded rule
(+15 percentage points, 95% paired interval +8 to +23). Late
reversals following early success fell from 35 to 22, across 96
and 95 early successes respectively. In the reduced-contrast control
no Gaussian path initiated a new drive, so the result reflects the
initial path. Poor contrast can prevent useful corrections too.

Turn holds gained 13 and lost four (+4.5 points, +0.5 to +9.0).
The change in failure rate was +2.5 points (−0.5 to +6.0) on turns
and +8.0 points (+3.0 to +13.0) on slow drift. The rapid variant
lowered mean turn error from 101.95 to 78.56, but slow drift still
failed more often. Requiring another reading delays the start of a
probe. The next test should check whether information from the probe
itself can reduce that delay.

Reproduce at `79e9eeb` on Darwin 27.2.0 arm64 with Python 3.13.7
and NumPy 2.5.5.

```sh
python -m tools.check_xh1_loop --persist --validation > artifacts/persistence.csv
cmp artifacts/persistence.csv evidence/xh1-af-persistence.csv
```

Two runs matched. Separate integration verified 12,800 paths across
3,200 cases and all 80 rows. The previous restart table reproduced
unchanged. Local log SHA-256 is
`78178c67c0b2e5d4139a1db8e87a3cbc5ea7afedf8f489056d951ecf0dd4c206`.

### Exposure during a probe trial design

Keep the previous nominal approach and the guarded two-reading
controller. Starting at frame 14, integrate each exposure over eight
evenly spaced midpoint samples ending at the capture time. Use a
duration of one eighth of a period for the primary comparison and
one half for a stress test. Average signed stripe amplitudes before
quantization and add noise once. Keep the target fixed from frame 20
while the lens continues moving. Require the entire exposure after
settling except for the explicitly tested moving frame.

Compare three paths using identical noise, jitter and preview losses.
The baseline uses only settled crops. The queued path may use the
next frame during a 160-unit direction probe. Match the unsigned
reading at the mean sampled lens position with the two original
candidates. Keep the existing displacement and ambiguity checks.
Reject readings or proposed endpoint changes within the existing
noise floor. A valid correction starts from the probe endpoint after
the full quarter-period rest. A timing control uses the same evidence
but waits until 2.2 periods after the original trigger. A missed
deadline, lost crop, invalid fit or ambiguous match leaves the pending
settled read intact. Do not queue beyond the scoring horizon.

Use development seeds 110000–110019 and validation seeds 111000–111099.
Keep the preceding turn, continuing, slow and stationary cases with
both light levels and blur models. Include a flat control from frame
14 and test complete loss and deadline ties. Score all original ticks.
Report queued moves, direction errors against the independent target
at move start, three-frame recovery, final eight-frame holds, absolute
error and renewed reversals as before. Use paired bootstrap seed 112000.
Require lower post-stop mean error and more final holds on turns
in both lights than settled reads alone, with no additional failures,
stationary hold losses or renewed reversals. Check the timing control
separately. All timings and exposure lengths remain hypothetical.

### Exposure during a probe results

**A moving frame sometimes gave a useful head start, mainly for
recovery after the subject stopped.** The [replay](../tools/check_xh1_probe.py)
launched an accepted correction 5/12 of a frame period earlier than
the deferred control. Each started at the endpoint after the mandatory
rest. There was no improvement in time in tolerance during the turn
itself. Keep queued corrections experimental.

The [results](../evidence/xh1-af-probe.csv) split the blur models.
Here each turn row pools 400 trials at the shorter exposure. Failures
and final holds use the preceding windows. Renewed reversals count
late changes of direction after an earlier three-frame confirmation.

| Light and method | In tolerance on 15–19 | Post-stop mean error | Failures | Final holds | Renewed reversals |
|---|---:|---:|---:|---:|---:|
| Normal, settled | 1.55% | 88.85 | 60 | 262 | 1 |
| Normal, deferred | 1.45% | 88.23 | 56 | 264 | 2 |
| Normal, queued | 1.35% | 85.33 | 52 | 269 | 2 |
| Dim, settled | 7.35% | 93.51 | 155 | 150 | 30 |
| Dim, deferred | 7.35% | 90.98 | 145 | 158 | 29 |
| Dim, queued | 7.35% | 88.58 | 142 | 161 | 30 |

Queued turn holds gained 1.75 percentage points over settled reads in
normal light (95% paired interval +0.25 to +3.25) and 2.75 in dim
light (+0.99 to +4.75). Compared with the deferred control the gains
were 1.25 (+0.25 to +2.75) and 0.75 (0 to +2). The primary test
failed because renewed reversals increased in normal light and dim
stationary holds fell from 152 to 151 of 200. Normal slow-drift
failures rose from 23 to 26 of 400.

Of 1,649 queued corrections across all shorter-exposure trials, none
started away from the target. With half-period exposure seven of
1,536 did. All seven occurred on dim Gaussian turns and reversed the
probe direction. The test uses the target at the actual start of the
correction. Correct direction alone cannot establish correct distance.
Flat crops triggered no new moves. Scores on flat controls reflect
only the initial path. In 800 short-exposure turns just 25 trials
queued any correction before frame 20. Direct moves with only one
plausible sign received no new observation until after settling.

Reproduce at `f895064` with Python 3.13.7 and NumPy 2.5.5 on Darwin
27.2.0 arm64.

```sh
python -m tools.check_xh1_probe --validation > artifacts/probe.csv
cmp artifacts/probe.csv evidence/xh1-af-probe.csv
```

Two runs matched. Separate integration verified all 19,200 paths,
deadlines, the 120 result rows and the first paired command in the
timing controls. The previous persistence study reproduced unchanged.
Local log SHA-256 is
`a3ea41aa98a482f231bff74a0baabee9a92d0d7bb8972e098c19533228ff81c3`.

### Early direct moves trial design

Retain the previous two exposures, motion cases, noise, loss, deadlines
and scoring windows. Compare settled guarded control with two changes.
First allow a single delivered reading to start a direct move if
defocus exceeds 160 units and exactly one of the two signs fits
the chart bounds. Keep two readings for everything else. Second,
after such a move saturates the 256-unit cap, check the next exposure
during motion. Queue one continuation at rest only if exactly one
new candidate lies within 128 units of the prior estimate, points
beyond the planned endpoint in the same direction and exceeds the
usual noise floor from there. Do not extrapolate, reverse from the
moving reading, chain continuations or use moving probe frames.
Keep the settled fallback.

Use seeds 113000–113019 for development, 114000–114099 for validation
and 115000 for paired intervals. The primary comparison is the
combined rule against settled feedback on turns during frames 15–19
at one eighth period exposure. Require higher time in tolerance and
lower mean error in both lights, no extra recovery failures, no loss
of stationary holds or increased renewed reversals on stationary
subjects and no wrong-direction continuations. Compare with the
single-reading change alone, report post-stop results and test the
longer exposure separately. Keep complete-loss and flat controls.

### Early direct move results

**The lens closed the gap sooner, but rarely caught a moving target.**
One continuation began in the wrong direction. Keep the combined
rule experimental. The [full results](../evidence/xh1-af-pursuit.csv)
include both exposures. Each turn row below pools 400 trials with
one-eighth-period exposure. Direct uses an early signed reading.
Follow also permits one continuation.

| Light and rule | In tolerance on 15–19 | Mean error on 15–19 | Recovery failures | Final holds |
|---|---:|---:|---:|---:|
| Normal, settled | 1.25% | 338.88 | 75 | 239 |
| Normal, direct | 1.45% | 293.22 | 59 | 296 |
| Normal, follow | 1.40% | 285.40 | 43 | 311 |
| Dim, settled | 4.05% | 273.77 | 179 | 133 |
| Dim, direct | 4.35% | 242.96 | 174 | 148 |
| Dim, follow | 4.15% | 236.18 | 161 | 163 |

Against settled feedback the combined rule reduced moving mean error
by 53.48 units (95% paired interval 48.78 to 58.37) in normal light
and 37.60 (33.41 to 41.78) in dim light. Time in tolerance gained
only 0.15 percentage points (0 to +0.40) and 0.10 (−0.35 to +0.55).
Final holds gained 18 points (+12.00 to +24.25) and 7.5 (+1.25 to
+13.75). Stationary holds and renewed reversals stayed unchanged.
The flat control triggered no new drives.

The same normal Gaussian turn (seed 114070, positive initial direction)
produced a wrong-way continuation at both exposure lengths. The short
exposure suggested another 42.13 units beyond 1534. The virtual subject
had already moved back to 1524.95 by the earliest restart. The
current rule checks reachability between measurements and misses
the time between the last exposure and the start of the next drive.

An exploratory upper bound on the shorter exposure also exposed a
timing problem. The median first eligible capture was frame 16 in
normal light and 15 in dim light. Starting at the first eligible
decision, allow perfect knowledge, full acceleration and cruise,
without braking or step limits. Even then only 16 of 400 normal
cases could be within tolerance at frame 15, versus 292 at frame 19.
This uses the unchanged path before the first decision. It says
nothing about the speed of a physical lens.

Reproduce at `9533618` in the same environment.

```sh
python -m tools.check_xh1_probe --pursuit --validation > artifacts/pursuit.csv
cmp artifacts/pursuit.csv evidence/xh1-af-pursuit.csv
```

Two runs matched and the prior probe results reproduced. A separate
calculation verified 19,200 paths and 120 rows. Local log SHA-256 is
`4f7f38d0b1e66a49827d2ddefec9bf3fc9506749f3c2c2c6ed810a0e15d3956c`.

### Initial tracking handoff trial design

Keep the direct-move trials and compare follow with two changes.
First, only continue when the endpoint error exceeds the noise floor
plus 64 times the interval from exposure start to the planned
continuation. This assumes a maximum target speed of 64 per period.
Test the previous crossing as a regression case.

Second, keep that margin and use delivered frames from frame 12 until
the first ordinary settled poll. Require a unique sign, measured
defocus over 160 and a completed initial approach by decision time.
A large error may cancel the remaining tracking segment. Brake any
current motion at the previous acceleration cap, respect the full
quarter-period pause and recalculate from the rest position. Require
the same direction and margin through restart. Start at most one
early move, capped at 256. Wait for a new settled reading afterward.
Never accelerate before a valid delivery or use future target motion.

Use development seeds 116000–116019 and validation seeds 117000–117099.
Resample paired seeds as before with seed 118000. Compare the combined
rule primarily with the margin alone at one eighth period exposure.
Require higher time in tolerance and lower mean error during frames
15–19 of turns in both lights, no additional recovery failures,
no lost stationary holds or increased renewed stationary reversals,
and no wrong-direction early moves or continuations. Record the
effect on frames 12–14 since an early move may now change them.
Include both exposure lengths, missing deliveries and the flat
control. The margin is a simulator assumption. It cannot establish
the accuracy of a measurement or a hardware safety limit.

### Initial tracking handoff results

**Earlier moves reduced the distance to a turning subject. They
rarely put it in focus.** Keep this as a host experiment. The
[full table](../evidence/xh1-af-handoff.csv) includes both exposure
lengths. The primary comparison below uses one eighth period, with
400 turns per light and rule. Margin checks for a possible crossing
before continuing a direct drive. Handoff also permits an early
correction while the initial tracking plan is still active.

| Light and rule | In tolerance on 15–19 | Mean error on 15–19 | Recovery failures | Final holds |
|---|---:|---:|---:|---:|
| Normal, margin | 2.80% | 239.39 | 51 | 284 |
| Normal, handoff | 3.10% | 147.83 | 27 | 319 |
| Dim, margin | 8.20% | 215.86 | 145 | 174 |
| Dim, handoff | 8.80% | 127.58 | 135 | 184 |

The paired reductions in mean error were 91.56 virtual units
(95% interval 74.00 to 110.81) and 88.28 (72.11 to 104.98).
Time in tolerance gained 0.30 percentage points (−0.05 to +0.65)
and 0.60 (+0.15 to +1.10). Only six additional normal-light frames
out of 2,000 met tolerance. Final holds gained 8.75 points (+3.25 to
+14.75) and 2.50 (−1.75 to +7.00). Counts improved overall, though
seven normal and 32 dim cases that recovered with margin failed
with handoff. Renewed reversals after dim turns rose from 33 to 41,
all on the Gaussian chart. In the half-period trial this rose from
27 to 44.

On the short exposure, stationary subjects lost no final holds and
gained one in dim light. Renewed stationary reversals stayed at two
in normal light and 32 in dim light. Holds throughout frames 12–14
on turns stayed at 4 and 29 respectively. Mean error over those
three frames fell from 127.36 to 122.35 and 131.36 to 123.06.
Flat inputs triggered no new drives.

The crossing check blocked the previous seed 114070 error at both
exposures. All three rules had zero observed wrong-way queued starts
on the new seeds, so this sample cannot establish a lower error rate.
For handoff, the 1,408 queued starts included 1,316 early moves and
92 continuations across both exposure lengths. This check covers
direction at launch only. Extra travel counts new drives and excludes
braking of the original tracking segment.

An exploratory check explains the remaining lag. For each early drive
on a short-exposure turn, evaluate the virtual target at
`start + 2 * sqrt(abs(delta) / 360)` in frame periods.
This is the instant motion ends, before the
pause. Of 460 drives, 328 were below the 256-unit cap. In **all 328**
the target was already more than 32 units ahead in the same direction.
The median gap was 90.41 in normal light and 92.08 in dim light.
Raising the cap alone cannot fix these misses. Test a forecast to
arrival using only observations available at decision time, with
separate controls for a sudden stop or a second reversal.

Reproduce at `ac17f29` on Darwin 27.2.0 arm64 with Python 3.13.7
and NumPy 2.5.5.

```sh
python -m tools.check_xh1_probe --handoff --validation > artifacts/handoff.csv
cmp artifacts/handoff.csv evidence/xh1-af-handoff.csv
```

Two runs matched, and the prior pursuit table reproduced. A separate
NumPy calculation checked 19,200 paths and all 120 rows, including
delivery, braking and dwell checks. The local raw log SHA-256 is
`71b2505ae2413bf75a52aeac1ccaa7edd2b460d0f2b8364de63b6018d4210e97`.
All 184 tests passed. Both 40-episode seed 42 benchmarks, with and
without the existing FocusNet model, matched earlier runs. These are
synthetic chart measurements. There was no new guest or camera run.

### Arrival prediction trial design

Keep handoff as the control. Compare two changes on the same seed,
lens path up to the first decision, noise, exposures and deliveries.

1. Lead the initial handoff only. Use the prior frame's signed chart
   candidates, even below the trigger threshold. Require exactly one
   within 128 units of the current unique target. Extrapolate only if
   the subject moved more than 16 units per period in the drive
   direction. Limit speed to 64. Solve for interception at the end of
   the triangular drive, counting from the exposure midpoint. Keep
   braking, pause and the 256-unit cap. Never shorten a step or
   extend it beyond the nominal chart limits. Fall back on ambiguity
   or lost data. Do not defer the first move to collect more evidence.
2. In addition, allow one renewed measurement two frames after the
   handoff trigger, before an ordinary settled poll. If one candidate
   is reachable from the trigger within 192 units, is still ahead by
   the crossing margin and shows the same forward trend, aim for its
   predicted position at arrival. Start only after delivery and full
   settling. Allow no further chain. Keep the normal fallback.

Use the previous controls plus two variants of the frame 11 turn.
At 14.25 the subject either stops or turns back at the same speed.
Both variants must match the original through frame 14 decisions.
Freeze all scenes from frame 20 and score the same fixed windows,
including 15–19 even after the sudden stop. Check the actual target
at the end of the first drive separately to see whether an accurate
intercept translates into useful frames. Never provide this to the
controller.

Use seeds 119000–119019 for development, 120000–120099 for validation
and 121000 for 2,000 paired seed resamples. Compare each change with
handoff at one eighth period on turns. Look for higher time in
tolerance and lower mean error in both lights, without a rise in
recovery failures or renewed stationary reversals, lost stationary
holds or wrong-way queued starts. Require no rise in error on either
surprise before adopting a lead. Report half-period results separately.

### Arrival prediction results

**Keep the unmodified handoff as the control.** Aiming ahead helped
through a single turn, then cost 45 additional recovery failures
when the subject turned again in normal light. The [full results](../evidence/xh1-af-arrival.csv)
cover two exposure lengths. Each short-exposure row below pools 400
turns. Lead predicts the first endpoint. Refresh also allows one
follow-up from the frame two periods later.

| Light and rule | In tolerance on 15–19 | Mean error | Recovery failures | Final holds |
|---|---:|---:|---:|---:|
| Normal, handoff | 4.35% | 141.86 | 25 | 347 |
| Normal, lead | 8.80% | 131.40 | 24 | 350 |
| Normal, refresh | 9.75% | 127.77 | 24 | 352 |
| Dim, handoff | 7.50% | 127.81 | 151 | 188 |
| Dim, lead | 8.80% | 124.03 | 148 | 186 |
| Dim, refresh | 9.85% | 119.79 | 150 | 184 |

Refresh gained 5.40 percentage points in normal light (95% paired
interval +3.80 to +7.25) and 2.35 in dim light (+1.60 to +3.25).
Mean error fell by 14.10 units (11.24 to 17.34) and 8.02 (5.90 to
10.36). Lead put 52 of 244 normal and 18 of 168 dim first drives
within tolerance at the instant travel ended, up from zero and two.
The number reaching the cap rose from 69 to 190 and 72 to 133.
Refresh added 24 follow-ups per light. Stationary holds and renewed
reversals stayed unchanged. Flat inputs triggered no drives.

After a second reversal, refresh increased mean error on frames
15–19 by 13.65 (10.02 to 17.83) and 8.21 (5.11 to 11.60). Failures
rose from 52 to 97 and 158 to 172. Lead alone also increased error
and failures. After a sudden stop, refresh reduced mean error by
0.16 and 2.26, but normal-light failures rose from 10 to 15.
Recovery is always measured from frame 20, even for the early stop.
At half-period exposure refresh raised single-turn time in tolerance
from 4.05% to 9.75% and 6.60% to 8.15%. Second-turn error still rose
in both lights and dim single-turn failures rose from 162 to 168.

Three refresh commands started in the wrong direction. All occurred
on the short dim Gaussian moving chart where the subject had already
stopped at its limit (seeds 120007 and 120054 positive, 120092
negative). The first drive ended within 36 units in all three cases,
then the second requested over 200 units away. A unique candidate
under noisy measurements can still give the wrong sign. Test requiring
a fresh motion trend before any forecast and leave the original
first drive unchanged.

Reproduce at `1cde9d8` in the preceding environment.

```sh
python -m tools.check_xh1_probe --arrival --validation > artifacts/arrival.csv
cmp artifacts/arrival.csv evidence/xh1-af-arrival.csv
```

Both runs matched and the previous handoff table reproduced. A
separate calculation checked 28,800 paths, including re-creating
the subject trajectories, comparing paired decisions and checking
all 168 rows. Local raw log SHA-256 is
`1f912cc86c2482b4e0642611fd410deaa04111b94be740d4213a6c566c8c325d`.
All 189 tests passed. Both seed 42 benchmarks reproduced. The speed,
scene limits and optics remain synthetic.

### Confirming continued motion trial design

Retain the same seven scenes, exposures, losses and scoring. Check
two additional scenes where the time of the second change is drawn
uniformly between frames 13 and 17 using a separate random stream
seeded with [seed, 6]. Pair the stop and turn at the same instant.
The controller has no access to the motion label or change time.

Compare handoff with two options that preserve the initial drive.
Two readings uses the handoff trigger and the exposure two periods
later. Apply the previous refresh rule, also allowing that reading
if it is the first settled poll. If it fails, retain the ordinary
poll where eligible. Three readings adds a delivered frame between
those two observations. Require one reachable middle candidate
within 128 units of the trigger estimate and a unique final candidate
within 192 of the first. Require both successive changes along the
drive to exceed 16 and be at most 96, differing by at most 32.
Use the calibrated noise floor plus the crossing allowance for
the final reading with three observations. Predict from mean speed
over both periods. Do not change travel bounds or chain follow-ups.

Use seeds 122000–122019 for development, 123000–123099 for validation
and 124000 for 2,000 paired resamples. Compare first against handoff
at one eighth period on turns using the previous criteria. In addition
require no extra recovery failures on either surprise, including
variable times. Check the three wrong-direction seeds separately.
Retain flat, stationary and complete-loss controls.

### Confirming continued motion results

**Keep handoff as the control.** Three readings removed the observed
wrong-way starts but lost a stationary hold and increased recovery
failures. The [full results](../evidence/xh1-af-confirm.csv) include
both exposure lengths. Each row here covers 400 single turns at
one eighth period exposure.

| Light and rule | In tolerance on 15–19 | Recovery failures | Final holds | Follow-ups |
|---|---:|---:|---:|---:|
| Normal, handoff | 3.10% | 19 | 348 | 0 |
| Normal, two | 4.00% | 21 | 346 | 29 |
| Normal, three | 4.00% | 21 | 346 | 29 |
| Dim, handoff | 7.80% | 128 | 170 | 0 |
| Dim, two | 8.95% | 130 | 171 | 41 |
| Dim, three | 8.25% | 130 | 169 | 23 |

Three readings gained 0.90 percentage points in normal light
(95% paired interval +0.40 to +1.50) and 0.45 in dim light (+0.15
to +0.80). Mean error fell by 4.32 and 3.80 units. At half a period,
time in tolerance rose from 2.35% to 4.65% and 6.75% to 6.90%.
Dim recovery failures rose from 161 to 164.

At short exposure the fixed second turn increased normal-light
failures from 58 to 61. The variable second turn increased dim
failures from 136 to 140. Neither light improved mean error on
either second turn. The fixed surprise stop left failure counts
unchanged, while the variable stop increased dim failures from 114
to 117. One extra drive on a stationary dim chart cost a final hold
(142 to 141 of 200). Renewed stationary reversals were unchanged.

The three old wrong-way cases reproduced with two readings and were
blocked with three. Across both exposures on the new seeds there
were three wrong-way starts among 461 follow-ups with two readings
and zero among 314 with three. Confirmation and the calibrated noise
floor were tested together. This cannot establish which helped more.
The flat control produced no new drives.

Reproduce at `28fdade` in the preceding environment.

```sh
python -m tools.check_xh1_probe --confirm --validation > artifacts/confirm.csv
cmp artifacts/confirm.csv evidence/xh1-af-confirm.csv
```

Two runs matched, the previous arrival table reproduced and a separate
calculation checked 38,400 paths and 216 rows. Local raw log SHA-256
is `4a222ae469c6b36fd2723bc20f967b4f64c7211c0fd1b38667c2474044712d65`.
All 193 tests and both seed 42 benchmark comparisons passed. No guest
or camera behavior is inferred from these chart trials.

### Finishing a capped probe return trial design

Short-exposure control traces at `28fdade` showed 395 of 516 dim
disc failures ending over 32 and at most 64 units from focus. Across
both models and lights, excluding flat controls, 1,740 post-stop
moves of 256 immediately followed a probe. The subject was still
over 32 ahead at the endpoint on 979 of those moves and over 32
behind on one. This diagnostic used the actual subject positions.
The controller must rely on delivered measurements.

Keep handoff and the nine scenes in the confirmation study. When
the usual post-probe match requests more than 256 units and the
estimated residual exceeds 32, remember that estimate for just
the first settled reading after the capped return. Expire on missing
delivery or after three periods. Permit a single forward correction
if the latest distance exceeds 32 and the forward candidate agrees
with the estimate within 32. Do not overshoot either estimate.
Keep ordinary logic on rejection, never chain and do not change
the restart threshold. Compare this pair of readings with a stricter
variant that also requires the estimate before the probe to agree
within 32. No special treatment of any frame number or motion class.

Use development seeds 132000–132019 and held-out seeds 133000–133099.
Use seed 134000 for 2,000 paired resamples. The primary comparison
is the pair against handoff on turns with one eighth period exposure.
Require fewer recovery failures, more final holds and fewer late
reversals in each light, no lost stationary holds, no additional
renewed stationary reversals and no extra recovery failures on
the surprise changes. Check direction at launch separately for
the new corrections. Include both exposure lengths and the same
flat and delivery controls. Also check how many actions precede
the stop because agreement across old readings may hide a new turn.

### Finishing a capped probe return results

**The pair improved recovery after a stop.** Keep it as a candidate
for further replay. It met the stated criteria on these scenes.
All 1,667 pair corrections and 1,121 stricter corrections started at
or after frame 20, when the chart was already frozen. No correction
started in the wrong direction. This does not test a moving subject
at launch. Time in tolerance on frames 15–19 was unchanged.

Each row of the [short-exposure comparison](../evidence/xh1-af-recover.csv)
pools 400 turns. Late reversals include returns from exploratory moves
that began before frame 28. The table counts reversals starting at
or after frame 28.

| Light and rule | Recovery failures | Final holds | Late reversals |
|---|---:|---:|---:|
| Normal, handoff | 25 | 334 | 70 |
| Normal, pair | 20 | 363 | 22 |
| Normal, triple | 20 | 363 | 22 |
| Dim, handoff | 135 | 185 | 161 |
| Dim, pair | 114 | 211 | 134 |
| Dim, triple | 114 | 209 | 135 |

Pair gained 7.25 percentage points in final holds (95% paired
interval +3.00 to +12.25) and 6.50 (+3.50 to +9.76). Post-stop
mean error fell by 3.43 and 3.18 virtual units. At half-period
exposure failures fell from 61 to 34 and 154 to 130. Stationary
and flat paths stayed unchanged at both exposure lengths.

The largest effect was on the fixed second turn. Failures fell from
76 to 18 in normal light and 171 to 70 in dim light at short exposure.
Late reversals fell from 196 to 30 and 212 to 106, but the dim subset
of reversals after an early success increased from 20 to 36. More
trials qualified as early successes. Separate these restarts from
total hunting. On variable second turns, failures fell from 33 to
13 and 156 to 93. Neither surprise stop increased failures. The
stricter rule missed useful corrections on both second turns.

Reproduce at `74126b0` in the preceding environment.

```sh
python -m tools.check_xh1_probe --recover --validation > artifacts/recover.csv
cmp artifacts/recover.csv evidence/xh1-af-recover.csv
```

Both runs matched. The previous confirmation table reproduced.
A separate calculation checked 38,400 paths, the direction and
timing of the additional corrections, and all 216 rows. Local raw
log SHA-256 is
`f0c0effe58a4b3c1c5c928646afc8091b8d1950168de329354468b7c23105828`.
All 198 tests and both seed 42 benchmarks passed.

### Recovery when the subject moves again trial design

Start with the same two reversals and the pause at frame 20. On the
resume branch, reverse again at a uniformly chosen instant from 20
to 26 (independent generator [seed, 7]). Use the earlier speed and
bounds, then stop at frame 28. Keep the matched frozen branch, a
stationary subject and the flat control. Require paired decisions
before the restart. Use one eighth period exposure and all existing
delivery, movement and optical assumptions. Compare handoff with
pair and triple without retuning.

Stress the previous independent constant noise with two alternatives
at every chart reading. First, scale its variance by 0.25 plus 0.75
times the pixel signal relative to mid-gray for that brightness.
Second, retain this dependence and replace 10% of the mid-gray
variance with a fixed offset per column, sampled once from [seed, 8].
These approximate signal-dependent and correlated errors in rendered
pixels. Neither is a measured X-H1 noise model.

Score all frames 20–27 for time within tolerance and mean error.
Measure recovery from 28 through 35, including failure to hold three
consecutive frames, all eight frames in tolerance and reversals
starting from 28. Count new corrections, how many start during
resumed motion, wrong directions at launch, and wrong directions
among them. Compare pair primarily against handoff on resumed motion.
Require no wrong-way corrections, no increase in failures, late
reversals or mean error, no lost stationary holds and no flat-scene
moves across both lights and noise alternatives. Preserve the frozen
comparison with the same scoring windows. Develop on seeds 135000–135019,
validate on 136000–136099 and use 2,000 paired draws with seed 137000.

### Recovery when the subject moves again results

**Do not adopt the extra correction.** On the resumed branches
pair started 35 of 312 corrections the wrong way. Of the 145
corrections starting between restart and frame 28, 32 were wrong.
The stricter rule still started 27 of 128 the wrong way overall.
An unsigned blur distance can agree with the earlier magnitude
after the subject has crossed to the other side of focus.

Each [resumed branch](../evidence/xh1-af-resume.csv) pools 400
runs across the blur models. Failures count no three consecutive
frames within tolerance in 28–35. Earlier tests used a longer window.
Here late reversals count all direction changes starting from 28.

| Noise and light | Failures, handoff / pair | Late reversals, handoff / pair | Wrong / all pair corrections |
|---|---:|---:|---:|
| Constant, normal | 84 / 80 | 380 / 347 | 6 / 76 |
| Constant, dim | 221 / 226 | 243 / 224 | 12 / 69 |
| Signal, normal | 84 / 76 | 394 / 357 | 6 / 75 |
| Signal, dim | 287 / 287 | 39 / 39 | 0 / 0 |
| Columns, normal | 83 / 77 | 407 / 358 | 10 / 82 |
| Columns, dim | 274 / 278 | 72 / 69 | 1 / 10 |

With constant noise in normal light, pair gained 1.31 percentage
points in tolerance on frames 20–27 (95% paired interval +0.28 to
+2.47). In dim light it gained 0.81 (0 to +1.72) but lost five final
holds. The matched frozen dim branch reduced failures from 168 to
96. Resumed motion removed that gain.

The dim signal-dependent case exposed another weakness. Even the
stationary handoff control went from 15 failures out of 200 with
constant noise to 117 with signal dependence. Total moves fell
from 183 to 39. Fewer reversals alone can mean lost feedback.
No rule moved on the flat input after the original approach.
The flat control checks abstention only.

Reproduce at `b3bb115` with the same environment.

```sh
python -m tools.check_xh1_resume --validation > artifacts/resume.csv
cmp artifacts/resume.csv evidence/xh1-af-resume.csv
```

Two runs matched. The preceding recovery table reproduced. A
separate calculation checked all 144 rows and 21,600 paths including
agreement before resumption, target motion and command direction.
Local raw log SHA-256 is
`219d45ac69c530ca6a095f8d3d6ecf9a25f54e6686572e0ea86e708d11303a06`.
All 201 tests and both seed 42 benchmark comparisons passed.

### Checking the remaining direction trial design

Keep the resume trial and handoff control. Test two guards on the
pair correction. Retain both signs at the beginning of the capped
return. At the final reading, require exactly one reachable sign and
require that it agrees with the forward correction. Also require the
observed distance to exceed the noise allowance plus 64 times the
interval from exposure start to launch. Use 32 units of uncertainty
per unclipped reading and 64 per clipped reading. A pair of estimates
is reachable if their difference is at most 64 times the number of
periods between them plus both uncertainties. These allowances are
hypotheses. They do not bound errors on a real lens.

Compare the guard using only settled endpoints with a version
that also propagates the reachable candidates through each available
image one and two periods after the capped return starts. Use
the average sampled lens position during each exposure. Skip
missing or unusable intermediate readings, retain the endpoint
guard, and abandon the correction on contradictory evidence.
Never issue a drive from an intermediate image.

Use development seeds 138000–138019, validation seeds 139000–139099
and paired resampling seed 140000. Retain both lights and all noise
profiles. Require zero observed wrong-way finishes, no increase in
resumed-motion mean error on frames 20–27, recovery failures or
late reversals, no lost stationary holds and no flat moves. Compare
with handoff. Check how often the extra readings recover a direction
that the endpoint guard alone cannot resolve, and how much of the
frozen improvement survives.

### Checking the remaining direction results

**Intermediate images disambiguated direction but did not meet the
failure criterion in dim light.** Of 236 extra corrections on resumed
branches, 66 started while moving. None started in the wrong direction.
Endpoints alone allowed 39, including nine in motion. On 197 resumed
trials only the intermediate rule could justify a correction. The
matched frozen scenes had 499 corrections and no wrong starts.
Stationary paths did not change. Flat inputs triggered no new drives.

Each row of the [direction comparison](../evidence/xh1-af-sign.csv)
pools 400 resumed trials. All failures are scored on frames 28–35.

| Noise and light | Failures, handoff / endpoints / interim | Late reversals, handoff / interim |
|---|---:|---:|
| Constant, normal | 79 / 81 / 76 | 472 / 418 |
| Constant, dim | 216 / 216 / 217 | 265 / 260 |
| Signal, normal | 80 / 82 / 78 | 467 / 411 |
| Signal, dim | 274 / 275 / 275 | 57 / 57 |
| Columns, normal | 82 / 84 / 74 | 461 / 412 |
| Columns, dim | 267 / 267 / 267 | 77 / 76 |

With constant noise in normal light the intermediate check gained
1.75 percentage points in tolerance on 20–27 (95% paired interval
+0.56 to +2.97) and cut mean error by 4.36 units (2.00 to 6.90).
On the frozen branch it reduced failures from 79 to 32 in normal
light and 172 to 137 in dim light. With signal-dependent noise in
dim light, only three corrections launched in each branch. The
absence of wrong starts there says little about direction accuracy.

Reproduce at `ff722f3` in the same environment.

```sh
python -m tools.check_xh1_resume --guards --validation > artifacts/sign.csv
cmp artifacts/sign.csv evidence/xh1-af-sign.csv
```

Two runs matched, the previous resume results reproduced and a
separate calculation verified 21,600 paths and 144 rows. The local
log SHA-256 is
`c43541534de92cfb52f54ef99dac680a15df2ea636ae6eaa726a66c55aac10e7`.
All 205 tests and both seed 42 benchmark comparisons passed.

### Brightness-dependent clipping trial design

On seeds 141000–141099, generate one dim crop per seed and distance
at 0, 32, 64, 96, 160, 240, 320 and 416 units. Use stationary phases
and the same first post-approach noise array across distances. The
original Gaussian estimator returned 800 of 800 readings with constant
noise and just 201 with signal-dependent noise. At zero offset the
mean corrected coarse modulation rose to 0.943 against calibration
near 0.874. Estimating the noise of dark pixels from bright ones
can overcorrect black clipping. Estimating it instead from repeats
of each individual chart phase restored 800 valid estimates in the
diagnostic. This does not establish correct closed-loop behavior.

Keep the resume trial, lights, noise profiles and decision windows.
Give all arms the exact same initial approach and handoff decisions.
At ordinary settled polls, compare the original handoff with a local
variance estimate for clipped crops. Also compare local estimation
combined with intermediate direction checks, using local estimates
for those checks. Keep the original validity thresholds, probe sizes,
motion caps and the existing independent direct-drive continuation.
Do not use the simulated noise profile as an input to estimation.

Use development seeds 142000–142019 and validation seeds 143000–143099,
with 2,000 paired resamples using seed 144000. Require fewer failures
and lower post-stop mean error in both frozen and resumed dim trials
with signal-dependent noise. Check column offsets separately. Require
no extra stationary failures or late reversals, no lost stationary
holds, no wrong-direction finishes or flat-scene moves, and no
regression in recovery with constant noise. Compare the original
and local estimators directly. Treat the combined rule as secondary.

### Brightness-dependent clipping results

**The local estimate restored feedback but also restarted searches.**
Keep it experimental. It reduced recovery failures under signal-dependent
noise and column offsets, yet lost sustained holds after renewed motion.
The normal-light handoff and local paths matched exactly.

The [estimator](../tools/xh1_chart.py) uses the mean and sample variance
of pixels at the same chart phase. For a standard normal variable Z
and signal-to-noise ratio z, the first two moments of max(0, Z + z)
are φ(z) + z Φ(z) and Φ(z) plus z times the first moment. Here φ and
Φ denote the standard normal density and cumulative probability.
Five iterations adjust the estimated noise scale from the variance
and subtract the expected clipping bias. This assumes repeated samples
of the same brightness, ignores white clipping and does not remove
fixed column offsets.

Each [dim condition](../evidence/xh1-af-clipping.csv) below pools
400 trials. Recovery requires three consecutive frames within
tolerance from 28 to 35. A hold requires all eight. Values show
original handoff / local clipping correction. Error is in virtual units.

| Noise and motion | Recovery failures | Mean error 28–35 | Holds | Late reversals |
|---|---:|---:|---:|---:|
| Constant, frozen | 152 / 158 | 57.09 / 57.44 | 127 / 130 | 244 / 235 |
| Constant, resumed | 247 / 235 | 52.27 / 51.50 | 42 / 46 | 274 / 274 |
| Signal, frozen | 361 / 185 | 153.48 / 55.90 | 36 / 126 | 67 / 217 |
| Signal, resumed | 276 / 210 | 76.55 / 48.57 | 102 / 40 | 25 / 280 |
| Columns, frozen | 319 / 221 | 122.38 / 78.80 | 59 / 100 | 80 / 280 |
| Columns, resumed | 276 / 216 | 80.85 / 52.99 | 74 / 51 | 72 / 303 |

On resumed dim signal-dependent trials, local estimation cut failures
by 16.5 percentage points (95% paired interval 9.0 to 24.2) but
reduced holds by 15.5 points (9.5 to 21.0). Stationary dim trials
also exposed renewed hunting. Late reversals increased from zero to
30 under signal-dependent noise and from four to 88 with column
offsets, each across 200 trials. Constant dim stationary failures
increased from 13 to 16.

With intermediate direction checks added, none of the 800 additional
finishing corrections began in the wrong direction. Only 99 began
during resumed motion. This metric covers those corrections alone.
The combined rule reduced frozen dim signal-dependent failures to
136 but left 213 failures and only 39 holds on the resumed branch.
Flat images triggered no new drives.

A diagnostic with two consecutive dim readings at the same position
used seeds 145000–145099, the first two post-approach noise arrays
and the direct tracker. With signal-dependent noise on a Gaussian
chart, at 160 units from focus the local rule moved in 100 trials
versus 13 originally. At exact focus it also moved in seven versus
zero. With column offsets it moved unnecessarily in 18 of 100.
The next check should distinguish a real change in contrast from
a noisy restart once focus has been acquired.

Reproduce at `fc99f03` on Darwin 27.2.0 arm64 with Python 3.13.7
and NumPy 2.5.5.

```sh
python -m tools.check_xh1_resume --clipping --validation > artifacts/clipping.csv
cmp artifacts/clipping.csv evidence/xh1-af-clipping.csv
```

Two runs matched. The prior direction table reproduced. A separate
calculation verified 21,600 paths and 144 rows. Local log SHA-256 is
`7af0be045c0b5e1f7cf89604a25f8c0832d914ec6103405a3def4cb11c3891b3`.
All 207 tests and both 40-episode seed 42 benchmarks passed. No new
firmware, emulator or physical camera measurement is implied.

### Holding a sharp chart before a departure

Use the local clipping and intermediate direction checks as the control.
On a clipped crop with an estimated distance above 64 through 112, test
three ways of requiring a third consecutive reading before a new search.

- **wait** always requires a third reading in that range.
- **contrast** accepts two if both raw fine-band modulations fell at
  least 0.025 below the last near reading (estimate at most 64).
  Without that reference it waits.
- **stable** waits only when both warning frames have raw fine
  modulation above 0.80 and differ by less than 0.02. This checks
  for similar sharp images even without a prior near reading.

Use contiguous settled images at one lens position. Keep the normal
strong-error response and probe returns. Thresholds are simulator
assumptions informed by earlier clipping runs. No target or motion
information enters the controller.

Add a departure from the stationary chart at frame 20–26 using the
resumed trial's random time. Move at the seeded 16–64 units per frame
in either direction until frame 28 or the chart boundary. Require
the stationary and departing branches to match through the last
pre-departure frame. Keep the prior turns, flat control, both optical
models, three noise profiles and both light levels.

Use development seeds 146000–146019 and hold out 147000–147099.
Resample whole seeds 2,000 times with seed 148000. Count probes from
frame 20 when the rounded lens position was within 32 at the decision
frame. Prefer fewer such probes and late reversals with more stationary
holds, without increasing recovery failures after motion or introducing
wrong finishing corrections. Check each dim noise condition separately.

### Sharp chart departure results

**Keep the existing controller.** All three experimental rules
reduced unnecessary searches at rest. Each also missed more recoveries
in at least one moving condition. The [full comparison](../evidence/xh1-af-anchor.csv)
uses the same virtual chart, timing and tolerance as the clipping test.

The stationary counts cover 600 dim trials per rule. Each moving
column counts failures in 1,200 dim trials. A hold requires all eight
frames from 28 to 35 within 32 units. A failure means no three-frame
run in that window. A stalled lens can therefore produce fewer searches
and more failures at the same time.

| Rule | Stationary probes in focus | Late reversals at rest | Stationary holds | Stationary failures | Departure failures | Resumed failures | Frozen after turns failures |
|---|---:|---:|---:|---:|---:|---:|---:|
| Control | 172 | 178 | 377 | 130 | 773 | 646 | 454 |
| Wait | 84 | 108 | 401 | 139 | 818 | 671 | 506 |
| Contrast | 91 | 114 | 398 | 139 | 799 | 664 | 504 |
| Stable | 123 | 136 | 394 | 136 | 775 | 653 | 460 |

Using the last near image improved stationary holds by 3.5 percentage
points (95% paired interval 1.0 to 6.3). Departure failures rose by
2.2 points (0.3 to 4.1). The stable pair rule had a smaller observed
departure penalty of 0.2 points (−1.2 to 1.3). It changed failures
from 266 to 264 under constant noise, 254 to 255 under signal-dependent
noise and 253 to 256 with fixed column offsets. The data do not
establish that it preserves recovery.

A timing check selected 626 dim departures with identical drive history
across rules and a settled lens already within tolerance. The control
made no new move before frame 35 in 36 cases. Wait missed that deadline
in 61, contrast in 57 and stable in 39. This measures the first response,
regardless of its direction. No guarded finishing correction started
the wrong way. Normal-light paths were identical across rules and flat
crops started no drives.

Reproduce at `48756e1` on Darwin 27.2.0 arm64 with Python 3.13.7 and
NumPy 2.5.5.

```sh
python -m tools.check_xh1_resume --anchor --validation > artifacts/anchor.csv
cmp artifacts/anchor.csv evidence/xh1-af-anchor.csv
```

Two runs matched. The previous clipping results reproduced. A separate
calculation checked all 38,400 paths and 240 rows. Local trace SHA-256
is `ca7cdc3cc1f22765a9e02dd4b42183a6a82247d6262e55fabd5fe29774878db5`.
All 210 tests and both seed 42 benchmarks (40 episodes each) passed.
These are synthetic host results. No new guest or real camera run was made.

### Shorter probes near focus

The previous departure study delayed the next search. Here the tracker
starts on the same two warnings but can shorten the first move. Compare
the existing local clipping and intermediate guard (`local_guard`) with
three probe lengths on clipped, two-direction readings above 64 through
112 units. Use 128 as a fixed control, the estimated defocus itself,
and that estimate plus 32. Otherwise retain the 160-unit probe. Keep
the existing direct correction threshold and probe return rule.

A stationary sharp chart mistakenly read as 80 away can produce an
ambiguous second estimate after moving 80. Moving 112 instead gives
the correct branch a 64-unit advantage with perfect endpoint feedback.
If the subject really was 80 away in the probe direction, 112 ends at
the edge of the scoring tolerance. These are simulator assumptions.

Exploratory dim trials on seeds 160000–160019 included shorter fixed
moves and fractions of the estimate. Freeze the comparison above for
seeds 161000–161099. Repeat the departure protocol including normal
light and flat controls. Resample whole seeds 2,000 times using 162000.
Report travel through frame 35, late reversals, probes within tolerance,
and recovery and holds as above. Count first corrections from pending
probes separately from the optional finishing step. Check direction
against the target at command start. A probe without a correction by
the end of the trial may be in focus, ambiguous or still moving.

Prefer less travel and fewer reversals at rest without losing stationary
holds, increasing failures after motion in any dim noise profile, or
increasing wrong corrections. Check the window during motion separately.
Do not change the default based on these synthetic trials.

### Shorter probe results

**Keep the 160-unit control.** The shorter probes helped recover after
motion but lost stationary recoveries. In the [paired trials](../evidence/xh1-af-probe-length.csv),
the stationary columns cover 600 dim episodes per method. Each moving
column counts failures in 1,200 dim episodes. A failure means no three
consecutive frames within 32 units in frames 28–35. Travel is the mean
absolute distance moved after the initial approach, including partial
moves through frame 35.

| Weak probe | Stationary travel | Late reversals at rest | Stationary holds | Stationary failures | Departure failures | Resumed failures | Frozen after turns failures |
|---|---:|---:|---:|---:|---:|---:|---:|
| 160 | 220.3 | 166 | 388 | 114 | 837 | 611 | 464 |
| 128 | 187.2 | 169 | 384 | 136 | 780 | 573 | 441 |
| Distance | 144.4 | 138 | 379 | 163 | 771 | 487 | 444 |
| Distance + 32 | 186.4 | 174 | 387 | 138 | 782 | 585 | 441 |

Matching the estimated distance reduced failures on resumed motion by
10.3 percentage points (95% paired interval 6.8–14.1), but raised
stationary failures by 8.2 points (4.8–11.7). Across the 7,320 frames
from 20 through 28 with actual displacement after resumption, mean
absolute error fell from 99.92 to 97.22. The share within tolerance
went from 21.24% to 21.00%. A better recovery count cannot establish
better tracking while moving.

In 103 stationary trials the first differing probe began before frame
30 with the lens already in tolerance. Five frames after the decision,
93 were back in tolerance under the control, 81 with 128, 22 with
distance and 79 with the added margin. The margin also increased
wrong first corrections from 13 to 28 on resumed motion. The control
made 1,323 such corrections and the margin rule made 1,258.

All four methods made the same wrong finishing move on one dim Gaussian
trial with fixed column offsets (seed 161019, resumed motion, sign −1).
At frames 23 and 24 the phase-specific clipping fit reported a distance
of 112 and the pooled noise fit reported zero. At command time 24.2
the lens was at 1231.90 and the target at 1241.85. The controller
ordered a further −96 units. This is a counterexample to treating
the earlier zero wrong finishes as a guarantee.

Reproduce at `ec12ea6` on Darwin 27.2.0 arm64, Python 3.13.7, NumPy 2.5.5.

```sh
python -m tools.check_xh1_resume --lengths --validation > artifacts/lengths.csv
cmp artifacts/lengths.csv evidence/xh1-af-probe-length.csv
```

Two runs matched. A separate scoring calculation verified all 38,400
paths and 240 rows, including pre-departure agreement. Normal-light
paths matched across methods. Flat crops triggered no drives. The
previous anchor table reproduced. Local trace SHA-256 was
`e56c71faa6180bf672736eabebf1daa04bcef2bb57b4a8608f280c955f454e9b`.
All 235 tests and both 40-episode seed 42 benchmarks passed.

### Checking a disputed finishing move

Compare the same local guard with an optional veto only on a proposed
finishing step after a capped probe return. When a clipped image gives
a pooled estimate at or below 32 units, withhold the additional move.
An unavailable pooled estimate gives no new evidence. Do not change
the probe length, the first return or other tracking decisions. Keep
the disagreement above as a known regression case outside validation.

Use seeds 163000–163099 on all prior branches, two optical models and
three noise conditions. Resample whole seeds 2,000 times using 164000.
Count wrong and correct finishing moves suppressed and check changes
to recovery failures, late reversals and stationary holds. A veto
can leave the lens short of a moving target. Require no increase in
failures for any dim motion branch and noise profile before considering
a change.

### Disputed finishing move results

**Leave the veto off.** It caught the original counterexample but
withheld 19 correctly directed moves and missed the only wrong finish
on [fresh trials](../evidence/xh1-af-finish-veto.csv). Six previously
successful recoveries failed and two earlier failures recovered.
Direction here is evaluated at command start. A subject can subsequently
cross the intended position.

| Dim scene | Episodes | Withheld | Failures, control → veto | Late reversals, control → veto |
|---|---:|---:|---:|---:|
| Stationary | 600 | 0 | 120 → 120 | 172 → 172 |
| Departure | 1,200 | 6 | 789 → 791 | 1,339 → 1,342 |
| Resumed motion | 1,200 | 6 | 681 → 682 | 768 → 770 |
| Frozen after turns | 1,200 | 7 | 476 → 477 | 534 → 538 |

The failure increases were all under signal-dependent noise without
column offsets. The 95% paired intervals for changes in failure rate
were 0 to +0.42 percentage points on departure, −0.33 to +0.58 on
resumption and 0 to +0.25 after turns. This experiment provides
little evidence about the frequency of rare wrong finishes.
Normal-light paths were identical and flat crops started no moves.

In the missed case (seed 163035, dim Gaussian, resumed motion, sign +1,
column offsets), the lens was at 1644.98. At 25.2 the target was already
behind it at 1620.09. The controller ordered +144. At frames 24 and 25
the phase-specific fit reported 144 and the pooled fit 96. Both indicated
substantial defocus, so the extra check permitted the move.

A diagnostic held the lens, scene, exposure and random pixel noise
fixed and zeroed just the additive column offsets before clipping.
At frame 25 the two estimates fell to 96 and zero. On seed 161019 at
frame 24 the same ablation changed 112 and zero to 96 and zero.
The simulated column offsets contributed to the error. Removing them
alone left a large error in one estimate on both frames. A next test
could use the two bands' shared columns to estimate this bias without
access to the simulated noise. Real X-H1 sensor noise remains unknown.

Reproduce at `5e56faf` using the same Mac environment as the probe
length study.

```sh
python -m tools.check_xh1_resume --veto --validation > artifacts/finish-veto.csv
cmp artifacts/finish-veto.csv evidence/xh1-af-finish-veto.csv
```

Two runs matched. Independent rescoring checked 19,200 virtual paths
and 120 rows. The previous length study reproduced. Local trace SHA-256
was `66ed9187943ec365c8f8762f4d255ae3dbb164492f9a35cfd5897cad33190465`.
All 236 tests and both seed 42 benchmarks (40 episodes each) passed.

### Shared column noise test

Use the fixed chart geometry to test a common additive offset across
both stripes. Compare the existing local guard with full subtraction
and a weighted subtraction enabled only when the stripes show shared
noise. At each frequency subtract the opposite stripe's complex
component before taking the magnitude. Keep the original DC level
and require a detectable signal before and after subtraction. Apply
this to clipped crops in the settled tracker and intermediate return
check only. Keep the initial approach, early handoff, 160-unit probe,
timing and other thresholds unchanged.

The two stripe signals repeat after 32 columns. Let a and b be the
vectors of differences in column sums 32 apart within each stripe.
Use twice their dot product divided by their combined squared norms
as a weight only above 0.5. With zero power or a lower score keep the
original estimate. This is an experimental threshold. These differences
cannot reveal an offset that itself repeats every 32 columns. They
test for common noise elsewhere in the image.

Development used seeds 165000–165019 and the two known counterexamples.
Use 166000–166099 for the paired recovery protocol. Report travel,
wrong returns, missed recoveries, holds, and late reversals. Separately
check dim single images on seeds 168000–168099 at distances 0, 32, 96,
160, 320 and 640 plus flat images on each blur model. Include independently
generated column patterns per band and a shared repeating pattern as
negative controls. Compare valid counts and errors, false warnings above
64 at distances 0 and 32, and missing or weak warnings at 160 and above.
Resample whole seeds 2,000 times with seed 167000. Prefer reduced hunting
at rest without more recovery failures, wrong corrections or lost holds.
Reject a change that helps only by suppressing valid readings.

### Shared column results

The weighted correction reduced hunting on a stationary dim chart with
shared column noise. **Keep it optional.** Recovery after departure was
worse in the observed sample. The paired interval still allows either
an improvement or a loss.

The [single-image comparison](../evidence/xh1-chart-columns.csv) used
7,000 dim crops including flat controls. For the 1,200 nonflat crops
with shared offsets, the gate opened 1,178 times. The weighted estimate
returned 1,188 valid readings versus 1,154 originally. On the 1,143
crops accepted by both, mean absolute error fell from 25.49 to 19.02
virtual units. The paired 95% interval for the reduction was 4.40–8.78
units. False warnings fell from 76 to 56 out of 400 near images. Weak
or missing warnings fell from 19 to five out of 600 far images.

With independent offsets the gate stayed closed on all 1,200 nonflat
crops. Full subtraction reduced valid readings from 1,131 to 1,044.
With offsets repeating every 32 pixels the gate opened only four times.
These patterns can corrupt the measured harmonics while disappearing
from the column differences. The weighted method returned a distance on
one independent and five repeating flat disc crops. All six were at
least 1,648 units away, outside the tracker's feasible range. A nonempty
estimate alone cannot establish a usable target.

The [tracking comparison](../evidence/xh1-af-shared-columns.csv) covers
28,800 virtual paths. Each pair below compares the original local guard
with weighted subtraction on dim images with shared column noise.
Recovery requires three consecutive frames within 32 units in frames
28–35. A hold requires all eight. Late reversals start at frame 28.

| Scene | Trials per method | Failed recovery | Holds | Late reversals | Mean travel |
|---|---:|---:|---:|---:|---:|
| Stationary | 200 | 53 → 39 | 117 → 129 | 85 → 57 | 319.86 → 270.38 |
| Departure | 400 | 237 → 246 | 17 → 20 | 447 → 435 | 607.86 → 590.39 |
| Resumed motion | 400 | 226 → 214 | 33 → 38 | 284 → 275 | 746.88 → 730.56 |
| Frozen after turns | 400 | 166 → 138 | 166 → 176 | 181 → 165 | 710.00 → 691.45 |

At rest, failures fell by 7 percentage points (95% paired interval
2.5–11.5) and reversals fell by 0.14 per trial (0.055–0.23). On
departure, failures increased by 2.25 points (−2.5 to +7.0). There
were 42 newly missed and 33 newly successful recoveries. Among the
280 paired trials with identical moves before departure, failures went
from 166 to 169. The weighted paths matched the control under constant
and signal-dependent noise without shared offsets. No flat tracking
control issued a new drive.

On the two earlier counterexamples, keeping the original lens position
and synthetic pixels fixed gave 112 → 112 units on seed 161019 and
144 → 112 on 163035. In a complete replay the first case still finished
in the wrong direction and lost recovery. In the second, an earlier
change to the path avoided the wrong finish and restored recovery.
A correct final decision cannot be inferred from improved distance
accuracy alone.

Reproduce the tracking study at `7e3a9ac` and both studies at `195d392`
on Darwin 27.2.0 arm64, Python 3.13.7 and NumPy 2.5.5.

```sh
python -m tools.check_xh1_chart --columns > artifacts/chart-columns.csv
cmp artifacts/chart-columns.csv evidence/xh1-chart-columns.csv
python -m tools.check_xh1_resume --shared --validation > artifacts/shared-columns.csv
cmp artifacts/shared-columns.csv evidence/xh1-af-shared-columns.csv
```

Both tables reproduced. Independent scoring checked 180 tracking rows
and all 28,800 paths. The prior veto table reproduced. Local trace
SHA-256 was `3a7a4667a8e9646ecf36887288d8605974e4ba9ab461510912186c02c8f477e4`.
All 239 tests and both 40-episode seed 42 benchmarks passed. On the M2,
15 alternating batches of 120 dim Gaussian images from the development
seeds took median batch averages of 211 µs per estimate for the control,
231 µs for full subtraction and 258 µs for the weighted method. This
excludes rendering and scheduling. These results depend on a known,
aligned chart and simulated noise. They do not measure X-H1 hardware.

### Early restart protocol

On development seeds 169000–169029, try starting a new move on one
strong reading. Keep the ordinary two-reading rule for weaker readings.
Compare the local estimate, weighted column correction and two variants
of the weighted controller. Both require a clipped crop and a positive
shared column weight. The early variant requires at least the earlier
[clipped p99](../evidence/xh1-af-restart-calibration.csv) plus 32 units
(144 Gaussian, 96 disc). The confirmed variant also requires the local
estimate on the same crop to exceed 64. The estimates share pixels.
This changes neither the direct path above 160 with a unique candidate
nor the rules for pending probes and finishing moves.

Freeze both rules for seeds 170000–170099. Use the preceding shared
column trial design and resample whole seeds 2,000 times with seed
171000. The primary comparison is missed three-frame recoveries after
departure in dim light with shared offsets, against the weighted controller.
Check final three frames in tolerance, all eight frames held, sharpness
on frames 20–28 where target position changed since the previous frame,
stationary false probes, travel, late reversals and return direction.
Retain the default unless recovery improves without a stationary or
motion penalty. Keep flat scenes, normal light and independent noise
as controls. These are synthetic host experiments.

### Early restart results

Keep the default unchanged. On [fresh simulated trials](../evidence/xh1-af-early-restart.csv)
an earlier move improved sharpness during motion at the cost of more
travel and more returns in the wrong direction. The effect on the
primary outcome remains uncertain.

Dim scenes with shared column offsets, both optical models combined.
Each entry compares the weighted controller, early restart and confirmed
restart in that order. Travel is the mean per trial in virtual units.

| Motion | Trials per method | Failed recovery | Held all eight | Late reversals | Wrong returns | Travel |
|---|---:|---:|---:|---:|---:|---:|
| Still | 200 | 38 / 36 / 37 | 130 / 133 / 132 | 79 / 79 / 79 | 0 / 0 / 0 | 318 / 323 / 323 |
| Departure | 400 | 280 / 268 / 270 | 16 / 20 / 19 | 479 / 480 / 479 | 6 / 10 / 10 | 627 / 677 / 673 |
| Resumed motion | 400 | 220 / 204 / 209 | 27 / 43 / 42 | 290 / 281 / 278 | 3 / 10 / 9 | 768 / 830 / 825 |
| Frozen after turns | 400 | 168 / 153 / 154 | 154 / 171 / 170 | 195 / 194 / 192 | 1 / 2 / 2 | 732 / 774 / 768 |

Early restart gained 30 departure recoveries and lost 18. The change
in failure rate was −3 percentage points (95% paired interval −6.5 to
+0.5). The local estimate alone missed 270. The final three frames
stayed sharp in 113, 123 and 121 trials respectively for the three
methods in the table. Probes while already sharp on stationary scenes
from frame 20 increased from 70 to 74 for both variants.

Counting only frames with a changing target, early restart improved
departure sharpness from 417 to 462 of 2,172 frames (gain of 2.07 points,
95% paired interval 1.25–2.91). On resumed motion it improved from 483
to 543 of 2,436 frames. Of the 272 departures where early restart
changed the path, the first different probe was already underway before
motion in 138. On development seed 169004, negative Gaussian departure,
both variants started at 25.2 instead of 26.2 and stopped at 1088
instead of 1056. The subject stopped near 1044. The earlier return
left a 44-unit error inside the clipped controller's 64-unit deadband
but outside the 32-unit scoring tolerance. This case is a regression test.

All four methods agreed under normal light and on both noise profiles
without shared offsets. No flat control triggered tracking movement.
The unmodified shared comparison reproduced byte for byte. No physical
camera, stock AF comparison or target timing measurement was involved.

Reproduce at `09ec8d4` on Darwin 27.2.0 arm64, Python 3.13.7 and NumPy 2.5.5.

```sh
python -m tools.check_xh1_resume --early --validation > artifacts/early.csv
cmp artifacts/early.csv evidence/xh1-af-early-restart.csv
```

Two runs agreed. Independent scoring verified 240 rows and 38,400
paths. Local trace SHA-256 was
`407bbb2aba0d68752cb44e8320a8bf6a831a96d8f91e0f703e9eb6385e6ca509`.
At `66ee26f` all 242 tests passed and the two seed 42 benchmarks
(40 episodes each, with and without FocusNet) matched prior outputs.

### Short tracking protocol

Use the [next guest schedule](../evidence/xh1-af-next.csv) and the
verified ARM substitution for move_1. The occlusion run has the same
timing and geometry, so count the schedule once. Retain the original
2048 to 1434 virtual approach. Simulate what happens if the subject
starts moving after the request, with no change to the preceding
contrast measurements. The archived scene itself stayed at 1408.

Freeze the following comparisons before scoring seeds 196000–196099.
Pair both directions, normal and dim light, Gaussian and disc blur and
all three travel profiles within seed. Generate independent preview
noise with a shared column component, the existing jitter and 10%
loss schedule, and one-eighth-period exposures. Start at 1408, move
at 8–48 units per period after a uniform delay of 0.25–3 periods,
and continue, stop or reverse at 3.75 periods. Include still and flat
controls. The two fast profiles cannot see the stop or reversal before
the tracking decision. No rate calculation sees target truth.

Compare holding 1434, a long move with no further watchdog polls,
a move limited to the remaining feedback lifetime, and a limited move
that waits for the first preview ending at or after approach arrival.
For each update use only delivered images at the decision. Propagate
both signs of the measured defocus with the existing chart reachability
rule. Require all remaining candidates to agree on a correction beyond
32 units (64 for clipped crops). Limit the rate to 64 units per period.
Simulate a polling stall after launch in all arms. Use the archived
guest request exclusively for scoring and handoff.

Primary outcome is the fraction of trials in tolerance (absolute
error at most 32) on all three common renders at 3.61573, 4.61573
and 5.61573 periods, with the next request accepted. The first render
precedes any effective correction on pause and slow. Report final-frame
error and sharpness, three-frame holds without the handoff condition,
additional travel, wrong-direction launches and guest conflicts as
separate checks. Resample whole seeds 2,000 times with seed 197000.
Do not promote a method that trades away guest availability.

A secondary timing check counts accepted next drives that take longer
than the archived 2,880,000 ticks to reach 2048. The timing check uses
the new origin after the correction, with the same profile bounds as
the first move. Busy requests are counted separately. A hold means the
three sampled positions were each within 32 units. The flat control
checks false drives only. It cannot demonstrate optical focus.

### Short tracking results

**Waiting for a preview improved some final frames without adding a
single sustained hold.** Keep the change experimental. The
[full table](../evidence/xh1-af-tail-focus.csv) covers 9,600 paired
synthetic trials with four methods. Motion rows below pool moving,
stopping and reversing targets, 2,400 trials per profile. A success
requires three sharp positions and acceptance of the next guest
request on time.

| Profile | Method | Successes | Sharp last frame | Last error | Guest busy | Accepted but late arrival |
|---|---|---:|---:|---:|---:|---:|
| Ramp | Hold | 372 | 740 | 69.52 | 0 | 0 |
| Ramp | Long | 369 | 908 | 54.10 | 684 | 0 |
| Ramp | Short | 372 | 740 | 69.52 | 0 | 0 |
| Ramp | Wait | 372 | 816 | 63.85 | 0 | 0 |
| Pause | Hold | 372 | 740 | 69.52 | 0 | 0 |
| Pause | Long | 372 | 831 | 60.39 | 312 | 0 |
| Pause | Short or wait | 372 | 772 | 66.67 | 0 | 0 |
| Slow | Hold | 64 | 740 | 69.52 | 0 | 2400 |
| Slow | Long | 64 | 775 | 63.84 | 535 | 1865 |
| Slow | Short or wait | 64 | 740 | 69.52 | 0 | 2400 |

The captured frame before the ramp restart was already 0.98427
periods old, leaving at most 0.0223 units of travel. Waiting for the
next frame let the lens move after that exposure. Of 76 new sharp
final frames, 75 were on reversals and one on a stop. No sharp final
frames were lost. The gain was 3.17 percentage points (95% paired
interval 2.13–4.33). The pause profile already had that frame, so
waiting made no difference. Neither fast profile launched a wait
correction while the first scored frame was sharp on these moving
trials. The rule waits for evidence outside the tolerance, so it can
miss the chance to prevent drift. No flat control launched tracking.
On the stationary ramp control the long move lost 26 of 400 holds
and the wait rule lost none.

On slow, the first scored frame still showed the initial approach.
Limited moves covered at most 0.379 units. Two started in the wrong
direction outside tolerance. Even holding 1434, the simulated next
drive to 2048 takes 4.524 periods, longer than the logged 3.6.
That is a mismatch between this profile and the archived schedule.
None of these tests measures physical AF performance.

Reproduce at `5642a36` on Darwin 27.2.0 arm64 with Python 3.13.7
and NumPy 2.5.5.

```sh
python -m tools.check_xh1_tail_focus --validation > artifacts/tail-focus.csv
cmp artifacts/tail-focus.csv evidence/xh1-af-tail-focus.csv
```

Two reports agreed. Separate aggregation checked all 240 rows from
38,400 paths. Local path CSV SHA-256 was
`8f8657be8d80e9e25d2510213409a46850efd304e86b85d1a431e312d58379dd`.
The earlier tracking interruption and window tables reproduced.
All 269 tests passed and both 40-episode seed 42 benchmarks matched.

### Anticipating drift before a miss

On development seeds 198000–198099, a velocity estimate from three
earlier unambiguous readings sometimes helped continuing motion.
With dim Gaussian and disc charts it lost nine stationary holds on
the ramp profile, so disable it on any clipped input. Relaxing the
minimum change caused extra stationary movement even in normal light.

For seeds 199000–199099, repeat the short tracking protocol with hold
and wait as controls. Only when the wait rule would hold, test one
or two periods of measured displacement as a rate. Require three
consecutive earlier singleton estimates, two changes greater than
eight units in the same direction, no clipped crops in the four
readings and all current candidates within 64 units of the endpoint.
Cap the one-period rate at 32 and the two-period rate at 64. Keep
the previous window limit and dwell. Count gains and losses on the
primary outcome separately for continued motion, stops and reversals.
Check stationary movement, guest readiness and arrival. Resample
whole seeds with seed 200000. Do not change the default on a tradeoff.

### Drift prediction results

**Keep prediction optional.** On the ramp profile, doubling the predicted
rate gained five more holds on continuing motion but lost eight more
on reversals. The [paired results](../evidence/xh1-af-tail-drift.csv)
compare 800 trials of each kind per profile. Counts are three-frame
holds with the next request accepted. Gains and losses compare with
waiting on the same trial. Drift uses the one-period estimate and
lead doubles it. Hold and wait had identical success counts.

| Profile | Method | Moving | Stop | Reverse | Total / 2400 | Gains | Losses |
|---|---|---:|---:|---:|---:|---:|---:|
| Ramp | Wait | 56 | 216 | 140 | 412 | — | — |
| Ramp | Drift | 62 | 218 | 139 | 419 | 8 | 1 |
| Ramp | Lead | 67 | 218 | 131 | 416 | 13 | 9 |
| Pause | Wait | 56 | 216 | 140 | 412 | — | — |
| Pause | Drift | 61 | 218 | 140 | 419 | 7 | 0 |
| Pause | Lead | 62 | 218 | 140 | 420 | 8 | 0 |
| Slow | All four | 0 | 0 | 76 | 76 | 0 | 0 |

The ramp drift gain was 0.29 percentage points (95% paired interval
0.00 to 0.62). Every changed success was in normal light. All
stationary and flat results matched wait, including one stationary
correction per profile and no flat launches. No request was busy.
The slow profile still arrived late on every return. Both predictions
started one wrong-way correction there on the same reversal.

For example, on seed 199049 with positive motion, normal light,
Gaussian blur and ramp travel, the last preview ended at 3.61573.
The reversal at 3.75 was still invisible. By 5.61573 the continuing
target was at 1489.01 and the reversing one at 1420.25. Their
separation exceeded the full 64-unit tolerance band. Lead reached
1458 rounded, gaining the continuing hold and losing the reversal.
No single lens position could keep both sharp. Test a later preview
before the next command to resolve this ambiguity. These are synthetic
positions on an archived schedule. Guest AF lock remains unverified.

Reproduce at `2c1573c` with the same environment as the short tracking
run. The clipping flag uses the chart rule of at least 16 zero samples.

```sh
python -m tools.check_xh1_tail_focus --trend --validation > artifacts/tail-drift.csv
cmp artifacts/tail-drift.csv evidence/xh1-af-tail-drift.csv
```

Two reports matched. Separate aggregation verified 240 rows from
38,400 paths. Local path CSV SHA-256 was
`4b48beaaa6c09ce4cc0bdec0c1c871a98eb4df231e3f89d645fd83a5feb64025`.
All 270 tests passed. Both seed 42 benchmarks with 40 episodes and
the earlier interruption, window and short tracking tables reproduced.

### Checking a prediction with the next preview

Use seeds 202000–202099 after exploring 201000–201099 and the prior
reversal example. Compare hold, wait and lead with two ways to defer
only the speculative part of lead. Retain the ordinary wait correction
when the candidates agree outside tolerance. Use a single move per
trial. Never extend a move past feedback expiry or restart an aborted
controller.

For the two faster profiles, keep the lens at the endpoint for the
second preview at 4.61573. Treat the earlier drift as a hypothesis.
Require a fresh unclipped estimate with a reachable candidate on the
predicted side. In the delay control apply twice the earlier rate.
In the growth test also require the unsigned defocus estimate to
increase. Skip on a lost frame. Do not defer beyond the second scored
frame. On slow there is no eligible second preview so retain only the
ordinary wait correction. Do not use the next guest timestamp to plan
motion.

Use the previous three-frame outcome with acceptance of the next
request. Compare gains and losses against wait and lead by mode,
including losses before the correction can begin. Check stationary
and flat controls, wrong direction outside tolerance, extra travel,
guest availability and return arrival. Resample whole seeds 2,000
times with seed 203000. Keep the default unchanged if there are
tradeoffs.

Include a third delayed rule, fine, using a decrease in the measured
eight-pixel chart harmonic instead of growth in the quantized defocus
estimate. The Gaussian calibration table has the same response at
0, 16 and 32. A small change can also be sensor noise. Use the same
eligibility checks and no tuned threshold.

### Later preview results

**The extra preview prevented six lost holds on ramp, but most misses
had already happened.** The [full results](../evidence/xh1-af-tail-later.csv)
use the same 2,400 moving trials per profile. Each column below counts
three-frame holds with the next guest request accepted.

| Profile | Hold | Wait | Lead | Delay | Growth | Fine |
|---|---:|---:|---:|---:|---:|---:|
| Ramp | 436 | 436 | 436 | 433 | 438 | 438 |
| Pause | 436 | 436 | 440 | 438 | 438 | 439 |
| Slow | 80 | 80 | 80 | 80 | 80 | 80 |

Against wait on ramp, lead gained five continuing holds and one stop,
then lost six reversals. Delay still lost all six. Growth avoided all
six losses, gained two continuing holds and lost none against wait.
The net change versus wait was 0.08 percentage points (95% paired
interval 0.00–0.21). Fine gained three continuing holds but lost one
reversal. On pause, growth added two holds versus wait and lost two
versus lead. Keep the existing default.

On the two faster profiles the first miss while holding 1434 came at
the first score in 1,692 trials, the second in 100 and the third in
172. Among the 60 speculative lead launches on ramp, only three had
two sharp frames at 1434 and a final miss. Even perfect recognition
after the second frame could rescue at most those three in that set.
An earlier change to the approach could address many more cases.

Growth added 20 launches over wait on each fast profile. It raised
mean correction travel from 6.37 to 6.64 units on ramp and 2.92 to
3.10 on pause. No delayed rule moved on a stationary or flat chart,
started in the wrong direction outside tolerance or blocked the
next guest request. All slow returns were late. The simulated timing
leaves 227,094 ticks between the second preview's expiry and the next
archived request. Actual firmware response to a revision is unknown.

Reproduce at `58843ec` on Darwin 27.2.0 arm64, Python 3.13.7 and
NumPy 2.5.5.

```sh
python -m tools.check_xh1_tail_focus --later --validation > artifacts/tail-later.csv
cmp artifacts/tail-later.csv evidence/xh1-af-tail-later.csv
```

The two reports matched. Separate aggregation checked all 360 rows
from 57,600 paths. Local path CSV SHA-256 was
`0cdc542879df90ce10fa5cb8a5c1f767209a12018a0c6af27c4a8af7753eec8c`.
All 272 tests passed. Both seed 42 benchmarks with 40 episodes, both
prior focus reports and both interruption tables reproduced.

### Braking during the approach

Use development seeds 204000–204009 and validation seeds 205000–205099.
Use the same archived request, synthetic targets, optics, noise, loss,
profiles, three scored positions and guest handoff as the later preview
comparison. Compare with wait. Use the scheduled preview ending at
2.61573 and decide one tick after delivery, before nominal arrival.
If the preview is missing, clipped or inconsistent, keep wait. No
change to the ARM proposal, abort latch or braking limits.

Test braking when every current candidate lies beyond 1434 by more
than 32 units and closer to the predicted braking endpoint than to
1434. Also test projecting the last change to nominal arrival when
the previous and current clear observations each have one possible
position. Cap the slope at ±64 and ignore changes of 12 or less.
Otherwise use the same current candidates. Treat these as synthetic
assumptions. A brake cancels every later correction until guest
handoff. Use no future preview or target in the choice.

Count sharp first frames and sustained holds with timely acceptance.
Record brake count, losses and gains, final error, guest busy and
late arrivals separately. Check both directions, stationary and
flat controls. Resample paired seeds 2,000 times with seed 206000.
Check the best possible gain from choosing between braking and wait
with hindsight on delivered previews, for diagnosis only. Keep the
default unchanged on any tradeoff.

### Early braking results

**Aiming for arrival helped after stops but added no holds on continuing
motion.** The [approach comparison](../evidence/xh1-af-approach.csv)
counts 2,400 moving cases per profile. Project uses the last measured
change when both estimates are unambiguous. The endpoint offset is the
absolute difference from 1434 at the last render. A brake shortens the
approach. Tracking counts and wrong directions cover later moves only.

| Profile | Method | Brakes | Sharp first | Held and ready | Sharp last | Last error |
|---|---|---:|---:|---:|---:|---:|
| Ramp | Wait | 0 | 780 | 464 | 847 | 60.03 |
| Ramp | Brake | 90 | 798 | 469 | 842 | 59.59 |
| Ramp | Project | 144 | 852 | 484 | 839 | 59.27 |
| Pause | Wait | 0 | 780 | 464 | 805 | 63.06 |
| Pause | Brake | 90 | 798 | 469 | 800 | 62.34 |
| Pause | Project | 144 | 852 | 484 | 797 | 62.02 |
| Slow | Wait | 0 | 348 | 48 | 764 | 65.94 |
| Slow | Brake | 24 | 372 | 56 | 770 | 65.33 |
| Slow | Project | 102 | 336 | 65 | 764 | 64.46 |

Project gained 16 stops and four reversals without losing a hold on
each fast profile (0.83 percentage points, 95% paired interval
0.33–1.33). Those profiles shared the same initial motion. The gains
are paired observations. Project also lost 24 sharp final frames on
reversals and gained 16 after stops. On slow it gained 20 stops but
lost three reversal holds. Only positive motion in normal light
triggered a brake. No stationary or flat case braked. One slow
stationary trial still launched ordinary tracking. All guest requests
were accepted, with late returns on slow throughout.

For diagnosis, independently integrate the cubic approach to the
decision tick, then brake at constant maximum deceleration on every
delivered preview, even on an unusable image. Choosing between that
stop and wait with knowledge of all three future positions could add
48 continuing, 68 stopping and eight reversing holds on each fast
profile. Slow had 44 possible gains after stops. These are upper bounds
for this single braking opportunity. The controller has no such
knowledge. The independent calculation also reproduced each actual
brake position and score.

Reproduce at `445ed7f` in the preceding environment.

```sh
python -m tools.check_xh1_tail_focus --approach --validation > artifacts/approach.csv
cmp artifacts/approach.csv evidence/xh1-af-approach.csv
```

Two runs matched. All 240 rows were checked from 38,400 paths with
local CSV SHA-256
`84900fb795584d9a38835ce90d149c6aa4b1ba3896020689298633b0026c6055`.
All 274 tests passed. The seed 42 benchmarks, three prior focus
reports and two interruption tables reproduced.

### Choosing the forecast time

Keep the braking rules and thresholds fixed. Compare projection to
nominal arrival with projection one period further ahead, near the
middle render. Include hold and wait. Use validation seeds
208000–208099, development seeds 207000–207009 and whole-seed
resampling with seed 209000. Check continuing holds against both
wait and arrival, and report losses on every mode. Preserve the same
checks on first and last frames, timing, stationary and flat controls.
No forecast is available on a clipped or missing current crop.

### Forecast time results

**Keep arrival as the experimental reference.** Aiming one period
further ahead added four continuing holds but lost seven reversals
against arrival on the ramp profile. The [paired table](../evidence/xh1-af-approach-middle.csv)
has 800 cases per motion on each profile.

| Fast profiles, each | Moving | Stop | Reverse | Total | Gains / losses vs wait |
|---|---:|---:|---:|---:|---:|
| Wait | 60 | 204 | 100 | 364 | — |
| Arrival | 61 | 245 | 103 | 409 | 46 / 1 |
| Middle | 65 | 248 | 96 | 409 | 56 / 11 |

On each fast profile the middle forecast added six stops and lost
three compared with arrival. Overall it exchanged ten successes for
ten failures (95% paired interval for the change −0.33 to +0.33
percentage points). Arrival improved on wait by 1.88 points
(1.21–2.67). Most gains occurred after stops. Arrival also lost 46
sharp final frames on reversals compared with wait. Across all
motion on ramp, the first and last sharp counts were 624 and 812
for wait, 765 and 808 for arrival, 774 and 807 for middle.

On slow, middle lost 13 reversal holds compared with arrival,
dropping from 83 to 70 sustained successes. All slow returns stayed
late. Neither forecast blocked a guest request. Only positive motion
under normal light triggered brakes. Both forecasts inherited wait's
one stationary tracking move per profile. The flat control stayed idle.
Keep braking optional. The next useful comparison is whether a smaller
change in stopping position can preserve more reversal holds.

Reproduce at `e164599` in the preceding environment.

```sh
python -m tools.check_xh1_tail_focus --middle --validation > artifacts/middle.csv
cmp artifacts/middle.csv evidence/xh1-af-approach-middle.csv
```

Both reports matched. Independent braking calculations and aggregation
checked 38,400 paths, local CSV SHA-256
`48aebd927bb15163459ea745057dd2d0794ee2e0fe836acae414314440252b49`.
All 274 tests passed. Both 40-episode seed 42 benchmarks and the prior
braking and interruption reports matched.

### Limiting the change in stopping position

Keep the arrival forecast and its eligibility test. Compare hold,
wait, immediate arrival braking and a cap of 32 virtual units (one
focus tolerance) on the change from the original endpoint. For the
cap only, let the existing approach continue until the first tick
at which full braking would stop within the cap. Require that tick
before the feedback expires, before nominal arrival and during the
approach. Skip an infeasible correction. This applies to an optional
chart decision only. Never defer a fault or manual abort.

Use development seeds 210000–210009 and fresh seeds 211000–211099.
Check identical brake decisions across motion types before the turn.
Primary comparisons are changes in sustained reversal holds and in
sharp last frames against immediate braking. Check continuing motion,
stops, first frames, false motion at rest and on flat charts, guest
handoff and late arrivals as before. Resample whole seeds 2,000 times
with seed 212000. Check the first eligible tick and stopping position
by independent integration. Preserve the default on a tradeoff.

### Capped braking results

**Shortening the correction helped reversals but cost holds after
stops.** Keep the cap experimental. The [paired comparison](../evidence/xh1-af-approach-cap.csv)
uses 800 reversal trials within 2,400 motion trials per profile.
Each pair below shows immediate braking followed by capped braking.

| Profile | Reversal holds | Reversal last sharp | First sharp, all motion | Holds, all motion |
|---|---:|---:|---:|---:|
| Ramp | 96 / 106 | 482 / 498 | 765 / 753 | 385 / 384 |
| Pause | 96 / 106 | 455 / 471 | 765 / 753 | 385 / 384 |
| Slow | 89 / 112 | 430 / 464 | 474 / 522 | 108 / 119 |

Each fast profile gained ten reversal holds without losing any
(+1.25 percentage points, 95% paired interval 0.25–2.50). It also
lost ten stops and one continuing hold. Waiting without braking had
100 reversal holds on each fast profile and more sharp final frames
on reversals than either brake. On slow, capped braking gained 23
reversal holds but every accepted guest return still arrived late.

Both rules braked on the same 231 motion trials per fast profile and
126 on slow, all in normal light with positive initial motion. Neither
braked or tracked on flat or stationary controls. Both accepted every
archived request. A separate calculation solved the polynomial for
the stop position, checked both sides of the chosen tick and reproduced
the observed scores. These checks cover the virtual schedule only.

Reproduce at `25c14ce` in the preceding environment.

```sh
python -m tools.check_xh1_tail_focus --cap --validation > artifacts/cap.csv
cmp artifacts/cap.csv evidence/xh1-af-approach-cap.csv
```

Both reports matched. Separate aggregation checked 240 rows from
38,400 paths, local CSV SHA-256
`9f907d4136a89240b741bc69ae250f12f509aa17a76a30ef3157d3677a5fc9ae`.
All 275 tests passed. Both seed 42 benchmarks, the previous forecast
comparison and both interruption tables reproduced.

## Staying still before another scan

Use the [original response timing](xh1-startup-analysis.md#feedback-before-the-next-rescan)
for a separate host experiment. Compare the unchanged four 32-frame
sequences, the verified approach correction alone, monitoring alone,
and both. At each original approach, evaluate the calibrated Gaussian
grating response at the settled position. Use the measured latency and
recompute contrast after a changed approach. A score at least as high
as at 32 units of defocus starts a stationary interval. Count every
subsequent recorded drive before release as omitted while stationary.
The real selector cannot authorize such omissions. Do not promote
this experiment to the guest path.

After starting a stationary interval, assume a new observation every
800,000 ticks at the same latency and a deadline at the same phase as
the original rescan mode. Stop at any failed check or S1 release.
Never queue an omitted drive or feed in later archived measurements.
A premature stop leaves no known path to score afterward.

### Noisy departure protocol

For an additional test, use the second moving decision corrected to
1434. Generate seven new two-band chart images starting at the last
pre-rescan contrast frame. Reuse the [shared column model](#shared-column-results)
and local clipping correction. Use normal light, dim light and normal
light with 20% lower chart contrast. Keep phase and column offsets
fixed within each sequence. Only the synthetic scene and evaluation
know the target. It starts at 1408 and moves by 0 or ±48 units per
period after the initial sample. Include ±8 in validation. Compare

- the eight-pixel modulation against its nominal calibrated threshold,
- its ratio to the simultaneous 32-pixel modulation against the
  calibrated ratio at 32 units of defocus,
- in validation, the same ratio with a guard. Reject 16 or more black
  pixels or an excess over unity beyond the reciprocal ratio threshold.

Use the same noise for all policies and rates within each seed.
Development seeds 221000–221099 exposed late stops in dim light.
Freeze before validation on seeds 222000–222099. Count full stationary
holds and any recommendation made outside ±32 at the observation
time. Count abstentions as lost opportunities, never as sharp holds.
An accepted observation cannot predict motion just after capture.
These two bands and repeated timing are simulator assumptions.

### Stationary interval results

From `e7726d8`, run `.venv/bin/python -m tools.check_xh1_stationary`
for calibrated sequences, then append `--noise` or `--validation` for
the development or validation trials. The rules are diagnostic only.

| Trajectory | Original sharp / 32 | Corrected | Monitor only | Both | Drives omitted with both | Last error with both |
|---|---:|---:|---:|---:|---:|---:|
| Fixed | 6 | 6 | 29 | 29 | 3 | 2 |
| Move | 1 | 3 | 1 | 9 | 1 | 26 |
| Occluded | 1 | 3 | 1 | 9 | 1 | 26 |
| Reverse | 0 | 0 | 0 | 0 | 0 | 1024 |

The fixed branch diverged at the first monitored rescan. Move and
occluded shared the same last approach. With a corrected virtual
position of 1434, the synthetic fine score changed from 90,788 to
97,992, above the 97,831 threshold. The extra six sharp samples all
follow the omitted request. The target was stationary throughout
those samples. There is no evidence that the actual guest would stay
still or that the override bounds could authorize this change.

With the target at 1408 when the observation is made, ±48 units per
period of motion starting immediately afterward leaves exactly the
same first score. On clean readings the first loss of tolerance comes
one period later for −48 and two for +48. With the original latency
the detector cannot see even the first lost frame before it happens.

Each entry below gives the fine / ratio / guarded count out of 100
paired noise trials. A wrong renewal accepts a sample outside ±32.
For −8, the first renewed frame is at error 34. With +8, every frame
remains within tolerance, so that direction cannot test rejection.

| Scene | Full seven-sample hold at rest | Any wrong renewal at −8 | At −48 | At +48 |
|---|---:|---:|---:|---:|
| Normal | 52 / 35 / 29 | 38 / 31 / 31 | 0 / 0 / 0 | 0 / 0 / 0 |
| Dim | 10 / 9 / 0 | 24 / 35 / 0 | 10 / 23 / 0 | 11 / 22 / 0 |
| Lower contrast | 0 / 32 / 13 | 0 / 23 / 16 | 0 / 0 / 0 | 0 / 0 / 0 |

The guard rejected every dim trial at entry. The absolute threshold
did the same on the lower-contrast chart. Keep all three rules offline.
On Darwin 27.2.0 arm64 with Python 3.13.7 and NumPy 2.5.5 the 4,500
validation rows had SHA-256
`08cfd571172315add851a961e02971dedd6af33c09d671764b5e625841480c9b`.

### Finer grating protocol

On new paired seeds 223000–223099, change the fine stripe period
from eight pixels to four, leaving the coarse period at 32. Compute
the fine modulation threshold for each frequency under the Gaussian
fixture at 32 units of defocus. Keep phases, noise draws, motion,
clip checks, crop size and timing paired. Compare full stationary
holds and wrong renewals under all three rules, especially at −8.
Report false renewals on faster departures and the dim control too.
Do not use the eight-pixel distance lookup on the new pattern.

### Finer grating results

Run `.venv/bin/python -m tools.check_xh1_stationary --periods` from
`ea85e50`. The four-pixel stripe produces a larger change in amplitude
near focus. At 32 units the Gaussian model gives 96,427 against an
in-focus 98,304. At eight pixels the same boundary gives 97,831.
This calculation assumes that the chart and imaging system preserve
the higher spatial frequency.

Counts out of 100 show eight pixels → four pixels. A full hold needs
seven accepted observations. A wrong renewal means at least one
accepted sample outside tolerance. Starting from 1434, a subject
moving from 1408 by −8 per period is outside tolerance at sample two.

| Scene | Rule | Full hold at rest | Wrong renewal at −8 | Wrong at −48 | Wrong at +48 |
|---|---|---:|---:|---:|---:|
| Normal | Fine | 53 → 88 | 40 → 28 | 0 → 0 | 0 → 0 |
| Normal | Ratio | 34 → 73 | 26 → 20 | 0 → 0 | 0 → 0 |
| Normal | Guard | 20 → 73 | 23 → 20 | 0 → 0 | 0 → 0 |
| Dim | Fine | 17 → 26 | 30 → 33 | 19 → 0 | 13 → 0 |
| Dim | Ratio | 8 → 14 | 29 → 29 | 23 → 0 | 12 → 1 |
| Dim | Guard | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Lower contrast | Fine | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Lower contrast | Ratio | 24 → 63 | 20 → 12 | 0 → 0 | 0 → 0 |
| Lower contrast | Guard | 13 → 63 | 17 → 12 | 0 → 0 | 0 → 0 |

In normal light the finer absolute test gained 41 complete stationary
holds and lost six. At −8 it prevented 27 wrong renewals but introduced
15 others. In dim light it made more errors on slow departures even
though the total wrong samples fell from 98 to 58. The guard abstained
on every dim trial. The fine rule abstained on every lower-contrast
trial. At +8 the target stayed within tolerance and the normal-light
fine rule improved from 71 to 96 full holds.

Keep the original fixture and guest schedule. These results justify
testing finer chart detail in the simulator, without establishing a
safe rescan decision, natural-image reliability or an on-body gain.
The two synthetic bands have no verified X-H1 equivalent. Validation
CSV SHA-256 on the same Mac and Python environment was
`e1dbb131144e1081930cdf9030657fbff5391b23dabd2b2f82bb63b28eecb18d`.

## Centering the AF-C approach

The Gaussian fixture's log contrast is quadratic in lens position.
Compare a log fit with the original interpolation on the same checked
inputs. Reject scans whose implied peak amplitudes differ by more
than 10% under the eight-pixel calibration. Require at least four
samples. Keep the same freshness, confidence and displacement limits.
The disc and reversal controls must keep the guest position. The
only two eligible archived requests have identical contrast samples.

- Keep every subsequent drive, including the 2048 rescan. Report
  the 32-frame scores on each archived trajectory. Separately let
  the moving target resume by ±8 or ±48 per period at the last
  approach request. Score the three settled samples ending with
  the next contrast frame. Neither estimator can see that motion.
- Check 1,000 paired synthetic targets per condition (seeds
  225000–225999). Sample integer centers uniformly from 1200 through
  1800 on the same four positions. Use no noise or independent 1%
  and 5% relative Gaussian score noise. Include ±10% blur width
  changes and disc blur at 1%. Report accepted estimates, misses
  outside ±32 and mean absolute error. Count abstentions at the
  recorded fallback of 1278. This is a fixed comparator, with no
  claim about the guest's answer on changed scenes.
- For the separate stationary interval test, reuse the four-pixel
  fine rule with the same seven samples and noise model on paired
  seeds 226000–226099. Use the two verified ARM positions. Start
  motion at the first observation. Count true sharp opportunities,
  retained sharp samples and false renewals per out-of-tolerance
  opportunity for both directions, stops and dim light. Centering
  changes how long a moving subject stays in range. Distinguish
  this effect from improvements to motion detection.

### Centering results

Run `.venv/bin/python -m tools.check_xh1_center` for the
[paired output](../evidence/xh1-af-center.txt). The
[ARM log fit](embedded-runtime.md#gaussian-peak-on-arm) chose 1408
instead of 1434 on move and occluded. These runs share a scan.
The guest originally requested 1278. Keeping all later drives, mean
absolute error over 32 frames changed from 436.03 (guest) to
437.25 (original fit) or 432.44 (log fit). Both fits yielded three
sharp frames followed by the same rescan and final error of 640.
Fixed and reverse stayed unchanged.

When motion resumed at the approach request, the log fit got one
of three settled frames within tolerance in either slow direction.
The original fit got zero at −8 and all three at +8. Neither got
any at ±48. The original offset happened to anticipate positive
motion. Centering alone does not predict travel.

In 1,000 synthetic scans per condition, noise-free Gaussian mean
error fell from 185.054 to 182.915 but misses increased from 541
to 553. The displacement limit rejects some accurate estimates.
At 5% relative score noise, mean error rose from 199.19 to 210.425.
With either 10% blur scale change or disc blur, the log fit rejected
every proposal. Fallback at 1278 missed 882 targets in each case.

For renewed motion after arrival, the following counts use the
separate seven-sample stationary experiment. Each row pools 100
paired sequences. A retained sample passed the fine rule while
within tolerance. The wrong column counts accepted samples outside
tolerance. Denominators count all opportunities, including after
the observer stopped. The two arms see different optical errors.

| Scene and motion | Original retained | Centered retained | Original wrong | Centered wrong |
|---|---:|---:|---:|---:|
| Normal, still | 646/700 | 700/700 | — | — |
| Normal, −8 | 95/100 | 438/500 | 28/600 | 1/200 |
| Normal, +8 | 665/700 | 438/500 | — | 1/200 |
| Dim, still | 253/700 | 340/700 | — | — |
| Dim, −8 | 59/100 | 234/500 | 63/600 | 24/200 |
| Dim, +8 | 287/700 | 234/500 | — | 24/200 |

The centered lens has equal error magnitudes in opposite directions
and shares noise draws, so the two centered results are duplicates.
In dim light at ±48 it also renewed incorrectly on 16 of 600
opportunities per direction, up from zero. Keep the log fit opt-in
for calibrated virtual scans only. No change to guest control or
real-camera behavior was tested.

### Spatial noise and AF-C holds

Use the [public ISO 800 X-H1 RAF](../evidence/hardware.json) numbered
2538. Work from the uncompressed mosaic, excluding the margins. Divide
the 6000 × 4000 area starting at (16, 16) into complete 384 × 288
rectangles, numbered from zero in row order. Select smooth areas using
phase (1, 1) of the repeating 6 × 6 pattern. Subtract a plane and
divide by residual RMS. Require absolute mean products below 0.1 at
one phase step horizontally and vertically and no absolute residual
above five RMS. Exclude rectangles with any native sample outside
(0, 16000). This selects six bright regions. Detrend and normalize
each of the 36 phases separately, then restore the original layout.
Texture, gradients and processing can remain in these spatial residuals.

Use the 108 nonoverlapping horizontal pairs of 64 × 48 crops, one
starting pair per seed from 227000 through 227107. Compare intact
residuals with independent pixel permutations within each crop. Either
repeat the pair or draw six more without replacement. Reuse the same
phases and draw order across tests. Both time models are hypothetical.
Apply the existing chart's signal-dependent scales in normal and dim
light. Add no synthetic column offsets. Neither these scales nor the
chart's pixel spacing are measured AF properties.

Replay the centered approach from the preceding experiment. Compare
the four-pixel fine rule on the first crop alone against averaging
simultaneous fine scores from both crops. Require both scores for
the average. Test a stationary subject and departures by 8 or 48
per period after observation one. In a separate depth control the
neighbor stays sharp as the subject departs. Stop at the first failed
check. Count full stationary holds, retained sharp observations and
incorrect renewals outside ±32, including all opportunities in the
denominators. Reject pooling as a default on any increase in false
renewals. No guest request changes or inference of X-H1 AF latency.

### Spatial noise results

**Keep the single region in this experiment.** The wider measurement
sometimes prolonged a stationary hold, but a sharp neighbor could hide
a moving subject. Even when both crops represented the same depth, the
average increased false renewals on some dim trials. The firmware and
the recorded lens schedule were unchanged.

Each entry in the last two columns reads **single crop / two crops at
subject depth / subject plus sharp neighbor**. A full stationary hold
passed all seven checks. At +8 the target was outside tolerance for two
observations per sequence. At +48 it was outside for six.

| Spatial pattern | Light | Full holds out of 108, single / two | Wrong at +8 out of 216 | Wrong at +48 out of 648 |
|---|---|---:|---:|---:|
| Fixed | Normal | 108 / 108 | 3 / 3 / 141 | 0 / 0 / 45 |
| Changing | Normal | 108 / 108 | 2 / 1 / 136 | 0 / 0 / 34 |
| Fixed | Dim | 77 / 78 | 73 / 78 / 121 | 27 / 28 / 56 |
| Changing | Dim | 10 / 14 | 2 / 10 / 18 | 20 / 19 / 38 |

Low error counts can reflect an early exit. With changing patterns in
dim light at +8, the single crop retained only 182 of 540 sharp samples.
Two same-depth crops retained 196. In normal light the sharp neighbor
still caused 132 wrong renewals at +8 after shuffling the changing
residuals, compared with two for a single crop. The [full comparison](../evidence/xh1-af-spatial.csv)
includes both time models and all shuffled controls. The columns
`kept` and `wrong` count accepted observations within and outside
tolerance. The `full` column counts uninterrupted holds, including
incorrect ones for moving subjects.

The source is one bright scene at ISO 800 reporting firmware 1.01.
[ExifTool documents the RAF strip fields](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/FujiFilm.pm#L1514-L1546).
The rightmost 128 stored columns were zero. They cannot supply a
dark-frame measurement. The 108 starting pairs reuse six regions of
one exposure. They do not represent independent camera trials.
The large gap between repeating and changing patterns makes temporal
noise a priority for future calibration. No hardware gain is established.

With a local copy of [sample 2538](../evidence/hardware.json), run

```sh
.venv/bin/python -m tools.check_xh1_spatial artifacts/xh1-samples/2538.RAF
```

The command checks the file hash before interpreting its fixed layout.
The protocol is in `d36d04c`. On Darwin 27.2.0 arm64 with Python 3.13.7
and NumPy 2.5.5, two runs produced identical 6,912-row CSVs with SHA-256
`9b68c0eea80e092a97e106fb9e78b9c324f0f69c7639788c8045a1d699eeacab`.
An independent check used separate plane fits, crop indexing and stop
logic with the same chart renderer and measurement function. All 320
rows matched for seeds 227000, 227008, 227044, 227055 and 227107.

### Temporal departure protocol

Keep the centered lens interval, timing, four-pixel chart and single
64 × 48 crop from the [spatial experiment](#spatial-noise-and-af-c-holds).
Keep the absolute test on every reading. Test two additional reasons to
stop, using the first accepted crop and the current one only. Neither
rule may extend a hold, fill a missing reading or access a future frame.

1. Compare fine modulation only if the fine stripes agree in measured
   phase within 0.05 radians and mean brightness within 2% of the
   first. Subtract four phase means independently in each stripe.
   Require correlation of these pixel residuals of at least 0.90.
   Stop on a fall greater than the calibrated drop from zero to
   32 units of defocus (1,877 score units).
2. Apply the same check but allow an extra grayscale level plus three
   estimated standard errors in the modulation amplitude. Use the RMS
   difference of phase residuals times √(2/1536) for one standard error.
   Convert to score units with 110 × 1024 divided by the first fine
   stripe's mean. This is a heuristic for digitization and varying
   noise. Correlation between pixels can invalidate that error estimate.

Development seed 8 with fixed Gaussian noise showed premature stops at
exactly 32 in both light levels for rule one. Freeze both rules before
testing seeds 228000–228107 on the 108 first crops from the previous
study and 229000–229107 on generated Gaussian noise. Test fixed noise,
fresh noise and a mix with 95% of noise power fixed. Keep the same
initial image, phases and subsequent draws across time models. Compare
normal and dim light. These are new simulated sequences sharing the same
public exposure. The 95% mixture is an assumption.

Use seven observations. Check rest, motion by 8 or 48 per period, a
jump to exactly 32 on the second frame, sideways motion by 0.01 fine
radians per period at rest, and a start at 26 moving through focus
by 8 per period. Count lost sharp samples and prevented false renewals
per paired sequence, plus full stationary holds. Require **no lost
sharp samples on any trial** and fewer false renewals to advance a
candidate. Report the number of retained sharp and wrong samples for
each rule, including early exits. Do not change the guest schedule.

### Temporal results

Reject the simple drop test. Across the [paired results](../evidence/xh1-af-temporal.csv)
it lost 528 sharp samples while preventing 120 wrong renewals with the
RAF residuals. The corresponding counts on generated noise were 479
lost and 66 prevented. Even a sideways translation at constant focus
cut short some dim holds.

With the extra margin, the RAF trials retained all 14,354 previously
accepted sharp samples. False renewals fell from 192 to 188. Only
seeds 228038 and 228105 changed, both with fixed residuals in dim
light. Each repeats the same comparison at 48 units of defocus on
the fast and slow trajectories. There are only **two distinct
comparisons** behind this gain. On generated noise the margin
changed nothing across 15,148 retained sharp and 136 wrong samples.
Neither rule gained a single stationary hold. Neither can restore an
early exit. Keep both out of the actuator path.

### Quantization check

The original fixture rounds chart luminance to eight bits and then
rounds again when converting to grayscale. It adds noise to that
image. This ordering represents a noisy preview and may itself obscure
a departure. Test a second renderer using the same scale and variance
law on unrounded grayscale with noise applied before the final rounding.
Keep the original fixture as default. Neither path establishes the real
X-H1 signal chain.

On generated seeds 230000–231023 use fixed noise, normal and dim light
and a centered first sample. The second sample is either at the focus
limit (32), slightly beyond it (40) or farther (48). Pair the phases
and noise between all branches. Count identical full two-frame inputs
at 32 versus 40 and 32 versus 48. Count common accepted pairs separately.
Test the frozen margin against the single-frame reference and report
lost sharp and prevented wrong second readings. Any lost sharp reading
fails the original criterion. Check the previous two apparent gains
against the alternate renderer as well.

### Quantization results

The margin lost valid sharp observations on normal-light seeds 230385,
230644 and 230681 with the original renderer. **Reject it.** Its two
earlier apparent improvements at 48 disappeared when noise preceded
rounding. In the new generated dim trials it prevented just one error
at each distance beyond 32 with the original ordering and none with
the alternative.

For dim light the table counts paired trials out of 1,024 per distance.
An identical pair means the complete second crop matched the crop at
32 byte for byte, with the same centered first frame. The single-crop
rule accepted both readings in the last column's trials.

| Noise applied | Defocus | Single accepted | Identical to 32 | Identical and accepted |
|---|---:|---:|---:|---:|
| After rounding | 32 | 469 | 1024 | 469 |
| After rounding | 40 | 311 | 718 | 253 |
| After rounding | 48 | 135 | 306 | 93 |
| Before rounding | 32 | 540 | 1024 | 540 |
| Before rounding | 40 | 253 | 0 | 0 |
| Before rounding | 48 | 50 | 0 | 0 |

A deterministic observer of just those two images cannot distinguish
identical inputs without losing the paired sharp example. Removing
the collisions still leaves errors. Entry also changed from 727 to
949 trials in dim light. See [all counts](../evidence/xh1-af-rounding.csv).
This is a sensitivity check on the fixture, not a measured property
of the camera.

### Rounding during virtual lens travel

With both noise orderings run the existing closed loop from the initial
forecast through frame 35. Use signal-dependent noise, no synthetic
column component and one eighth of a frame for the tracking exposure.
Compare the local clipping controller and its stable-pair restart
variant on seeds 233000–233099. Test normal and dim scenes with both
Gaussian and disc optics. Pair each stationary run with departures
in both directions. Check identical target positions and paired drives
before departure within each renderer. Compare probes and reversals at
rest, holds across frames 28–35, recovery failures (no three-frame run
within tolerance in that window) and mean error on frames 20–27.
Report changes by ordering, including any reversed method preference.
The renderer affects the entire initial approach. Do not attribute
changes to the restart rule alone.

### Rounding during virtual lens travel results

**Keep the controller unchanged and test both renderers.** Changing
where noise enters the simulation reversed one apparent advantage
of waiting for stable readings. This comparison uses the closed
loop's existing eight-pixel fine stripe. The earlier four-pixel
departure veto is disabled. Only the synthetic signal path changed.

Each row gives counts across 100 dim Gaussian trials per motion.
Probes start from frame 20 when the lens is already within ±32.
Late reversals start from frame 28. Holds require all eight final
frames sharp. The last two columns count failed recoveries after
departure in opposite directions.

| Noise applied | Restart | Probes at rest | Late reversals at rest | Holds at rest | Failures moving − | Failures moving + |
|---|---|---:|---:|---:|---:|---:|
| After rounding | Local | 34 | 36 | 67 | 63 | 64 |
| After rounding | Stable pair | 17 | 21 | 76 | 59 | 70 |
| Before rounding | Local | 3 | 4 | 89 | 63 | 68 |
| Before rounding | Stable pair | 0 | 2 | 91 | 67 | 72 |

For negative motion the stable pair recovered seven cases lost by
the local rule and lost three in return with noise after rounding.
With noise before rounding it recovered zero extra cases and lost
four. These are descriptive comparisons. On the dim disc target the
two restart rules produced the same counts and moving noise earlier
increased late reversals at rest from eight to eleven. The
[full results](../evidence/xh1-af-rounding-loop.csv) include normal
light and mean absolute position error over frames 20–27.

Seed 233001 shows how an unnecessary virtual move starts. The dim
Gaussian target stayed at 1408. The two initial approaches ended at
1424 and 1384. To isolate rounding from approach error, the
[regression test](../tests/test_xh1_temporal.py) holds each of those
positions and 1408 itself for frames 24 and 25. For all three positions
the original renderer gave estimated distances of 96 and 80, triggering
a probe. With noise before rounding the estimates were 64 and 48,
and the lens stayed put. No physical camera or guest AF gain follows
from changing the renderer.

### Reproducing the temporal and rounding checks

From the repository root, with a local copy of the public RAF, run

```sh
.venv/bin/python -m tools.check_xh1_temporal
.venv/bin/python -m tools.check_xh1_temporal --sample artifacts/xh1-samples/2538.RAF
.venv/bin/python -m tools.check_xh1_rounding
.venv/bin/python -m tools.check_xh1_rounding --sample artifacts/xh1-samples/2538.RAF
.venv/bin/python -m tools.check_xh1_rounding_loop
```

Each command prints trial rows. The evidence tables sum counts
within each condition and average `active_mae`. Temporal columns
carry the rule name followed by the count from the spatial protocol.
For rounding, `same_accepted` counts rows with both `same_as_edge`
and `single`. All five outputs repeated byte for byte on Darwin
27.2.0 arm64, Python 3.13.7 and NumPy 2.5.5. Independent checks
matched 1,296 temporal rows using separate phase fits, harmonic
comparisons and stopping logic with the same chart and measurement
code. All 48 lens summary rows matched the 4,800 trial records.

### X-H1 spatial variance protocol

The first spatial experiment kept the shape of the residuals but
assigned their amplitude. Now estimate a scale from the uncompressed
ISO 800 [public sample 2538](../evidence/hardware.json). The image
reports firmware 1.01. The check is exploratory. Previous work used
other areas of this same photograph and an independent review
considered tile screens across the whole file.

* Subtract the recorded black level of 1023 in floating point. Use
  complete 48 × 48 tiles in the same active area as before. Assign
  alternate 8 × 8 groups of tiles to fit and check by checkerboard
  parity. Keep all measurements of one tile together.
* Reject zero and near-clipped values (at least 16000 before subtraction).
  Separate the 36 repeating phases. Fit planes to the 18 phases with
  even column offset. Require pooled residual RMS at most 28% of their
  mean signal and absolute horizontal and vertical lag products at
  most 10% of residual power at a six-pixel step. These thresholds
  were chosen after a pilot on the fit partition.
* Use the odd columns for measurement. For each disjoint 2 × 2 block
  within a phase, compute half the difference of the two diagonal
  sums. Its coefficients cancel a plane and have unit squared norm.
  Average the squared contrasts within each tile. Estimate a common
  variance to signal ratio by the median tile ratio on the fit side.
  Compare against vertical and horizontal second differences scaled
  by 1/√6 and repeat the check with screen and measurement phases
  exchanged. Report counts and median relative RMS error by signal
  band, including sparse or missing bands. Use this scale in a
  sensitivity test only if median absolute relative RMS error stays
  below 15% in each check band with at least 20 tiles, for both
  phase assignments. Keep the original fit fixed.
* Assume a linear conversion from the entire 14-bit interval above
  black to 0–255 for one simulator run and four times that conversion
  gain for another. Add independent Gaussian noise before rounding.
  Neither conversion, the independence assumption nor the choice of
  grayscale is verified for camera AF. Test both against the previous
  signal-dependent stress setting with noise before rounding, using
  the same lens replay and scores as the rounding comparison. Use
  new paired seeds 234000–234099. Check both directions, stationary
  targets and both optical models. Do not replace the stress setting.

### X-H1 spatial variance results

The median variance per unit of signal above black was 2.066766
on 747 fit tiles, 2.061545 on 738 other tiles and 2.059610 on 773
tiles when screening opposite phases on the check side. These are
spatial statistics of one file. They can include image detail.
The [band table](../evidence/xh1-iso800-variance.csv) groups tiles by
mean signal above black in raw digital numbers (DN). Each band ends
just below twice the indicated lower bound. The middle three columns
are median variance to signal ratios from the three contrasts.

The maximum median absolute relative RMS error in bands with at
least 20 check tiles was 8.63%, passing the exploratory threshold.
Across all check tiles the median was 4.81% and the 95th percentile
was **54.53%**. Swapping phases gave 4.68% and 54.72%. Only four
check tiles fell between 1024 and 4095 DN. The model is particularly
uncertain there. Independent indexing and plane fits reproduced all
45 rows. No temporal noise floor or physical AF gain was measured.

The simulator uses gray = k × signal, so projected variance is
2.066766 × k × gray. With k = 255/15360 the standard deviation at
the chart mean is 2.10 gray levels in normal light and 1.05 in dim
light. Multiplying k by four gives 4.19 and 2.10. The dim linear
and normal higher-gain means both correspond to about 1928 DN,
inside the sparse band. The stress control uses 4 and 12. Both
projections use Gaussian draws with no extra column offsets.
No noise reduction is applied to the camera.

The [7,200 simulated trajectories](../evidence/xh1-iso800-loop.csv)
use the same metrics as the rounding check. The table below uses
the local controller in dim light. Stationary holds cover all eight
final frames. Failures count departures without three consecutive
sharp frames in that window. Each count is out of 100.

| Blur | Noise | Holds at rest | Failures moving − | Failures moving + |
|---|---|---:|---:|---:|
| Gaussian | Stress | 86 | 60 | 61 |
| Gaussian | Linear | 100 | 45 | 54 |
| Gaussian | Fourfold gain | 100 | 47 | 54 |
| Disc | Stress | 66 | 61 | 58 |
| Disc | Linear | 100 | 35 | 63 |
| Disc | Fourfold gain | 99 | 36 | 62 |

Lowering simulated noise made stationary results look much better.
It did not fix departures. With disc blur, positive motion failed
more often in both projections. Keep the original stress controls.

```sh
.venv/bin/python -m tools.check_xh1_variance artifacts/xh1-samples/2538.RAF
.venv/bin/python -m tools.check_xh1_rounding_loop --iso800
```

The lens command uses the frozen coefficient and needs no sample.
The raw CSV on Darwin 27.2.0 arm64 with Python 3.13.7 and NumPy 2.5.5
had SHA-256 `bb510abd121e714118be3405182371f40a20cc7e4bc70b67c7c66a9da39713f6`.

### Updating a capped return after departure

In the dim disc simulation with the linear projection and seed
234000, the positive departure reached 1792 by frame 29. After
an exploratory step to 1248 the controller had estimated 1672
and moved the maximum 256 towards it. At 1504 the new distance
was 288. The earlier estimate differed by more than 32, so the
controller started a new search instead of finishing that approach.

Test one alternate correction after a capped return. Preserve
the intermediate reachability check, including both initial signs,
the exposure margin, missing-frame behavior and the three-period
expiry. When a single reachable estimate lies farther in the same
direction than the prior estimate by more than 32, use the measured
remaining distance up to the existing cap. Do not chain corrections
or use the target trajectory in the controller. Keep the old behavior
when the estimates agree or the new reading is ambiguous.

Compare with the unchanged local controller. Use one-eighth-period
exposures, Gaussian and disc optics, both light levels and both
directions. Run the stress profile with noise before rounding,
both ISO 800 projections and the older column-offset stress control.
Use seeds 236000–236019 for development and 237000–237099 for
validation. Include rest, departure, renewed motion after a turn
and a flat signal. Check the pre-departure paths, new correction
directions at launch, stationary holds, recovery failures, late
reversals and active error. Reject as a default on any additional
wrong-way correction, new drive on flat input, lost stationary hold
or increase in failures in a motion, light and noise group with
both optics and directions pooled. Report direction-specific
regressions separately.

### Updating a capped return results

**Reject an unconditional extension.** The
[validation comparison](../evidence/xh1-af-extend.csv) contains
9,600 paired paths. Each moving row below pools both directions
across four noise assumptions, two light levels, two optical models
and 100 common seeds. Multiple variations of the same seed are
correlated. Recovery needs three consecutive sharp samples in frames
28–35. A complete hold needs all eight.

| Motion | Extensions | Failures before → after | Gained / lost | Late reversals before → after |
|---|---:|---:|---:|---:|
| Departure | 400 | 1745 → 1351 | 394 / 0 | 3984 → 3228 |
| Renewed motion | 51 | 822 → 830 | 12 / 20 | 2865 → 2829 |

The correction launched in the right direction in all 451 cases.
Only one departure launch and 15 renewed-motion launches occurred
while the target was moving. The other departures had already
stopped or reached a boundary. Thirteen of the 20 lost recoveries
involved a moving launch. Two paths on seed 237038 acquired a later
wrong-way return. Two complete holds were lost on renewed motion.
No stationary or flat path changed. In the flat control the shared
initial approach precedes the flat tracking images.

For seed 234000 the virtual lens moved from 1504 to 1760 at the
existing cap, ending exactly 32 units from 1792. The old sequence
ended 192 away. Conversely, on resumed motion with seed 237080, disc
blur, normal light and linear noise, the target began moving between
the image at frame 22 and the command at 22.2. Correct direction at
launch did not ensure recovery. The experiment uses only host
simulation, with no change to X-H1 guest commands.

### Requiring a prior hold

Limit the optional extension to probes preceded by at least three
consecutive settled readings at the same lens position within 32
estimated units. Require the last such reading within four periods
of the probe. No missing or unusable observation may bridge the
confirmation run. Keep all previous direction, freshness, distance
and single-correction constraints. No scene labels or future samples
enter the decision.

Use the same profiles and criteria with validation seeds
238000–238099. Add a reversal after a stationary start. Move at
the existing seeded speed for four periods from departure, then
reverse at the same speed until frame 28. Stop at frame 28 even
if the reversal has not yet occurred. Compare against the same
controller with no extension. Count moving launches separately
from launches after the target stopped. Report regressions and
keep both options experimental pending independent calibration.

### Prior hold results

With a [recent hold required](../evidence/xh1-af-extend-hold.csv),
the 3,200 paired departures gained 197 recoveries and lost zero.
Failures fell from 1,589 to 1,392. Negative motion gained 56 and
positive motion gained 141. Late reversals fell from 3,815 to 3,433.
The 197 corrections came from only 19 of 100 seeds. All launched
after motion stopped or reached the scene boundary. The active
error on frames 20–27 and the 149 complete departure holds did
not change. No additional drives occurred on stationary, flat,
renewed-motion or four-period reversal controls. Those controls
do not establish that a new correction would tolerate a later turn.

### A second departure during recovery

On the same 238000–238099 seeds, add a paired branch that turns
back just after frame 28. Use the original sampled speed in the
opposite direction for three periods and then stop. Keep the same
target through frame 28, the same image noise and timing, and both
controllers. Confirm identical paths to the parent through that
exposure and check each launch against the changed target. Report
the original recovery criterion, final three sharp frames, absolute
error at frame 35, late reversals and new wrong-way moves. This is
a stress control on known seeds. Reject promotion on any new wrong
correction or additional recovery failures in a light/noise group.

### Late reversal results

**Keep the existing local controller.** A recent hold helped when
the target stayed still but failed the [late reversal check](../evidence/xh1-af-extend-late.csv).
The 3,200 paired runs lost 44 recoveries and gained none. These
losses came from six seeds in seven of eight light and noise groups.
Negative motion lost 14 and positive motion lost 30.

| Metric | Local | Extension after hold |
|---|---:|---:|
| Failed recovery, frames 28–35 | 1695 | 1739 |
| Final three frames all within tolerance | 1438 | 1394 |
| Late reversals | 4077 | 3983 |
| Mean absolute error at frame 35 | 32.76 | 31.42 |

An independent check of all 149 extensions found three qualifying
readings in every case. The age limit applies at the probe decision,
0.2 periods before launch. All 149 corrections pointed toward the
target at launch. Of those, 116 launched in motion and 33 at rest.
All 44 losses came from moving launches. In 13 cases the error at
arrival exceeded the error of staying at the launch position.

For seed 238024, negative departure, Gaussian blur, normal light and
the linear projection, both branches place the target near 1048 at
frame 28. The guarded correction starts at 28.2, taking the lens
from about 1310 to 1054. The stationary branch recovers. With a
late reversal the target is already near 1202 by frame 31. The
corrected lens finishes only four units away but misses the third
consecutive sharp frame. The local controller finishes twelve units
away and retains all three. This [regression test](../tests/test_xh1_extend.py)
is a reason to check sustained recovery even when final error improves.

### Replaying capped returns

Run with NumPy from the project root. No camera, RAF or firmware
input is needed. The three commands print the aggregate tables for
unconditional, prior-hold and late-reversal comparisons respectively.
Append `--raw` for paired trials. The `extend_` columns always
refer to the candidate named by the command. A return is a drive
after a probe. A finish is a subsequent correction after a capped
return. The `wrong_` counts check direction at launch. The
`active_mae` column covers frames 20–27, `final_mae` covers frame 35,
and `final_three` counts successful runs across frames 33–35.

```sh
.venv/bin/python -m tools.check_xh1_extend --validation
.venv/bin/python -m tools.check_xh1_extend --validation --after-hold
.venv/bin/python -m tools.check_xh1_extend --validation --late
```

On Darwin 27.2.0 arm64 with Python 3.13.7 and NumPy 2.5.5,
separate runs of the three summaries matched aggregation of all
25,600 paired raw rows. The raw SHA-256 values in order were

```text
d61916996adf84c4539acee397e8e8be8b17e104342f94bad8ee5d2b57f8dc31
34ee1c224625625c37e4aaa369b0fad4209f50ba1d1ecda7d590eab5ea43cccb
67430e92d50627f8a5e6a8e6ee14944c2b6c1bd9458a93a44a48b1a89bc577b0
```

### Rechecking focus after a virtual extension

All 44 losses in the previous fixed reversal test had a delivered
frame with only one plausible direction at the first settled exposure.
The original controller waited for another reading. For example, in
238024 the drive launched at 28.2 and settled at 30.137. Frame 31
supported reversing by 144 units. Acting at 31.2 instead of 32.2
restored three sharp frames. The controller sees no target coordinates.

Allow one earlier reverse only after a prior-hold extension and only on
the first exposure entirely after settling at the expected endpoint.
Require a single possible direction opposite the preceding drive.
Distances above 160 already trigger an immediate drive. Missing feedback
expires the opportunity. Leave all other restart rules alone.

On the same development seeds, allowing just measurement uncertainty
plus movement over exposure and delivery gained 46 recoveries and
lost 21 against the prior-hold rule. All 21 losses involved reacting
to a still-moving target at frame 30. Reserve one additional period
at the assumed maximum target speed of 64 units per period. This
restored 43 of the 44 original losses with no new losses against
prior hold. The remaining miss on 238063 involved a fresh probe
after two estimated errors of 40 even though the actual error was
under 7. With the reverse motion lasting a random 2–5 periods,
the revised rule gained 37 and lost 11 against the local controller.
These are development observations, all on seeds 238000–238099.

Freeze this second rule for seeds 239000–239099. Compare the local
controller, prior hold and the settled recheck on identical inputs.
Use the previous controls and fixed reversals plus the variable
duration drawn independently from stream 9. Check identical paths
before the first changed drive and score wrong directions at launch.
Keep the 28–35 recovery window and report the final three frames
separately, since motion can now last until frame 33. Count gains
and losses against both baselines. Keep the candidate experimental
if any wrong extra drive or lost recovery occurs. These tests use
archived scan timing and simulated optics only.

### Settled recheck results

**Keep the local controller as default.** On 239000–239099 the
recheck improved all three totals, but lost 16 previously successful
variable reversals. Each row has 3,200 trials sharing 100 seeds
across noise, lens model, lighting and direction. A recovery requires
three consecutive frames within 32 units during frames 28–35.

| Failed recoveries | Local | Prior hold | Recheck | Gained vs local | Lost vs local |
|---|---:|---:|---:|---:|---:|
| [Stopped departure](../evidence/xh1-af-recheck.csv) | 1744 | 1488 | 1488 | 256 | 0 |
| [Three-period reversal](../evidence/xh1-af-recheck-late.csv) | 1921 | 1922 | 1879 | 42 | 0 |
| Variable reversal | 1990 | 2006 | 1982 | 24 | 16 |

The recheck gained 43 fixed and 24 variable recoveries against prior
hold without losing any. All 93 earlier reverse launches and all 568
extensions pointed toward the simulated subject. The fixed reversal
ended with three sharp frames in 1,242 trials versus 1,200 locally,
but mean final error increased from 38.43 to 38.78. For variable
reversals those counts were 1,013 versus 1,005 and mean error rose
from 40.81 to 40.86. Still, flat, resumed motion and early turnback
controls were unchanged. This does not establish guest AF-C lock.

All 16 variable losses involved two seeds and no earlier reverse.
After extending at 29.2 the first settled observation was ambiguous
on 239019 and unavailable on 239069. The preceding two images
already suggested a turn. Restricting the extension to positions
with a single plausible sign at 116.8 units of defocus would have
excluded all 16 but also 152 of the 256 departure gains.

Run at 96dcd54 on Darwin 27.2.0 arm64, Python 3.13.7 and NumPy
2.5.5. Both summaries matched independent aggregation of the raw
rows. Append `--raw` to reproduce the raw SHA-256 values in order.

```sh
.venv/bin/python -m tools.check_xh1_extend --validation --recheck
.venv/bin/python -m tools.check_xh1_extend --validation --recheck --late
```

```text
5610df67109df998c63fda5853cb1ca85bf81b098851ce4a9cf1f613e23d99b9
bbce92a119e27125b8b04c7b0f27601a9992d645daa413af3fae83c519848b73
```

### Withholding an extension when the target retreats

Test a veto on fresh seeds 240000–240099 using the same controls
and recovery criteria. If the immediately preceding in-flight
estimate has one feasible target and the new estimate has retreated
by at least 16 units (one calibration interval), withhold the extension.
Use the ordinary local fallback. This threshold is experimental.
On the 239000 development replay this would have skipped all 16
losses, 29 fixed gains and 12 variable gains, while preserving all
256 departure gains. Compare to local and recheck. Report paired
losses, retained gains, wrong directions and any control changes.

### Retreat results

**Leave both changes opt-in.** On 240000–240099 the rule recovered
319 more cases than the local controller without losing a successful
case. The simpler recheck recovered 17 more than the veto on these
same trials. The extra recheck losses seen on the previous set did
not recur here. The reversal gains against local came from just one
seed on fixed turns and two seeds on variable turns.

| Failed recoveries out of 3,200 | Local | Recheck | Recheck with veto | Gained vs local | Lost vs recheck |
|---|---:|---:|---:|---:|---:|
| [Stopped departure](../evidence/xh1-af-retreat.csv) | 1662 | 1382 | 1382 | 280 | 0 |
| [Three-period reversal](../evidence/xh1-af-retreat-late.csv) | 1764 | 1744 | 1750 | 14 | 6 |
| Variable reversal | 2024 | 1988 | 1999 | 25 | 11 |

An independent replay of all 124 vetoes found that the target
had turned in every case. Each decision at frame 29 used a unique
estimate from frame 28 and restored the local trajectory. The same
eight seeds produced the vetoes in both reversal groups. A real
change of direction alone was insufficient reason to skip a move.
Both variants still failed more than half the reversal trials.

The 504 extensions and 71 early reverse drives remaining with the
veto all pointed toward the simulated target at launch. Each
reversal group still had 298 drives in the wrong direction on the
return from a probe. Stopped departures took 9,090 moves
versus 9,403 locally, with one more probe while already close.
Neither variant changed the 9,600 stationary, flat, resumed motion
and early turnback controls. The 19,200 trials reuse 100 seeds.
These are simulated lens outcomes. There is no measured gain over
stock X-H1 autofocus or validated deployment path.

Run at eed2e2c with the same environment as the settled recheck.
Separate summaries matched aggregation of all raw rows. Add
`--raw` to reproduce these SHA-256 values in order.

```sh
.venv/bin/python -m tools.check_xh1_extend --validation --retreat
.venv/bin/python -m tools.check_xh1_extend --validation --retreat --late
```

```text
82ed2b1997cba3e475738cbe91c97bdee63a72b337eee56524a38fb2813b4be5
fe215027f8c18118d99d7bf0779a6acf43022ec8926607ab6ed2bf176b7e48ed
```

### Choosing the return direction after a virtual probe

Of 298 wrong local returns on the fixed reversal trials above,
297 reversed the probe. Both directions fit the latest image in all
298 cases. The closest match to the previous target can be the wrong
choice when the subject continues to move in the probe direction.

Test three alternatives against the same local guard. Use only
consecutive warnings at the same position. If unsigned distance grew
by 32–96, project the subject along the probe direction at that
growth rate capped at 64 units per period. A change requires two
possible targets, a baseline move back, and a unique match within
32 units of the projected location on the far side. Limit changes
to measured distances no greater than 160 and above the existing
noise floor plus maximum subject travel during exposure and delivery.
A missed settled poll expires this estimate. Keep the original probe
return logic available as fallback.

- Trend changes only the sign of a settled return.
- Corroborated also requires the first in-flight image to agree with
  the projection at the mean lens position during its exposure.
- Probe lead uses that same check and aims ahead with the existing
  triangular travel model, estimating speed from the probe launch
  and settled images. Keep the 256-unit travel cap.

On development seeds 240000–240019, the trend alone launched five
wrong redirects in 640 stopped departures and 17 in 640 early turns.
The moving check removed these wrong redirects. On 240000 with
negative departure, Gaussian optics, normal light and noise added
before rounding, unsigned readings were 40, 120, 80 and 80.
The first two were at the same position and the third was during
the probe. At 24.2 the local rule moved +80. With corroboration it
moved −80. Aiming ahead moved about −181 and recovered on departure
but overshot on an early turn. See the [paired test](../tests/test_xh1_probe_trend.py).

Freeze these rules for 241000–241099. Repeat all seven modes with
the same two blur models, four noise profiles and two light levels
at exposures of 0.125 and 0.5 periods. Compare paired three-frame
recoveries on 28–35, complete holds, sharp final triples, errors,
travel and wrong directions. Count separately how many redirected
moves finish travel by frame 35 and how many end farther from the
subject than remaining at the launch position would have. Reject
promotion for any additional wrong redirect, paired loss of recovery
or hold, or new flat-control move. Do not infer real lens performance
or firmware behavior from these host simulations.

### Probe trend results

Each exposure has 19,200 paired host simulations. Counts below
include all modes. The independent units are the 100 seeds shared
across motion branches and renderers. A wrong return points away
from the target at launch after a probe. A redirect changes the
original return direction. Gains and losses compare three-frame
recovery during frames 28–35 against the local guard.

| Exposure and method | Wrong returns | Wrong redirects / redirects | Farther at arrival | Recoveries gained | Lost |
|---|---:|---:|---:|---:|---:|
| [Short](../evidence/xh1-af-probe-trend.csv) local | 1000 | — | — | — | — |
| Trend | 755 | 90 / 425 | 196 | 128 | 64 |
| Corroborated | 713 | 10 / 307 | 112 | 125 | 15 |
| Probe lead | 713 | 10 / 308 | 180 | 113 | 58 |
| [Long](../evidence/xh1-af-probe-trend-long.csv) local | 1263 | — | — | — | — |
| Trend | 1120 | 127 / 393 | 163 | 93 | 62 |
| Corroborated | 1110 | 83 / 315 | 119 | 76 | 35 |
| Probe lead | 1109 | 83 / 315 | 149 | 140 | 42 |

**Keep the default.** The moving check reduced wrong launches but
lost recoveries on variable turns. The longer exposure spans part
of settling at the second poll. The first fully settled reading
arrives one period later. Leading the target helped on some stops
but made all 37 redirected short-exposure early turns end farther
away than staying at the launch position. Every redirected move
completed travel by frame 35. All methods preserved complete holds
and all flat controls produced zero drives.

For seed 241047, negative direction, disc optics, normal light and
noise before rounding, the short-exposure estimates grew from 64
to 104 before the probe. At frame 28 the moving image supported
continued motion. At frame 29 the lens was at 1248 and either
1192 or 1304 could explain the remaining blur. The prediction
favored 1192. The subject had reversed and was near 1314 at launch.
This seed accounted for all ten wrong corroborated redirects at
short exposure. Eight seeds contributed at long exposure.

Raw results at 90e89f8 used Darwin 27.2.0 arm64, Python 3.13.7
and NumPy 2.5.5. Independent aggregation checked all 153,600 rows,
paired flags and unchanged active errors across branches through
frame 27. After tightening expiry for callers that omit a poll
entirely, both summaries matched all numerical fields. The replay
already supplied an empty observation on drops. In the tables,
`active_mae` covers 20–27 and `rest_mae` covers 28–35, which can
include reversal motion. Travel and errors are means. Other metrics
are counts. Append `--raw` to reproduce the raw SHA-256 values.

```sh
.venv/bin/python -m tools.check_xh1_probe_trend --validation
.venv/bin/python -m tools.check_xh1_probe_trend --validation --duration .5
```

```text
0e421630da31acc988835ca4df3f5ed609cb6d14bd638d6622c8993c9143eec3
d0ec78732e350be8452e1d65e16d00a4b4b0af42f469d76df2e300c20014f8a1
```

### Checking both parts of the probe

On the previous trials, ask whether the original closest-match
rule also supports the forecast from the trigger to the moving
reading, then from that reading to the settled image. Require the
same unique choice with the existing 32-unit separation each time.
Only 153 of 307 short redirects passed both tests. They included
50 gains, zero losses and zero wrong launches. No long redirects
passed. Test the combined rule against local and corroborated on
fresh seeds 242000–242099 with the same modes, exposures, metrics
and rejection criteria. Leave the fallback unchanged.

### Checking both parts of the probe results

**The extra check improved initial direction but failed the sustained
focus test.** Keep the local guard. On seeds 242000–242099, all 183
redirects passed the independent launch-direction replay. They
accounted for 183 trials with fewer wrong returns. Later decisions
brought the reduction to 190 wrong returns overall. In 49 cases the
redirect ended farther from the subject than holding still. The
longer exposure produced no qualifying redirects.

| Exposure and method | Wrong returns | Wrong redirects / redirects | Gained | Lost | Complete holds lost | Late reversals |
|---|---:|---:|---:|---:|---:|---:|
| [Short](../evidence/xh1-af-probe-matched-short.csv) local | 1102 | — | — | — | — | 18484 |
| Corroborated | 737 | 14 / 386 | 86 | 57 | 13 | 18712 |
| Both matches | 912 | 0 / 183 | 42 | 13 | 11 | 18595 |
| [Long](../evidence/xh1-af-probe-matched-long.csv) local | 1374 | — | — | — | — | 17002 |
| Corroborated | 987 | 67 / 514 | 169 | 15 | 0 | 17008 |
| Both matches | 1374 | 0 / 0 | 0 | 0 | 0 | 17002 |

Each comparison used 19,200 paired simulations with the same 100
seeds across both exposures. An exploratory paired bootstrap
resampled whole seeds 10,000 times using NumPy default_rng(243000).
For both matches at short exposure, the 95% percentile interval for
avoided wrong returns was 53 to 364. Net recoveries improved by 29,
with an interval from −16 to 78. All 11 lost complete holds came
from early turns on one seed. Neither exposure produced flat-scene
drives. These results do not show a reliable gain in sustained focus.

In [the regression case](../tests/test_xh1_probe_trend.py), positive
variable return 242052, Gaussian optics, normal light and noise
before rounding, the probe ends near 1566. At 25.2 the new rule
chooses +72 instead of −72. It reduces error on arrival. The target
subsequently reverses at frame 28 and ends near 1563. The local
controller stays near 1590 over the final three frames. The changed
path reaches 1694, then starts another probe at 34.2. It ends near
1585 but misses sustained recovery. This seed accounts for 12 of
the 13 lost recoveries. Check the timing and direction of the
**next probe** after a successful return before increasing the lead.

Run at edc5bca in the same environment. All 672 aggregate rows were
checked against the paired logs. Append `--raw` to reproduce the
raw SHA-256 values in order.

```sh
.venv/bin/python -m tools.check_xh1_probe_trend --validation --matched
.venv/bin/python -m tools.check_xh1_probe_trend --validation --matched --duration .5
```

```text
d10bead30d2e8fee1e7257529586d38204ff939342de52038715376414e6426b
9748a974129f46712f9421a7af0fa6c475114a3671d681176a6003e13927144a
```

### The next probe after a redirected return

Replayed the 183 changed short-exposure trials from 242000–242099.
All 12 variable-turn losses on 242052 started the next probe at
28.2 toward the center and away from the target. The stationary
and turning paths still had identical observations at that point.
On the positive Gaussian trial the images at 28, 29 and 30 gave
positions near 1790, 1742 and 1694. The lens was at 1478 when the
controller requested +216. Its first fully settled observation
would be frame 33. At the observed speed of −48 units per period
a +72 move would instead target 1550, near the final position of
1563. The same evidence also occurs on a shorter turn that stops
near 1632. The decision cannot know which case will occur.

On 242064, dim disc optics, negative turn and the higher projected
noise, the lens needed about +123. It probed +160 after two readings
of 120. The next preview dropped and a 32-unit estimate hid the
remaining error of 37. These two examples motivated separate tests.

1. Shorten an uncapped return longer than 160 when three readings
   agree on an approaching subject. Use the trigger, the last image
   before the first fully settled poll, and that settled image.
   Require consistent signs, speeds within 32 units per period of
   each other and average speed from 32 through 64. Project to the
   original drive's first fully settled observation and keep the
   original direction. Retain the normal move on missing evidence
   or a projected distance of 32 or less.
2. On the first two settled polls immediately after a redirected
   return, shorten a new search to the measured distance if both
   estimates agree within 16 units. Keep its original direction.

The combined changes restored all 13 development losses. Compared
with both matches they gained 24 recoveries and lost none in these
183 cases. Probes starting away from the target rose from 101 to
112. Always following the redirect direction and exploratory short
moves of 16, 64 or 80 units also lost recoveries. These trials
inform design only.

Freeze both checks for 244000–244099. Test the original local
controller, both matches, the first change alone on each, then
both changes on top of both matches. Test the two exposure lengths
on all seven motion branches. Count probes separately from returns
and score both at actual launch. Check identical prefixes through
each changed decision. Report sustained recovery, complete holds,
late reversals, newly shortened moves and wrong-way starts. Keep
a candidate experimental if it loses recoveries or holds, adds
wrong-way launches or increases hunting.

### Approaching subject results

**Reject the full projection.** Shortening the return and limiting
the next probe restored all 13 earlier development losses, but the
return change lost more recoveries than it gained on fresh seeds.
In particular, the same trend can precede a stop or continued
motion. A correct direction at launch still allows a poor endpoint.

| Exposure and method | Failures | Wrong probe starts | Wrong returns | Shorter returns | Resized probes | Late reversals |
|---|---:|---:|---:|---:|---:|---:|
| [Short](../evidence/xh1-af-incoming-short.csv) local | 7792 | 12675 | 1248 | 0 | 0 | 18431 |
| Both matches | 7759 | 12621 | 1117 | 0 | 0 | 18513 |
| Local with projection | 7923 | 12780 | 1255 | 559 | 0 | 18384 |
| Both matches with projection | 7884 | 12726 | 1117 | 559 | 0 | 18452 |
| Add the probe limit | 7878 | 12726 | 1117 | 559 | 25 | 18440 |
| [Long](../evidence/xh1-af-incoming-long.csv) local or both matches | 9518 | 11813 | 1523 | 0 | 0 | 16905 |
| All three projection variants | 9569 | 11843 | 1523 | 275 | 0 | 16874 |

Each row represents 19,200 trials per method. Wrong starts include
zero initial error. A probe is an exploratory move. A return is
its first correction. All shortened returns pointed toward the
subject at launch. Relative to both matches alone, the short
projection gained 72 recoveries and lost 197. Of the losses, 91
came on fixed late turns and 83 on variable turns. The long
projection gained 34 and lost 85. No complete holds were lost.
Adding the probe limit to the short projection gained six more
and lost none, but those six shared one seed. It did not trigger
at the long exposure.

Run at 746b54c on Darwin 27.2.0 arm64, Python 3.13.7, NumPy 2.5.5.
Checked all 192,000 raw rows for paired changes, counts and
unchanged paths up to the first modified drive. Append `--raw` to
reproduce the raw SHA-256 values in order.

```sh
.venv/bin/python -m tools.check_xh1_probe_trend --validation --incoming
.venv/bin/python -m tools.check_xh1_probe_trend --validation --incoming --duration .5
```

```text
a250d59ea931e0c03aea87a163f05e5b51856ef7fbc45ff33d2817f1c729ca35
2e2cfb11b6be50d6843dfedae5331050c830cf3bd207a72fea03470b04015aa4
```

### Limiting the projection to half a frame period

On the 244000 development replay, estimating the arrival time or
extrapolating a full period still lost at least 107 short-exposure
recoveries against both matches. Half a period gained 133 and lost
20. At long exposure it gained 21 and lost two. Keep the eligibility
checks, including the original projection's direction and minimum
travel check, but test shortening by just 16–32 units. Compare local
and both matches with and without this reduction on 245000–245099.
Keep the probe limit off. Use the same motion, controls, launch
checks and rejection criteria. Resample whole seeds 10,000 times
using seed 246000 for paired changes in recovery and late reversals.

### Half-period results

The [short exposure](../evidence/xh1-af-half-period-short.csv)
improved with the smaller adjustment, but the
[long exposure](../evidence/xh1-af-half-period-long.csv) did not.
Keep both variants experimental. Counts compare each method
against the local guard on 19,200 paired simulations per exposure.

| Exposure and method | Gained | Lost | Wrong probe starts | Wrong returns | Late reversals |
|---|---:|---:|---:|---:|---:|
| Short local | — | — | 11936 | 1228 | 17456 |
| Both matches | 31 | 13 | 11896 | 1098 | 17483 |
| Local with half period | 122 | 11 | 11948 | 1226 | 17387 |
| Both matches with half period | 153 | 24 | 11908 | 1096 | 17427 |
| Long local or both matches | — | — | 11503 | 1311 | 15959 |
| Either with half period | 2 | 5 | 11504 | 1310 | 15959 |

On the short local path the correction gained 111 net recoveries
(95% paired interval 52 to 179) and avoided 69 late reversals
(27 to 119). It added 12 wrong probe starts and lost two complete
holds. All 515 shortened moves started toward the target. A separate
replay verified all 514 affected trajectories. At long exposure the
net change was −3 recoveries (−8 to 2), with no net change in late
reversals (−3 to 3). All 233 changed paths were replayed.
Intervals use percentiles from the specified resampling of whole
seeds. These figures describe this simulator's motion distribution.

Run at a6ed7bc in the same environment. Summaries were calculated
from 153,600 raw rows. Append `--raw` for the hashes in order.

```sh
.venv/bin/python -m tools.check_xh1_probe_trend --validation --half-period
.venv/bin/python -m tools.check_xh1_probe_trend --validation --half-period --duration .5
```

```text
08d5cd8909dd83c04d00843c38977423a07c299d087e65e3412c6c8f32e100b9
b210ec30f5ded7b9de61ce942770ebf4dff0e483b10bb4b4742f3d117cf8aa41
```

### Clipping during a return

In the short local comparison, all 11 lost recoveries and both lost
holds included clipped readings. For instance, on stationary seed
245056 with dim Gaussian optics and column noise, the lens was at
1392 and the target at 1408. The chart estimated a distance of 96.
The three estimates across the probe supported apparent motion and
shortened a −176 return to −156. The subject never moved.

Use the existing clipping test of at least 16 zeros in a 3,072-byte
crop. Skip half-period adjustment if any of the three images meets
that threshold. Restrict the new rule to the short exposure because
the longer exposure showed no net improvement. Freeze this test
for seeds 247000–247099 against the local controller and the same
half-period adjustment without checking clipping. Keep the motion,
light, noise and rejection criteria. Resample whole seeds 10,000
times using seed 248000.

### Clipping check results

**Leave the default unchanged.** On [19,200 short-exposure trials](../evidence/xh1-af-unclipped.csv)
the clipping check preserved the stationary and flat trajectories,
but two subjects still lost sustained recovery after a late turn.
The table compares each candidate with the local guard.

| Method | Recovery gains | Losses | Wrong probe starts | Wrong returns | Late reversals |
|---|---:|---:|---:|---:|---:|
| Local | — | — | 11957 | 1247 | 17919 |
| Half period | 113 | 13 | 11973 | 1247 | 17880 |
| Require unclipped images | 74 | 2 | 11959 | 1247 | 17890 |

Requiring unclipped images avoided 11 of 13 lost recoveries but
also gave up 39 gains. Compared with local, the net gain was 72
(95% paired interval 32 to 119) and the reduction in late reversals
was 29 (4 to 62). Eleven seeds contributed gains and two contributed
losses. Sixty-seven gains came on fixed late turns and seven on
variable turns. All 361 changed drives pointed toward the subject
at launch. Wrong starts on later probes increased by two. There
were no lost complete holds. The simulated image threshold has no
established equivalent on the camera.

In both [regression cases](../tests/test_xh1_incoming.py), frames
33 and 34 estimated an error of 40. True absolute errors were
about 25 on 247067 and 20 on 247017, within the 32-unit threshold.
Both new searches started at 34.2 and drove away from the subject.
Both subjects were out of tolerance on 35–37 and back within it
from 38 through 43. This cost five periods before the next three
consecutive sharp frames, compared with local.

As a follow-up, extend only the 361 changed paths through frame 43
by setting END in both replay modules as in the regression test.
The original lens and target positions through 35 and moves before 35 matched.
The local guard held all of frames 36–43 in 208 cases, versus 314
with the clipping check. Six holds were lost and 112 gained. The
last three frames were sharp in 324 versus 351 cases, with ten
lost and 37 gained. These are selected paths. Extending the trial
does not erase the original failures or establish a camera gain.

Run at 3a77190 with the preceding environment. A separate summary
run matched the independent aggregation of all 57,600 rows byte
for byte. Replayed all 361 changes and verified delivery, clipping,
timing, direction and recovery. The command below emits the table.
Append `--raw` for SHA-256
`dff91cca8a5241a408f6c6b9e113cf51f378c2e2ef6e03c487d85d70fe380bf2`.

```sh
.venv/bin/python -m tools.check_xh1_probe_trend --validation --unclipped
```

### Checking a restart after a shortened return

On both known losses the four readings admitted every Gaussian chart
sample from 0 to 80. The midpoint was 40. The nearest modulation match
was 48 on all four, so switching to that fit would still have started
both searches. Repeated images can share a column error.

Compare local, the existing unclipped forecast, and two alternatives
only on the first two settled readings after a shortened return.
Require two on-time, unclipped warnings no larger than the unclipped
near-focus calibration floor and a proposed direction probe. Move the
remaining 16–32 units toward the original destination, or as a control
move the same distance in the ordinary probe direction. Treat both as
standalone corrections. Resume normal monitoring immediately after
settling. Expire the opportunity on a missing or strong reading.
Do not broaden the threshold for new departures.

Use fresh seeds 249000–249099 for the same seven motion cases, four
noise profiles, two light levels and both blur models at one eighth
period. Preserve recovery and holds on 28–35. Also measure holds on
36–43 and sharpness on 41–43. Count movements, late reversals,
wrong directions and probes launched within tolerance at their actual
start. Compare gains and losses per episode against the unclipped
forecast, checking departures and active error on 20–27 separately.
Require fewer probes in tolerance without lost recoveries or later
holds, wrong new corrections or poorer tracking. Report how many
distinct seeds actually test the change. This is an offline chart test.

### Short restart results

**Reject both fixed directions.** Finishing the original move reduced
the two known examples to errors of about 3 and 4 by frame 35 and
held through 43. On the fresh replay it pointed away on all 21 uses.
Only six independent seeds triggered a replacement, including 20
variable returns and one fixed late return across their variants.

| Method on those 21 paths | Wrong small moves | Probes | Late reversals | Held 36–43 | Sharp 41–43 |
|---|---:|---:|---:|---:|---:|
| Unclipped | 0 of 0 | 57 | 78 | 15 | 21 |
| Toward center | 6 of 21 | 42 | 69 | 13 | 19 |
| Finish original | 21 of 21 | 57 | 84 | 0 | 21 |

Neither replacement changed active error, recovery on 28–35 or any
departure trial. Both replaced one probe launched in tolerance. The
other 20 probes started outside tolerance. Exchanging a probe for
another wrong move is no improvement. Over all 19,200 trials, the
unclipped forecast gained 87 recoveries and lost seven against local.
It gained 98 full holds on 36–43 and lost nine, yet lost 28 final
triples and gained only nine. Those last two metrics disagree because
brief late recoveries count toward the final triple alone.

Reproduce the four paths at d585e06 on Darwin 27.2 arm64, Python
3.13.7 and NumPy 2.5.5. SHA-256 of the 76,800 data rows with header
is `4f07efccb046abadbde1cb1c0d5c5396094d7639c3ace1b856f1ed7d4b954e2a`.

```sh
.venv/bin/python -m tools.check_xh1_restart_fit --validation
```

### Checking direction during the return

In a follow-up on those 21 paths, the first image during the shortened
drive measured less blur than the remaining travel to its endpoint.
In the two original losses it measured more. Use that difference only
as a sign check, assuming that the subject was initially on the forward
side of the moving lens. A crossing or a later turn can invalidate it.

Keep the two weak warnings and deadlines. Require a delivered,
unclipped, in-flight exposure one period after the shortened drive
decision. Compare its estimated distance to the remaining travel from
the mean exposure position. If the difference exceeds half a calibration
step (8 units), move along the drive for positive differences and
against it for negative ones. Otherwise preserve the probe. Compare
the same 16–32 unit size as before with a fixed 32, the largest move
that keeps an exactly centered stationary subject within tolerance.
Use seeds 251000–251099 with the same windows and criteria.

### Guided restart results

**Keep the default unchanged.** The fixed 32-unit correction passed
the comparison with the unclipped forecast on this sample. It changed
15 of 19,200 paths across just five seeds. All 15 moved opposite the
previous drive. A simple reversal would give the same direction on
those paths. The two earlier examples on 247067 and 247017 required
the opposite choice, continuing the previous drive.

| Method on the 15 changed paths | Probes | Late reversals | Recovered 28–35 | Held 36–43 | Sharp 41–43 |
|---|---:|---:|---:|---:|---:|
| Unclipped | 39 | 42 | 1 | 5 | 15 |
| Guided 16–32 | 30 | 43 | 6 | 9 | 14 |
| Guided 32 | 24 | 32 | 6 | 15 | 15 |

Both guided variants moved toward the subject at launch on all 15.
The fixed step removed two probes launched in tolerance. Its five
recovery gains came from two seeds and its ten later hold gains
from three. No change in active error or the departure control.
The disc floor of 32 excludes these corrections by design.

Against the original local guard the full fixed-step variant gained
87 recoveries and lost six. It gained 76 later holds and lost 20.
It gained 14 final triples and lost 35. The shorter forecast it
builds on still has unresolved losses. These are synthetic results
using archived timing, with no measured X-H1 improvement.

**A crossing can be invisible.** In the [paired counterexample](../tests/test_xh1_restart_fit.py)
on 251082, the final moving image at 31 and both settled images at
33 and 34 are byte-identical for two target paths. The alternate
path moves about 49.2 units between frame 31 and the start of
the next settled exposure at 32.875, within the assumed speed limit.
The subjects finish about 24.6 units on opposite sides of the stop.
The same −32 move leaves errors of 7.4 and 56.6. Further tuning
of the two settled thresholds cannot distinguish this pair. Look
for an independent observation during the gap or a signed measurement
before relying on a direction estimate.

Run at a2c4070 in the preceding environment. Raw CSV SHA-256
`e99051bc4d8c721b0f1ed52080279a68764e935c757fad110692a596e3039385`.
Replayed all 316 shortened paths to check the original frame 35
prefix, image delivery, correction direction and scoring. The
357-test suite included two Mac window tests run separately.
Both benchmarks and the archived stationary, sequence and center
reports matched the prior outputs. Logs are local under `artifacts/fit`.

```sh
.venv/bin/python -m tools.check_xh1_restart_fit --validation --guided
.venv/bin/python -m unittest discover -s tests -v
XNE_TEST_TK=1 .venv/bin/python -m unittest tests.test_review.ReviewTests.test_native_burst_review tests.test_burst_check.BurstCheckTests.test_label_window_locks_grades_and_never_edits_review
.venv/bin/python -m xne.benchmark --seed 42 --episodes 40
.venv/bin/python -m xne.benchmark --seed 42 --episodes 40 --model artifacts/focusnet.pt
```

### Testing the gap and a correction after a crossing

Extend the paired 251082 case without changing the recorded initial
scan timing. Check whether the skipped exposure on frame 32 arrives on
time and spans the required pause. Compare no motion after 31, the
earlier crossing from 31 to 32.875, and a crossing starting at 32 and
ending at 32.875. Both cross to the reflected target, at the same
distance on the opposite side of the resting lens. Keep the gap crop
out of the controller because it overlaps settling.

Test one bounded response to a 32-unit correction that appears to have
made focus worse. On the first fully settled image only, reverse by
the measured distance if the estimate is above the previous weak band
but no more than two focus tolerances. Require a clean on-time crop.
Preserve the normal controller in all other cases. Compare with guided
32 through frame 43. Measure the direction at launch, time out of
tolerance on 35–43, reversals, and holds on 36–43 and 41–43.

For a stress control, start an unobserved departure at 34 along the
correction or against it at 32 and 48 units per period, stopping at 35.875.
Keep the original scene up to each branch. Repeat each scenario with
fresh temporal noise from frame 32 onward, seeds 253000–253199.
Preserve delivery, phase and fixed column noise. These are repeated
measurements of a single scene. Check for missed recoveries, lost
holds and new wrong directions before considering a broader test.

### Checking the reversal against an opposite departure

On the original seven paths the early and late crossings each gained
144 sharp final triples in 200 trials. No loss appeared on the four
departures. The two speed choices left a gap. A further departure
of exactly 64 units from 34 to 35.875 placed the subject opposite
the late crossing relative to the new lens position. Every delivered
crop through frame 36 matched, and the reversal lost 144 final triples.

Add that mirror and a faster version completing at 35. The exposure
on 35 falls inside the pause after the small move. Use it only to
veto a proposed reversal. Require a fall in fine modulation between
34 and 36, with 35 at least twice as close to 36 as to 34. Require
clean on-time crops at all three positions and retain the normal
response if any are missing. Repeat with seeds 254000–254199.

### Using a reversal to measure direction

On seeds 254000–254199 the pause image prevented all 139 wrong
reversals in the slower mirror. The faster mirror still had 33.
A follow-up control reflects the fast departure about the new stop
from 34.875 onward. It travels roughly 41.2 units in 0.875 periods
and another 8 in 0.125. The two paths have opposite defocus throughout
the exposure and can deliver identical pixels even on frame 35.

Keep the initial reversal as a diagnostic move. If contrast still
indicates blur, apply the existing direction matching and expiry
rules of a probe at the next settled observation. Compare with the
three earlier rules on all ten paths using seeds 255000–255199.
Preserve the original losses in the record. Check missed frames on
35–43, final triples, late turns, direction of each subsequent return,
and behavior after lost feedback. Add no new command on a missing
reading. A favorable result on repeated noise still requires tests
on independent motion.

Test normal motion separately on seeds 256000–256099 with both
light levels and all seven scenarios and four noise profiles used
for the guided restart trial. Include the disc model as a negative
control because its floor excludes the trigger. Count how often a recheck
actually runs before interpreting recovery results.

### Focus crossing results

**A fresh observation after a small move distinguished two opposite
targets in this fixture.** The original guided correction at 34.2 was
−32 units. On the reflected pair, all observed images through 36
matched, including the optional pause exposure. After a +48 probe at
36.2 the image at 38 distinguished the targets. The reflected path
stayed put. The fast mirror needed a −112 return at 38.2. Both held
41–43. Missing feedback at 38 issued no return, a fresh image at 39
could still trigger it, and by 40 the opportunity had expired.

On the original 251082 scene, frame 32 arrived 34,247 ticks after
capture, within the assumed 160,000-tick allowance. Its exposure
began at 31.875, after the drive stopped at 31.691 and before its
pause ended at 31.941. The earlier crossing read 32, compared with
40 for the stopped subject. Delaying the crossing to 32 gave the
same pixels as the stopped subject. The required speed was 56.21,
below the assumed limit of 64. The controller did not use frame 32.
These timings and distances belong to the virtual lens.

The table compares guided 32 to the diagnostic reversal. Each row
uses the same 200 noise seeds. A final hold means three sharp frames
on 41–43. Misses count individual out-of-tolerance frames on 35–43.
Wrong probes and extra turns refer to the new reversal and its effect
on late direction changes, respectively.

| Motion | Final holds before → after | Misses before → after | Wrong diagnostic probes | Extra turns |
|---|---:|---:|---:|---:|
| Stopped | 200 → 200 | 63 → 63 | 0 | 0 |
| Early crossing | 21 → 158 | 1316 → 631 | 0 | 0 |
| Late crossing | 21 → 158 | 1316 → 631 | 0 | 0 |
| Along 32 | 200 → 200 | 949 → 949 | 0 | 0 |
| Against 32 | 1 → 53 | 1378 → 1118 | 0 | 0 |
| Along 48 | 200 → 200 | 949 → 949 | 0 | 0 |
| Against 48 | 21 → 21 | 1328 → 1328 | 0 | 0 |
| Mirror | 200 → 200 | 949 → 675 | 137 | 137 |
| Fast mirror | 200 → 200 | 1128 → 854 | 137 | 137 |
| Reflected | 21 → 158 | 1316 → 631 | 0 | 0 |

All measured returns after 35 pointed toward the subject at launch.
The probe still guessed wrong 274 times, adding as many late turns.
No moving case held all eight frames 36–43. This fixture shares one
scene, one phase and one column pattern across all noise repeats.

**Keep the change experimental.** Across the separate 19,200 usual
motion trials, just 12 paths from four seeds made the initial small
correction and none triggered the diagnostic reversal. Its results
matched guided 32. There is no evidence here of a general tracking gain
or a change in guest AF-C. More threshold tuning on this chart cannot
resolve the identical histories. The priority is independent evidence
of focus direction and actual lens response.

Reproduce at a8f88b2 with Darwin 27.2 arm64, Python 3.13.7, NumPy
2.5.5, Pillow 13.0.0 and PyTorch 2.15.0. The two CSVs including headers
have SHA-256 digests `b2928b61eaf2ff6cb4b9a3675ed5ded33843843d947d83c2b1b4265b201d641c`
and `db9173f18cd4b7aa83d7efa4c1b72617247bcf7bcf66c438891e5cfd6208cbeb`
in command order. The same suite and benchmark commands as in
[guided restart results](#guided-restart-results) passed all 363 tests
including two separate Mac window tests. Benchmarks and the stationary,
sequence and center reports reproduced. Local logs are in `artifacts/gap`.

```sh
.venv/bin/python -m tools.check_xh1_crossing --validation
.venv/bin/python -m tools.check_xh1_restart_fit --verify-return --validation
```

## Paired optical views in the virtual lens

Could an extra measurement resolve the [opposite focus crossings](#focus-crossing-results)
and support motion tracking? This host experiment supplies **synthetic** paired
images. XNE has no verified X-H1 interface for reading them. No firmware ran
in this experiment. The [archived guest](xh1-startup-analysis.md#af-c-after-acquisition)
provides timing, a starting position and reference drives only. The new
controller moves its own virtual lens. Its results cannot establish a
stock improvement, guest lock, physical distance, or a deployable AF mode.

### Direction at a crossing

Start with 48 monochrome patches from the same two [public X-H1 previews](stacking.md#bracket-tests).
Place a patch at the chart's depth. Model a pupil with 16 rays per half
disc, bilinear sampling, a signed radius of one pixel per 16 virtual units,
eight samples per exposure and independent Gaussian noise with standard
deviation 3 before rounding to 8 bits. Each view has 64 × 48 samples.
Compare horizontal differences across four pixels at shifts −8 through +8.
Both vertical halves must agree on direction. Reject boundary peaks,
correlations below 0.55 and leads below 0.12 over zero shift or any
competitor at least two pixels away.

On the same ten crossing trajectories use four noise seeds per texture,
258000–258191. Only the sign of an already eligible diagnostic move
can change. Use the same delivered exposure and leave timing, length
and subsequent contrast feedback intact. On missing or uncertain input
the entire path must match the original diagnostic rule.

| Input | Signs accepted out of 782 probes | Wrong moves | Misses on 35–43 | Late turns |
|---|---:|---:|---:|---:|
| Contrast alone with diagnostic move | — | 293 | 7,512 | 5,860 |
| Extra paired views | 563 | 82 | 7,090 | 5,438 |
| Extra views at one eighth brightness | 66 | 275 | 7,476 | 5,824 |
| Left and right exchanged | 566 | 650 | 8,226 | 5,860 |

All four finished with 1,479 of 1,920 final holds. The earlier rule
without the diagnostic move finished with 990. All 563 ordinary signs
were correct when accepted. All 566 exchanged signs were wrong.
Physical signal orientation would need independent calibration.

### Tracking over the archived motion schedule

Start at 1022 on the last pre-motion frame of each archived run.
Compare the unaltered archive, a stationary lens and separate host paths.
The latter omit all subsequent guest requests, including rescans. Use
the original targets and 800,000-tick interval. Capture over the last
eighth of a period on a settled lens. Assume delivery at 0.2 periods.
Hold on rejected input and forget motion history. Each triangular move
uses the existing pause profile, up to 256 units inside 0–2048 and
must settle before release. Occlusion renders a blank patch with noise.

The disc simulation uses the radius scale from the existing virtual
disc chart, 720 × 0.06 / 4096 pixels per unit. The centroid separation
is 11/12 of this radius. One pixel of disparity therefore represents
about 103 units, over three times the 32-unit scoring tolerance.
Assume perfect calibration. The integer estimator on the disc scale
finished within tolerance on 17 of 48 normal-light departures.
The larger scale from the crossing test achieved 7 of 48 and missed
every occluded release. These are modeling choices.

- **Fraction** fits a parabola to the best correlation and its two
  neighbors, allows a central peak, and requires the two estimates
  to agree within half a pixel. It corrects errors above 32 units.
- **Lead** also estimates velocity from the last two accepted positions
  and aims for interception at arrival. The forecast is capped at 64
  units per period. Large steps retain the original limit.
- **Settled** also checks a small residual using the brightness difference
  between views and the horizontal gradient of their average. A correction
  requires agreement with the first estimate's sign, both half estimates
  within 64 units and within 16 of each other, and two consecutive estimates
  over 32 within 16 of each other. No forecast applies to this correction.

Use seeds 259000–259047 on the 48 public patches. The table counts
legs containing three consecutive in-tolerance samples during visible
motion, individual misses during the original 32-frame scoring window,
and trials ending within tolerance. Each leg contains eight frames.
The reversal repeats the first leg with identical observation noise.
The two moving columns below count only the outbound leg for move
and only the return leg for reverse. The other columns retain the
original scoring windows. The last sample precedes release by half
a period. The simulator knows the release deadline in advance.
An unchanged lens alone passes the reversal release test. Counting
moving frames separately prevents this from looking like tracking.

| Normal light | Moving legs held | Moving frames sharp | Scoring misses | Last sample in tolerance | Turns |
|---|---:|---:|---:|---:|---:|
| Move, fraction | 0/48 | 0/384 | 384 | 36/48 | 0 |
| Move, lead | 13/48 | 161/384 | 480 | 33/48 | 0 |
| Move, settled | 13/48 | 161/384 | 384 | 36/48 | 1 |
| Reverse, fraction | 0/48 | 12/384 | 489 | 48/48 | 37 |
| Reverse, lead | 12/48 | 172/384 | 451 | 42/48 | 40 |
| Reverse, settled | 12/48 | 175/384 | 334 | 48/48 | 41 |

The nine lost finishes with lead ended 33–44 units away, on both
sides of the target. These cases informed the settled check. It recovered
the nine but added turns. At one eighth brightness, settled held 6/48
outgoing legs and 2/48 return legs. After occlusion only 7/48 finished
in tolerance, down from 36/48 in normal light. No static control moved.

**Separate texture check.** Freeze the rules and generate 16 new textures
by summing five scales of interpolated Gaussian noise (260100–260115).
Use each at two contrast levels with paired observation noise (260200–260215).
In normal light settled held 24/32 outgoing and 13/32 return legs.
The historical CSV includes the outbound leg in both profiles. Subtract
the move counts from the reverse counts to isolate the return leg.
Fraction held zero. Settled finished all 32 departures and all 32 reversals
within tolerance but made 40 turns on reversals against 32 for fraction.
After occlusion only 18/32 finished in tolerance. At one eighth brightness
settled held **zero moving legs** and failed all 32 departures and all 32
occlusions at release. The fixed lens passed every stationary trial.
These tests vary texture and noise, with repeated motion and assumed
optics. Keep all variants experimental. Test different motion, delayed
delivery and mixed depths before drawing broader conclusions.

Reproduce at e8bd99e on Darwin 27.2 arm64 with Python 3.13.7, NumPy
2.5.5 and Pillow 13.0.0. The public sample folder uses the two hash-checked
files described in the bracket tests. Raw outputs stay in the ignored
local directory `artifacts/paired`.

```sh
.venv/bin/python -m tools.check_xh1_pupil artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_pursuit artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_pursuit
```

CSV SHA-256 digests in order

- `4d2f41d9cfb7b1d81016bbb3a6931722e09ce0aa340fcb5758106e808fc5c144`
- `7a03b0ac0d4697a8b0384728739f80105e4020ffccac35f1b95847e95b049dfc`
- `5949e1fccbd02bb106a1b24f24301c6ce37f76995818ac90bff876446ace80f0`

## Low-light paired feedback

This is a host-only extension of the [motion replay](#tracking-over-the-archived-motion-schedule).
The Mac supplies hypothetical paired views at one eighth brightness.
The same synthetic read noise remains after reducing the signal.
No physical lens was measured. This test neither runs a guest controller
nor changes the archived guest requests or stock fallback.

- **Settled** repeats the original contrast and forecast checks.
- **Pooled** retries a failed correlation with the average horizontal
  differences of each group of four adjacent rows. Smoothing across
  eight rows plus horizontal smoothing moved a stationary virtual
  lens in a preliminary test. Keep the horizontal detail intact.
- **Centered** first subtracts the mean of each column separately in
  each view and each half of the image. This removes a constant vertical
  pattern from both correlation and the small residual check. It can
  also erase useful vertical edges. An earlier trial used a shared mean
  across halves, which coupled the two agreement checks.
- **Temporal** uses centered matching first. If two adjacent valid pairs
  fail separately at the same settled lens position, retry on their
  average with four-row pooling. Move only if the combined estimate
  exceeds 64 units. Never use a combined estimate for velocity. Missing
  or malformed pairs clear the history. The extra retained pair occupies
  6,144 bytes, excluding temporary arrays and Python objects on the Mac.

Match all runs by texture, noise and motion profile. Count three
consecutive positions within 32 units on each eight-frame leg. Count
outbound only in move, return only in reverse. After occlusion, count
any three consecutive positions in tolerance from reappearance to
the last sample. This can differ from the final position. Count
launches during blank exposures through the exposure ending exactly
at reappearance. The first visible exposure ends one period later.

### Low-light results

Each row uses the same 48 patches from two public RAF previews. The
turn count covers both legs and all pauses in the reverse run.

| Method | Outbound holds | Return holds | Reacquired after occlusion | Reverse turns | Reverse last sample in tolerance |
|---|---:|---:|---:|---:|---:|
| Settled | 6 | 2 | 7 | 18 | 46 |
| Pooled | 9 | 6 | 20 | 39 | 45 |
| Centered | 9 | 5 | 12 | 33 | 44 |
| Temporal | 9 | 5 | 21 | 37 | 45 |

The preliminary shared mean yielded 26 occluded finishes. Keeping
the two checks independent reduced that to 21. Temporal gained 14
occluded recoveries over settled and lost none. On move it gained 15
in-tolerance finishes and lost two, ending with 28. On reverse it gained
one and lost two. Both losses ended 33 units away. The 32-frame
reverse error averaged 76.42 units versus 116.55 with settled, at the
cost of more turns. None of these gains establish a hardware benefit.

On the previous generated set (16 textures × two contrasts), temporal
held 2/32 outbound and 1/32 return legs and reacquired 8/32 occlusions.
Settled scored zero for all three. The lower contrast still prevented
all movement. A subject returning to the initial position can therefore
pass the final position check without being tracked.

**Fresh loss and fixed pattern controls.** Use new textures 261000–261015
and paired noise seeds 261100–261115. Withhold every fourth frame,
starting at the seed modulo four. Temporal held 1/32 outbound and 2/32
return legs. After occlusion, 10/32 finished in tolerance and only 9/32
held three consecutive samples. All nine used the higher contrast.
Settled scored zero holds on each measure. No method moved in a fixed
textured scene or launched during a fully hidden exposure in these runs.

Finally, simulate a blank field at level 16 with a persistent random
column pattern of standard deviation 3. Shift that pattern two pixels
between views, alternating direction over seeds 261200–261231. Keep
independent noise and deliver all frames. Settled moved on 5/32 trials.
Pooled drove to a travel limit on **32/32**. Centered and temporal
never moved. This adversarial pattern is an assumption. The genuine
X-H1 phase readout, fixed offsets and timing remain unknown.

**Keep the controller experimental.** It still misses moving subjects,
particularly with dropped frames. Verify behavior on rapid stops and
mixed depths before adopting a new rule. The archived replay remains
the reference for guest behavior.

Reproduce at 384eabb on Darwin 27.2 arm64, Python 3.13.7, NumPy 2.5.5
and Pillow 13.0.0. Keep the original sample files and local reports
in ignored storage. For CSV summaries, sum `held` by profile and method.
Count nonempty `first_three_ticks` for reacquisition, including zero.
The 32-frame miss count excludes the outbound motion.

```sh
.venv/bin/python -m tools.check_xh1_dim
.venv/bin/python -m tools.check_xh1_dim --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_dim --validation
```

CSV SHA-256 digests in order

- `8a317d144fe4d1761ed555c1bcde1e87a6f55241b3826839d5a0c2238bd24b7b`
- `94270011b06a0ae2331faf9b3129d0a1f5777dc9c8332abe0ba7895263fdc112`
- `2b77a31138ef76ef9d857524367096edbdd38f3af7c45c54335d0ac3499b8c0c`

## Selecting a subject for virtual focus

The Mac [burst tracker](burst.md#following-a-moving-detail) can select
the two crops that drive the [virtual lens](#low-light-paired-feedback).
This tests closed-loop software behavior. The paired images are synthetic,
including those using public RAF textures. No firmware or camera ran in
this comparison. There is no verified X-H1 source for these paired views.

Start the lens at 1022 and the selected detail at 1024. Use the existing
settled-image delivery schedule and expose over the last eighth of each
period. Each 64 × 96 view contains a 64 × 48 subject band and a second
texture at depth 864. Blur each depth independently, then compose the
bands with a hard edge. The subject shifts vertically by four pixels per
frame from frame 4 through 9, alternating up and down between trials.
Translation happens between exposures. There is no lateral motion blur,
rotation, scale change or optical blending at the boundary.

Select the middle band once in frame zero. Track its appearance on the
average of the two views, multiplying preview brightness by four when
the mean is below 48. This helped the existing tracker initialize in
dim light. Both defocus crops use the original samples at the same
estimated location. A failed match clears the controller's measurement
history. A failed initial selection leaves the lens at rest for the trial.
Only the renderer and scorer have the true depth and displacement.

- **Hold** stays at the initial position. **Fixed** always measures
  the central band. **Tracked** follows the selection with the two-frame
  controller and forecast. **Direct** follows it without forecasting.
- **Guard** vetoes an estimated depth jump exceeding 32 units plus
  64 per elapsed period, capped at three periods. A veto clears velocity
  and leaves the previous depth reference unchanged. This can prevent
  recovery indefinitely.
- **Rejoin** removes that reference after two consecutive failed visual
  matches. Dropped inputs do not count. **Expire** instead lets the
  depth comparison lapse after three periods. Only a fresh estimate
  can start the next move.

### Stops and immediate reversals

Use the first of each of 24 pairs of public X-H1 crops as the subject
and the second as background. These patches share two source images.
Move in depth at 48 units per period from frame 4 through 10. Stop or
immediately return at the same speed through 16. The histories through
10 are identical. Score outbound frames 5–10 only in the stop case and
return frames 11–16 only in the reversal case. The table uses normal
light and includes failed selections. A finish requires all last three
positions within 32 units. Turns count changes in lens direction.

| Controller | Sharp outbound frames / 144 | Stop finishes / 24 | Turns after launch in stop trials | Sharp return frames / 144 | Reversal finishes / 24 |
|---|---:|---:|---:|---:|---:|
| Hold | 0 | 0 | 0 | 24 | 24 |
| Fixed | 28 | 0 | 0 | 31 | 10 |
| Direct | 0 | 18 | 0 | 9 | 24 |
| Tracked | 52 | 18 | 18 | 36 | 24 |

Tracking initialized in 22 trials. The forecast helped during motion
and overshot on stopping. Among successful stop trials, the median
wait to the first three in-tolerance frames rose from one period to
three. With the subject alone, fixed finished 18 trials and tracked
finished 20. With both depths at one eighth brightness, tracked
initialized in 20 and finished 17 stops. The reversal ends where it
started, so even a motionless lens passes every reversal finish.

### Separating a replacement from a return

Hide the selected subject behind a different texture at 864 during
exposures 8–15. The fixed box triggered 26 moves during cover and
finished zero of 24 normal-light trials. Tracking triggered none during
cover and finished 18. Score a move by the exposure that triggered it,
excluding travel already underway. The earliest clear exposure is 16.

When the replacement had identical texture and translation, appearance
alone was insufficient. The table compares this twin with a second
case where the subject disappears earlier, a different texture occupies
frames 4–9, then the twin occupies 10–15. Count frames near the competing
depth only when the two depths differ by more than 64 units.

| Public textures, normal light | Moves during twin | Finishes / 24 | Moves during early cover and late twin | Frames near competing depth in late twin trial | Late twin finishes / 24 |
|---|---:|---:|---:|---:|---:|
| Tracked | 38 | 18 | 20 | 162 | 18 |
| Rejoin | 2 | 18 | 20 | 738 | 0 |
| Expire | 38 | 18 | 20 | 216 | 18 |

The jump veto stopped all 32 moves during the immediate twin on the
16 generated development textures. However, when a different texture
covered frames 4–15, the same veto also prevented every recovery.
Rejoin restored those recoveries but could accept a late twin and
reject the actual subject when it returned.

**Keep the vetoes experimental.** On 16 fresh generated pairs with
one frame missing in four and speeds 32, 56, 64 and 40, expire restored
14 normal-light late twin finishes versus zero with rejoin. It still
moved during replacement in every trial. Simple tracking also finished
14 with fewer frames near the competing depth (164 versus 195). This
set informed the expiry test. On a further 16 generated pairs traveling
through depth 864 at speeds −40, −56, −32 and −64 without lost frames,
tracked and expire both finished all normal-light stops. They captured
only 28/96 moving frames within tolerance versus 40/96 with the fixed
box, which finished just two stops. Finishing well and following motion
remain separate problems.

Reproduce at 38c2a8a on Darwin 27.2 arm64, Python 3.13.7, NumPy
2.5.5 and Pillow 13.0.0. Generated pairs use adjacent textures from
a ring of 16 at the higher contrast, so pairs are not independent.
Texture seeds start at 262000, 262100 and 262500 for development,
validation and challenge. Observation seeds start at 262200, 262300,
262400 and 262600 in command order. Local reports remain in
`artifacts/subject`. The suite passed 396 tests including four Mac
window tests run separately. The seed 42 benchmarks with 40 episodes
and the previous low-light validation CSV reproduced unchanged.

```sh
.venv/bin/python -m tools.check_xh1_subject
.venv/bin/python -m tools.check_xh1_subject --validation
.venv/bin/python -m tools.check_xh1_subject --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_subject --challenge
```

CSV SHA-256 digests in order

- `c8c1b8635d1bfb2bc88f8fee0e2428a7a21ecee9b0eda90776e3e12ba42808c4`
- `bb29df4b4a8a7e3709b58fdd4a9e19dc57a892d88c86036d2617344fe8967f2c`
- `675cf9816fc54ee5702a9152bc5fcc19002f3a021de73949eedffd13248cd289`
- `bb10edb7452509a6a0301291e9501a195dfd028fbd02977da10602e7309be8fc`

## Observing a moving lens

**Keep the original forecast.** Shortening only repeat moves helped
on a six-period stop. The extra image added no sharp frames there,
and the result did not hold across other stop times. These are Mac
simulations using the [same subject selections](#selecting-a-subject-for-virtual-focus).
No X-H1 phase signals, stock AF measurements or firmware runs are involved.

A fresh image arrives one period after launch. Even the longest
256-unit move starts braking by √(256/360) ≈ 0.843 periods. With the
assumed acceleration bound, braking harder when the image arrives is
impossible. Instead, start braking early and test whether the image
justifies extending the move.

- **Tracked** retains the original forecast. **Short** caps its extra
  lead at 32 units beyond the measured correction.
- **Always** restores the original destination if the shortened move
  is still braking at delivery. **Feedback** does so only if the new
  estimated depth lies beyond the shortened destination. Average the
  eight lens positions during exposure, then add the estimated signed
  defocus. A missing view, failed match or inconsistent disparity keeps
  the shorter move. Match on a copy of the tracker to preserve history.
- **Repeat short** and **Repeat** apply Short and Feedback respectively
  only when the last launch was in the same direction within four
  periods. Keep the first intercept and any change in direction.

An extension preserves position and velocity through delivery, then
accelerates and brakes within the original bounds. Never restart a
stopped move or shorten the quarter-period pause. Reject extensions
that cannot settle by release. The CSV counts extensions delaying the
next settled capture relative to a direct trip to the same forecast
(`late`) and those based on a frame during cover (`covered`).

### Effect of stop timing

Normal light, 24 pairs of public textures, six periods of motion.
Count a trial as overshooting if the lens passes the stopping depth by
more than 32 units at or after the stop, including between frames.
Every method finished 18/24 stops and 24/24 immediate returns in focus.

| Method | Stop overshoots | Stop reversals | Sharp outbound / 144 | Sharp return / 144 |
|---|---:|---:|---:|---:|
| Tracked | 18 | 18 | 52 | 36 |
| Short | 0 | 1 | 4 | 13 |
| Always | 16 | 16 | 34 | 9 |
| Feedback | 0 | 1 | 5 | 26 |
| Repeat short | 0 | 1 | 52 | 31 |
| Repeat | 0 | 1 | 52 | 27 |

Repeat extended two of 20 eligible moves on stops. Both delayed the
next settled capture. In dim light, Repeat lost four moving frames
against Tracked (39 versus 43). Both still launched 20 moves during
the delayed look-alike in normal light. On the generated depth
crossings, Repeat matched 28/96 sharp outbound frames and eliminated
12 overshoots. With one frame missing in four on the separate
validation set, it lost eight sharp outbound frames (16 versus 24).

Change **only the depth schedule** within each of 16 new generated
texture pairs. Use the same observation noise and vertical translation
for stops and immediate returns. In normal light, Tracked and both
repeat variants overshot all 16 two-period stops and none of the rest.

| Motion periods | Possible outbound frames | Tracked | Repeat short | Repeat |
|---|---:|---:|---:|---:|
| 2 | 32 | 0 | 0 | 0 |
| 4 | 64 | 32 | 32 | 32 |
| 8 | 128 | 78 | 46 | 53 |
| 12 | 192 | 106 | 46 | 57 |
| Total | 416 | 216 | 124 | 142 |

Repeat recovered 18 sharp frames against Repeat short but lost 74
against Tracked. All 19 extensions delayed a settled capture. On
returns, Repeat kept 65/416 frames sharp versus 134 for Tracked.
An exploratory rerun of Feedback requiring growth beyond the original
measurement by just 0 or 16 units instead of 32 gave 124/416 sharp
outbound frames at either threshold. Neither justified changing the
default.

Reproduce the six main methods at `b5ed19e` on Darwin 27.2 arm64,
Python 3.13.7, NumPy 2.5.5 and Pillow 13.0.0. Reuse the subject seeds
above. The duration sweep uses textures 263000–263015 and observation
seeds 263100–263115 at 48 units per period. Local reports are in
`artifacts/moving-view`. All 1,152 previously recorded Tracked rows
matched on every shared field. The suite passed 404 tests including
four Mac window tests run separately. The seed 42 benchmarks over
40 episodes with and without FocusNet reproduced unchanged.

```sh
.venv/bin/python -m tools.check_xh1_moving
.venv/bin/python -m tools.check_xh1_moving --validation
.venv/bin/python -m tools.check_xh1_moving --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_moving --challenge
.venv/bin/python -m tools.check_xh1_moving --durations
```

CSV SHA-256 digests in command order

- `b36d4a465c3550ca79c99def8ea3cd29bd6cb6e5b5d84a8dfbb0d6a9a2e34123`
- `94474551cae4adc47fac2b4ee3e5814eb03434f8f7728d730645e77806351288`
- `9fb063dfe0a89ebc4d56f74b70f65d26e74c8447a91ed4f55561fbf344f95bc5`
- `ae0e326da0bac2ecc771b6f2b2347c8e61f63ac70c94415aa8e0e8718a79beca`
- `da43f2715bdeeae79895609d55929a9ea315515f2144a660ba1f45374cdca647`

## Capture after braking

A fresh view arrives too late to shorten the original forecast. Can
it guide the *next* move sooner? Keep the full original destination
and the entire pause. Allow an exposure during the pause only when the
lens has stopped **before the exposure begins** and the next launch
would come after the pause. At 210 units this permits a reading on
frame two instead of three. At 256 the lens is still braking when the
second exposure begins, so both methods wait for frame three. This
assumes no residual vibration after braking. The real lens and sensor
timing remain unknown.

Run the previous generated duration sweep with six periods added as
a fifth schedule. Test normal and dim light, each with all frames and
with one missing in four. On the 80 normal-light returns without
losses, early capture raised sharp frames from 154 to 210 of 512 and
cut lens reversals from 136 to 113. It also lost one finish on dim
stops with all frames available.

Repeat on fresh texture seeds 263200–263215 and observation seeds
263300–263315. Use 3, 5, 7 and 9 periods, speeds 32, −40, 56, −64,
−32, 40, −56 and 64, and both directions of vertical translation.
Each pair has one speed and loss phase. Multiple schedules reuse
each pair, so trials are correlated. Score outbound frames on stops,
return frames on turns and reversals over the entire trial.

| Fresh trials | Sharp frames / 1,536 | Lens reversals | Finishes / 256 |
|---|---:|---:|---:|
| Stops, usual capture | 332 | 76 | 251 |
| Stops, early capture | 333 | 87 | 251 |
| Returns, usual capture | 354 | 317 | 252 |
| Returns, early capture | 389 | 338 | 253 |

**Keep early capture experimental.** Of 512 paired trials, 37 gained
sharp frames and 13 lost them. There were 32 more reversals. Two
trials gained a finish and one lost it. Retain seed 263309, a dim
nine-period stop at −32 with frame loss, as a failure case.

Reproduce at `21e7898` in the same Mac environment with
`.venv/bin/python -m tools.check_xh1_moving --pause`. The local CSV
`artifacts/moving-view/pause-final.csv` has SHA-256
`a264ec12296dc7bbc362650851a40e4d03ac8ffa4c07d857dca3fbdaf8b5aa0a`.
The suite passed 405 tests including four Mac window tests run
separately. Both seed 42 benchmarks reproduced unchanged.

## Confirming a virtual lens reversal

**Keep the usual capture timing as the control.** Earlier views can
help on a return, but using every in-focus observation to estimate
velocity can send the next move too far. Requiring two observations
for each small reversal can also delay recovery.

### Why the dim stop failed

Replay seed 263309, dim light, speed −32 for nine periods and loss
of frames 1, 5, 9 and every fourth frame thereafter. Neither original
path reversed. The extra frame 7 estimated an error of −18, already
within tolerance. Using that measurement for velocity changed the
frame 8 estimate from −46.5 to −75 units per period. The resulting
move was −207 instead of −169. The lens remained at 774 against a
target of 736. Preserving the previous velocity reference restored
the frame 16 correction and a final position of 737.

Compare the following rules with [usual and early capture](#capture-after-braking).
All retain the same pause and motion limits.

- **Isolate** keeps the previous velocity reference if an extra
  pause reading is within 32 units. Missing inputs still clear it.
- **Confirm** adds a second observation for opposite corrections
  of 33–64 units, including after the pause. It must arrive on the
  very next frame. Larger corrections can act immediately. A
  gradient correction already requires two observations.
- **Defer** adds a narrower check to Isolate. Ignore small reversal
  requests during the pause. The next settled reading can request
  a fresh move on its own.
- **Bounded** instead checks an early opposite reading against
  the preceding depth estimate. Require two single-frame estimates
  differing by at most 32 plus 64 per elapsed period. Clear velocity
  on rejection and let the next settled view decide. These bounds
  come from the simulation. They are uncalibrated for the X-H1.

### Paired results

Replay the 512 trials above, then change textures, speeds and
durations. Use 32 new texture pairs, both light levels, stops and
returns, with no losses and with each of four loss phases. Keep the
same noise and scene for every timing rule and loss phase. Frame
zero is always available. The 640 trials share textures and are
correlated. This second set was held out for Isolate, Confirm and
Defer. Bounded was added after inspecting those results and the
public look-alike control.

| Rule | Replay sharp / 3,072 | Replay reversals | Replay finishes / 512 | New sharp / 4,480 | New reversals | New finishes / 640 |
|---|---:|---:|---:|---:|---:|---:|
| Usual | 686 | 393 | 503 | 936 | 509 | 619 |
| Early | 722 | 425 | 504 | 993 | 510 | 620 |
| Isolate | 726 | 420 | 505 | 977 | 509 | 622 |
| Confirm | 696 | 392 | 498 | 960 | 469 | 619 |
| Defer | 721 | 410 | 505 | 976 | 510 | 622 |
| Bounded | 726 | 420 | 505 | 977 | 509 | 622 |

On the new set, Isolate gained three finishes and lost none against
usual capture. Total reversals were unchanged, but 22 trials had
more and 22 had fewer. Confirm eliminated 40 reversals overall.
It gained nine finishes and lost nine others.
It also added 116 out-of-tolerance frames across the full sequences.
A reversal can be necessary to follow the returning subject.

### Look-alike control

On 48 simulated returns with the two public X-H1 source images,
Isolate and Bounded both kept 71/288 moving frames sharp versus
64 for usual capture. Both finished all 48 versus 47. All rules
held the lens still on all 48 stationary trials.

When an identical texture covered the subject on frames 8–15,
count reversals launched while the lens was within 32 units of the
true subject (`near_turns`). Usual capture had two, Early and
Isolate had 25 each and Bounded had three. **The depth check mainly
delayed the wrong move.** All four launched 66 moves during cover
and finished only 29/48 trials. With the delayed twin, all launched
38 moves during cover and finished 26/48. None establishes subject
identity after replacement.

Reproduce at `19dc768` on Darwin 27.2 arm64 with Python 3.13.7,
NumPy 2.5.5 and Pillow 13.0.0. The replay uses observation seeds
263300–263315. The second set uses texture seeds 263400–263415
and 263600–263615 with observation seeds 100 higher. Motion lasts
4, 6, 8 or 10 periods at signed speeds of magnitude 36, 44, 52
or 60. Public textures reuse seeds 262400–262423. Reports stay
in `artifacts/confirm-turn`. The suite passed 410 tests including
the four Mac window tests run separately. Both 40-episode seed 42
benchmarks reproduced unchanged.

```sh
.venv/bin/python -m tools.check_xh1_turns
.venv/bin/python -m tools.check_xh1_turns --holdout
.venv/bin/python -m tools.check_xh1_turns --public artifacts/xh1-samples
```

CSV SHA-256 digests in command order

- `0600a5cb86f4a2bb211a22693da4661b95abfbe1108ab45d891286017573f0d2`
- `4a21a53ed075fa27cf6218cd87944f35da822d1de6334f0ff172a621bfbbe126`
- `5685700a5dc0f9055232c55834bcd4571a4d92b6aea1ad1e6f6712a110dd96ac`

## Reacquiring a subject behind a look-alike

The [previous replacement](#look-alike-control) filled the entire
image. A controller could reject it simply because the surrounding
pixels changed. Test a harder replacement that fills only the
selected 64 × 48 band, keeping the original background. Also move
the background by two pixels per frame for 12 frames while the real
subject stays visible. These are simulated paired views on the Mac.
Public RAFs provide texture only. No actual phase measurements or
camera firmware participate.

A **clean recovery** requires zero launches from hidden exposures
and three consecutive frames within 32 units after the subject
returns, with the last three frames also in tolerance. A move
already underway at the start of cover can finish. A stationary
lens fails all the covered scenes. Report finishes separately to
distinguish a later recovery from avoiding the replacement.

Compare the usual settled tracker with five checks. Only the
renderer and scorer know the true depth and cover schedule.

- **Outer** compares the top and bottom 24 rows with frame zero.
  Average both pupil views and reduce each strip to 4 × 4 pixel
  block means. Require normalized correlation of at least 0.65 in
  one strip before updating the tracker. **Recent** refreshes the
  reference after a successful appearance match.
- **Plane** estimates the initial background depth from disparity
  in the two outer strips. If that estimate fails, keep ordinary
  tracking. Reject a measured subject depth within 64 units of
  this background only when the subject jumped more than
  32 + 64 × min(elapsed periods, 3) since the last accepted reading.
  This checks the focus decision after matching the detail. It
  cannot undo a change in the appearance track.
- **Gap** reduces the jump threshold to 96 after more than three
  periods without an accepted depth. This can hold indefinitely.
  **Retry** lets the next valid observation through once three
  periods have elapsed since the first rejection. An accepted
  reading clears the timer. A timeout alone cannot initiate a move.

### What the surrounding pixels reveal

Public textures, 24 pairs from two images, normal and dim light.
The look-alike occupies frames 8–15 at depth 864. Both replacements
show the same pixels in the subject band at a given lens position.

| Check | Clean recoveries, full image / 48 | Clean recoveries, band only / 48 | Band finishes / 48 | Moving background finishes / 48 |
|---|---:|---:|---:|---:|
| Tracked | 3 | 3 | 29 | 35 |
| Outer | 28 | 2 | 22 | 6 |
| Recent | 28 | 2 | 22 | 11 |
| Plane | 21 | 21 | 33 | 35 |

Plane reduced launches during band replacement from 64 to 28.
On 16 new generated texture pairs at both light levels with one
frame lost in four, clean recoveries rose from 7 to 14 of 32.
Both methods finished 29. Outer finished zero of 32 trials with
a moving background. A match to a fixed scene is unreliable when
the camera or background moves.

### When the images are identical

Move the real subject at −40 per period from frame 4. When it goes
through 864 to 784, Plane and ordinary tracking both finish 36/48
public trials with 77/288 sharp moving frames. Both finish all 32
generated trials with losses. When it stops at 864 instead, its
image is indistinguishable from a replacement at 864 covering a
subject that kept moving behind it from frame 9 through 15.

A second test covers the scene with a different texture on frames
4–9. At frame 10, either the subject returns at depth 864 or a
look-alike appears at 864 against the same background. The images
and decisions must match until the replacement leaves. Tests compare
the pixels and every launch over the common history. Waiting longer
protects against some replacements at the cost of real acquisitions.

| Public textures | Real return finishes / 48 | Median delay in frames among recoveries | Clean with 2 frames of replacement | Clean with 6 | Clean with 10 |
|---|---:|---:|---:|---:|---:|
| Tracked | 36 | 2 | 0 | 0 | 0 |
| Plane | 36 | 2 | 0 | 0 | 0 |
| Gap | 18 | 2 | 15 | 15 | 15 |
| Retry | 36 | 4 | 15 | 0 | 0 |

On the generated trials with losses, Retry restored all 32 genuine
finishes versus 15 with Gap. It raised clean recoveries on two-frame
replacements from 4 to 20 versus Tracked. Neither had a clean
recovery on six or ten frames. **Keep the checks experimental.**
The early DepthCheck variants and Plane can keep rejecting a genuine
subject. A timeout limits that failure but cannot establish identity.

Reproduce at `993bb0c` on Darwin 27.2 arm64 with Python 3.13.7,
NumPy 2.5.5 and Pillow 13.0.0. Generated development textures start
at seed 262000 with observations at 262200. Public observations start
at 262400. The second generated set uses 263800 and 263900, speeds
40, −48, 56, −64, −40, 48, −56 and 64, and drops one frame in four
after initialization. The tests at −40 override those speeds. Cases
share noise and textures. The second set informed Retry after the
initial comparison. Local reports stay in `artifacts/context`.
All 320 shared baseline rows matched the prior subject reports.
The suite passed 417 tests including four Mac window tests run
separately. Both seed 42 benchmarks over 40 episodes reproduced
unchanged.

```sh
.venv/bin/python -m unittest tests.test_xh1_context -v
.venv/bin/python -m tools.check_xh1_context
.venv/bin/python -m tools.check_xh1_context --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_context --holdout
```

CSV SHA-256 digests in command order

- `3e91d31f9d7f52ba876b09f26440c487c661862970ce67c33223b8a90f52be47`
- `b9592d9f527c15e4ede7c850df220e5f64cea4680e5f5d7018bbcae7fef639ac`
- `93556c9a5ac01411cb12283942fd78e0b7b0b23ab8147930adf09592a00b7d62`

## Turning details in virtual autofocus

At `83f104a` the [virtual focus test](../tools/check_xh1_subject.py)
rotates the subject texture by 4° per frame from frame 4 through 10,
then holds it at ±28°. Rotation precedes blur and translation. A twin
shows the same turning detail at the other depth. Compare ordinary
tracking with [rotated templates](burst.md#matching-a-turning-detail).
Only the renderer and scorer know the angle. Normal and dim trials
share textures. The public set uses 24 pairs of crops from two X-H1
previews. The generated set uses 16 textures and drops one in four
observations after the anchor. These are Mac simulations with
synthesized pupil images and virtual lens timing.

A finish requires all three final frames within 32 virtual units.
Pairs show ordinary / rotation matching. Reversal means the subject
returns to its starting depth. It can finish even with no lens motion.

| Texture source | Stop finishes | Reversal finishes | Finishes after cover | Moves triggered by a twin |
|---|---:|---:|---:|---:|
| Generated, 32 trials per case | 0 / 31 | 18 / 31 | 0 / 32 | 0 / 37 |
| Public, 48 trials per case | 0 / 31 | 24 / 46 | 0 / 30 | 4 / 54 |

On public stop trials, sharp frames during motion rose from 41 to
85 out of 288. Lens reversals rose from zero to 24. There were no
moves in either stationary control. A finish alone conceals wrong
moves during cover. Some trials had multiple launches from a twin.

Repeat the [surrounding depth checks](#reacquiring-a-subject-behind-a-look-alike)
with rotation matching enabled. Compare a twin in the subject band
with a real subject arriving at the background depth after cover.
The two sets use different motion schedules. The generated check
also drops frames. Count clean recoveries as defined above.

| Texture source and case | Rotation alone | With Plane | With Gap |
|---|---:|---:|---:|
| Generated band, out of 32 | 5 | 11 | 11 |
| Generated arrival, out of 32 | 31 | 31 | 14 |
| Public band, out of 48 | 2 | 18 | 18 |
| Public arrival, out of 48 | 31 | 31 | 14 |
| Public late band, out of 48 | 0 | 0 | 16 |

Plane helped on a brief replacement but missed the late one.
Gap blocked some genuine returns. Keep both checks experimental.
These trials do not establish faster stock AF, camera timing or a
safe way to control a physical lens.

Reproduce on the Mac with the two hash-checked public RAFs. Omit
the public commands for a generated-only run.

```sh
.venv/bin/python -m tools.check_xh1_subject --rotate --validation
.venv/bin/python -m tools.check_xh1_subject --rotate --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_context --rotate --holdout
.venv/bin/python -m tools.check_xh1_context --rotate --public artifacts/xh1-samples
```

## Virtual autofocus with spatially correlated noise

At `287069e`, replay the [low-light test](#low-light-results) on the
Mac. The virtual lens and split-pupil geometry remain synthetic. The
guest did not run in this test. Four separate 16-bit developments from
[one ISO 6400 X-H1 burst](stacking.md#raw-burst-checks) supplied example
noise patterns. Rendering, scene texture and camera motion can all
affect them. They do not measure the X-H1 phase readout.

Use the rendered brightness proxy from the burst check. Compare the
same disjoint 48 × 64 blocks in two frames without warping. Keep blocks
where neither brightness array reaches 0 or 255, the standard deviation
of the 8 × 8 cell means is below one in both images and the two block
means differ by less than two. Subtract the two images, remove each
block's mean and divide by √2. This estimates the noise of one image
only for independent equal-variance noise on a stationary scene.
Common patterns can cancel. Frames 2 minus 1 gave 3,083 blocks at
RMS 3.004. Frames 3 minus 4 gave 3,084 at RMS 3.010.

Normalize each bank to RMS 3. Draw 98 distinct blocks per texture, one
per view per frame, indexed before any exposure is skipped. Repeat
the schedule across the two contrasts, profiles and methods. Compare
the original arrangement (`native`), the same values permuted separately
within each block (`shuffled`) and independent Gaussian samples
(`white`). Only the simulated signal is reduced to one eighth. All
frames are available. The first bank had approximate adjacent-pixel
correlations of 0.311 horizontally and 0.314 vertically. A generated
control filters white noise with weights 1 and 0.35 along each axis to
approximate this one statistic. It does not reproduce the full pattern.

### Weak peak recovery

Keep the usual 0.55 correlation requirement by default. The exploratory
`weak_pooled` rule accepts 0.35 on centered, four-row averages, including
two-frame retries. The `weak_paired` rule allows 0.35 only on the combined
measurement after **two adjacent failed readings** at a settled lens
position. A gap clears the first reading. Both image halves still need
distinct peaks within half a pixel of one another. A combined measurement
can only move the virtual lens for an error above 64 units and never
supplies velocity.

Use 16 generated textures at contrasts 32 and 8 per set. Texture seeds
start at the listed value. Noise schedules use each texture seed plus
100. The first two sets informed development. The third uses fresh
textures with the second bank. The fourth uses only generated data.
These are paired stress tests, all using the same motion schedule.
There are no independent camera sessions here.

| Starting seed and noise | Method | Recovered after cover /32 | Moving holds /64 | Reversals in reverse runs |
|---|---|---:|---:|---:|
| 341000 first bank | Temporal | 3 | 0 | 16 |
| 341000 first bank | Weak pooled | 16 | 3 | 27 |
| 341000 first bank | Weak paired | 16 | 0 | 16 |
| 342000 second bank | Temporal | 2 | 1 | 15 |
| 342000 second bank | Weak pooled | 16 | 4 | 25 |
| 342000 second bank | Weak paired | 16 | 1 | 16 |
| 343000 second bank | Temporal | 1 | 1 | 15 |
| 343000 second bank | Weak pooled | 13 | 5 | 31 |
| 343000 second bank | Weak paired | 13 | 1 | 16 |
| 344000 generated | Temporal | 2 | 1 | 15 |
| 344000 generated | Weak pooled | 15 | 9 | 25 |
| 344000 generated | Weak paired | 15 | 1 | 16 |

Sum `held` on move and reverse to count separate eight-frame legs
with three consecutive samples within 32 units. On occluded, count
nonempty `first_three` values including zero. Sum `turns` over entire
reverse runs. For 343000 the temporal rule recovered 10 after shuffling
and 7 under white noise versus 1 with the original spatial pattern.
The paired retry recovered 12 additional cases on the original pattern
without losing the existing one. Neither it nor the baseline reversed
during those occlusion runs. The pooled rule reversed twice.

No method moved in the fixed scene or launched from a fully hidden
exposure. **The lower contrast produced no movement** on any of the
four unshuffled sets. A subject returning to its initial distance can
therefore finish within tolerance even though the controller never
followed it. Keep both relaxations experimental. The paired retry
helped recovery after cover but added no moving holds and sometimes
added a reversal. Neither establishes a gain over stock autofocus.

Reproduce the generated control without photographs on Python 3.13.7,
NumPy 2.5.5 and Pillow 13.0.0 on arm64 macOS.

```sh
.venv/bin/python -m unittest tests.test_xh1_residuals -v
.venv/bin/python -m tools.check_xh1_residuals --seed 344000 | shasum -a 256
```

Expected CSV SHA-256 is
`25110b490ac19b92bcfa7accce0abf4d8caa845f8a92c04a55234161ac7c10b9`.
For a local comparison append two matching, individually developed XNE
TIFF paths to the Python command. Keep the renders and logs private.

## Longer exposures between virtual lens moves

At `d9bf7dc`, test whether a longer integration while the lens is idle
helps the [dim AF-C replay](#weak-peak-recovery). Keep the frame rate,
travel limits, pause and delivery lag unchanged. The virtual sensor
can expose for half a frame period when the lens has settled for that
entire interval. Otherwise use the usual eighth of a period or skip
the reading if even that would overlap travel or settling. Estimate
velocity from the elapsed time between exposure midpoints and aim
from the latest midpoint. The motion and reversal runs must match
through the last observation before the return, including any move
triggered by that observation.

**Assumption.** At equal output brightness, four times the exposure
halves the amplitude of the added noise in the main experiment.
Each comparison uses the same noise blocks at the same frame indices.
The model averages eight samples along the depth trajectory, with no
lateral blur. No independent X-H1 exposure timing, phase noise or
per-frame gain control is established. The Mac supplies all signals.

- `pooled` and `paired` are the short-exposure weak-peak rules above.
  Pooled was the stronger moving comparator on the prior generated set.
- `anchor` changes only the paired velocity estimate. When the previous
  estimate was within 32 units of the current lens position exactly
  one period ago, average that estimate with the lens position before
  differencing. This reduces the effect of noise in a quiet reading.
- `duration` adds the longer window to paired with no noise benefit.
  `long` also halves the noise on longer exposures. `both` adds the anchor.
- `strict` uses both changes and retains the original 0.55 peak threshold
  for all matches. In development, weak matches in long exposures could
  start a move on a low-contrast patch and leave the lens away from the
  returning subject. Smoothing along the disparity axis also caused
  false moves at rest. Keep the original pixel comparisons.

### Continuous tracking results

The first three sets each use 16 generated textures at two contrasts
and 64 motion legs. The last uses 48 patches from two public X-H1 RAF
previews and 96 legs. Noise comes from the generated correlated bank
or the second ISO 6400 render pair above. Drop one frame in four in
the loss run, phase equal to the noise seed modulo four. Each row
counts three consecutive samples within 32 units during an eight-frame
leg. Reversals count changes in travel direction over an entire run.
One turn can be appropriate when the subject reverses.

| Texture seed and noise | Rule | Outbound holds | Return holds | Recovered after cover | Turns on one-way run | Turns on reversal run |
|---|---|---:|---:|---:|---:|---:|
| 348000 generated | Pooled | 6 | 2 | 16 | 13 | 28 |
| 348000 generated | Strict | 11 | 5 | 16 | 2 | 22 |
| 349000 rendered with loss | Pooled | 2 | 2 | 15 | 4 | 16 |
| 349000 rendered with loss | Strict | 7 | 1 | 16 | 3 | 19 |
| 350000 rendered | Pooled | 4 | 1 | 14 | 9 | 31 |
| 350000 rendered | Strict | 12 | 4 | 16 | 3 | 21 |
| 351000 public textures, generated noise | Pooled | 10 | 3 | 28 | 15 | 41 |
| 351000 public textures, generated noise | Strict | 22 | 6 | 29 | 5 | 42 |

Strict gained 12 moving holds and lost one versus pooled with rendered
noise and full delivery. It gained 17 and lost two on public textures.
On those textures pooled launched three times at rest and strict never
did. No strict run launched during a fully hidden exposure. The
duration-only control achieved zero holds across the three generated
texture sets and 16 on public patches. Exposure length alone did not
explain the gain. At contrast 8, strict never moved, so a return near
the starting position can look successful without tracking.

**Keep the default unchanged.** The improvement depends on a hypothetical
sensor benefit. The loss run traded one return hold and three additional
reversals for five outbound holds. Multiple crops, repeated schedules
and noise from a single burst cannot establish a stock camera advantage.

Run on arm64 macOS with Python 3.13.7, NumPy 2.5.5 and Pillow 13.0.0.
For 349000 and 350000 supply two matching, individual XNE TIFFs in
capture order. The originals and reports stay local.

```sh
.venv/bin/python -m unittest tests.test_xh1_integration -v
.venv/bin/python -m tools.check_xh1_integration --seed 348000
.venv/bin/python -m tools.check_xh1_integration third.tif fourth.tif --seed 349000 --loss
.venv/bin/python -m tools.check_xh1_integration third.tif fourth.tif --seed 350000
.venv/bin/python -m tools.check_xh1_integration --public artifacts/xh1-samples --seed 351000
```

Generated and public CSV SHA-256, respectively

- `463786a9a5d8af6e9e8c9f7a443155787958e7600e88c94e0c0f22d42adb3350`
- `9035ead0e2a4bc1bc58b0b35a27d84e664a5349becc20a5bb1c2ab1530422cae`

## Low-contrast retry at a settled lens

At `c755aad`, compare the [strict exposure rule](#longer-exposures-between-virtual-lens-moves)
with an optional retry after weak readings. These are Mac simulations
of split-pupil images. The phase data, exposure control, rates and
travel units have no X-H1 calibration. Guest firmware did not run.

Keep the original single and two-frame checks. For a longer retry,
require six consecutive pairs at one lens position and exposure duration.
Store up to five old 48 × 64 pairs (30,720 pixel bytes). A missing or
malformed input clears the history. A new estimate supersedes the
old window. No velocity estimate uses the combined result.

The newest pair must support the direction pattern of the older five.
Subtract the right view from the left, remove each column mean within
each half, then smooth the older difference template with weights
1:2:1 along each axis. Compare the unsmoothed latest difference to
the template interior. Require positive correlation in each half and
a mean above 0.10. Only then try the average horizontal differences of
all six pairs with centered four-row pooling and the 0.35 peak threshold.
Both half estimates must agree within half a pixel. Only an error
over 64 units can initiate this move.

### Stale readings

On 16 generated textures (359000–359015, contrast 8), take five
readings at each of four positive errors and vary the sixth. Repeat
over eight disjoint windows per texture and error. The table isolates
the six-frame calculation, even where an earlier estimate might already
have moved the lens. Each row has 512 windows sharing noise schedules.

| Latest image | Large estimates before latest check | Accepted |
|---|---:|---:|
| Same scene and error | 318 | 63 |
| Blank | 211 | 0 |
| Opposite phase | 192 | 0 |
| Same scene in focus | 282 | 0 |
| Scene shifted horizontally by 20 pixels | 213 | 0 |

The check rejected most genuine readings too. A matching difference
pattern cannot establish subject identity. Natural occlusions, lateral
motion and shared noise in the two views remain open.

### Faint target results

Use the same eight-period legs and three-sample hold as before. Each
cell gives the number of runs out of 16 at contrast 8. A departure
hold after the stop is counted from the same visible interval used
for recovery after cover. The last column excludes runs without motion.

| Noise and rule | Departure hold after stop | Recovery after cover | In tolerance at end of reversal | In tolerance there after moving |
|---|---:|---:|---:|---:|
| Generated, strict | 0 | 0 | 16 | 0 |
| Generated, six | 9 | 6 | 10 | 2 |
| Rendered, strict | 0 | 0 | 16 | 0 |
| Rendered, six | 11 | 7 | 9 | 5 |

**Keep the retry experimental.** Neither method held three samples on
a moving leg at low contrast. Strict stayed at the initial position.
The retry left seven rendered-noise runs outside tolerance after
reversal. With one frame in four missing, six consecutive pairs were
impossible and every recorded metric matched strict. The higher
contrast also gave identical results on both full-delivery sets.
On 48 public preview patches both rules held 32 of 96 moving legs.
Recovery rose from 31 to 32 and reversal finishes fell from 47 to 45.
Neither rule launched from a fully hidden exposure or moved at rest
in these trials. One burst provided the rendered patterns.

Reproduce on the same Mac environment as the preceding trial. The two
individual TIFFs come from shots 3 and 4 of the same ISO 6400 burst.
Keep all private inputs local.

```sh
.venv/bin/python -m unittest tests.test_xh1_faint -v
.venv/bin/python -m tools.check_xh1_integration --faint --seed 355000
.venv/bin/python -m tools.check_xh1_integration --faint --seed 356000 third.tif fourth.tif
.venv/bin/python -m tools.check_xh1_integration --faint --seed 357000 --loss
.venv/bin/python -m tools.check_xh1_integration --faint --seed 358000 --public artifacts/xh1-samples
```

## Observation before an AF-C rescan

Replay all 20 [pre-rescan windows](../evidence/xh1-af-response.csv).
Keep every recorded request unchanged. Ask whether the integer tracker
could identify an already focused subject before the recorded mode
change. Do not use the later drive as the deadline. An advisory result
must arrive strictly before mode. Compare total delivery and processing
delays of one eighth and one fifth of a simulated period, measured from
the end of the latest exposure. A late result counts as no advice.

At each position start a fresh tracker. Generate two trailing half-period
exposures one period apart ending at the final contrast frame. Require
both exposures to start after the recorded position reply. These are
hypothetical paired views. Only the final contrast output was observed.
Use the disc geometry and eight midpoint samples per exposure. Keep the
target, contrast score and future movements out of the estimator.

Compare four nested tests for evidence of focus.

1. The latest observation uses one pair and proposes zero correction.
2. Also require a valid centered gradient estimate within ±32 units.
3. Tighten that gradient limit to ±16 to allow for uncertainty.
4. Require the ±16 check on both consecutive observations.

Score against the ±32 tolerance at the mode tick. Count correct and
false indications separately. Include rejected observations in the
denominator. Stress each rule at constant errors of ±32, ±33, ±48 and
±64, and with a blank subject. Also switch from zero error to ±48
between exposures. Use the same noise for both signs. A false indication
in any control rules out using that check to suppress a rescan.

Use 16 generated textures at both contrasts from seed 384000, then
48 public X-H1 preview patches from seed 385000. Repeat generated
textures from 386000 with noise patterns from the two local ISO 6400
renders. Test gain 1 and 0.125, matching the noise bank to RMS 3
before the hypothetical twofold reduction for longer exposures.
These repeated windows and patches are paired simulator tests. They
are not independent physical measurements.

### Motion controls for the rescan check

The exploratory runs added 3000 to each seed. Two readings inside ±16
still gave 490 false indications on departures at 56 or 64 units per
period. Requiring the two residuals to differ by at most 8 reduced this
to 26 and retained 1,316 of 1,322 indications on the original windows
at the shorter delay. Limits of 4 and 2 withheld more correct readings.
Freeze 8 for the next comparison. Count failures even when both estimates
are consistent. Do not change a guest request.

Add 6000 to the original seeds for validation. Use the first archived
mode deadline and the shorter delay for the extra controls. Move from
zero error in both directions starting at the beginning of the final
exposure at 56 and 64 units per period. Also compare a stationary
subject at ±22 against an identical pair of exposures followed by
outward motion at 64 units per period. Only the latter exceeds tolerance
by the mode tick. Public patches and the source noise bank from local
renders are reused. Only the generated scenes and noise draws change.

### Rescan observation results

**Keep the guest rescan.** A zero correction sometimes means that the
tracker is waiting for confirmation. On the original bright generated
controls it proposed zero after all 64 jumps of 48 units. Checking two
signed residuals helped when motion began during the exposure. Even
the strictest rule still flagged some moving subjects as near focus.

The [per-source counts](../evidence/xh1-af-rescan-advice.csv) at
`f06125f` group the eight in-tolerance windows as near and the other
twelve as far. Those windows are unusually easy to separate. Errors
were 2 or 10 units in the near group and at least 130 in the far group.
All 20 windows fit a 100,000-tick delay. Only four fit 160,000 ticks,
including just one near window. The contrast read and later drive
timestamps do not establish the availability of paired images.

The entries below count indications on the final seeds across both
light levels and all three sources. Within tolerance, more indications
mean higher coverage. Outside tolerance, each indication is a mistake.
The stable column adds the 8-unit change limit to repeat.

| Condition | Trials | Zero | Gradient | Margin | Repeat | Stable |
|---|---:|---:|---:|---:|---:|---:|
| Near, 100,000 ticks | 1,792 | 1,327 | 1,326 | 1,326 | 1,318 | 1,314 |
| Near, 160,000 ticks | 1,792 | 165 | 165 | 165 | 165 | 165 |
| Far, 100,000 ticks | 2,688 | 0 | 0 | 0 | 0 | 0 |
| Static, 32 units | 448 | 116 | 95 | 1 | 0 | 0 |
| Static, 33 units | 448 | 93 | 78 | 1 | 0 | 0 |
| Jump to 48 units | 448 | 275 | 3 | 0 | 0 | 0 |
| Departure to 37 units | 448 | 332 | 331 | 323 | 322 | 15 |
| Departure to 43 units | 448 | 332 | 332 | 172 | 172 | 5 |
| Still at 22 units | 448 | 330 | 330 | 13 | 2 | 2 |
| Late motion to 33 units | 448 | 330 | 330 | 13 | 2 | 2 |

The stable check reduced departure errors from 494 to 20 out of 896
trials at a cost of four correct indications on the near windows.
It missed every static 32-unit case. Its two correct indications on
the still subjects became two false indications on the indistinguishable
late departures. It never indicated focus on a blank patch. The
measurements cannot establish a safe way to omit a scan, or what the
firmware would do afterward.

The [stateless C diagnostic](../runtime/pursuit.c) evaluates one pair
without a position or a target. It returns a signed residual only when
the gradient is within ±16 and the strict phase estimate is within ±32.
The host checks both results and the deadline. On the final inputs, a
soft-float Cortex-A7 Unicorn test returned the same acceptance and
signed value as native C on all 17,472 calls. Of these, 4,182 returned
a residual. The test image used 5,752 code bytes with unused functions
removed. Observed stack depth peaked at 1,688 bytes. Median, p95 and
maximum instructions per call were 57,663, 307,747 and 406,706.
These counts exclude rendering, image delivery, timing checks and
the host comparison. They cannot be converted into guest ticks or a
physical X-H1 deadline.

Run the following on the Mac. Omit `--validation` for the base inputs
or replace it with `--motion` for exploratory inputs. The stable column
on those earlier sets is retrospective. Each command prints separate
windows and signs. Sum by gain, delay and absolute error group for the
table. Keep the two local renders private.

```sh
.venv/bin/python -m unittest tests.test_xh1_rescan tests.test_phase -v
.venv/bin/python -m tools.check_xh1_rescan --validation
.venv/bin/python -m tools.check_xh1_rescan --validation --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_rescan --validation --renders third.tif fourth.tif
```

## Following faint subjects out and back

The [ARM budget trials](embedded-runtime.md#reusing-overlapping-phase-windows)
at 640,000 instructions had nine cases with more missed frames after the
optimization. All nine were faint reversals. In each one the earlier
build made zero moves. The target came back to a stationary lens.

Use the existing Mac six-frame simulation to test an extra source of
direction evidence. Keep all existing decisions. Only consider an extra
move when the six-pair estimate exceeds 64 units and the existing
latest-pair check fails. Build a brightness template from the previous
five sums of left and right views. Center each column within each half
and smooth the template with 1:2:1 weights along both axes. Require
correlation above 0.10 with the newest centered sum in each half.
Compare the newest centered left-minus-right signal with the four-pixel
horizontal difference of the template. Require agreement with the
candidate direction in each half and mean signed correlation above
0.10. Never reverse an old distance on the strength of a new sign.

Exploration used the ten generated textures from the budget trials.
A reversal-only retry and a lower 0.08 threshold each lost some
recoveries. Freeze 0.10 with either direction eligible. Keep the
six-frame baseline and guest behavior unchanged.

Compare full trials starting at 401000 with generated noise, 402000
with the same local rendered noise bank and 403000 with both public
preview sets. Repeat on 404000 with one frame in four missing. Use the
same long-exposure assumptions, gain and noise schedule as the strict
and six-frame comparison. On reversals require three consecutive frames
within 32 units during **each** stop, from the end of its eight-period
leg up to but excluding the next turn or release. Check the moving
legs separately. Report paired gains and losses, false moves at rest
or under cover, wrong directions, turns and missed frames.

Challenge the extra rule with the earlier stale-view test on new
textures from 405000 in both directions. Include a new control with
only 16 units of error on the last exposure. Also test the same noise
scaled from the two private renders. An added false move, lost
recovery or increase in hunting keeps the new rule experimental.

### Checking both ends of the retry

The latest-only check added no moves on the stale controls, yet
reversals at contrast 8 cost 39 more missed frames on generated noise
and 26 more with rendered noise. Many extra moves launched after five
or six periods with a six-frame estimate of only 65–120 units. A
correct direction at launch did not guarantee a useful destination.

Try one further restriction on extra moves. Build the same template
from only the middle four pairs. Independently require both the oldest
and newest pairs to pass the brightness and signed-gradient checks
against it, at the same thresholds. The original six-frame estimate
still supplies the distance. On the two exploratory sets this variant
held both stops on four rather than two faint reversal trials. Freeze
the three-way comparison before adding 5000 to each of the five
previous seeds. Reuse the public textures and rendered noise source.

### Confirming a six-frame retry

At seed 410008, a last exposure at +16 following five at +96, +128
or +256 produced corrections of +101, +128 and +224 in native C.
Each case reused the same final noise draw. The brightness-gradient
check rejected all three when applied independently. Using both checks
as requirements retained 192 of 263 correct isolated candidates on
410000 across the two noise sources. Freeze this intersection without
changing either threshold. Compare it with the existing rules on new
seeds 411000 through 415000 in the same order. Keep both positive
and negative controls and score lost holds as well as prevented moves.

### Faint return results

**Keep all three changes experimental.** The existing six-frame
retry remains optional. A single settled position can have enough
history to estimate direction but still have a stale distance. In
particular, the target can move inside tolerance on the last exposure.

The [paired results](../evidence/xh1-af-return.csv) at `e87923f`
cover 576 simulated trials per rule. The table isolates the 32
low-contrast textures with full delivery across two noise sources.
Each texture has four motion profiles. Both stops counts only the
reversal profile. Recovery requires three consecutive sharp frames
after the subject becomes visible in the occlusion profile. Misses
count visible frames with over 32 units of error. Better and worse
count trials with fewer and more misses than six, respectively.

| Rule | Both stops / 32 | Recovery / 32 | Reversals | Misses | Better | Worse |
|---|---:|---:|---:|---:|---:|---:|
| Six | 3 | 8 | 21 | 2,228 | — | — |
| Add latest gradient | 6 | 15 | 29 | 2,252 | 34 | 25 |
| Add both endpoints | 5 | 12 | 19 | 2,124 | 21 | 1 |
| Require latest gradient | 2 | 3 | 13 | 2,331 | 7 | 15 |

The endpoint rule gained two paired recoveries on generated noise and
none on rendered noise, with no paired losses. None of the four rules
held three frames during either faint moving leg. No rule launched at
rest or from a fully hidden exposure. At higher contrast, on the 48
public patches and when dropping every fourth frame, all reported
metrics matched six. The drop schedule prevents six consecutive
observations. Previously seen public scenes and the two local rendered
noise sources limit independence.

The [isolated retry controls](../evidence/xh1-af-return-stale.csv)
test 2,048 windows per condition across signs and noise sources. On
unchanged defocus, six accepted 269, latest 656, endpoints 420 and
confirmation 194. No rule accepted blank, opposite or shifted views.
Latest accepted two near views. Endpoints accepted one near view and
one exactly focused view. Both six and confirmation rejected all near
and focused controls in this batch. Earlier, six accepted three near
views at 410008. On that failure the same noise was used on the last
frame of each sequence. The [regression test](../tests/test_xh1_faint.py)
replays those six-observation windows in order. Confirmation blocked
the corrections but lost 75 useful readings on the new unchanged
controls. These isolated counts include windows a running controller
might have left earlier.

Reproduce with the two private TIFFs in capture order. The new modes
use only the Mac simulator. The original integer replay reports for
all 576 trials matched the prior build byte for byte. No guest request,
C runtime policy or physical lens setting changed.

```sh
.venv/bin/python -m unittest tests.test_xh1_faint tests.test_xh1_integration -v
.venv/bin/python -m tools.check_xh1_integration --gradient --seed 411000
.venv/bin/python -m tools.check_xh1_integration --gradient --seed 412000 third.tif fourth.tif
.venv/bin/python -m tools.check_xh1_integration --gradient --seed 413000 --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_integration --gradient --seed 414000 --loss
.venv/bin/python -m tools.check_xh1_integration --stale --seed 415000
.venv/bin/python -m tools.check_xh1_integration --stale --seed 415000 third.tif fourth.tif
```

For the motion summary, pair by texture, contrast and profile within
each command. Sum the two stop flags separately and count their
intersection per trial. The regained column counts nonempty
`first_three` values using the existing profile-specific start time.

## Early motion from three faint paired views

A six-frame retry can miss the chance to follow a departure. In the
48-unit simulation a single integer move from 1022 needs to cover
162–178 units after the first moving exposure or 210–226 after the
second to hold three consecutive positions during motion. Later single
moves miss this test. These ranges use the assumed launch delay, ramp
and ±32 tolerance. They are a diagnostic only.

On generated pilot textures 416000–416015, two-frame gradient ratios
were noisy and sometimes nearly singular. Fit three consecutive
half-period exposures instead. Require a settled pose and three
abstentions by the native integer controller. Check whether horizontal
shifts of the two pupil images in opposite directions align all six
views under constant velocity. Fit each half separately and jointly,
with no position, target, frame index or future image in the fit.

Freeze the pilot's 1/8-pixel grid, horizontal frequency bins 1–20,
vertical bins ±1–8 and 0.08 minimum mean signed gradient correlation.
The initial estimated error must be within 32, the latest magnitude
52–144 and growing at least 20 units per period. Require both halves
to agree on direction with peak correlations at least 0.12, errors
within 64 and speeds within 40. Limit speed to 64. Compare four rules.

- Six keeps the native controller alone.
- Direct adds the current estimated error without forecasting.
- Arrival aims for the end of travel using the existing intercept.
- Later aims 2.5 periods after capture, between two future sampling
  times. Account for the quarter-period exposure age in both forecasts.

Use new generated textures and noise from 417000, the local rendered
noise source from 418000, public patches from 419000 and one frame
missing in four from 420000. Preserve the shared move and reverse
prefix. Report sustained moving holds including and excluding the stop
sample, total moving error, post-motion misses, both stops, turns,
wrong directions and hidden launches. The first two sets use separate
textures. The rendered noise library and public patches are reused.

Stress fresh departures from 421000 at ±32, ±48 and ±64 units per
period. Pair continued motion with an identical first two periods
followed by a sudden stop. Include stationary depth with lateral
image shifts. Compare early decisions before the stop is observable.
Any spurious motion, loss of recovery or increased hunting keeps the
rule experimental. The existing C controller and guest requests stay
unchanged.

### Motion forecast timing follow-up

The two full-delivery faint sets at 417000 and 418000 gave 100,464
total absolute moving error for six, 89,215 for direct, 79,865 for
arrival and 77,453 for later. None of their 64 moving legs held three
frames. On the 421000 speed controls, arrival held six legs at speed 32.
Later missed all 96 sudden stops. A local quadratic fit to the joint
peak on the two faint sets also produced no moving holds.

A grid speed near 52 with estimated errors around 91 and 103 puts
the arrival and later proposals on opposite sides of the narrow
48-unit hold interval. Try the midpoint of these two bounded proposals.
This choice explicitly uses the earlier 48-unit results. Keep the
other four rules for comparison. Use fresh sets starting at 422000
through 426000 in the same order. Test both signs and include speeds
36, 44, 52 and 60 between the earlier controls. Check gains outside
speed 48 and compare sudden stops against aiming directly at the
estimated position. Do not adopt a rule on the strength of matching
one speed or schedule.

### Three-frame motion results

**Keep the forecast on the Mac and opt-in.** At `5cd92f4` the midpoint
aim held four of 64 faint moving legs. Three were outbound, one was a
return. All four holds ended before the subject stopped. Performance
depended on speed and noise. Sudden stops favored direct corrections.

The [motion replay](../evidence/xh1-af-flow.csv) covers 576 trials per
rule. Below, sum the move and reverse rows at contrast 8 with full
delivery, seeds 422000 and 423000. Outbound samples count once in
move and return samples once in reverse. Moving error is the sum of
absolute position errors over 512 samples. The later miss count uses
the original visible interval beginning 16 periods after departure.
Turns count actual travel reversals in both runs. Both stops requires
a hold at each destination during the same reversal run.

| Aim | Sharp samples | Moving holds | Moving error | Later misses | Turns | Both stops / 32 |
|---|---:|---:|---:|---:|---:|---:|
| Six | 19 | 0 | 100,183 | 1,320 | 20 | 5 |
| Direct | 25 | 0 | 88,415 | 1,343 | 25 | 4 |
| Arrival | 40 | 0 | 80,752 | 1,365 | 26 | 5 |
| Later | 53 | 0 | 80,720 | 1,372 | 31 | 3 |
| Midpoint | 49 | 4 | 83,137 | 1,338 | 30 | 4 |

Midpoint reduced moving error by 17.0% versus six and 6.0% versus
direct. It added ten reversals and 18 later misses versus six. At
422007, the first 210.7-unit move produced consecutive errors of 31,
17 and 31, then 79 and 127. The return leg missed every sample.
The [test](../tests/test_xh1_flow.py) preserves that distinction.
A short hold is insufficient evidence of continuous tracking.

No method launched on a fully hidden exposure or at rest. At contrast
32 the extra rule never triggered. On public textures, six and midpoint
both held 32 of 96 legs including the stop sample. Midpoint added three
turns and lost one return recovery. The missing-frame run had no extra
midpoint proposals. These are simulated views of generated textures
and reused public preview patches. One private burst supplied noise
patterns, with the same assumed benefit from longer exposures.

#### Surprise stops and lateral motion

The [independent speed controls](../evidence/xh1-af-flow-speeds.csv)
use 16 more faint textures, both directions and seven speeds. They
reuse each initial sequence for continued motion and a sudden stop
at the second period. Every proposal through that exposure matched
between the two futures. Error sums cover the same eight samples.
The hold check excludes the eighth sample and on stop trials can
include the last moving sample.

| Aim | Continuing holds / 224 | Continuing error | Stop holds / 224 | Stop error |
|---|---:|---:|---:|---:|
| Six | 0 | 379,537 | 0 | 159,314 |
| Direct | 0 | 328,026 | 75 | 118,561 |
| Arrival | 8 | 284,399 | 12 | 144,458 |
| Later | 4 | 273,113 | 2 | 157,460 |
| Midpoint | 7 | 278,267 | 7 | 150,898 |

All seven continuing midpoint holds occurred at speeds 32 or 36.
None of the 32 controls at speed 48 repeated the earlier gain.
Equal lateral shifts of zero, one or two pixels per period, in
either direction, produced zero launches across 80 controls per rule.
The lateral test wraps the image between exposures. It omits motion
blur, mixed depths and subject changes.

#### Cost and reproduction

The [host estimator](../tools/check_xh1_flow.py) evaluates 637 motion
hypotheses using normalized cross correlations for the 15 possible
pairs of six views. Its cached NumPy arrays use 123,080 bytes and
three retained exposure pairs use 18,432 more, excluding temporary
arrays, object overhead and the native controller. On the arm64 Mac,
50 warm passes over the first three half-period exposures ending at
departure plus two periods for textures 422000–422015 returned 200
estimates and 600 abstentions. Median estimate time was 0.526 ms and
p95 was 0.539 ms. Median abstention time was 0.055 ms. Timings cover
`departure` alone. There is no demonstrated target budget, access to
paired images, stock-camera comparison or effect on guest behavior.

Run with the same Python environment as the other paired-view tests.
Use the two private TIFFs locally in capture order. Sum metrics by
source, contrast, profile and rule. Pair by texture within each group.
The summary's proposals count is extra proposals before the release
deadline check. The control table separates signed speeds and shifts.

```sh
.venv/bin/python -m unittest tests.test_xh1_flow -v
.venv/bin/python -m tools.check_xh1_integration --flow --seed 422000
.venv/bin/python -m tools.check_xh1_integration --flow --seed 423000 third.tif fourth.tif
.venv/bin/python -m tools.check_xh1_integration --flow --seed 424000 --public artifacts/xh1-samples
.venv/bin/python -m tools.check_xh1_integration --flow --seed 425000 --loss
.venv/bin/python -m tools.check_xh1_flow --seed 426000
```

### Preview during a faint forecast

Can a fresh view distinguish a stop from continuing motion before the
virtual lens reaches the midpoint forecast? At the next frame plus
the usual processing lag, even a 256-unit triangular move is already
braking. Start with at most 32 units of lead beyond the direct estimate.
Test keeping that cap, always extending to the original midpoint and
extending only if a new half-period exposure favors continuation over
a stop at the previous frame. Use the existing acceleration, dwell
and release checks. Preserve the actual motion up to the decision.
Compare against direct and uninterrupted midpoint on the same trials.

Use 426000 for development. Reserve 427000 with generated noise and
428000 with the local rendered differences for evaluation. Repeat
the signed speed, sudden stop and lateral controls. Compare error
and three-sample holds on continuing motion, overshoot and final
three samples on stops. Report the extension rate for both futures.
Keep the experiment off the default path if it sacrifices tracking
or fails to distinguish the two futures.

#### Moving preview results

**Keep the preview experimental.** On the [two reserved sets](../evidence/xh1-af-flow-preview.csv),
the preview recovered some moving accuracy compared with the cap alone,
but lost nine final holds after stops. The cap itself explains most of the
improvement over the uninterrupted midpoint on stops. Even always extending
lost nine moving holds compared with the uninterrupted forecast.

| Method | Moving holds / 448 | Moving error | Final stop holds / 448 | Stop error | Total overshoot |
|---|---:|---:|---:|---:|---:|
| Direct | 0 | 649,027 | 163 | 227,434 | 991 |
| Midpoint | 24 | 546,006 | 10 | 300,231 | 18,362 |
| Cap | 1 | 615,902 | 112 | 238,027 | 5,221 |
| Always extend | 15 | 548,499 | 10 | 299,549 | 18,362 |
| Preview | 4 | 593,782 | 103 | 240,543 | 5,779 |

A preview covers eight samples of the actual capped trajectory in the
half-period ending one frame after the original shutter close. Compensate
for mean lens travel. Compare the two new views with the six prior views
aligned by the original velocity fit. Require each half of the image to
favor continuation and reach 0.12 normalized correlation. At decision
time, 0.2 periods after the new shutter close, resume acceleration from
the current braking state or keep the cap. Missing views preserve the cap.
Only the three-frame supplement can request this check. The native
controller never consumes a moving exposure.

Across 139 eligible matched launches at frame three, 45 extended only
when motion continued, ten extended in both futures and 84 in neither.
These paired decisions isolate the first new exposure after the surprise
stop. Later opportunities may differ between runs. All 160 fixed or
lateral controls per method stayed still. No method kept the final three
samples sharp on continuing motion. Trials reuse texture and noise across
speeds and directions. They are simulations on the Mac. Neither access to
these views nor this exposure and travel schedule is verified on an X-H1.

Reproduce at `61296e0` with the same local TIFFs in order as above.

```sh
.venv/bin/python -m unittest tests.test_xh1_flow tests.test_xh1_moving -v
.venv/bin/python -m tools.check_xh1_flow --preview --seed 427000
.venv/bin/python -m tools.check_xh1_flow --preview --seed 428000 --renders third.tif fourth.tif
```

Group by noise source, rule and case (speed zero, continuing, stopped)
and sum the numeric metrics. Each trial uses the previous eight-sample
error and moving hold definitions. Final holds require all last three
errors within 32 units. Overshoot sums the worst positive excursion per
stop in the original direction, counting all commanded endpoints through
settling. Eligibility includes commands whose preview would fall beyond
the last available frame. The paired columns count only decisions due
from frame four. Rendered differences come from the same private burst
as before, applied to new generated textures. They provide no ground
truth about the physical lens.
