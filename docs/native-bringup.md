# Native Apple Silicon bring-up — 2026-12-03

Work continues on `bootstrap/xne`, starting at
`b0df6bddf2b405b061318d191c09a10d453f81ab` (draft PR #1). FujiMod lives in a
separate sibling checkout, pinned to
`f10731754c03ee7ddfe2aa751c7b8d1907c86b92`, including its recursive CPU-backend
submodules. No upstream source or proprietary bytes are copied into XNE.

## Environment check

The host reports `arm64`, macOS `27.2.1` build `26B131`, Python `3.13.7`, and
Apple Clang `21.0.0`. XNE `.venv` was created before dependency installation.
The existing host tests use only the standard library plus a C compiler.
PyTorch is optional and is not installed in this venv.

Initially the Apple `git`/compiler shims failed at the Xcode license prompt.
The owner reviewed/accepted the license manually; the shims now run. Before
that, the existing tests ran using these explicit Command Line Tools inputs:

```sh
CC=/Library/Developer/CommandLineTools/usr/bin/clang \
SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk \
.venv/bin/python -m unittest discover -s tests -v
```

Homebrew installation of `mise cmake ninja boost` first failed at the license
gate, then failed with `unknown or unsupported macOS version: :dunno` after
the license was accepted. No administrator command was executed by an agent.
The official mise installer was reviewed and installed `2026.12.1 macos-arm64`
under ignored `artifacts/tooling/bin/mise`. It verifies the release checksum.
No shell startup file was changed.

The native subset was installed with mise: Rust `nightly-2026-10-10`
(`rustc 1.101.0-nightly`, commit `32dba69d6`), CMake `4.4.4`, Ninja `1.13.2`,
Python `3.14.8`, and uv `0.13.1`, matching upstream pins. Python 3.13 cannot
parse `scripts/emulator_profiles.py`; the separate Python 3.14 installation is
needed even though XNE itself works in its Python 3.13 venv. Boost `1.92.0`
headers were downloaded from the official archive and verified against its
published SHA-256
`5c1d40cb8e19adbf740a4ec2da35b3e58f3f5804b1dce44deb53df72193cbc6c`.
An independent CMake probe resolves `Boost::headers` with these paths.

The local launcher `artifacts/native-bringup-2026-12-03/native-env.sh` sets
explicit tool paths, isolated mise/uv directories, Boost, SDK and a two-job
build limit. It uses Apple Clang 21 rather than the optional conda Clang 23
listed in upstream mise configuration; record that distinction when comparing
builds. Native artifacts go to `artifacts/fujimod-native-target` through
`CARGO_TARGET_DIR`, and the upstream build venv is
`artifacts/fujimod-venv`, separate from XNE `.venv`.

The mise installer rewrote the upstream lockfile; its diff was saved locally
and only that installer-generated change was restored to preserve the pin.
Subsequent explicit-version installs used a neutral directory and
`MISE_LOCKFILE=false`.

The first full build failed in Unicorn with an `Int128` typedef conflict.
The underlying cause was missing `pkg-config`: QEMU configure aborted before
feature detection and upstream CMake continued with an incomplete header.
Conda `pkg-config 0.29.2` was installed through local mise and added to the
launcher and XNE preflight. An experimental `CFLAGS=-DCONFIG_INT128` retry was
stopped; the subsequent canonical build has no such override. With pkg-config
available, configure independently emits `CONFIG_INT128 1` in its full header.
Initial and retry logs are retained separately.

## Existing tests and simulation checks

All 15 original tests pass with the explicit compiler/SDK, including C/Python
fixed-point parity. The initial default invocation failed at the Xcode license
gate; that failure is retained, not counted as a pass. Raw commands, exit
codes, environment and output are in ignored
`artifacts/native-validation-2026-12-03/metadata.json` and adjacent logs.
After the owner's Xcode license action, the default venv invocation also passed
all 22 tests then present, including the seven catalog-probe tests, without
compiler or SDK overrides. That output is in
`artifacts/native-bringup-2026-12-03/xne-tests-default.stderr`.
After integrating the native preflight, malformed-catalog check and startup
evidence validator, all 33 tests passed. The final output is in
`artifacts/native-bringup-2026-12-03/xne-tests-final.stderr`.

```sh
.venv/bin/python -m xne.benchmark --seed 42 --episodes 40
.venv/bin/python -m xne.stress --seed 2000 --episodes 40
```

Both existing seeded checks completed successfully. In the seed-42 synthetic
benchmark, velocity prediction MAE was `0.0746331440`, reactive MAE
`0.1046407614`. These are simulator coordinates, not measurements on an X-H1;
successful execution alone does not satisfy the evaluation contract or show
neural improvement. No neural model was trained in this session.

## Firmware provenance check

The owner authorized downloading the official X-H1 2.15 update after terms
review. The binary is local at
`data/local/firmware/xh1/2.15/FWUP0015.DAT`, ignored by Git. The public metadata
is in `evidence/xh1-215-update.json`:

- Size: `54407600` bytes.
- SHA-256: `98187635e5b3e8356fbd9ad91d2d9b45863f2b451d8ce04f3a418d06e99646d0`.
- Source: [official X-H1 page](https://www.fujifilm-x.com/global/support/download/firmware/cameras/x-h1/).

The agreement's Article 3 restricts reverse engineering, decompilation and
disassembly. Downloading signifies agreement. This record is not an assessment
of legal exceptions. HTTPS provenance and a locally computed hash do not
constitute vendor signature authentication.

```sh
.venv/bin/python -m xne.firmware_inventory \
  data/local/firmware/xh1/2.15/FWUP0015.DAT \
  > artifacts/native-bringup-2026-12-03/firmware-inventory.json
```

Inventory establishes file identity and descriptive entropy only, not ISA,
memory layout, encryption, or successful parser coverage.

## Native parser and offline analysis checks

From the separate pinned checkout, using the local launcher:

```sh
cargo test --locked -p fujimod-firmware
```

All 14 upstream unit tests and both decompression CLI tests passed. The
`firmware-tests.log` retains output. An original GPL-2.0-only analysis harness
was kept separately from tracked XNE code in ignored
`artifacts/fujimod-analysis-harness`. It calls the tested upstream `outer_header`,
`scan`, `inner_header` and `raw` APIs, emits metadata only, and has one passing
synthetic bounded-extent test. Its dependency lock was seeded from the pinned
upstream lock and resolved offline; it does not alter that upstream lock.

The official local update has a type-6 outer container, payload offset `0x27c`,
and raw version words `0x2` / `0x15`. The scanner validated two Method-4 streams
at DAT offsets `2294388` and `5046900`, plus one self-consistent 32-bit raw
header candidate at `393844`. Details and digests are in
`evidence/xh1-215-analysis.json`. These describe program-declared mappings, not
measured hardware or a verified loader path. No signature was authenticated.

The first stream decodes to `5879716` bytes while its inner header declares
`5881856` initialized bytes, a `2140`-byte discrepancy. Its cause is unresolved.
Do not silently pad that output, call it BSS, or use the larger declaration as
a validated startup image size. Raw sections, overlay tables, loader handoff,
NOR backing and complete initialized-image coverage remain unresolved.

## Startup catalog check

`cargo test --release --locked -p fujimod-emulator-camera catalog_plans --
--nocapture` passed all three selected tests (17 other integration tests were
filtered out). Raw output is in `catalog-plans.log`. This verifies the selected
catalog-planning subset, not the entire upstream test suite or X-H1 startup.

The canonical native build succeeded: `uv run --locked python
scripts/emulator_build.py`, with the launcher sourced in the sibling checkout.
The CLI is `artifacts/fujimod-native-target/release-emulator/fujimod-emulator`
and `file` identifies it as Mach-O arm64. Both `--help` and `boot --help` ran.
The final successful build log is `native-build-retry.log` (6m55s for that
incremental retry); this is a host build duration, not emulated performance.

An explicit `boot` request selected X-H1 2.15, the local update,
`execution_policy: "exact"`, `--instruction-limit 1` and `--wall-seconds 1`.
It exited 1 with `body xh1 has no firmware 2.15; the catalog has none`.
The CLI prefixes this with “camera open stopped after boot ROM”; that generic
stage label does not mean a ROM ran. Selection refused the missing identity
before guest execution. No JSON boot receipt was emitted. The command and raw
stdout/stderr remain local under `xh1-boot-*` / `xh1-boot.*`.

```sh
.venv/bin/python -m xne.emulator_probe --upstream ../fujimod \
  --update data/local/firmware/xh1/2.15/FWUP0015.DAT \
  > artifacts/native-bringup-2026-12-03/catalog-probe.json
```

The probe checks the exact upstream revision and whether the working tree is
clean, checks model identities, and compares local bytes with any declared
update/startup identity. Its output is explicitly source inspection, not a
substitute for FujiMod `plan` or execution. Tests cover refusal of sibling
identities and changed firmware, revision mismatches, a modified checkout, and
the distinction between modeled address extent and unknown physical RAM.

At the pin, the body selects XPP and declares two SD slots, but has no body
board facts or DRAM extent. The firmware directory contains bulk and UI
analysis but no `firmware.json` or `application-startup.generated.json`.
`catalog_plans` enumerates registered firmware identities, so it currently has
no X-H1 row. Passing that upstream test alone cannot establish X-H1 support.
A run configuration is optional and does not bypass the earlier gaps.

Prioritize application entry after exact firmware identity, initialized-image
extents, entry state, loader handoff, and exact-body wiring have been justified.
Keep full-ROM boot separate; no applicable boot ROM is available locally and
no live extraction is authorized. Do not borrow a sibling ROM or claim that a
modeled address extent is installed or available RAM. See
[emulator-bringup.md](emulator-bringup.md) for the acceptance ladder.
