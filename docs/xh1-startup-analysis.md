# X-H1 application startup evidence

Inspected FujiMod revision `f10731754c03ee7ddfe2aa751c7b8d1907c86b92` on 2026-12-03. This note records public source inspection, not a successful firmware execution. FujiMod remains in its separate GPL-2.0 checkout; no upstream implementation or proprietary payload is copied into XNE.

## Why a startup JSON alone is insufficient

At this revision `catalog/bodies/xh1/body.json` declares the XPP processor and two SD slots. The `catalog/firmware/xh1/2.15` directory has generated bulk/UI observations, but no `firmware.json` identity or `application-startup.generated.json`. The bulk record's `internal_version: "1.90"` is an opaque observation, not a replacement for the official 2.15 update identity or proof that the file is wrong.

The source-level refusal chain is:

1. `crates/emulator-camera/src/open.rs::plan` first calls `Library::select`. In `src/library.rs`, selection looks at firmware identity records, not the existence of a directory or UI analysis. For an explicit `xh1` / `2.15` request the source predicts `body xh1 has no firmware 2.15; the catalog has none`. This wording must be checked by an executed planner before being recorded as a measured result.
2. `Library::resolved` and catalog resolution require a start and a valid emulated DRAM address extent. `crates/catalog-resolution/src/lib.rs::dram_address_space_limit_bytes` accepts the firmware's memory-plan extent when physical RAM is unknown. A firmware extent is not installed RAM capacity.
3. `crates/emulator-boot/src/lib.rs::startup_path` selects application startup for XPP even when the body has no typed run inputs. Body wiring is needed later when assembling the XPP board. X-H1's body currently has no hardware board/device list. The X-T2/X-T20 records illustrate the format.
4. `open.rs::plan` requires either a catalog application startup record or `Request.application_plan`. The explicit plan only bypasses that record check; it bypasses neither identity, hardware nor address-space validation.
5. `crates/emulator-boot/src/application.rs::open` verifies exact update length/SHA-256. A supplied `PlanFile` must match the selected configuration ID; its image files must match their declared SHA-256. The XPP assembly also requires hardware inputs, per-SoC core counts, flash backing and compatible peripheral models.

The bundled `crates/emulator-camera/tests/integration/catalog_plans.rs` test lists firmware identities exhaustively. X-H1 is absent because it has no identity record; running this test alone cannot produce an X-H1 refusal. Add an explicit X-H1 planner request or invoke the CLI once built, preserving stdout, stderr and exit status.

Executed later in this session: the native arm64 CLI's explicit X-H1 2.15
`boot` request with exact policy and a one-instruction limit exited 1 and
confirmed `body xh1 has no firmware 2.15; the catalog has none`. No guest
instruction ran. See [native-bringup.md](native-bringup.md) for logs and limits.

## Application entry is the first target

`crates/emulator-boot/src/lib.rs::boot_rom_use` returns `BootRomUse::Unused` for `StartupPath::Application`. Thus the XPP application-entry path can avoid a ROM once all other facts are available. The shared CLI README's boot-ROM discussion does not make a sibling ROM necessary or acceptable for this path. Full ROM boot remains a separate objective with separate exact-model identity and hardware requirements.

`catalog/firmware/xt2/4.41/application-startup.generated.json` demonstrates the public record interface: update identity, placed raw/Method-4 extents, entry registers, loader handoff block, NOR slice and model assets. Its values must never be reused as X-H1 facts. `crates/catalog/src/application_startup.rs` defines the record, while `application.rs::catalog_start` verifies and loads it. A repository-wide search of maintained sources found consumers/schema generation but no reproducible application-startup extraction generator at this pinned revision. Do not hand-edit a `.generated.json` file to fill that gap.

## XNE evidence checker

`python3 -m xne.startup_manifest UPDATE.DAT evidence.json` validates an explicit local evidence manifest and prints a metadata-only receipt. It reads no camera and changes no firmware. It deliberately produces no executable FujiMod configuration.

Required manifest fields:

| Field | Meaning |
| --- | --- |
| `schema` | `xne.startup.evidence.v1` |
| `body`, `firmware` | Explicitly `xh1`, `2.15` |
| `source` | Acquisition/analysis provenance, without personal identifiers |
| `update_sha256` | Previously recorded digest, checked against all local bytes |
| `address_space` | `limit` in bytes and `source`; explicit emulated extent, not physical RAM |
| `images` | Nonempty list of `offset`, `size`, `address`, `encoding`, `sha256`, `source` |
| `entry` | `pc`, `instruction_set` (`arm` or `thumb`), `source` |
| `handoff` | `image_index`, `source`, and a `basis` explaining loader semantics |

Each extent uses `stored_raw` or `inverted_raw` encoding and its digest covers the bytes that would be placed. The checker refuses unknown encoding, malformed/bool integers, update/image digest mismatch, file/memory overflow, overlapping image mappings, missing evidence, and an unaligned entry or entry outside a checked image. Sources and loader semantics remain caller claims: byte consistency cannot prove them. Overlays require an explicit future model rather than weakening overlap checks.

Method-4 bytes, image initialization versus BSS, loader execution state, per-core register values, synthetic peripheral fixtures and physical body wiring still require independent analysis. The receipt lists these remaining prerequisites and always sets `executable_configuration` to false. A safe manifest cannot yet be populated from the X-H1 public UI/bulk observations alone. Do not fill missing fields with sibling values merely to get a passing receipt.

## Next executable checks

From the separate pinned FujiMod checkout, after its toolchain is available:

```sh
cargo test --release --locked -p fujimod-emulator-camera catalog_plans -- --nocapture
target/release-emulator/fujimod-emulator --help
target/release-emulator/fujimod-emulator boot --help
```

Use the actual CLI help to construct an explicit X-H1 request with a bounded instruction limit and exact execution policy. Until identity/hardware/startup facts are present, a refusal is the expected result. After local update inventory, use the upstream firmware scanner/parser APIs to establish each mapping and hash. Write a reproducible extractor in the separate upstream checkout only when those inputs and the handoff are independently supported; compare its output against the public record schema and exercise strict bounded application entry. No first instruction, display or REC milestone is established by this document or the XNE evidence checker.

Validation of the checker: `python3 -m unittest discover -s tests -p test_startup_manifest.py -v` passed six synthetic tests on Python 3.13.7, macOS arm64. Fixture addresses and bytes are synthetic and convey no camera facts.

## Identity-only experiment

The native CLI was rebuilt from the pinned revision in the local
`artifacts/fujimod-identity-test` checkout with one catalog addition,
`catalog/firmware/xh1/2.15/firmware.json`. The record contains the model,
version, update size, and SHA-256, verified again against the official local
file. The exact-policy request with a one-instruction and one-wall-second
limit selected the new identity and exited 1 with
`catalog: firmware xh1-215 declares no start`. No guest instruction ran.
The record and result are in
[emulator-frontier.json](../evidence/emulator-frontier.json).

The next catalog input is a supported start declaration. Source inspection
shows that firmware address-space validation follows that declaration.
Both still need evidence from this firmware. The raw-header candidate and
partially characterized Method-4 streams leave the loader handoff unresolved.
