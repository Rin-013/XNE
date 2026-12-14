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
