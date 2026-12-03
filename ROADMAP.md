# Research roadmap

| Gate | Evidence required |
|---|---|
| M0 | Reproducible host simulation and unit tests |
| M1 | USB capability inventory and hardware evidence, with unknowns explicit |
| M2 | Offline firmware characterization and exact-model emulator port |
| M3 | Real trace replay and classical vs neural evaluation |
| M4 | Documented tethered overlay, measured latency |
| M5 | Target inference benchmark: worst-case latency, peak RAM, power, deadline impact |
| M6 | Approved reversible integration and demonstrated fallback |
| M7 | Independently benchmarked photography modules |

Proposed targets, not promises: >=15% relative reduction in median acquisition latency and >=10% reduction in tracking error vs strongest applicable baseline; no increase in failed acquisitions, hunting or p95 latency. Evaluate per lens, light, motion and subject type. Pre-register thresholds and held-out sets.

Future modules: MotionNet, EyeNet, BirdNet, ExposureNet, SceneNet, StabilizationNet, NoiseNet, RAW stacking and focus bracketing. Pixel shift is speculative. Do not implement physical stabilization control before safety and calibration gates.
