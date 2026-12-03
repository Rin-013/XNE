# Desktop handoff checklist

Start with the development branch, not main (draft PR remains open).

```powershell
git clone -b bootstrap/xne https://github.com/Rin-013/XNE.git
cd XNE
.\tools\desktop_check.ps1
python -m unittest discover -s tests -v
python -m xne.stress --episodes 40
```

If already cloned, inspect status and fetch changes without discarding local modifications. Ensure the working tree is clean before updating the branch. Review AGENTS.md and SAFETY.md. C parity test requires a compatible C compiler on PATH; if absent it is skipped, not a pass. CI additionally cross-compiles and uses QEMU Cortex-A7 for functional checks, not performance measurement or FujiMod emulation.

Optional local training: install PyTorch appropriate for the PC, use the commands in docs/embedded-runtime.md. The CI ML smoke workflow tests the pipeline using a short training run, not a performance gate. Keep weights and raw camera data local.

## Initial swarm tickets
- Lead: capture repository commit and environment, coordinate separate worktrees; no concurrent physical device sessions.
- Runtime: inspect ARM build, test numerical edge cases, benchmark only host and emulator; plan scalar vs NEON conditional on verified capability.
- AF: train on synthetic episodes, compare all stress scenarios, investigate failures; design trace schema with independently measured ground truth.
- Firmware: obtain correct official firmware locally only after reviewing terms; fingerprint using xne.firmware_inventory, follow docs/emulator-port.md.
- Tether: follow docs/first-session.md only after explicit owner approval, document actual supported interfaces and frame timing.
- QA: reproduce every result, distinguish unmeasured assumptions, review any proposed camera experiment.

No live camera writes or firmware changes. Stop if any workstream lacks independent evidence. The owner must approve physical actions individually.
