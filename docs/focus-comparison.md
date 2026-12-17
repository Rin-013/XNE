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
