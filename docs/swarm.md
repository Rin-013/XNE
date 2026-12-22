# Local swarm — X-H1 investigation

## First physical session (owner-operated)
Back up images. Use a charged battery and data-capable USB cable. Set Setup > Connection Setting > PC Connection Mode > USB Tether Shooting Auto, following the official manual. Connect to Windows. Start with Device Manager or Microsoft USBView descriptor inventory. Do not replace drivers. If needed, use official Fujifilm tether software with passive USBPcap/Wireshark capture of ordinary, separately approved operations. Capture only the camera's traffic, isolate private content, save locally. Disconnect if camera behaves unexpectedly. Restore original settings afterward.

USB exposes interfaces and documented operations, not inherently CPU RAM, flash, clocks or raw PDAF. No blind opcode scanning or arbitrary memory access. Each live interaction has a named human-approved operator; other agents consume immutable sanitized evidence. The owner can stop at any time.

| Agent | Workstream | Deliverable |
|---|---|---|
| Lead | Coordinate and approve offline work | Dependency graph, daily summary, evidence review |
| USB | Passive descriptors, normal traffic | VID/PID, interfaces, endpoint types, trace index |
| Tether | Review official APIs and libgphoto2 | Capability matrix, supported read-only calls, latency plan |
| Firmware | Authorized offline analysis | Hash/version, file layout, architecture evidence, function hypotheses |
| Emulator | Fujimod exact-model support | Reproduction steps, missing peripherals, trace comparison |
| Hardware | Public docs/teardowns and evidence | ISA, clocks, RAM, accelerators, each sourced or unknown |
| AF | Replay and classical controls | Trace schema, predictive baseline, evaluation |
| ML | Tiny networks and quantization | Trained model, RAM/MAC estimates, latency |
| QA | Independent verification | Reproducibility, privacy/license/safety and go/no-go |

Parallelize analysis, not camera commands. Put public notes in evidence/, local captures in data/local/. Record exact model, firmware version, mode, tool version, timestamp, hash, evidence, confidence, and counterevidence. Redact serials. USB inventory can start immediately; deep firmware analysis can proceed without a connected camera.

## Native macOS work session — 2026-12-03

The lead integrates `bootstrap/xne` (starting at `b0df6bd`). Separate agents
own native test/preflight validation, exact-model application-startup analysis,
and the pinned FujiMod native build. Independent edits use topic worktrees;
the lead reviews and commits the selected changes. FujiMod is a separate
sibling checkout pinned to `f10731754c03ee7ddfe2aa751c7b8d1907c86b92`.
No agent owns or accesses a physical camera in this session.

The owner authorized build-dependency installation without sudo after creation
of the XNE `.venv`, and download of the official X-H1 2.15 update into ignored
local storage. The owner handled the Xcode license prompt manually. Public
content identity and provenance live in `evidence/xh1-215-update.json`; raw
validation output stays in ignored `artifacts/`. Firmware and decoded bytes
must remain untracked.

## References
- Official X-H1 connection menu: https://fujifilm-dsc.com/en/manual/x-h1/menu_setup/connection_setting/index.html
- Official USB instructions: https://fujifilm-dsc.com/en/manual/x-h1/connections/computer/index.html
- Microsoft USBView: https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/usbview
- Wireshark: https://www.wireshark.org/
- libgphoto2: https://github.com/gphoto/libgphoto2
