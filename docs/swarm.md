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

## References
- Official X-H1 connection menu: https://fujifilm-dsc.com/en/manual/x-h1/menu_setup/connection_setting/index.html
- Official USB instructions: https://fujifilm-dsc.com/en/manual/x-h1/connections/computer/index.html
- Microsoft USBView: https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/usbview
- Wireshark: https://www.wireshark.org/
- libgphoto2: https://github.com/gphoto/libgphoto2
