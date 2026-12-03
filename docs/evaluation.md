# Evaluation contract

The simulator is synthetic and one-dimensional. It is not a model of stock Fujifilm AF. The observation is normalized focus position, not actual phase pixels or subject tracking. Results cannot establish real camera speed.

Run `python -m xne.stress --seed 2000 --episodes 40` for seven scenarios. Optional `--model artifacts/focusnet.pt` adds the trained predictor. Training seeds 10000–10159 are excluded. Default training distribution is nominal; stress scenarios test shifts in noise, motion, stale observations, lens lag and measurement bias. A held-last observation does not reproduce real PDAF dropout.

Compare with reactive, velocity and stateful alpha-beta filter (fixed baseline parameters, reset each episode). Record seed, model SHA-256, software commit, compiler, dependencies, per-scenario metrics and raw output. Report failure rate alongside conditional acquisition latency; a lucky first in-focus frame is not sustained acquisition. In-focus fraction is an additional tracking metric. No retuning on final held-out data.

Before claiming real improvements, define sustained acquisition and matched lens, AF settings, subject, illumination, latency, error and power measurements. Collect independently annotated ground truth and use paired repeated trials. Report confidence intervals, p95/p99 latency, failure rate and movement/hunting. A model that loses to the best baseline stays experimental.
