# XNE — X-H1 Neural Engine

Open research into hardware-aware ML, predictive autofocus and computational photography on Fujifilm X-series cameras, starting with X-H1 / X-Processor Pro. GPL-3.0; unaffiliated with Fujifilm.

**Host-only research prototype. No firmware image, device control, or measured real-camera gains.**

Start with [AGENTS.md](AGENTS.md), [swarm investigation](docs/swarm.md), [safety](SAFETY.md), [roadmap](ROADMAP.md), [architecture](docs/architecture.md) and [hardware evidence](evidence/hardware.json).

Python 3.10+, from repo root:
```sh
python -m unittest discover -s tests -v
python -m xne.benchmark --seed 42 --episodes 40
python -m xne.budget --mmacs 1 --fps 30 --throughput 100
```
Optional ML experiment (install appropriate PyTorch for your platform):
```sh
python -m pip install -r requirements-ml.txt
python -m xne.train --epochs 12 --output artifacts/focusnet.pt
python -m xne.benchmark --model artifacts/focusnet.pt --episodes 40
```
Synthetic simulation is not a reproduction of stock AF. Compare neural methods with classical predictors and validate with camera traces before hardware integration.

## First camera session

Follow [docs/first-session.md](docs/first-session.md) for Windows USB snapshots, offline metadata analysis, and firmware fingerprinting. The tools do not open or command a camera. Hardware measurements remain unverified until an owner-operated session.

## Embedded inference and emulator research

See [fixed-point runtime](docs/embedded-runtime.md) and [offline emulator port work package](docs/emulator-port.md). The C runtime runs host-side only; no camera firmware integration. On Windows run `./tools/desktop_check.ps1` to inventory local prerequisites without installing software.

## Synthetic stress evaluation

Run `python -m xne.stress --episodes 40` (optionally `--model artifacts/focusnet.pt`). See [evaluation contract](docs/evaluation.md). Results are not X-H1 measurements.
