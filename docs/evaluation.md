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
