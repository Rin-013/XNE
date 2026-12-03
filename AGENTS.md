# Fable / local swarm handoff

Mission: improve the actual X-H1, not simply build a generic AI camera demo. Work on independent branches and coordinate through a single lead. Read SAFETY.md first.

1. Run tests and benchmark; record commands, seed, commit, environment and raw outputs. Audit implementation and train FocusNet.
2. Assign parallel workstreams in docs/swarm.md: USB observer, tether API research, firmware research, emulator, hardware evidence, autofocus, model optimization, independent validation.
3. Keep hardware access exclusive to a single owner-approved operator; all others analyze captured evidence offline. No autonomous commands to camera. Start with passive USB descriptors and approved vendor software traffic only.
4. Maintain source/version/measurement/confidence in evidence/hardware.json. No guessed memory maps, CPU clocks or camera capabilities.
5. Compare neural model against strong classical predictors on disjoint episodes, then independently collected real traces. If neural loses, keep classical method.
6. Make small commits, retain logs locally, respect third-party licenses. Do not upload firmware binaries, dumps, keys, identifiers or personal photos.
7. Report blockers and negative results. No flashing, persistence, raw undocumented commands, or hardware actuation without separately approved gates.

First owner-operated hardware session: follow docs/first-session.md. Begin with the PowerShell PnP snapshots and xne.usb_inventory comparison. Offline analysis tools are xne.trace_summary and xne.firmware_inventory. Do not capture or share raw personal data.
