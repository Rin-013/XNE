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
