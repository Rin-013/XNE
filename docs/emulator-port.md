# X-H1 emulator port: offline work package

Upstream reference: https://github.com/justjake/fujimod/tree/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0

This is a research plan, not a working port. Keep upstream checkout separate from XNE, verify license and terms, and never publish vendor images or extracted proprietary code. No camera commands required.

| Stage | Output | Exit evidence |
|---|---|---|
| 0 | Reproducible pinned upstream build | Related-model upstream tests pass locally |
| 1 | X-H1 official package inventory | Version, length, SHA-256, acquisition provenance, local file |
| 2 | Identify parser coverage and exact body ID | Offline parser output, sections, hashes, unresolved features |
| 3 | New exact-model catalog hypotheses | Every field has source, confidence and validation plan |
| 4 | Initial offline execution | Reproducible entry point and first unsupported dependency |
| 5 | Incremental peripheral models | Tests based on independent exact-model evidence |
| 6 | AF/live-view research | Trace-backed task and buffer hypotheses; no physical actuation |

Use upstream documentation and CLI help rather than inventing commands. Start with XPP CPU config and sibling X-T2/X-T20 catalog records; do not reuse body-specific register values, RAM sizes, startup state or calibration. X-H1 has IBIS and may differ significantly. Keep emulator synthetic inputs marked synthetic and do not treat emulator ticks as real cycles. Record all failures and unmodeled hardware.

Parallel work: one agent owns upstream emulator changes; another package provenance; another test fixtures; QA reviews evidence. No flashing, service mode, raw opcodes or temporary hardware execution is part of this package.

## Updated upstream inspection

See [emulator-bringup.md](emulator-bringup.md) for the newer pinned revision, concrete build commands, observed X-H1 records and application-entry versus ROM-boot distinction.
