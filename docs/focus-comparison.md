# Offline focus comparison

On the M2 Mac, starting at e44b25e with the five-observation fit added,
Python 3.13 and PyTorch 2.15.0 on CPU, run from the activated venv.

```sh
python -m xne.train --epochs 12
python -m xne.stress --seed 4000 --episodes 100 --model artifacts/focusnet.pt
```

FocusNet used initialization seed 42 and training episodes 10000–10159.
Each scenario reused seeds 4000–4099 across policies. The table shows the
percentage of simulated ticks within 0.025 of the target after latency
and travel limits. No real lens measurements were used.

| Scenario | Reactive | Velocity | Alpha-beta | Five-sample fit | FocusNet |
|---|---:|---:|---:|---:|---:|
| Nominal | 17.13 | 34.26 | 39.53 | 43.52 | 31.34 |
| Low signal | 14.02 | 14.50 | 19.81 | 20.10 | 15.66 |
| Fast motion | 12.20 | 20.96 | 17.44 | 22.68 | 20.40 |
| Stale | 16.26 | 25.57 | 32.48 | 34.78 | 24.64 |
| Slow lens | 10.90 | 14.97 | 16.61 | 18.46 | 12.73 |
| Biased | 15.64 | 27.81 | 27.92 | 30.84 | 28.87 |
| Compound | 8.84 | 9.57 | 10.12 | 10.70 | 9.28 |

Keep the five-sample predictor as a classical benchmark. It fits a line
through up to five recent observations and reflects predictions at the
simulation boundaries. That last assumption favors trajectories like
those in this simulator. FocusNet gets three observations and no explicit
reflection. It achieved lower mean absolute error than the fit in nominal,
fast and biased scenarios. The fit also took longer to acquire at p95
than velocity in the stale case (21.05 vs 18.10 ticks). Neither method
is validated for camera use or runs inside the guest.

## Sustained tracking on held-out motion

**Keep the five-sample fit as a baseline.** The new seven-sample
`TurnVelocity` fit performed best on tracking error in every original
scenario, all of which simulate a subject bouncing off hard boundaries.
The midrange control exposed a weakness. As the subject changed speed
and reversed away from the edges, the new predictor took longer to
confirm focus and failed more often. It remains a host experiment.

The arrows compare the five-sample fit with the new predictor.
Each row covers 250 paired episodes. Error is mean absolute distance as a
percentage of the simulated focus range. Confirmation requires three
consecutive ticks in tolerance after commands can arrive. Median and p95
are ticks among successes. Intervals are paired 95% bootstrap estimates
of new minus baseline, in percentage points or ticks. Failures are counts.
Reversals are means per episode.

| Scenario | Error % | Error difference | Median | Median difference | p95 | Failures | Reversals |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nominal | 7.08 → 3.77 | [-3.66, -2.97] | 9 → 9 | [-0.5, 0] | 40.2 → 22.0 | 1 → 0 | 45.4 → 14.4 |
| Low signal | 9.39 → 6.79 | [-2.87, -2.34] | 37 → 25 | [-17.5, -4] | 136.0 → 95.0 | 23 → 0 | 55.8 → 43.9 |
| Fast motion | 10.67 → 7.40 | [-3.52, -3.03] | 21 → 25 | [-2, 7] | 111.8 → 92.5 | 4 → 0 | 38.5 → 17.0 |
| Stale observations | 8.48 → 4.78 | [-4.05, -3.34] | 10 → 10 | [-2, 0] | 62.0 → 26.0 | 4 → 0 | 49.0 → 19.1 |
| Slow lens | 15.32 → 12.74 | [-2.75, -2.40] | 25 → 24 | [-2, 2] | 130.0 → 104.0 | 25 → 17 | 26.6 → 14.9 |
| Biased observations | 7.73 → 5.04 | [-2.98, -2.38] | 13 → 12 | [-2, 0] | 52.2 → 40.5 | 1 → 0 | 44.6 → 15.6 |
| Compound | 16.47 → 13.52 | [-3.15, -2.75] | 58.5 → 52 | [-18, 2.5] | 159.9 → 147.5 | 48 → 23 | 32.7 → 26.1 |
| Midrange control | 5.01 → 6.36 | [1.28, 1.44] | 17 → 21 | [1, 6.5] | 53.2 → 57.0 | 41 → 57 | 31.5 → 9.6 |

Only low signal met both the 15% median and 10% tracking improvement
targets against the five-sample fit with no regression in p95, failures
or reversals. Confirmation improved from 37 to 25 ticks and error fell
27.8%. Even then the lens was in tolerance only 25.3% of the time.
Fast motion improved in mean error and p95 but median confirmation
slowed by four ticks. Its interval includes zero.

In the separate control, mean error increased 27.1% despite fewer lens
reversals. The simple velocity estimate had the lowest error (4.47%)
and fewest failures (13) there, but averaged 60.6 reversals. Fewer
direction changes can reflect missed turns. FocusNet did not lead on
tracking error in any scenario. Keep the control in future experiments
and use fresh test episodes. These comparisons provide no evidence of
a gain over stock X-H1 autofocus.

### Reproduction

Use commit `53e3b3d` and the [frozen protocol](evaluation.md#sustained-autofocus-comparison).
The original run used Python 3.13.7, CPU PyTorch 2.15.0, NumPy 2.5.5
and Apple clang 21.0.0 on Darwin 27.2.0 arm64. From the activated venv
with the existing checkpoint, run

```sh
python -m xne.stress --model artifacts/focusnet.pt --paired --seed 55000 --episodes 250
```

The [six-policy results](../evidence/sustained-focus.csv) include p99,
time in focus and total travel. The raw JSON stayed local with SHA-256
`f2bf8cf41d8cdbf20e80425855653255aa70e42beb3bb44d7ba075ca5571da3d`.
Omit `--model artifacts/focusnet.pt` to run all classical methods
without PyTorch. Stress schema v2 retains the earlier first-hit fields
and reports sustained confirmation separately.

## Learning from overshoot

On 250 fresh centered sinusoidal tracks the adaptive correction cut
mean error by **60.4%** against velocity, the strongest earlier method
on this metric. The paired 95% interval for the change was −2.99 to
−2.63 percentage points of the virtual range. Median confirmation time
fell from 17 to 13 ticks against the five-sample fit, the previous
latency leader. The paired interval for the change was −6 to −2 ticks.
Only the centered control met all the improvement and regression
criteria against all three designated comparators.

`AdaptiveTurn` tracks how far earlier forecasts overshot later
observations. It learns a correction toward the middle of the simulated
focus range when earlier predictions consistently went too far outward.
It has no input identifying the scenario or the true direction change.
Its midpoint assumption limits transfer to other subject distances.

Each arrow compares `TurnVelocity` with `AdaptiveTurn` on the **same**
new episodes. Errors are percentages of the simulated range. Turn error
covers the tick at each reversal and the following five ticks. Median and
p95 are confirmation ticks among successes. Failures are counts out of
250. Reversals count changes of lens travel direction per episode.

| Motion | Mean error | Turn error | Time in focus % | Median | p95 | Failures | Reversals |
|---|---:|---:|---:|---:|---:|---:|---:|
| Centered | 6.70 → 1.84 | 8.46 → 1.74 | 18.8 → 83.4 | 19.5 → 13 | 67.6 → 23.6 | 62 → 0 | 9.7 → 9.0 |
| Noisy and stale | 9.30 → 5.32 | 8.70 → 4.94 | 15.6 → 31.5 | 39 → 27 | 137 → 76.1 | 64 → 0 | 34.1 → 38.6 |
| Irregular | 4.39 → 2.50 | 6.01 → 2.13 | 35.1 → 67.7 | 15 → 13 | 39 → 21 | 0 → 0 | 10.4 → 8.5 |
| Off center | 4.17 → 3.77 | 5.42 → 4.55 | 35.9 → 43.8 | 14.5 → 14 | 37.7 → 36.1 | 0 → 0 | 12.3 → 10.0 |

**Keep the correction experimental.** On the noisy control, reversals
increased. On irregular motion, the median gain against the five-sample
fit was only 7.1%. Off center, velocity and the five-sample fit both
beat the adaptive method on mean error. FocusNet led there with 3.03%
error and a median of 12 ticks but averaged 83.6 reversals per episode.
The original seven stress scenarios also show costs. With stale inputs,
p95 confirmation rose from 26 to 34.1 ticks against the edge-turn fit.
In the compound scenario, failures rose from 19 to 22 and median time
rose from 38 to 46 ticks. No predictor passes across conditions.

### Reproduce the reversal test

Use commit `b6d5b69` and the [follow-up protocol](evaluation.md#reversal-follow-up).
The original run used the existing FocusNet checkpoint with CPU PyTorch
2.15.0, Python 3.13.7, NumPy 2.5.5 and Apple clang 21.0.0 on Darwin
27.2.0 arm64. From the activated venv run

```sh
python -m xne.stress --model artifacts/focusnet.pt --paired --seed 58000 --episodes 250
```

The [seven-policy summary](../evidence/reversal-focus.csv) includes
all 11 scenarios, with 95% intervals for adaptive minus each of the
three designated baselines on their respective rows. Errors in the CSV
are fractions of the range. Blank cells indicate measures outside the
protocol for that row. A separate batch calculation from the same base
forecasts reproduced mean error, turn error, in-focus fraction, median
confirmation, failures and reversals for the four adaptive controls.
The local schema v3 JSON has SHA-256
`fc942701f823db064acfa2f919a082071cdd819798fe682de504b054890a5577`.
No real or emulated X-H1 firmware took part in this host simulation.

## Learning the motion center

A subject moving through one side of the virtual range benefits from a
correction centered on observed motion. The `local_turn` variant of
`AdaptiveTurn` estimates the position and error means from past forecasts
once their matching observations arrive. It uses no subject location
labels. The estimate is specific to one uninterrupted track.

| Off-center motion | Mean error | Time in focus | Median ticks | p95 ticks | Reversals |
|---|---:|---:|---:|---:|---:|
| FocusNet | 3.04% | 56.2% | 14 | 34 | 83.6 |
| Fixed center | 3.67% | 45.6% | 13 | 32.55 | 9.7 |
| Learned center | 2.02% | 80.2% | 12 | 22 | 9.6 |

All three confirmed focus in every one of the 250 paired off-center
trials. Mean absolute error is a percentage of simulated travel. The new
method reduced it 33.4% relative to FocusNet. The 95% paired interval
for the difference was −1.05 to −0.99 percentage points. Median
confirmation fell by 14.3% against FocusNet, below the 15% target.
Its difference interval was −3 to 0 ticks. Against the fixed center it
was −1.5 to 1 ticks. Neither interval establishes faster acquisition.

Mirroring the same trials preserved the learned method's scores. When
subjects stopped, the learned method averaged 6.7 direction changes in
the final 60 ticks, versus 34.7 for FocusNet and 8.1 with a fixed center.
Stationary error was 1.34%, slightly worse than the fixed center's 1.25%.
The new method can still hunt when the subject is stationary.

**Keep both corrections experimental.** Learning the center increased
mean error relative to the fixed center in all seven original stress
scenarios. On centered motion time in focus fell from 83.0% to 79.1%.
On noisy motion median confirmation rose from 27 to 34 ticks. These
synthetic inputs do not establish a way to obtain reliable position
observations from an X-H1 or a gain over its stock autofocus.

### Reproduce the off-center test

Use commit `0b2d42f`, the [frozen protocol](evaluation.md#off-center-tracking)
and the same CPU checkpoint. The run used Darwin 27.2.0 arm64, Python
3.13.7, PyTorch 2.15.0, NumPy 2.5.5 and Apple clang 21.0.0.

```sh
python -m xne.stress --model artifacts/focusnet.pt --paired --seed 60000 --episodes 250
```

The [eight-policy results](../evidence/off-center-focus.csv) include
all 13 scenarios. The last four columns on the neural and adaptive rows
are paired 95% intervals for learned minus baseline. Errors are fractions
of the range. A separate batch fit from the same base predictions reproduced
the key measures on the off-center, mirror and stop controls. The local
schema v4 JSON has SHA-256
`26da2ae2246841c532f9dc10895aaf1599f1511377c10f9c7dd639590768a37b`.
