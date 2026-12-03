# FocusNet fixed-point runtime

An original portable C99 inference kernel for the existing 4–16–16–1 synthetic predictor. It is not camera firmware, and it uses no peripheral or device APIs.

- 336 signed INT8 weights; 33 INT32 Q12 biases; three per-layer shift bytes (plus compiler-dependent struct padding).
- 336 dense multiply-accumulates per prediction; Q12 signed activations; 64-bit accumulators and saturating conversion; 33-entry sigmoid table with linear interpolation.
- Explicit scratch arrays total 66 bytes; actual stack usage, code size and cycles must be measured for the eventual compiler/ABI.
- C/Python integer parity is checked on randomized and extreme inputs. A floating-point fixture checks approximation error, not trained-model accuracy.
- No heap, dynamic allocations, clock manipulation or device writes.
- Scalar C first. NEON backend is a future task after verified target support. Do not infer camera performance from host or QEMU.

Train and export from the repository root:
```sh
python -m pip install -r requirements-ml.txt
python -m xne.train --epochs 12 --output artifacts/focusnet.pt
python -m xne.export_fixed artifacts/focusnet.pt
python -m unittest discover -s tests -v
```

Export writes a local C header and reports held-out synthetic float/fixed output differences and closed-loop metrics vs reactive/velocity. A model with poor tracking or quantization errors is rejected by the research lead; no real AF claim follows from the fixture.

Future: profile memory/latency on real target under separately authorized temporary execution. Measure p50/p95/p99/max latency, stack, free RAM, deadline interference, power/thermal effects and fallback. For 60-signal AF model, define the exact observed signal schema before changing input dimensionality.
