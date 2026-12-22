# X-H1 emulation bring-up (2026-12-03)

Pinned upstream: justjake/fujimod @ f10731754c03ee7ddfe2aa751c7b8d1907c86b92. Keep separate checkout (GPL-2.0-only upstream vs GPL-3.0 XNE). No upstream or proprietary code copied into XNE.

## Current frontier
- Existing `catalog/bodies/xh1/body.json` selects XPP and declares two SD slots, but no exact-body DRAM or full wiring.
- Existing X-H1 2.15 generated bulk/UI analysis; no `firmware.json`, `application-startup.generated.json` or exact-model run configuration at this revision. This is not a demonstrated boot.
- Shared CPU/backend and peripherals exist. Do not clone X-T2 board facts as X-H1 evidence.
- Two paths: application-entry execution (prefer for early progress, requires generated startup plan, may avoid ROM depending on selected path) and full ROM boot (requires exact applicable ROM, matching identity). Never substitute a sibling ROM. No live extraction is authorized by this document.

## Local setup
Use WSL2 Ubuntu on Windows or native Linux/macOS. Install host C/C++ tools, Boost headers, Git, and mise through reviewed official instructions. Upstream pins tool versions in mise.toml. Build independently of XNE:
```sh
git clone https://github.com/justjake/fujimod.git
cd fujimod
git checkout f10731754c03ee7ddfe2aa751c7b8d1907c86b92
git submodule update --init --recursive
mise install
mise run emulator-build
target/release-emulator/fujimod-emulator --help
target/release-emulator/fujimod-emulator boot --help
```
Honor CARGO_TARGET_DIR if set. Do not auto-install software or run device tooling on behalf of the owner. Build commands are from upstream docs and not executed in this chat.

## First experiments
1. Run upstream catalog planning tests (locate catalog_plans in emulator-camera tests) and save the exact X-H1 refusal. Build tests before accessing proprietary inputs.
2. Obtain the official X-H1 2.15 update locally after reviewing terms and applicable law; run XNE firmware_inventory to identify size/hash. Verify version and provenance; no binary or decoded proprietary code in Git.
3. In the separate upstream checkout, use fujimod-firmware decoder and validated scan APIs to inspect the update. Discover the relevant generator inputs from the upstream X-T2 4.41 startup record and source. Never edit generated files by hand. Record only independently supported image extents, entry and startup metadata; fail on unknowns.
4. Generate missing firmware identity and application startup data through upstream tooling. Derive the required mapped address range from the actual image; do not infer physical RAM. Select program-independent peripheral models with explicit evidence or marked stand-ins. Prefer application entry to full ROM boot for first instruction if the upstream builder supports it without a ROM. If not, stop at the missing-input gate.
5. When a validated profile exists, invoke CLI with local inputs according to its help and upstream docs. Capture JSON report and first frontier; use strict/exact execution for debugging. Do not spoof REC, ignore unmapped accesses globally, or insert code-address-specific device behavior.
6. Resolve one frontier at a time with evidence, independent peripheral tests, and bounded guest instruction budgets. Add display and button/menu observations, then REC; later model synthetic image input and AF traces. Compare to actual camera only during separately approved observation sessions.

## Acceptance ladder
E0 upstream builds and tests; E1 exact update identified and parser coverage documented; E2 first reproducible X-H1 application instruction; E3 startup tasks/first display; E4 verified shooting screen and controls; E5 repeatable AF-related trace; E6 candidate neural integration in emulator. Every gate remains unverified until executed.

Full camera timing, sensor/ISP fidelity, actual RAM and real AF improvement are separate from boot success. A virtual lens or IBIS stub is not a physical model. No camera flashing, service commands or live control in this work package.

## Sources
- https://github.com/justjake/fujimod/blob/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/crates/emulator/README.md
- https://github.com/justjake/fujimod/blob/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/crates/emulator-camera/README.md
- https://github.com/justjake/fujimod/blob/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/crates/firmware/README.md
- https://github.com/justjake/fujimod/blob/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/catalog/bodies/xh1/body.json
- https://github.com/justjake/fujimod/tree/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/catalog/firmware/xh1/2.15
- https://github.com/justjake/fujimod/blob/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/catalog/README.md
- https://github.com/justjake/fujimod/blob/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/AGENTS.md
- https://www.fujifilm-x.com/global/support/download/firmware/cameras/x-h1/
