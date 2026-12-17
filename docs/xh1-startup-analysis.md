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

## Section descriptors and native CPU execution

The X-H1 section probe cross-checks three independent image headers against
one nine-row descriptor table and a common flash-to-DAT offset. It follows
the descriptor roots to three overlay entries, whose highest exclusive
address is `0x30dc000`. That address provides a lower bound for a modeled
mapping. Installed RAM and the full required address space remain unknown.

```sh
.venv/bin/python -m xne.xh1_section_probe \
  data/local/firmware/xh1/2.15/FWUP0015.DAT evidence/xh1-215-analysis.json
```

The first Method-4 image's decoded length rounds to the declared extent on a
4 KiB boundary. The loader code in that image conditionally zero-fills the
adjacent range `[0x10ed000, 0x156d000)`, consistent with the section descriptor.
That operation leaves the semantics of the 2,140 bytes inside the preceding
page unresolved. Local inspection of the raw entry also found incoming R0
used as an optional callback and R1 as an optional pointer to a 1,472-byte
block. The initial values and block contents remain unknown.

In the isolated FujiMod CLI, declaring the test loader exposed the missing
DRAM extent. Providing the overlay-derived lower bound for planning exposed
the missing application plan. An empty plan failed the core-count check.
With two empty register lists matching the upstream SoC model, the CLI
reached XPP assembly and reported `X-Processor Pro assembly requires hardware
inputs`. The empty lists are a planning fixture. They convey no X-H1 reset
state or physical core-count measurement. The test checkout holds the
catalog metadata and the two plan fixtures remain in the local logs directory.

The CPU-only probe uses the pinned Unicorn archive and verifies the update
and raw image digests before mapping its read-only executable pages. Two
fresh runs executed the instruction at `0x57980` and advanced to
`0x57984`. The probe selects an ARM SVC starting state and uses Unicorn's
default values for the other registers. With only code mapped, it faults on
the 67th fetch event at a stack write. With one explicitly synthetic stack
page, two fresh runs reach the same unmapped write at `0x10c000` from
`0x5889c` on fetch event 194,708. The count includes the faulting instruction.
The test verifies execution of the raw image under those CPU assumptions.
Full XPP assembly and the genuine loader handoff remain open.

The local harness source and runner are in `artifacts/xh1-cpu-probe`. Build
with Clang against the pinned Unicorn headers and the native build's
`libunicorn.a`, then run `.venv/bin/python artifacts/xh1-cpu-probe/run.py`
from the XNE root. The command sandbox traps during Unicorn memory setup on
this Mac, so the measured run used the approved host command environment.
The runner emits address traces and exit statuses. Decoded firmware bytes
are passed in memory and are not saved to disk.

The write at `0x10c000` begins the firmware's 16 KiB translation-table
initialization. Local ARM inspection verifies that startup clears
`[0x10c000, 0x110000)` and later installs its base in TTBR0. Mapping that exact
scratch range advances the CPU probe to a write at `0x7f710`, next to the
handoff globals. Adding a synthetic writable page for those globals reaches
a write-protection fault at `0x5bac8` from `0x58964` on fetch event 325,604.
Two fresh runs agree. The address falls inside the loaded raw image. Its
role and expected guest permissions require further analysis before changing
the harness mapping.

The store at `0x58964` writes the value 2 to `0x5bac8`, and a nearby path
polls for that value before installing the translation table. The CPU probe
allowed writes on just the containing guest page `[0x5b000, 0x5c000)`. Two
fresh runs reached the same read fault at `0x4920c` on fetch event 325,724.
The firmware calculates this address as CBAR plus `0x1000`, which is the
GIC distributor offset in the pinned XPP model. Bare Unicorn supplied a
zero CBAR. FujiMod's XPP SoC model declares CBAR `0xffff0000` and a GIC
distributor at `0xffff1000`. The X-H1 code independently corroborates the
offset. The absolute base remains an upstream model assumption. The local
CPU variant and raw receipt are `artifacts/xh1-cpu-probe/run-mailbox.py` and
`artifacts/native-bringup-2026-12-03/xh1-mailbox-receipt.json`.

The isolated FujiMod assembly fixture presented an empty reset input and
board object, then supplied the required `dram_basis` text describing the
overlay-derived lower bound. It advanced to `GPIO map and body input must
be declared together`. The shared XPP catalog already contains the GPIO
register map. The new refusal identifies missing X-H1 reset levels or an
explicitly scoped model for the first-instruction experiment. Neither
assembly probe ran guest code.

## First instruction on the FujiMod XPP board

The scoped strict fixture executed the raw X-H1 application entry at
`0x57980` on core 0 in two independent one-instruction runs. FujiMod's
per-core counters reported `[1, 0]` and each trace recorded the same
four-byte instruction address. A 128-instruction run and two
one-million-instruction runs reached their limits. The longest run reached
ten million instructions, split evenly across the two modeled cores, within
the configured two-second wall limit. The receipt reported strict mode, exact
policy, and no device refusal or discovery callee stub. It recorded no
display frame or shooting screen. Instruction count alone cannot show
whether the firmware progressed beyond an initialization loop.

The [scoped fixture evidence](../evidence/xh1-scoped-board-entry.json)
includes the exact catalog additions. Use its two `fixture_catalog` entries
in a separate checkout at the recorded upstream pin, then rebuild the CLI
with the native toolchain. From the XNE checkout, run
`.venv/bin/python tools/xh1_board_probe.py /absolute/path/to/fujimod-emulator`.
The runner verifies both hashes and removes its temporary decoded image on
exit. Override the default one-instruction repeats and 128-instruction run
with repeatable `--budget` options.

The entry address and raw image come from the exact X-H1 update. The partial
memory extent comes from the X-H1 overlay descriptors. Both cores use
synthetic ARM supervisor state and default handoff registers. Seven
peripheral windows are omitted by the scoped assembler configuration.
The plan includes an erased placeholder flash asset while the flash
controller is omitted. The result establishes guest execution on the actual
FujiMod board path under these assumptions. Full camera startup still needs
the loader handoff, the remaining firmware mappings, and exact-body reset
and peripheral evidence.

## Reproducible transitions past the first startup waits

A complete one-million-entry baseline trace reached the same loop at
`0x400c8` on both cores. The loop indexes pointer slots at `0x5bfb4` and
`0x5bfb8` using MPIDR, waits for a nonzero pointer, then tests a flag in the
pointed-to state. The final traced PCs were `0x400e8` and `0x400dc`.

The candidate callback experiment decodes and hash-checks both Method-4
streams and maps their actual decoded bytes. It uses the first stream's
declared entry `0xd40870` as R0 in the raw entry fixture. Local analysis
already identified R0 as the optional callback. The real loader's choice
still needs verification. Two fresh complete traces were identical.
Core 0 called the candidate and moved into the compressed image. Core 1
passed the raw loop and reached a firmware wait-for-interrupt instruction
at `0xd40868`. Core 0 instead polled mask `0x2` at `0xfff0b06c`.
The two-million-instruction callback run remained at this PLL wait.

The pinned XPP clock model assigns that status bit to PLL index 0. A separate
fixture declared this PLL running at handoff, leaving all other reset inputs
as before. The modeled PLL responds to guest control writes and schedules
lock on virtual time. Two fresh strict, exact runs produced identical
one-million-entry traces and each hit the PLL routine's successful exit at
`0xc9b5f0` once. There was no injected register read or patched guest code.
Core 0 advanced into `0xc9ad9c`–`0xc9adb8` by the trace limit. The assumed
initial clock state remains a fixture input.

Use the scoped fixture and add
`--candidate-callback /absolute/path/to/fujimod-decompress --budget 1000000
--trace-limit 1000000` to the board runner. For the PLL trial, add
`pll_wait.fixture_input` from [the trace evidence](../evidence/xh1-startup-waits.json)
as `hardware.reset_inputs.pll_input` in the separate test checkout and
rebuild the CLI. The evidence stores trace fingerprints and addresses.
Full traces and decoded data stay local.

## Flash access after the PLL wait

A complete three-million-entry trace advanced beyond the PLL code and
reported no first frame. With an eight-million-instruction ceiling the
same fixture stopped at the first unowned write to the XPP flash controller,
`0xfff1402c`. Re-enabling the existing flash and DMA models and selecting
`--update-flash` backs the virtual aperture with the inverted update slice
starting at the descriptor-derived DAT offset `0x274`. The model supplies
erased bytes beyond the slice. The runner stores the decoded data only in
its temporary local directory.

Two fresh runs with flash backing reached a 64-byte guest bus request at
`[0x3268000, 0x3268040)`. After enlarging the virtual extent just enough to
cover that request, two fresh runs reached `[0x3269000, 0x3269040)`.
The repeated request at the next boundary makes the final required extent
an open question. These addresses cannot establish installed DRAM size.
The isolated build added error context for the request end in
`board/memory.rs` and `board/domain/worker.rs`; it changed no bus behavior.
The [fixture and receipts](../evidence/xh1-post-pll-flash.json) record
the exact catalog inputs and stops. To reproduce, build the recorded
catalog fixture and use the callback runner with `--update-flash --budget
8000000 --budget 8000000`. An uninstrumented build reports the same fault
address without the end of the request.

### DMA span and subsequent initialization writes

The pinned PL330 interpreter's existing read-only preview measured a
single `0xd0000`-byte data copy on channel 4 from flash aperture address
`0xf3840000` to `[0x3268000, 0x3338000)`. Its 64-byte stores account for
the successive faults at the previous fixture's RAM boundaries. The
copy sources bytes beyond the known update slice. They are erased bytes
in this fixture, and the exact camera's contents there remain unknown.

Extending the modeled address range to cover the complete DMA destination
advanced two fresh runs past that request to a CPU write at `0x33c4700`.
Fault register diagnostics and the firmware's fill loop show a zero-fill
request for `0x4000` words. Covering that request advanced two more runs
to a `0xc0`-word zero fill starting at `0x33e4a00`. Each pair reached the
same PC and address. These are lower bounds for the scoped virtual
memory layout. No display frame was captured.

Reproduce using the recorded firmware catalog entry in the isolated
checkout and the same callback and flash runner command as above.
The local diagnostic build prints the channel-4 transfer preview at
PL330 DMAGO, annotates failed stores with their initial addresses and
progress, and appends R0, R1, R2 and LR to unmapped ARM faults.
The diagnostics change no execution behavior.
[Transfer and fault evidence](../evidence/xh1-flash-dma-span.json).

### Later flash copies and buffer initialization

Covering the measured zero fill at `0x33e4a00` exposed later channel-4
flash copies. In two fresh runs per fixture, increasing the virtual extent
to each observed destination advanced startup through the same sequence.
The latest two runs completed the copy to
`[0x33d8000, 0x3408000)`, then stopped in the firmware copy at `0xd3b458`.
The faulted write is at `0x3408004`, the second word of the first eight-byte
group. At that point the counter is `0xe0` with no residual tail, which
gives the requested range `[0x3408000, 0x3408700)`. The source is the
`0x12c2ec0` buffer just filled by the flash transfer from `0xf39e0000`.

The earlier occurrence of the same routine copied `0xc700` bytes from
that buffer to `0x33f8000`. The fault's R2 value of `0xffffffff` was loaded
data from the erased flash fixture, while R7 and R12 held the copy counts.
This distinguishes an ordinary bounded copy from a possible corrupt-length
interpretation. The physical flash contents beyond the update slice and
installed RAM capacity remain unknown. No frame was verified.

[Reproduction fixture, transfer sizes, and repeated stops](../evidence/xh1-post-dma-initialization.json).

Mapping the measured 1,792-byte span at `0x3408000` let both fresh runs
continue through three additional flash transfers. The same firmware copy
routine later reused that destination with a different length. It reported
`0x8e0` groups of eight bytes and no tail, for a total of `0x4700` bytes.
It faulted after copying the first page, leaving `0x6e0` groups. The
observed exclusive endpoint is `0x340c700`. The paired runs stopped before
a display frame. The source remains in the erased tail fixture.

[Per-run fixture limits and DMA previews](../evidence/xh1-later-flash-copies.json).

### Beyond ten million instructions

Two fresh strict runs reached ten million instructions after the modeled
extent covered the observed `0x4700`-byte copy. Neither reported a frame.
A longer run revisited the same buffer with `0x10e0` eight-byte groups and
no tail, so the modeled extent was increased to cover those `0x8700`
bytes. The next DMA operation used a 64 KiB destination at `0x3428000`.
Covering it exposed a second 64 KiB flash read into the staging buffer and
a CPU copy of `0xffc0` bytes to `[0x3438000, 0x3447fc0)`.

The longer runs use `--budget 30000000 --budget 30000000 --wall-seconds 12
--capture-frames` alongside the existing callback and update-flash flags.
Each invocation gets a new ignored frame directory. Neither run produced
a PNG. Flash bytes beyond the update extent still use the erased fixture.
[Paired run evidence and fixture](../evidence/xh1-extended-startup.json).

### ADC, GPIO, and a firmware exception loop

The measured copy and subsequent 128 KiB zero fill let two strict runs
reach the first ADC access at `0xfff19000`. Attaching the pinned ADC
model with twelve synthetic zero samples advanced both runs to a GPIO
write at `0xfff0c01c`. Attaching the pinned GPIO model with sixteen
synthetic zero input banks let two fresh runs reach 30 million instructions
with the same per-core counts. Actual X-H1 wiring and input levels remain
unmeasured. No startup code or device response was patched.

At 100 million instructions, both runs had the same per-core counts and
their 1,024-entry trace tails were entirely at `0x57bc4`. The instruction
there branches to itself. Two event-triggered traces show core 0 reaching
it through the firmware's exception handling code. The saved exception
record at `0x7f6c8` had tag 2 and identical context words in two fresh
runs. The record's saved PC field was zero. The exception trigger and
upstream cause still need to be established.

The isolated diagnostics rewrote only trace retention, first as a rolling
tail and then freezing on entry to `0x57bc4`. The final CLI variant reads the
68-byte guest exception record after the run and logs its tag and context.
All captured frame directories were empty. The
[scoped fixture and repeated-run evidence](../evidence/xh1-adc-gpio-exception.json)
include the exact reset inputs, trace hashes, and saved context.

### Resolving two exceptions with firmware image data

A 32,768-entry trace frozen at the terminal loop identifies the original
trigger. At `0xd34bc4` the firmware dispatches through a zero function
pointer, then enters its ARM prefetch-abort vector at `0x58b4c`. The
firmware's own initializer sets the dispatch table pointer to `0x950400`,
the start of raw section 3. The verified first table word is `0x96777c`.

Loading raw sections 1–4 moved both strict runs past that null dispatch.
The next saved exception was at `0xd3fbd0`, where firmware dereferences the
overlay pointer read from `0x950004`. The separate descriptor block starts
at DAT offset `0x120274` and maps to `0x950000`; its word at offset 4 is
`0x9501c8`. Its guest span ends at section 3's base. Section 3's DAT offset
is separate. The runner's `--raw-sections` flag loads the four sections
and descriptor block with hash checks and keeps decoded bytes temporary.

With all five raw mappings in place, two fresh runs reached a
`0x18784`-byte zero-fill at `0x39ff000`. The callee and immediate byte
count were verified from raw section 3. Mapping through its page-rounded
endpoint advanced two further runs to the same write at `0x3a1b7c0`
from `0x969af0`. No frame was captured. The modeled extent is a lower
bound, and the synthetic reset assumptions from the earlier fixture
still apply.

Use the firmware catalog entry in
[the paired run evidence](../evidence/xh1-raw-startup-progress.json)
with the body fixture above. Reproduce with the callback, update-flash,
and raw-sections flags, `--budget 70000000 --wall-seconds 25
--trace-limit 32768 --capture-frames`. The local diagnostic CLI retains
the trace history leading to the exception loop and reports unmapped accesses.

### Workspaces in the two raw sections

Raw section 3 initializes two words spaced `0xe00` bytes apart, then sets
up the remaining workspace from `0x3a20900` for `0xf738` bytes. The
modeled mapping through that workspace let both strict runs reach the
zero-fill in raw section 4. The fault registers at `0xa77350` and the
identical fill loop in section 3 establish the remaining endpoint as
`0x3a48784`.

Covering that endpoint exposed the section 4 copy of the same workspace
initializer. The guest access shifted by `0x31000`. A comparison of the
initializer through its faulting instruction found only MOVT relocations
of references to each section's own globals. Using this evidence, the
isolated fixture applied the same shift to the previous workspace endpoint
and rounded the result to `0x3a62000`. Both runs passed the RAM writes and
stopped on a read at `0xfff2f0a0`. The pinned XPP catalog has no device
window claiming that address. No display PNG was emitted.

Reproduce using the firmware entry in
[the workspace evidence](../evidence/xh1-raw-workspaces.json) and the
earlier ADC/GPIO body fixture. Use the callback, update-flash, and
raw-sections flags with `--budget 70000000 --budget 70000000
--wall-seconds 25 --trace-limit 4096 --capture-frames`. The evidence
records the exact virtual limits and repeated stops.

### Control-word probe

The retained trace identifies the caller at `0xc9d274`. It selects
`0xfff2f0a0` or `0xfff300a0` and changes one of the low eight bits
using a 32-bit read-modify-write. The physical peripheral and reset
values are unknown. The isolated probe models exactly those two words
with synthetic zero reset and write readback, using the catalog blocks
in the workspace evidence.

With these blocks and the same run flags, raising both ceilings to
`80000000` exposed a read at `0xfff2f04c` through the same MMIO helper
at `0x5ab9c`. Both runs agreed on stderr and the retained trace, which
records the call at `0xc9d340` immediately before the helper.
Neither run produced a display PNG.

### Indexed startup word

The read call at `0xc9d340` belongs to an indexed getter whose entry is
`0xc9d2f4`. It accepts indices 0 through 7. Indices 0 through 4 select
five words starting at `0xfff2f00c`. Indices 5 through 7 select three
words starting at `0xfff3000c`. Both banks have a `0x20` stride, so
the observed `0xfff2f04c` read selects index 2. The companion routine at
`0xc9d360` invokes the getter and writes back the value masked with
`0x00010001`. The physical device and reset values remain unknown.

The isolated fixture adds a single four-byte block for the observed
address with synthetic zero reset and plain write readback. The other
indexed words remain unmodeled in this probe.

Both runs passed the read and stopped on a zero write to
`0xfff2f040`. The writer at `0xc9ccb0` uses the same index and bank
calculation, with a base of `0xfff2f000` in the first bank and
`0xfff30000` in the second. This places the clear word 12 bytes
before its corresponding getter word. The trace records the write
call at `0xc9ccf0`. The clear-word probe adds one synthetic four-byte
block at the observed address.

Both clear-word runs then reached a PL330 channel 5 store from
`0x114c068` to `0xfff2f044` with CCR `0x810237`. The channel
transferred zero bytes before the fault. The same PC trace and DMA
diagnostic were recorded in both runs, with no display PNGs.

The destination is four bytes after the indexed clear word. Firmware
helpers at `0xc9d408` and `0xc9d44c` compute this neighboring word
using the same bank and stride. The pinned PL330 model routes peripheral
bursts through its explicit source windows. This destination has no
such window, so the store falls through to the physical RAM path and
faults. The trace establishes a DMA-facing word and a CPU write helper.
It leaves the peripheral's buffering and completion behavior unknown.

### PL330 endpoint probe

The channel 5 CCR encodes a four-byte destination beat with destination
increment clear. The isolated FujiMod checkout adds an explicit PL330
source window that accepts only four-byte stores at `0xfff2f044`.
The probe discards the payload, rejects reads, and leaves transfer timing
and interrupts to the existing PL330 model. It adds no CPU mapping.
Discarding payloads and using the controller's default transfer timing
are synthetic diagnostic behavior. The physical device and any status,
buffering, or completion behavior remain unknown.

Run the same paired 80-million-instruction probe with
`XNE_XH1_DMA_WORD_PROBE=1`. This switch activates the local diagnostic
in `emulator-xpp/src/board.rs`. The separate FujiMod
checkout and the local patch remain under ignored artifacts.

The first probe was attached to the XP4 board constructor and
reproduced the previous DMA fault. The strict XPP application board
uses its own PL330 construction. With the probe wired there, both
runs continued to a 16-bit read of `0xfff92228` at `0x5abb4`. Bank 0
remained disabled with frame sequence zero in both runs.

### SD host control

The guest call at `0xc92100` reads a halfword at port 0's
`0xfff92000 + 0x200 + 0x28`. The firmware sets bits 6 and 7 and
writes the halfword back. The register location and width match the
pinned XPP SDHCI model. The prior X-H1 body fixture omitted this host
because the board assembler pairs it with a card input.

The SD probe removes the body override for `sd0` and reuses the pinned
controller with a blank virtual 8 GiB FAT32 SDHC card. Card parameters,
presence, and controller timing and interrupt settings are fixture
inputs. They are unverified on the X-H1. The probe uses the same
instruction limits and DMA switch as above.

Both 80-million-instruction runs reached their instruction ceiling
with identical PC traces and guest timing. The final retained PC lies
in an indexed handle validator. The paired runs ended with display
bank 0 disabled and zero PNGs.

Two extended runs at `100000000` instructions and
`--wall-seconds 30` also reached their ceiling. Both ended at guest
tick `1365168827` with matching traces. The last PCs fall inside the
raw-section-0 ARM cache clean-by-set/way routine, which reads CP15 cache
geometry and iterates the reported sets and ways. This identifies the
code at the sampling boundary. The trace alone does not establish that
the routine remains stuck there. Display bank 0 stayed disabled and
neither run produced a PNG.

### Extended startup trace

With the same SD and DMA fixtures, run `--budget 250000000 --budget
250000000 --wall-seconds 60 --trace-limit 8192`. Both runs reached
250 million instructions at guest tick `5303966187` with matching
per-core counts, PC traces, and device access counts. The trace
advanced beyond the cache routine. Its final sample was in a
raw-section-0 routine that advances a per-core halfword index using
ARM exclusive accesses.

Both scanout outputs remained inactive, the runtime reported no first
frame, and neither run produced a PNG. The device summary recorded
216 accesses to the HDMI transmitter and no accesses to either modeled
scanout controller. This places the next investigation before scanout
programming. The SD host, ADC, and serial activity shows that the
firmware continued to service devices over the extended interval.

### HDMI initialization and scanout entry points

The local diagnostic switch `XNE_XH1_HDMI_TRACE=1` logs the HDMI
transmitter's accesses with guest ticks. It leaves reset values,
register semantics, and guest execution unchanged. Keep the DMA
probe and SD fixture from the preceding runs.

At 100 million instructions, both runs recorded the same 52 HDMI
accesses. Initialization starts at tick `1327825109` and concludes
with the write at `1327826867`. The only subsequent HDMI access in
that interval was a read at `0xf800c010` returning zero, at tick
`1351887428`. This is the pinned transmitter model's disconnected PHY
status. The firmware getter at `0xd02090` decodes bits 7, 6, 5, 4, 1,
and 0. One caller at `0xd08ffc` publishes bit 1 separately and
combines bits 4 through 7 into a second result. A separate firmware
routine checks bit 1 before calling three helpers. This establishes a
conditional HDMI path. Whether it also gates internal scanout remains
unverified.

The firmware contains distinct register access paths for both modeled
scanout banks. The code around `0xcec6b0` and `0xcec72c` reads
registers from the `0xfff64000` and `0xfff59000` banks into RAM,
respectively. The code around `0xcef344` and `0xcef3c0` issues
writes in those same banks. These locations provide targets for
following the guest's scanout setup path.

The paired 250-million-instruction runs recorded the same 216 HDMI
accesses. All 165 accesses after transmitter initialization were
reads of `0xf800c010` returning zero. They continued through guest
tick `5287886779`, with both outputs still inactive at the
instruction ceiling. This distinguishes ongoing PHY polling from
continued transmitter configuration. Both runs reproduced the
uninstrumented instruction counts and final guest tick.

### HDMI hot-plug comparison

The isolated diagnostic switch `XNE_XH1_HDMI_HPD_PROBE=1` changes only
PHY status bit 1 from zero to one. The firmware consumes bit 1
separately, and the pinned transmitter documents it as hot-plug
detect. This synthetic input supplies no receiver sense, PHY lock,
EDID, or sink interrupts. Run it with the DMA, SD, and HDMI trace
settings above, using two 100-million-instruction budgets,
`--wall-seconds 30`, and `--trace-limit 8192`.

Both runs continued to their instruction ceilings with equal traces
and guest timing. The first asserted status read occurred at the
same guest tick as the first disconnected read. The guest then read
and updated the HDMI global interrupt mute register at
`0xf80007fc` from `0x02` to `0x03`. All subsequent HDMI accesses
through the ceiling were status reads. Both scanout outputs remained
inactive and neither run produced a PNG. This tests bit 1 alone over
the observed interval.

### Scanout call coverage

With hot-plug off, the local opt-in
`XNE_XH1_DISPLAY_LANDMARKS=1` counters observe 12 exact guest PCs
across both cores independently of the retained trace suffix. Use
two 100-million-instruction budgets, `--wall-seconds 40`, and
`--trace-limit 8192`. Both runs reproduced the disconnected
baseline's per-core instruction counts and final guest tick.

CPU1 reached the HDMI status decoder at `0xd08ffc` and its caller at
`0xd09064` once each. Neither core reached the eight scanout
landmarks, including the read routine entry `0xcec2bc`, the
register-write routine entry `0xcee0e0`, and their selected callers
and MMIO instruction paths. This narrows the internal display
investigation to how these routines are reached. It also identifies
the early HDMI status check as an observed path separate from those
scanout routines.

### Scanout callers and initialization state

Static analysis follows the scanout paths upstream to two branches in
the firmware. The routine at `0xce8c88` can pass `0xce811c` as a
callback at `0xce8db8`, or call `0xce844c` at `0xce8dbc`. The
callback can reach scanout register reads through the helpers at
`0xce7910` and `0xce8094`. It also increments the state byte at
`0x121ba72` at PC `0xce8244`. A companion path decrements the byte
at `0xce8274`. The routine at `0xce844c` reads this same byte
and takes an early return if it is zero. These operations establish
the byte's role in these call paths. Its intended startup value
outside this firmware sequence is unknown.

The extended diagnostic adds the upstream callers, the state-byte
updates, and the branch at `0xce84a0` to the previous landmark set.
Use the disconnected SD and DMA fixture and
`XNE_XH1_DISPLAY_LANDMARKS=1` with two 250-million-instruction
budgets, `--wall-seconds 60`, and `--trace-limit 8192`.

Both runs reached their budgets at guest tick `5303966187` with
matching PC traces and matching counts at all 35 landmarks. The only
nonzero counts were 165 CPU1 visits each to the HDMI status decoder
and its caller. Neither core reached the display initialization
entry point, its callback installation, or the request's early-return
branch. Both outputs stayed disabled and neither run emitted a PNG.

An upstream indirect path passes callback `0xd5a9b4` at call
`0xd5b49c`. That callback can in turn call the display initializer
at `0xd5aafc`. These exact upstream points were outside this
counter set and provide positions for tracing initialization dispatch.

### Display callback dispatch

The firmware word at `0x10b13c4` points to `0xd5c96c`. That
routine calls `0xd5b474`, which passes `0xd5a9b4` as a callback
at `0xd5b49c`. The callback can invoke the display initializer
`0xce8c88` at `0xd5aafc`.

The table-driven dispatch routine at `0xd5c218` loads the resource-2
table from `0x10b13ac`. For this resource the selector index is
six times the halfword at `0x13bb820` plus the halfword at
`0x13019dc`, truncated to 16 bits. The dispatcher looks up a
selector byte in the two-byte rows at `0x10b11dc` and calls the
corresponding table entry at `0xd5c294`. Row zero selects slot two,
which is the display callback path above. The guest's runtime state
values at this dispatcher remain unverified.

The dispatch probe adds these callback entries and call sites to
the previous landmark set, keeping the same disconnected fixture
and paired 250-million-instruction limits.

Neither core reached callback registration or invocation in the
first dispatch probe. The two runs matched the previous guest tick,
instruction counts and trace. The subsequent selector probe adds the
generic dispatcher, its indirect call, and the resource-2 preparation
paths. For example, `0xd5c3dc` dispatches resource 2 after writing
zero to `0x13bb820`; the branch at `0xd5c3c4` selects this path
when the byte at `0x136ec6c` is zero.

The selector counters recorded two CPU0 visits to the generic
dispatcher and two indirect calls in each run. None of the monitored
resource-2 preparation sites or display callback PCs executed.
Both outputs stayed disabled and neither run produced a PNG. This
distinguishes active dispatch from delivery of the display callback.
The next discriminating observation is the resource argument at
`0xd5c218` and the actual callee at `0xd5c294` for those two calls.

### Dispatcher register capture

The isolated diagnostic switch `XNE_XH1_DISPATCH_REGISTERS=1`
reads scalar registers at the generic dispatch entry `0xd5c218`
and at its indirect call `0xd5c294`. It logs up to 16 samples per
core. At entry, R0 is the resource index and LR identifies the
caller. At the indirect call, R4 preserves the resource index, R3
holds the callback target, and R6 points to the selected row.
The probe uses the same disconnected SD and DMA fixture, paired
250-million-instruction ceilings, `--wall-seconds 60` and
`--trace-limit 8192`.

Both runs recorded identical register samples. The first call used
resource 0 from `0xd5c344`, row `0x10b118c`, and callback
`0xd5c7ec`. The second used resource 3 from `0xd5c524`, row
`0x10b1384`, and callback `0xd5cd18`. Static control flow shows
that the resource-0 callback calls the resource-3 preparation routine
at `0xd5c7f4`, before its later call into display preparation at
`0xd5c814`. Both runs finished at the same guest tick as the
baseline, with both outputs inactive and no PNGs.

The paired resource-3 return probe shows that the nested callback
returns. CPU0 reaches `0xd5c298` once, returns through
`0xd5c528`, then reaches `0xd5c7f8` and `0xd5c7fc`. Neither
run reaches the instruction at `0xd5c800`, which follows a
direct call to `0xd5b274`. This localizes the first outstanding
initialization call on the observed path before the display
resource. Both runs still reached their instruction ceilings with
both scanout outputs disabled and no PNGs. The evidence establishes
that the call had not returned by that ceiling.

### Call immediately before display preparation

With `XNE_XH1_DISPLAY_LANDMARKS=1` expanded to cover
`0xd5b274..0xd5b358`, both paired 250-million-instruction runs
executed the first 20 instructions of this routine on CPU0. Both
reached the direct call at `0xd5b2c0` to `0xd29c8c` and neither
reached the following instruction at `0xd5b2c4`. The earlier calls
returned. Display stayed inactive and both runs emitted zero PNGs.

The callee prepares two callbacks, `0xd293c8` and `0xd29800`,
and passes them to `0xd2739c` along with a 4096-byte size and a
handle output at `0x11f104c`. It then passes that handle to
`0xd27540`. The nested probe adds counters across these routines
to distinguish the callback setup from the subsequent data request.

In both nested runs, setup and the data request returned, and neither
registered callback executed. The initializer prepared its fallback
buffer, performed a 15-byte accumulation, and checked the signature
byte against `0xaa`. The unsuccessful signature check led to a
second attempt through the descriptor-based byte reader. CPU0
reached the call at `0xd29d90` to `0xca1314` once and did not
reach `0xd29d94` within the budget.

For the first lookup, the firmware table at `0x10a2abc` supplies
index 15 and the six-byte descriptor table at `0xfb3fb8` supplies
word `0x5000`. Static control flow maps that descriptor to a
transaction helper at `0xca1138`. The helper obtains a handle
with ID 10 and polls a three-byte predicate before reading the
response. This identifies where to sample the transaction next.
The trace has yet to establish which individual poll condition
is delaying its return.

### Fallback serial handle acquisition

The first status probe sampled the shared serial helper at 100 million
instructions. Earlier transactions returned status bytes `[0, 1, 1, 0]`.
The next probe gated sampling on the exact fallback return address
`0xd29d94`. At 120 million instructions it confirmed entry with
logical index 15. Other serial calls on CPU0 filled the sample budget
while that caller was outstanding, so those samples cannot identify
the fallback's status.

The instruction counters locate the outstanding operation before
status polling. Each paired 120-million-instruction run counted ten
CPU0 calls to the serial handle opener at `0xca1160` and nine returns
at `0xca1164`. In the opener, CPU0 reached the wait call at
`0xc774e8` 1147 times and its continuation at `0xc774ec` 1146 times.
That call passes a table-selected handle and a timeout of `-1`.
Both cores continued running other code. The missing return points
to handle contention or an incomplete wakeup, and identifying the
owner or signaling path requires a handle-specific trace.

For reproduction, use the disconnected SD and DMA fixture, enable
`XNE_XH1_DISPLAY_LANDMARKS=1` with counters at the call and return
sites above, and run two 120-million-instruction boots with
`--wall-seconds 40 --trace-limit 8192`. Both runs emitted zero PNGs.

### Handle 27 contention

Enable the isolated read-only diagnostic `XNE_XH1_HANDLE_OWNER_TRACE=1`
with the same 120-million-instruction paired run. The probe samples
the serial wait call, its return site, and the firmware wait and
release wrappers for handle 27. Both runs agree on all 124 samples.

The fallback path requests handle 27 with timeout `0xffffffff`.
Earlier serial transactions on both cores acquired and released the
same handle. The last observed release was on CPU1. The next request
came from CPU0 at `0xc9bf50`, an independent table-driven open routine.
CPU1 then entered the serial wait, followed by CPU0's display
fallback. No further release was observed within either run.

The `0xc9bf50` request is a candidate for the outstanding owner.
This probe did not capture its return or identify the requesting
task, so it cannot establish ownership. Both runs finished with zero
display PNGs.

### Confirmed handle acquisition and event wait

Two paired 120-million-instruction probes with
`XNE_XH1_COMPETING_OPEN_TRACE=1` confirmed the earlier acquisition.
CPU0 calls the competing open at `0xce311c`, requests handle
27 at `0xc9bf50`, sees a zero return at `0xc9bf54`, and then
returns success to its caller at `0xce3120`. The open's
configuration selects index 2.

The follow-through probe adds `XNE_XH1_DISPLAY_LANDMARKS=1` for
the subsequent caller PCs. Both traces reach the operation at
`0xce31f8` and proceed down its successful return path. At
`0xce3210`, the caller invokes `0xd37784` with an event mask of
3 and timeout `-1`. Neither trace reaches the next instruction,
the cleanup call at `0xce3250`, or the cleanup routine at
`0xc9c098`. The remaining question is which producer sets that
event. No scanout frame was emitted in either paired probe.

### Completion callback and pending DMA interrupt

The transfer call at `0xce31f8` passes callback `0xce34e0`.
The callback posts event bits 1 or 2 on resource 142, depending on
its argument. A separate callback at `0xce3500` posts bit 4 on
the same resource. Both paired 120-million-instruction runs reached
the bit-4 callback once and never reached the transfer callback.

With `XNE_XH1_DMA_EVENT_TRACE=1` added to the existing DMA and
landmark probes, both runs recorded channel 5 moving `0x920` bytes
from `0x114c048` to `0xfff2f044` in the preview. Both final board
snapshots show PL330 event bit 5 latched and its interrupt enabled at
the PL330. The pinned route, GIC line 212, was asserted and pending
on CPU0, with the line disabled on both cores. Neither run reached
the cleanup or captured a frame.

This connects the outstanding event to a missing guest completion
callback and identifies an undelivered DMA interrupt in the same
interval. The X-H1 interrupt route and the precise handler chain
from PL330 completion to the callback remain to be established.

### Guest DMA route and interrupt enable

The X-H1 firmware uses the IRQ resource table at `0xfb1c20`.
The normal DMA interrupt setup uses resource `31 + channel`. The
first word in row 36 at `0xfb1dd0` is 212, matching the emulator's
channel-5 route. The separate callback table at `0x10dd648`
selects `0xc84504` for channel 5. This handler passes channel 5
to the common callback dispatcher at `0xc84494`.

Two strict 120-million-instruction runs with
`XNE_XH1_GIC_TRACE=1` matched all 862 nonzero GIC distributor
enable/disable writes. The guest wrote 26 enables and 52 disables
for line 211, and no enable or disable for line 212. Both runs
visited the DMA start routine `0xc8b9d8` 27 times and the resource
lookup call at `0xc83dd8` 26 times. Neither reached the monitored
callback registration or dispatcher PCs, and neither emitted a
frame. The IRQ number agrees with the firmware table. The next
distinction is why the final transfer follows a path that leaves
its GIC line disabled.

### Peripheral completion interrupt

Two strict 120-million-instruction runs with
`XNE_XH1_DMA_LAUNCH_TRACE=1` matched all 109 register samples.
The channel-5 request at `0xc9caf8` passes handle `0x50427` and
reaches the launcher with channel 5. It skips the interrupt-resource
lookup that the earlier channel-4 requests use, then returns zero
at `0xc9cafc`. Both runs emitted zero PNGs.

The peripheral driver has its own interrupt path. Its configuration
selects index 2, which maps through byte `0xfb336e` to resource 29.
That resource's descriptor at `0xfb1d7c` names GIC line 90, enabled
on CPU0 in the run snapshot. The lower-bank handler registered from
`0xfb3364` is `0xc9bdc4`. Its common routine reads and acknowledges
the indexed status through `0xc9bd2c` and `0xc9bd34`. Nonzero
status takes the path to the stored callback at `0xc9bd88`, with
bit 16 selecting the error result. This is a separate path from
PL330's line 212. The existing diagnostic DMA endpoint discards
payloads and supplies no peripheral completion status or interrupt.

### Synthetic peripheral completion

The isolated FujiMod probe `XNE_XH1_DMA_COMPLETION_PROBE=1`
posts a completion only after a nonempty channel-5 transfer to
`0xfff2f044`. The posted write sets status bit 0 at `0xfff2f04c`
and asserts GIC line 90. A guest acknowledgment of bit 0 clears
the status and deasserts the line. This models the firmware's
observed status, interrupt and acknowledge path. The choice to
complete at the end of DMA, the success bit, and the continued
discard of the DMA payload are synthetic fixture assumptions.

Run with the existing disconnected SD and DMA fixture and enable
`XNE_XH1_DISPLAY_LANDMARKS=1`. Use two `--budget 120000000`
arguments, `--wall-seconds 40`, and `--trace-limit 8192`.

The first paired runs both asserted line 90 at tick `1329129399`.
The handler then stopped on a 32-bit read at `0xfff2f00c` before
reaching index 2. The second probe adds the observations the guest
handler makes while scanning indices 0 through 4. Four single-word
catalog windows at `0xfff2f00c`, `0xfff2f02c`, `0xfff2f06c`, and
`0xfff2f08c` use synthetic idle zero. Index 2 retains the active
completion behavior.

With the complete lower status bank, both runs posted and acknowledged
two interrupts, invoked the guest completion callback twice, returned
from both waits, and reached the handle release once. They then stopped
at a channel-4 DMA copy to `0x6594000`. The preview gave a 64 KiB span,
so the next pair extended the contiguous virtual RAM fixture to
`0x65a4000` exclusive. That range is a model assumption. Both runs
passed the copy and stopped when serial-flash chip select 0 had no
attached register device. None of these runs emitted a display PNG.

### Serial-flash chip select 0

The strict failure occurs at the command-port start write from
`0xc7f4dc` through the raw MMIO helper at `0x5ab54`. The caller
loads the opcode and phase count from a firmware command table
before writing 1 to `0xfff1401c`.

The isolated body fixture attaches the pinned XPP NOR model on
chip select 0 using the X-T20 discovery parameters. Identification,
reset state, geometry and timing are synthetic on X-H1. The flash
aperture still uses the private update backing. Enable the local
`XNE_XH1_FLASH_TRACE=1` switch in addition to the completion
fixture and repeat the same paired 120-million-instruction run.
The trace records command metadata without logging flash payloads.

Both 120-million-instruction runs recorded 93 commands on chip select
0, starting with write-enable (`0x06`), followed by status reads and
64 KiB erases. The guest reached the display initializer at `0xce8c88`
and the instruction that prepares its callback at `0xce8dac`.
The callback itself had zero visits.

Both extended runs used 250-million-instruction ceilings,
`--wall-seconds 60`, and the same fixture. They stopped at the same
channel-4 transfer from `0xf04d0000` to `0x7994000`. The preview
establishes a 64 KiB destination span. The next probe extends the
contiguous virtual RAM bound to `0x79a4000` exclusive, as an emulator
assumption. Neither earlier pair emitted a display frame.

The pair with the extended RAM fixture passed that transfer and
stopped at the adjacent 64 KiB copy from `0xf04e0000` to
`0x79a4000`. Both traces and command logs matched. The matching
source and destination increments identify a sequential transfer
to investigate for its full firmware-declared extent. Neither
run emitted a display PNG.

### Section 6 staging and scanout register polling

Section 6 starts at flash offset `0x4d0000` after subtracting
the descriptor's DAT bias. Its flash extent is `0x430000`. The
observed destination starts at `0x7994000`, so the probe uses a
contiguous virtual RAM limit of `0x7dc4000` exclusive. This is
an emulated staging span. The installed DRAM remains unverified.

Both strict 250-million-instruction runs reproduced all 67 sequential
64 KiB transfers across that span and continued into three later
copies. The display callback and register-read routine each ran
once, and the register-write routine ran 136 times. The runtime
counted 1,335,412 accesses to the modeled display bank at
`0xfff64000`. Both outputs stayed inactive and neither run produced
a PNG.

The trace repeats a display status read at `0xcf7154` from the
wait at `0xce7874`. That wait requests selector 1, which checks
bit 1 of the status word at `0xfff65030` or `0xfff5a030` based on
the selected bank. The captured bank states returned zero at both
status offsets. This identifies the next device behavior to verify.

### Display ready and high RAM buffer

The isolated display catalog adds a synthetic read-set bit at offset
`0x1030` of the `0xfff64000` bank. The mask is `0x2`, matching the
guest predicate. Its readiness timing and reset behavior remain
unverified. Both strict runs passed that wait and reached a zero-fill
at `0x3f589b04`, with `0x348c` words pending.

A second pair mapped the page-rounded window
`[0x3f589000, 0x3f597000)` as sparse read/write virtual RAM on both
cores and the DMA bus. It covers the observed fill. Both runs
continued to an unmodeled CPU1 read of `0xfff0e0ec`. The pinned XPP
catalog declares that address inside the DRAM controller window,
which the current X-H1 body fixture omits. Neither pair captured a
display PNG. Reproduce with the previous section 6 fixture, the
display catalog change, and two 250-million-instruction budgets with
`--wall-seconds 60 --trace-limit 8192`.

### DRAM controller and full-budget runs

CPU1 calls the MMIO read helper from `0xcd326c`, extracts bits 8–10
from the word at `0xfff0e0ec`, and stores the result at `0x114371d`.
A conditional path reads `0xfff0f0ec`. The pinned XPP DRAM controller
model covers both addresses. Removing the X-H1 body's unmodeled
`dram-controller` override alone failed assembly twice because the
model requires a reset input.

With the override removed and `hardware.reset_inputs.dram_refresh`
set as recorded in [the fixture evidence](../evidence/xh1-raw-workspaces.json),
both strict runs completed the full 250-million-instruction budget.
Level 2 is a synthetic input drawn from the X-T20 fixture. The physical
X-H1 reset level remains unmeasured. Both runs produced identical
guest state and instruction traces. Host timing varied. The guest
accessed the DRAM controller five times and the display model 1,440
times. Both outputs stayed inactive and neither run emitted a PNG.
Both cores spent most of the final 8,192 traced instructions at
`0x590d4`–`0x590f0`. Offline disassembly identifies this as
the inner loop of ARM data-cache maintenance by set and way.
It reads cache geometry through CP15 and counts down the ways
and sets. This trace window alone cannot establish a stall.

The `0xfff64000` display bank retained control word `0x01010100`.
Bits 0 and 2 are clear, disabling the video and OSD planes under
the pinned scanout model. The guest had programmed 720 × 480
plane sizes, video buffer `0x72ea000`, and OSD buffer `0x3b4d000`.
The other display bank had no retained register writes.

Apply the DRAM catalog changes to the preceding display-buffer fixture,
rebuild the native release CLI, and run the same paired capture.

```sh
XNE_XH1_DMA_WORD_PROBE=1 XNE_XH1_DMA_COMPLETION_PROBE=1 \
XNE_XH1_FLASH_TRACE=1 XNE_XH1_DISPLAY_LANDMARKS=1 \
.venv/bin/python tools/xh1_board_probe.py \
  artifacts/fujimod-native-target/release/fujimod-emulator \
  --candidate-callback artifacts/fujimod-native-target/debug/fujimod-decompress \
  --update-flash --raw-sections --capture-frames \
  --budget 250000000 --budget 250000000 --wall-seconds 60 --trace-limit 8192
```

### First guest display frame

At the larger instruction ceiling, strict X-H1 2.15 application-entry
emulation reached the **START MENU** language selection screen.
The guest enabled the OSD plane by writing `0x01010104` to display
bank `0xfff64000`. The pinned scanout model read one premultiplied
RGBA layer from guest RAM at `0x3b4d000` and composed it over black.
The first-frame event occurred at guest tick `1526400000`.
The 720 × 480 PNG remains in the ignored local capture directory.
Video scanout and physical display behavior remain unverified.

For reproduction, use the separate FujiMod checkout pinned to
`f10731754c03ee7ddfe2aa751c7b8d1907c86b92` and the complete local
`artifacts/native-bringup-2026-12-03/xh1-first-frame-fixture.patch`
on a clean copy of that revision. The patch contains the body and
firmware catalog, synthetic reset inputs, and diagnostic instrumentation.
It was checked against the pristine pin. Keep the FujiMod tree
and the hash-checked official update separate from the XNE source.

From the XNE root, rebuild the local fixture and run two fresh captures.
The optional tail probe reads the cache routine from virtual RAM into the
private receipt. Its 112-byte sample matched the update image.

```sh
source artifacts/native-bringup-2026-12-03/native-env.sh
cargo build --manifest-path artifacts/fujimod-identity-test/Cargo.toml \
  --locked --release -p fujimod-emulator-cli
cargo build --manifest-path artifacts/fujimod-identity-test/Cargo.toml \
  --locked -p fujimod-firmware --bin fujimod-decompress
XNE_XH1_IDLE_PROBE=1 XNE_XH1_DMA_WORD_PROBE=1 \
XNE_XH1_DMA_COMPLETION_PROBE=1 XNE_XH1_FLASH_TRACE=1 \
XNE_XH1_DISPLAY_LANDMARKS=1 \
.venv/bin/python tools/xh1_board_probe.py \
  artifacts/fujimod-native-target/release/fujimod-emulator \
  --candidate-callback artifacts/fujimod-native-target/debug/fujimod-decompress \
  --update-flash --raw-sections --capture-frames \
  --budget 500000000 --budget 500000000 --wall-seconds 120 --trace-limit 8192
```

Two fresh runs each completed 500 million instructions with identical guest
state, instruction traces, and diagnostic milestones. Each captured one
nonblack frame, with byte-identical PNGs and matching first-frame ticks.
The [first-frame evidence](../evidence/xh1-first-frame.json) records the
hashes. The startup probes and synthetic RAM, clocks, peripheral state,
DMA and interrupt behavior, and display timing described in the earlier
sections still apply. These results establish application-entry emulation
through the language screen under that fixture.

### Timed virtual MENU/OK input

The runner accepts an `--actions` JSON file and passes it to each fresh
FujiMod process. A 150 ms press of `menu_ok_button` at virtual time
30 seconds was rejected before guest execution with
`selected firmware has no control IDs`. The pinned body catalog
defines the physical MENU/OK button, and the X-H1 2.15 firmware catalog
lacks the firmware input map required to resolve it.

To reproduce the input resolution check, create an ignored action file.

```sh
printf '%s\n' '[{"at_ms":30000,"press":{"control":"menu_ok_button","hold_ms":150}}]' \
  > artifacts/xh1-menu-ok-probe.json
.venv/bin/python tools/xh1_board_probe.py \
  artifacts/fujimod-native-target/release/fujimod-emulator \
  --candidate-callback artifacts/fujimod-native-target/debug/fujimod-decompress \
  --update-flash --raw-sections --budget 1 --wall-seconds 2 \
  --actions artifacts/xh1-menu-ok-probe.json
```

The one-instruction budget is sufficient because resolution happens before
board startup. A successful button test needs the X-H1 guest input identity
and the GPIO contact or ADC band that delivers it.

#### MENU/OK firmware path

The decoded second Method-4 image contains a table of 16-byte debug
key records. The record at `0x1bd449c` names `EXE_M` and carries event
`1`. The same table names the directional events and DISP/BACK.
Firmware near `0x18f77c0` reads the halfword at record offset 12.

The forward translation loop at `0xc4f514`–`0xc4f538` reads
six-byte rows from `0xfa36a4`. Row 17 at `0xfa370a` translates physical
key 22 to event 1. Scanner row 23 at `0x10ddbc4` matches key 22 and
selects reader kind 1, channel 3. The channel sampling loop at
`0xcd1004` stores the samples at `0x1142844 + 2 * channel`.
The kind-1 scan at `0xcd0ccc` reads the calibration halfwords at
offsets `0x3812` (lower bound) and `0x3810` (upper bound) through
`0xd23d28` and checks the sample against the inclusive interval.
The configuration reader uses the pointer at `0x116b728`.

The default initializer at `0xd23c54` zeroes the configuration and
applies the four-byte records from `0x10a242c`. Its 143 records omit
the MENU/OK bounds. The initialized fallback values therefore cannot
establish a physical calibration. The configured interval and a
released level outside the other channel-3 bands must be checked in
the running guest before a press can be validated.

A read-only probe in the release CLI sampled the runtime configuration
after a fresh 500-million-instruction run. The run reproduced the first
frame hash and guest timing. The pointer at `0x116b728` contained
`0x3268000`. The inclusive MENU/OK band was **0–33**, and the row's
stable and immediate pressed flags were both 1. The fixture supplies
ADC channel 3 with zero, inside that interval, so the guest already
sees MENU/OK held at the language screen. The loaded bounds are
evidence for this emulated boot and remain unmeasured on physical
hardware. A button test must establish a released sample before
applying a press and verify both edges in guest state.
[Input mapping and run evidence](../evidence/xh1-menu-ok-input.json).

#### Timed channel-3 pulse

A local CLI diagnostic schedules synthetic channel-3 samples
`1023 → 16 → 1023` at 30.0, 31.0 and 31.2 guest seconds. Sample
16 is inside the observed MENU/OK interval. Sample 1023 is a
candidate release level. The probe reads the row's stable and
immediate pressed flags before each transition.

The first run reached the initial release at tick `1620000000`
with both flags still set. FujiMod refused the ADC input because
the application control path looked up `xp4-adc` and `xpp-adc`,
while the XPP board names its ADC node `adc`. The release was
therefore never delivered in that run. The first PNG still
matched the verified language screen.

The follow-up fixture adds the `adc` node lookup to the application
control path. To reproduce locally, apply the ignored
`artifacts/native-bringup-2026-12-03/xh1-menu-adc-wiring-fixture.patch`
to a clean copy of the pinned FujiMod revision and build the native CLI
and decompressor as in the first-frame procedure. Use one
`--budget 500000000` with the same first-frame capture command, plus
`XNE_XH1_KEY_CALIBRATION_PROBE=1 XNE_XH1_MENU_PULSE=1`. The tail probe
is optional. Leave `--actions` unset for this raw ADC experiment.

With the ADC lookup fixed, guest scanner flags confirmed the release,
press, and final release. The guest accepted the selected language and
advanced to the smartphone pairing prompt. Display output 0 reached
sequence 2 and remained an OSD-only capture. The snapshot at
500 million instructions still shows setup in progress.

The prompt offers DISP/BACK to skip pairing. Its debug name
`DISP_B` maps to event 9. Translation row 18 maps physical key 23 to
that event. Scanner row 16 uses reader kind 1 on the same ADC channel.
It reads the lower bound at configuration offset `0x37f6` and the
upper bound at `0x37f4`.

Two fresh runs reached the pairing prompt with identical guest state,
trace, and both captured PNG hashes. The read-only calibration probe
in the second run gave DISP/BACK an inclusive interval of **660–865**
in the loaded configuration. These levels describe the emulation
fixture's loaded values. Physical calibration remains unverified.
[Paired receipts and input levels](../evidence/xh1-menu-ok-input.json).

One fresh run with the ignored
`artifacts/native-bringup-2026-12-03/xh1-skip-pairing-fixture.patch`
and the additional switch `XNE_XH1_SKIP_PAIRING=1` delivered
sample 762 at 34.0 guest seconds and sample 1023 at 34.2 seconds.
The guest saw DISP/BACK pressed before the release. It changed
to a confirmation screen asking whether to show the pairing
prompt again at the next startup. The first two frame hashes
matched the paired MENU/OK runs. The new third frame remained
OSD-only. The screen offers DISP/BACK to suppress the prompt
and continue setup.

With the local `xh1-confirm-skip-fixture.patch` and
`XNE_XH1_CONFIRM_SKIP=1`, a second DISP/BACK press sent the same
synthetic samples at 36.0 and 36.2 guest seconds. The scanner changed
from released to pressed before release. The guest reproduced the first
three frame hashes and reached the initial date and time screen, which
displayed January 1, 2018 at 12:00 AM. Output 0 was still OSD-only.

A fresh run with the local `xh1-accept-date-fixture.patch` and
`XNE_XH1_ACCEPT_DATE=1` added a MENU/OK press after the date screen
appeared. It sent samples 16 and 1023 at 38.0 and 38.2 guest seconds.
The scanner showed the press and the first four frame hashes matched
the earlier run. The guest then disabled display output. Both planes
were disabled in the final control word `0x01010100`, and no fifth
frame appeared within 500 million instructions. The board remained
powered in strict mode. CPU1's tail trace concentrated in the
configuration-byte reader at `0xd23a88`. The trace does not establish
whether the display shutdown persists or shooting mode was requested.

Both patches are in `artifacts/native-bringup-2026-12-03` and apply
to the pristine FujiMod pin. Start with the timed channel-3 pulse
procedure and enable the skip switches above. Use the same single
500-million-instruction budget, 120-second wall limit and 8192-entry
trace. [Setup run evidence](../evidence/xh1-menu-ok-input.json).

#### English setup

The firmware debug label `UP` denotes event 2. Translation row 21
maps physical key 26 to that event, and scanner row 20 uses ADC
channel 3 with calibration offsets `0x3806` (lower) and `0x3804`
(upper). A fresh probe read the inclusive band **226–336** from the
loaded configuration. The midpoint sample 281 produced ten verified
press edges, and sample 1023 released the key each time. These
are synthetic inputs. Ten presses moved the selection from Japanese
to German on page 1, with English two rows above German.

The first schedule with twelve one-second steps ran out of instructions
after starting the twelfth press. Shortening the spacing to 500 ms
delivered all twelve UP presses, confirmed **ENGLISH** with MENU/OK
at 36.5 guest seconds, and used DISP/BACK at 38.0 seconds. The guest
rendered the pairing confirmation in English. The run reached its
500-million-instruction limit at tick `2113697229`, before the
scheduled second DISP/BACK at 40.0 seconds. Shooting mode and live
view remain unverified in English.

To reproduce, apply the local `xh1-english-setup-fixture.patch` to
the pristine FujiMod pin, rebuild, and use the single-budget capture
procedure with `XNE_XH1_LANGUAGE_PROBE=1` and
`XNE_XH1_KEY_CALIBRATION_PROBE=1`. Leave the Japanese setup switches
unset. [English setup evidence](../evidence/xh1-menu-ok-input.json).

A revised English schedule moved the two DISP/BACK presses to 37.3 and
38.1 guest seconds. Both were registered by the scanner. The guest
captured the English **DATE/TIME NOT SET** screen as frame 15. The
500-million-instruction run ended at tick `2100787202`, just before
the MENU/OK press scheduled at 39.0 guest seconds. Output 0 still showed only the OSD plane at the date screen.

The tail of the earlier Japanese date-confirmation run includes callers
at `0xcd0cd8` and `0xcd0cfc` reading key-band bounds through
`0xd23d28`. The repeated configuration-byte reads therefore include
normal scanner activity. They do not locate the reason the display
stays inactive after date confirmation.

The same fixture at 750 million instructions accepted the default
date in English. It reproduced all 15 frame hashes before reaching
an unmapped write at `0xe791b00` after 590,010,801 traced
instructions. The firmware table contains a one-record entry at
`0x1bc97c8` with base `0xe78e000`. The faulting initialization
writes two words and a byte at that base plus `0x3b00`, `0x3b04`
and `0x3b08`. A synthetic read/write page at `0xe791000` covers
those accesses. The physical memory configuration remains unverified.

With that single page mapped, the run passed the first write and
reached the same initializer's 154-record table at `0x3e9d0000`.
It stopped on the first write at `0x3e9d3b00`. The trace advanced to
590,547,660 instructions and the 15 captured frame hashes still
matched. Live-view scanout has yet to appear.

Reproduce with the local `xh1-english-date-fixture.patch` and the
existing English capture switches, using `--budget 750000000
--wall-seconds 180 --trace-limit 16384`. The
`xh1-post-setup-page-fixture.patch` adds only the observed page to that
fixture. Both apply to the pristine FujiMod pin.
[Run evidence](../evidence/xh1-menu-ok-input.json).

The local `xh1-setup-records-fixture.patch` maps
`[0x3e9d3000, 0x3ec09000)` as synthetic read/write RAM on both
cores. The bounds cover the first and last writes of the observed
154-record initializer. The same English run passed the initializer
and stopped at a zero-fill of `0x586` words at `0x3f5ab004`. It traced
591,366,701 instructions and reproduced the 15 setup frames.

The local `xh1-post-setup-fill-fixture.patch` adds only the synthetic
read/write span `[0x3f5ab000, 0x3f5ad000)` to cover that fill. With
the same English capture command, the guest advanced to 606,723,684
traced instructions and reproduced all 15 setup frames. It stopped on
a read at `0x3f480360`. The guest routine at `0x1a378b0` reads 256
words, shifts each left by two bits, and stores them starting at
`0x3f53f000`. The caller obtains the source by adding offset
`0x360` to a descriptor base. The source contents still need to be
identified before modeling this table. Live view remains unverified.

The pinned XPP statistics model documents `0x3f480360` as the
first zone-sums buffer on X-T20 2.11. The X-H1 caller derives the same
address from its descriptor base `0x3f480000` plus offset `0x360`.
The local `xh1-statistics-fixture.patch` maps a candidate double
buffer at `[0x3f480000, 0x3f487000)` and the transform destination
page at `0x3f53f000`. It configures a synthetic uniform scene using
the X-T20 comparison values. X-H1 statistics production and timing
remain unverified.

The same English run reproduced all 15 setup frames and passed the
lookup. It stopped after 606,729,014 traced instructions on a write
to `0x3f540004`. Guest disassembly shows the next routine copying
four 8-byte records into `[0x3f540000, 0x3f540020)`. The run reached
that copy without publishing a live-view frame.

The local `xh1-statistics-records-fixture.patch` extends the synthetic
transform workspace through `0x3f541000` exclusive. The same English
capture reproduced all 15 setup frames and passed the four-record copy.
It stopped after 606,785,226 traced instructions while writing a
classification byte at `0x3f548ce0`. The loop increments that byte
pointer and also writes to four separate halfword outputs. Their
extents remain to be established. No live-view frame was captured.

The classification routine takes its output descriptor in R2. It loads
four halfword-output pointers from offsets 0, 4, 8 and 12, and the
classification-byte pointer from offset 16. The entry count is the
16-bit product of the two dimensions in its R1 parameter block.

The local `xh1-classification-page-fixture.patch` maps one synthetic
read/write page at `0x3f548000` on both cores. The same English run
reproduced all 15 setup frames and passed the classification-byte
write. It stopped nine traced instructions later at the first
halfword output, `0x3f547e40`. Live view remains unverified.

The local `xh1-classification-halfwords-fixture.patch` extends that
synthetic mapping down through `0x3f547000` on both cores. The run
passed the halfword writes and reproduced all 15 English setup frames.
After 607,334,023 traced instructions it stopped at a write to
`0x3f5498e0`. Guest instructions at `0x19d04e8`–`0x19d0504`
load both `0x3f548ce0` and `0x3f5498e0` as distinct workspace
pointers. No live-view frame was captured.

The local `xh1-classification-neighbor-fixture.patch` extends the synthetic
workspace through `0x3f54a000` exclusive. The English setup run passed
that workspace and reached a fill of `0x21c0` words with
`0x80808080` starting at `0x126e7000`.

The local `xh1-imaging-fill-fixture.patch` adds synthetic read/write RAM
at `[0x126e7000, 0x126f0000)` on both cores. The next run passed the
first fill and reached the second fill in the same function, at
`0x12774900` with the same word count and value. The second fill
would end at `0x1277d000` exclusive. Both runs reproduced all 15
English setup frames. Neither published a live-view frame.

The local `xh1-imaging-second-fill-fixture.patch` covers the second
fill and reaches another invocation of the fill routine at
`0x1277d000`. The caller at `0x1aa292c`–`0x1aa2988` selects
640 × 480 for the observed fill and iterates one pointer per
32-byte descriptor. The matching descriptor initializer at
`0x1a9cd64`–`0x1a9cd9c` advances seven times by 614,400 bytes
per buffer. The local `xh1-imaging-buffer-group-fixture.patch`
replaces the two smaller probes with the synthetic read/write
span `[0x126e7000, 0x12b01000)` on both cores.

The seven-buffer run reached 611,128,676 traced instructions and
reproduced all 15 English setup frames. A scheduled event in
`xpp-display-output` then failed in strict mode with the generic
unmodeled-register diagnostic. The final instruction trace was
in a guest copy loop. That is where execution was interrupted by
the device event. The receipt does not identify which scanout
validation or memory access failed. No live-view frame was published.

The local `xh1-scanout-diagnostic-fixture.patch` logs rejected decoder
registers and failed RAM reads while preserving strict execution. At
tick 2,799,200,000, bank `0xfff64000` had control `0x01010101`,
format `0x333` and a 720 × 480 video plane at `0x12b01000`.
The model accepted the format and tried to read its packed 4:2:2
buffer. The read failed because the address sits at the end of the
previously mapped region. The `xh1-video-scanout-fixture.patch`
adds synthetic CPU and DMA RAM at `[0x12b01000, 0x12baa000)`
to cover that plane.

With the video buffer mapped, the run passed the display event and
traced 611,308,703 instructions. It reached the statistics transform
again, this time writing `[0x3f5acd40, 0x3f5ad140)`. The first
unmapped write was at `0x3f5ad000`, just past the previous synthetic
fill mapping. All 15 English setup frames matched. The run ended
before a video-plane PNG was published.

The local `xh1-video-statistics-fixture.patch` covers the first
statistics transform and reaches its second instance, with output
`[0x3f5adea0, 0x3f5ae2a0)`. The guest uses two adjacent workspaces
starting at `0x3f5acd40` and `0x3f5adea0`. At each base the
same helper processes three 1 KiB planes and then copies a fourth.
Nearby code also references `0x3f5af4c0` and `0x3f5af7d4`.
The local `xh1-video-statistics-group-fixture.patch` extends
synthetic RAM through `0x3f5b0000` exclusive on both cores.

The grouped statistics run got past those transforms and stopped in
another imaging workspace at `0x3f569af0`. The local
`xh1-video-wide-fixture.patch` combines the neighboring synthetic
imaging RAM into `[0x3f480000, 0x3f600000)` and retains the most
recent frame on a strict stop. The run reproduced all 15 English
setup frames and captured frame 16, a uniform green video-plane
image. Scanout then moved to `0x12d59000`, where it requested
`0xa8c00` bytes and stopped because the second buffer is unmapped.
Scene imagery and interactive shooting remain unverified.

The local `xh1-video-second-buffer-fixture.patch` maps the second
framebuffer and passes that scanout. The guest then switches to
`0x12fb1000`. The three observed addresses use stride `0x248000`.
The local `xh1-video-scene-fixture.patch` maps their span and one
candidate fourth slot through `0x13282000` exclusive. It also
assigns FujiMod's synthetic moving test scene to output unit 1
at `0xfff56000`, using the pinned X-T20 model as a comparison.

The scene producer attempted a 720 × 480 write from unit
`0xfff56000` to `0x13209000`. The correct end is `0x132b1c00`,
so the preceding candidate span was too short. The local
`xh1-video-scene-mapped-fixture.patch` extends the mapping to the
page boundary at `0x132b2000`.

The mapped scene run completed all 750 million instructions in strict
mode. Output 0 reported `osd-layers-over-video` and the capture
directory contained 55 PNGs, including the 15 matching setup frames.
The final 720 × 480 frame shows the synthetic test scene and the
guest's English AF-S shooting overlay. The firmware also overlays
restart and NP-W126S battery warnings. No focus operation has been
verified.

Run the same single-budget English capture with the
`xh1-video-scene-mapped-fixture.patch` applied to the pinned
FujiMod checkout. The local result is
`artifacts/xh1-frames-uij_owwa/bank0-000055.png`.

#### Virtual shutter half-press

X-H1 2.15 scanner row 3 maps physical key 2 to S1 event 7.
Its interrupt descriptor row 20 names GIC line 151. Row 4
similarly maps S2 to line 152. The local
`xh1-half-press-fixture.patch` wires GPIO bank 0 bits 0 and 1
to the two lines, with synthetic released-high inputs and a
48,000-tick poll interval. Add `XNE_XH1_HALF_PRESS=1` to the
English live-view run to send a 700 ms half-press at 52.5 guest
seconds. The guest scanner recorded stable and raw states
`0 → 1 → 0`. Strict execution completed the full budget and
published 56 frames. This confirms input delivery. A focus
operation and its result remain to be verified.

At the end of the previous live-view baseline, I²C bus 1 retained
unanswered transfer attempts to addresses `0x1c`, `0x1d`, and
`0x39`. Their relationship to the restart and battery warnings
is unresolved.

#### Lens control

The private build uses the local
`artifacts/native-bringup-2026-12-03/xh1-lens-discovery-fixture.patch`
on the pristine FujiMod pin, built with the release CLI and debug
decompressor commands above. The X-T20-derived lens peer has no
registration data. Its X-H1 wiring, timing and protocol are assumptions.
Keep the patch, firmware and generated frames local.

Run `.venv/bin/python tools/xh1_live_view.py --no-press` and repeat without
the flag. The tool selects the same diagnostic switches for both runs,
including English setup. It needs native Unicorn execution. On this Mac
the command sandbox stopped Unicorn with SIGILL.

Both strict 750-million-instruction captures produced 56 pairwise
byte-identical numbered PNGs. The no-press control reached 57.733 guest
seconds and the S1 run reached 57.732. Each recorded 358 accesses at
the simulated lens port, 17 unconfigured replies across 11 IDs and
zero recognized drives. The restart warning remained. The access count
alone gives no evidence of focusing in response to S1.

#### Registered lens and startup drive

Use the local `xh1-lens-trace-fixture.patch` from the same directory
on the pinned FujiMod revision for per-command traces. Rebuild as above.
The registration option reads the hash-checked synthetic X-T2 fixture in
the separate checkout. Only the temporary backing used by the emulator
gets the three regions. Two replace bytes from the DAT-derived slice,
and the list lies beyond it. This layout is an emulator assumption.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --no-press
.venv/bin/python tools/xh1_live_view.py --registered-lens
```

X-H1 2.15 code at `0xcbbb70` checks lens identity, then compares
entry offsets 0x48 and 0x49 with configuration fields 0x204 and 0x205.
The initializer at `0xd23cd8` sets them to 01 90. Those bytes are an
internal version, distinct from the public 2.15 release. The experiment
uses that pair in the synthetic entry. Both runs reached the matching
path at `0xcbbbf8`, read the registration list at virtual flash
0x3820000 and read the correction span [0x3320000, 0x3360000).

Both strict 750M runs sent 183 commands with identical IDs and payloads.
Command 0xc0 disappeared. Each sent one 0x56 with data zero at tick
2771090115, before the scheduled half-press at 2835000000. The lens
model held its ready line low and completed the drive. This is startup
activity. S1 went 0 → 1 → 0 with no further drive. The guest visited
0xcccab8 once and 0x1581da8 five times, consistent with its stabilizer
communication error path. The overlay still showed the restart warning.

#### Stabilizer experiment

Use the local `xh1-lens-late-fixture.patch` instead of the trace patch
for all flags below. The pinned source tree and private assets remain
separate. The default replay remains unchanged.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --no-press
```

The firmware selects resource 15 at 0xcc99f4. The table row at
0xfb0c90 selects serial channel 4. The ready handlers at 0xcc4d54 and
0xcc4d24 sample GPIO 0:9. The optional peer reuses the XPP framing model
at 0xfff2c000 and treats GPIO 13:9 as power. It pulls ready low after
960000 ticks, raises it on the first word and uses zero response data.
The timing, power interpretation and responses are synthetic. This does
not model physical stabilization.

Both 750M captures reached the low and high handlers and the callback
at 0xccd7d8. Neither visited the error sites at 0xcccab8 and 0x1581da8.
The stabilizer received command 0xc0 with data 4. The only 0x56
on the separate lens port was at tick 2744536394, before S1. Video
continued but the final frame lacked the shooting overlay. Treat this
as a diagnostic configuration.

Adding `--late` raises the budget to 950M instructions and moves the
700 ms S1 press to 55 guest seconds. Both registered runs completed
the full press and release. Without the stabilizer peer the run reached
56.558 seconds, with it 56.946 seconds. The lens saw 5213 and 5643
port accesses respectively. Neither sent 0x56 after S1. Increasing
time alone did not produce a focus response in this window.

#### Stabilizer data transfer

The local `xh1-lens-pages-fixture.patch` offers one synthetic page
in response to stabilizer command 0xc0. With ready raised at the first
frame, both late runs reached 0xccd278 and 0xccd74c but never
entered 0xccd48c. Neither transferred a page. The local
`xh1-lens-timed-fixture.patch` instead releases ready 9600000 ticks
after it goes low. Both runs then exchanged two 2051-byte frames
and stopped at 0xd3b404 writing to 0xb285800. The return PC 0xccd4c4
follows a 2048-byte copy at 0xccd4c0, with destination indexed in
2048-byte steps at 0xccd4b4. The local `xh1-lens-mapped-fixture.patch`
adds synthetic read/write space [0xb285000, 0xb287000) on both cores
for the page workspace. The size is an emulator assumption. The page
contains zero payload bytes and no measured calibration data.

Rebuild the release CLI with the mapped fixture and use the following pair.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late --no-press
```

Both mapped runs reached the full 950M budget. The guest restored
the English overlay and posted the stabilizer communication warning at
0xccce88. Both runs completed one lens drive at tick 2753362705.
The S1 run scanned 0 → 1 → 0 and produced no additional drive.

The mapped peer counted transfers of 2051, 2051 and 4 bytes as pages.
The last size indicates a return to word framing. A subsequent word
0xa55a3cc3 was decoded as command 0xf3. The X-H1 handler compares
0xc33ca55a and 0xa55a3cc3 at 0xcc89b0 and 0xcc89f8. The local
`xh1-lens-sync-fixture.patch` ends the data session after the second
frame's 0xffff header and tests a resync reply at the word boundary.

That test exposed 0x2a immediately after the pages. The unsolicited
resync reply caused the guest to request resynchronization and retry
0x2a. Both runs still visited 0xccce88. The local
`xh1-lens-status-fixture.patch` returns to an empty pending reply after
the final page. It only queues a resync reply after a guest resync word,
then clears it once exchanged. Use the same late pair above.

The status fixture passed the previous communication-error sites.
The English AF-S display showed a central box without the restart
warning. With no S1 the guest completed 950M instructions. With S1
at tick 2970000000, it stopped on the first write to 0x3ec38000.
The reported PC was 0x18c26fc. The preceding halfword store is at
0x18c26f8. The address calculation at 0x18c26d0–0x18c26e8 uses
6208 bytes per record and a one-based index. The record at
0x1bc9738 lists 154 entries with bases 0x3e9d0000 and 0x3ec38000.
The local `xh1-lens-focus-fixture.patch` extends the existing synthetic
workspace from 0x3e9d3000 through 0x3ed25000 exclusive to include
154 × 6208 bytes from the second base. Rebuild and run the late pair.

The first table extension passed that write. The next strict stop after
S1 was 0x3f3bfc90 (reported PC 0x1995988). Code at 0x199596c–0x19959a8
adds 0x63db7c to a workspace pointer, then stores words at offsets
0x2114, 0x2118 and 0x211c. The observed destination implies base
0x3ed80000. The local `xh1-lens-work-fixture.patch` joins the synthetic
record space to the existing imaging workspace at 0x3f480000. The
intervening span is an approximation, not evidence of installed RAM.

The work fixture sent lens commands 0x24 (data 1), 0xa9 (data 0)
and 0xff (data 0) at ticks 2971122990, 2971270724 and 2971327579,
after S1 at 2970000000. The control did not send these commands in
that interval. CPU0 then stopped at 0x3fd7e384. The store at 0x1a0f354
uses a base of 0x3f5b6774 plus 0x7c7c10. Nearby code initializes
more words starting at offset 0x7c90d8 in steps of 0x14c8.
The local `xh1-lens-image-fixture.patch` extends the synthetic
imaging span from 0x3f480000 to 0x40000000 exclusive on both cores
and the DMA view. This is a test boundary, not measured capacity.

The image fixture reached five post-S1 focus commands (0x56), then stopped on a 720 × 480 live-view output at 0x13461000.
Its requested end was 0x13509c00. The new start is 0x258000 beyond
the earlier 0x13209000 output.
The local `xh1-lens-scanout-fixture.patch` reserves four more
0x248000 strides through 0x13bd2000 exclusive as synthetic buffer
space. The exact number and spacing of active buffers remain unverified.

#### Autofocus replay

Use the local
`artifacts/native-bringup-2026-12-03/xh1-lens-scanout-fixture.patch`
on the pristine pin, without stacking earlier patches. Build the CLI and
decompressor as above. The fixture and firmware are excluded from Git.
The [paired evidence](../evidence/xh1-lens-drives.json) records hashes,
per-core counts, scanner state and focus command times.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late --no-press
```

Both strict runs finished 950 million instructions. Each sent 0x56 at
tick 2753612466 during startup. With S1 at tick 2970000000 the firmware
sent five additional 0x56 commands between 2973928914 and 2993313432,
all before release. The control sent none after startup. The model
recorded six versus one drive, with no drive pending at either stop.
The S1 capture ended on frame 158 with an F1.7 readout and `!AF`.
The control captured 157 frames. The restart warning was absent from
the S1 final frame.

This supports testing the firmware's focus request sequence and failure
display. FujiMod simulates a busy interval on the ready line. It has no
calibrated focus position or scene sharpness linked to those commands.
The next experiment should test how the guest consumes position and
image statistics before attempting to predict focus lock.

#### Check saved autofocus runs

Pass the two frame directories printed by the launcher in half-press,
control order. The reference is the strict 950M scanout pair above.

```sh
.venv/bin/python tools/check_xh1_af.py "$PRESS_DIR" "$CONTROL_DIR"
```

This checks the local DAT and reference patch hashes, the per-core
instruction counts, S1 samples, drive times, final busy state and final
PNG hashes. The reference images were visually identified as `!AF`
and idle. The comparison detects any image change, including a changed
scene or PNG encoder. Inspect mismatches before updating a reference.
The local file hashes do not establish which executable created a saved
run. No image or firmware data is stored in the evidence file.

#### Which lens replies change the next focus drive?

The stock X-H1 2.15 guest builds 0x21 at 0xcb3f44 and selects individual
bits of its request data at 0xcb3f50–0xcb3f74. In the observed trace the
request data after S1 is either 1 or 0x10. These are separate cases.
The routine at 0xcb47e4–0xcb48b4 assembles 0x54 from a 15-bit field,
0x55 from packed fields and 0x56 from a 16-bit value at offset 10.
This describes the message layout only. The units and direction of
travel remain unknown.

Use the local `xh1-lens-selector-fixture.patch` on the clean pin and
rebuild the emulator. Keep the normal command as the baseline and add
one flag per trial, for example

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late --feedback query01
```

The change starts after the second simulated drive (the first after S1).
The launcher checks request ticks and reply values against the lens log.
The changes are confined to the simulated lens. They never write guest
memory or alter the firmware image. All values below are synthetic.

| Trial | Changed reply | Changes | Post-S1 drives | Second drive data |
|---|---|---:|---:|---|
| baseline | none | 0 | 5 | 0 |
| status20 | 0x20 → 0x400 | 30 | 5 | 0 |
| status26 | 0x26 → 0x20 | 30 | 5 | 0 |
| query21 | all 0x21 → 0x400 | 7 | 3 | 0x400 |
| query01 | 0x21 request 1 → 0x400 | 3 | 3 | 0x400 |
| query01low | 0x21 request 1 → 0x100 | 3 | 3 | 0x100 |
| query10 | 0x21 request 0x10 → 0x400 | 8 | 5 | 0 |

The [results](../evidence/xh1-lens-feedback.json) combine the initial
feedback fixture with its selector extension. All seven strict runs
completed 950M instructions. The fresh baseline and no-press control
matched the saved regression pair. In the two request-1 trials the
second 0x56 copied the injected value. Request 0x10 alone shifted timings
slightly without changing the drive data. The next model should vary
the reply to request 1 with virtual travel and keep request 0x10 separate.

Every press trial displayed `!AF` during the sequence. To check for the
known warning, compare each numbered PNG's blue pixels (B > R + 50 and
B > G + 50) in the rectangle [480,520) × [204,240) with the same mask
on the reference half-press final frame. A match identifies the same
392-pixel pattern. A mismatch cannot establish lock. Fewer drives did
not establish faster focusing. No physical lens positions were measured.

### Virtual lens travel

Use the separate local FujiMod build with the travel fixture. Run
`.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late --travel near`.
Repeat with `far`, `frozen` and `near --no-press`. Keep the original
regression pair separate. No camera connection is involved.

The following choices are **emulator assumptions**. The initial position
is 256 for near and frozen, 1792 for far. Startup leaves it unchanged.
After startup, treat 0x54 as a span capped at 768 and the high byte of
0x55 as direction (0x12 increases, 0x11 decreases, otherwise hold).
On 0x56 interpolate with cubic smoothstep over the fixture's 2,880,000
ticks, bounded to [0, 2048]. Frozen holds position. Return the current
position for 0x21 request 1 only after the second drive. The checker
replays those commands and compares the logged responses and render
positions. These units and timings have no physical calibration.

A synthetic eight-pixel-period grating in live view has maximum contrast
at position 1024. Gaussian blur sigma is the absolute position error
divided by 256 in pixels. The first positive full step from near lands
on the target by construction. Measure the population standard deviation
of Pillow L values in the crop (216, 164, 296, 196) of numbered bank 0
PNGs after setup. This checks the rendered signal independently of the
position log. The statistics model still uses its separate scene input.

All four [strict replays](../evidence/xh1-lens-travel.json) used the
same firmware, base command, host and backend as the drive reference,
with the indicated extra flags and travel patch. Each completed 950M
instructions. No random seed was used.

| Start | Position replies | Peak crop standard deviation | Guest warning |
| --- | --- | ---: | --- |
| Near | 1024, 1024, 256 | 79.10 | !AF |
| Far | 2048, 2048, 1280 | 58.35 | !AF |
| Frozen | 256, 256, 256 | 4.97 | !AF |
| Near without S1 | none | 4.97 | none |

Each S1 run echoed the first position in the second 0x56. Near peaked
in frames 122–125 then returned to 4.97. The same warning appeared in
frames 143–154 in all three press runs. The grating changes the blue
mask to 487 pixels. Use visually verified near frame 145 as the reference
for this fixture, hashing one byte per mask pixel in row-major order.
The idle control had no matching mask. There is no verified AF lock.
Trace which statistics the guest reads during the sweep before changing
the simulated statistics. A constant-mean grating can change contrast
while leaving the average brightness unchanged.

### Statistics during AF-S

Use the local stats-read fixture and append `--stats-reads` to the
near travel run. Repeat with `--no-press`. Both strict runs reproduced
the untraced instruction counts by core, stop ticks, lens command logs
and final PNG hashes. The CPU read hook covered the two output halves
from tick 2960000000 through 3020000000. It records the board clock,
which can group multiple loads at one tick. Counts below start at
2970000000 in both runs. They exclude DMA and any access via other
addresses. Output labels use the final programmed pointers normalized
by the guest's 0x3690 stride. They assume the same layout across frames.

Three outputs had CPU reads only in the press run within this window.
Each was read in seven groups, alternating halves, from tick 2978456945
through 2983260648. The first group follows the first position reply
and precedes the second drive. The last group precedes the third drive.

| Output | Offset in half | Loads | Reader PCs on core 0 |
| --- | --- | ---: | --- |
| 0x1bc | 0x310 | 84 | 0x1a403c0, 0x1a403c4, 0x1a403ec, 0x1a403f0, 0x1a40420, 0x1a4042c |
| 0x1c0 | 0x2c70 | 56 | 0x1a37f34, 0x1a37f3c |
| 0x1c8 | 0x1568 | 7 | 0x1a37e58 |

For the local contrast fixture replace `--stats-reads` with
`--contrast 1bc`, `--contrast 1c0` or `--contrast 1c8` in separate
near trials. Each enables tracing and supplies one candidate output
at frame completion in the same S1 window. The other outputs retain
their defaults. The chosen signal is the grating amplitude times 1024,
rounded to an integer. The fixture repeats it as ten little-endian
64-bit values for 1bc, eight 32-bit values for 1c0 or one 32-bit value
for 1c8, following the accessed spans and strides. These are hypotheses
about the format and scale. The checker associates guest loads with the
latest preceding modeled write in the same half. It does not measure
the value returned by the CPU or establish how the firmware uses it.

The [fixed-target results](../evidence/xh1-af-statistics.json) show the
same seven sampled amplitudes (98304 after scaling) for each candidate.
The synthetic lens had already settled at 1024. Relative to the traced
near run, the second drive moved by +958, −379 and −712 virtual ticks
respectively. All three still sent 0, 0x400, 0 as their 0x56 payloads
and displayed the same warning in frames 143–154. Timing shifts alone
do not identify an autofocus metric.

The sweep fixture adds `--sweep` to each near run, including the control
with no contrast output selected. Move the target from 256 to 1792
linearly between ticks 2977600000 and 2984000000, rounding down to whole
virtual units. Hold the endpoints outside that interval. The grating
and the selected statistics output use the same target at their respective
render and frame completion times. The control renders the same scene.

**False lock in the 1c0 sweep.** Each candidate supplied the same
seven-point sequence (20628, 49112, 82647, 98304, 82647, 49112, 20628).
Only 1c0 produced a green focus box and green dot. The moving control,
1bc and 1c8 displayed `!AF`. All four had identical crop contrast from
frames 120 to 128 and the same three 0x56 payloads. Under this motion
model the last drive returned to 256 while the target reached 1792.
The grating crop had zero contrast throughout the green indication.
This demonstrates a guest response to a synthetic signal. It cannot
establish correct focus, the actual sensor format or physical lens motion.

With Pillow installed, run
`.venv/bin/python tools/check_xh1_lock.py --check-false-lock FOLDER`
on the saved 1c0 sweep. It checks the green focus box mask and centre
of the green dot in frames 142–153 against the simultaneous crop contrast.
Omit the switch to inspect any of the nine late replays. None of the
other eight showed both indicators from frame 111 onward. The next
experiment should test how the firmware associates each statistic with
a lens position during scanning. Keep this moving-target case as a
negative control even if stationary-target focus succeeds.

### Position sampling during a stationary scan

Use the separate local destination fixture with the pinned build.
The base command is
`.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late --contrast 1c0 --travel near --scan --sample frame`.
Change `near` to `far` or `frozen` for the other starts. Omit
`--sample frame` for the default zero reply or use `--sample live` for
instantaneous position. To reproduce the moving-target comparison replace
`--scan` with `--sweep`. Run `.venv/bin/python tools/check_xh1_lock.py FOLDER`
on each receipt directory to inspect the green indicator against the
simultaneous contrast crop.

The scan is a diagnostic motion hypothesis. Hold position for the first
post-S1 0x1203 group. On 0x1200 move to 2048 minus the starting position
using the same 2,880,000-tick smoothstep. For the final 0x1103 group,
interpret the 0x56 argument as an absolute destination bounded to
[0, 2048]. Frozen holds throughout. These rules do not inspect the
target. Selector 1 still reports current position. Selector 0x10 is
queried four times during the seven statistics groups. In frame mode
sample at the most recent 800,000-tick boundary. In live mode use the
request tick. The checker reconstructs the commanded trajectory and
verifies position replies, statistics positions and rendered positions.

The near scan had identical contrast samples with zero, frame and live
replies. Even the live reply sequence 451, 1024, 1598, 1792, which
included the target position, left the last 0x56 at zero. Far reversed
the motion and changed the second 0x56 from 256 to 1792. Both ended
at zero under this model. The grating peaked at 79.10 but measured
0.50 for all twelve green frames. Frozen stayed at 4.97 and showed
`!AF`. On the previous moving-target fixture, supplying four replies
of 1024 also left the false lock intact. Neither timing choice alone
solves the association between the peak and the final drive.

The [nine additional runs](../evidence/xh1-af-position.json) completed
950M instructions each with the strict bus. The scan fixture introduced
motion and sampling options. The origin fixture added read-only caller
tracing. The destination fixture added conversion tracing and two failure
controls. The repeated near frame trial reproduced the drive ticks,
commands, contrast samples, indicator frames and final PNG hash. Appending
`--scene flat` sets the grating amplitude to zero. Appending
`--scene unreachable` places its peak at 2816, beyond the modeled limit
of 2048. Both controls showed `!AF` on frames 143–154.

The first two post-S1 groups entered the command builder at 0xcb478c
with return address 0xd9ae20. The third returned to 0xd9ad94. In the
near scan and both scene controls the write at PC 0xd3b4b0 copied a
word with low half 0xf900 to 0x12e8eb4. The signed halfword load at
0xdc7e70 feeds the second argument at 0xdd0998. The diagnostic recorded
−1792 at entry and again at 0xdd0abc. After calling 0xdce03c, the
value at 0xdd0ac0 was zero. The observed addition is consistent with
the last selector-1 position of 1792. The role of the added field on
real hardware remains unverified. Trace the source of the copy next.
The guest's indication and its requested destination must be evaluated
separately. No real lens limits or position calibration were measured.

### Where the final offset comes from

Use the near scan command above with the local shift or record fixture.
Repeat with `--scene early` (640) and `--scene late` (1408). These names
refer to the order in the near scan. They change only the synthetic
target distance. The [results](../evidence/xh1-af-offset.json) use the
same firmware, backend and bus as the position experiment. All traces
and native changes stay in the private workspace.

| Target | Highest 1c0 sample (one-based) | Peak rendered contrast | Guest result |
| --- | ---: | ---: | --- |
| 640 | 2 | 42.89 | !AF |
| 1024 | 3 | 79.10 | green at contrast 0.50 |
| 1408 | 4 | 66.23 | !AF |

Contrast here is the standard deviation of the central L crop
(328,216,392,264) inside the AF box from numbered frame 111 onward.
It agrees with the original crop during the green indication. The
statistics engine samples more often than the PNG capture. These scenes
change both the timing and height of the sampled peak, so the table
cannot isolate either factor as the cause of the different indications.

The shift fixture records completed position transfers. The seven
four-byte replies in each near trial carried 256, 433, 999, 1580, 1792,
1792 and 0. For the three distinct interior samples the guest stored
433, 999 and 1580 at 0x12d96e6 from PC 0xdcea80 after transfer. This
checks delivery without assuming which contrast frame each value belongs
to. Verify sampled traces with `check_transfers` in the live view tool.

The offset fixture traced the same signed low halfword from 0x1293370
through 0x130e29c and 0x13c3be0 into 0x12e8eb4, via PC 0xd3b4b0.
At 0x195439c the guest subtracts current position from the halfword at
0x2052c7e. In the record fixture, both near and far scans first stored
the end position there (1792 or 256), then wrote zero at 0x19608ec and
again at 0x195515c. The subtraction therefore produced −1792 or −256.
In both runs PC 0x1962e34 had already copied a zero word from the local
result record at 0x1293250 to 0x1e61878. The final lens message
faithfully carries that zero. The cause of the zero remains open.

### AF result status and destination

The local source and result probes use the same near frame scan with
and without `--scene flat`. The two control runs matched the earlier
flat reference and the textured runs matched the earlier center reference
in instruction counts by core, stop tick, lens commands, green indication
and final PNG hash. The following addresses and field meanings are local
observations from the 2.15 guest in this specific fixture.

The result routine at 0x196614c uses a structure at 0x1dc9908. It
builds a status byte from offsets 0x164 and 0x165 and separately reads
a signed position from offset 0x92. It passes that value through
0xda006c, which returns the input unchanged, then stores it to 0x1293250
at PC 0x19661c4. The call at 0x1966f44 passes the local record to
0x1962e0c. Status was 0 on the green run and 2 on the flat run. Both
positions were zero.

A 32-bit copy from 0x2072954 to 0x1dc9998 supplied the two adjacent
halfwords at offsets 0x90 and 0x92. On the green run the word was zero
and no subsequent CPU store changed the position before the result
was read. On the flat run the word was 2. At PC 0x1a0cc1c the firmware
then wrote 0x7fff to the position and at 0x1a0cc3c replaced it with
a zero from 0x1dc93f2. The two paths diverge before the subtraction.
The flat-scene fallback alone cannot explain the false lock.

### Candidate position and range check

The local selection fixture traced writes to the structure at 0x20723f8.
At PC 0x19fb7d0 the firmware stored status at offset 0x55c. At 0x19fb848
it stored position at offset 0x55e. These fields form the word copied
to 0x1dc9998. The range fixture then traced the signed comparisons
between the candidate load at 0x19fb7d4 and that position store.
Use the near and far frame scans and the near flat control above.

| Start and scene | Status | Candidate | Upper bound compared | Selected |
| --- | ---: | ---: | ---: | ---: |
| Near, textured | 0 | 129 | 0 | 0 |
| Far, textured | 0 | 897 | 0 | 0 |
| Near, flat | 2 | 0 | skipped | 0 |

The [verified selections](../evidence/xh1-af-selection.json) distinguish
a zero candidate in the flat control from a positive candidate limited
to zero in both textured runs. The upper comparison at 0x19fb814
short-circuits the lower comparison. A null comparison in the evidence
means the guest skipped it. During setup of the scan the guest enabled
this range and supplied zeros for both endpoints at 0x1dc9366 and
0x1dc9368. The range describes this emulator configuration only.
Neither candidate is the target of 1024. A corrected range alone may
still leave a position or timing error. Preserve the range check.

In the bounds fixture, the raw inputs at 0x1dc8650 and 0x1dc8652
were already zero when read for setup at PCs 0x1a042e8 and 0x1a04304.
The near trial without selector-0x10 feedback still proposed 129,
compared it to zero and returned zero. Use the bounds fixture to
check the candidate and executed comparisons with `check_selection`.
The next question is which virtual lens profile values supply those
endpoints. No range enforcement or guest code was modified.

### Virtual lens range calibration

The 2.15 guest looked up key `0x1a0572` at index zero during AF setup.
The lookup fixture recorded 152 zero returns at PC `0xd9d918` during
the first three million ticks after S1. The profile fixture traced the
configuration base to `0x3268000` in emulated RAM. The word containing
the field at `0x3408572` had been cleared during startup. This explains
the zero readback in this fixture. It does not establish where a real
body gets its calibration or what units a real lens uses.

The first attempt to supply a synthetic value during initialization
never reached its setup hook. Discard those trials as calibration tests.
The local calibrated fixture instead checks the configuration pointer
and zero field on lookup before supplying 2048 in volatile emulator RAM.
This is the existing virtual travel limit. Guest instructions, range
checks and the private update file remain unchanged. The launcher
requires one setup event and matching guest readback.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --travel near
```

Repeat with `--travel far`, then with `--travel near --scene flat`.
Omit `--virtual-limit` to leave the original profile in place.

All [three trials](../evidence/xh1-af-calibration.json) completed 950
million instructions each in strict mode with 184 matching readbacks
per trial. Near (256) and far (1792) both moved to zero before scanning
to 2048. They therefore exercised the same scan direction. The guest
proposed −1, compared it against 2048 and zero, and selected zero.
The flat scene skipped both comparisons and showed 12 warning frames.

Both textured runs produced 12 green frames. The central grating's
luminance standard deviation peaked at 79.10 during travel and fell to
0.50 in every green frame. These are false locks. The next trace should
pair positions and contrast inside the guest's candidate calculation.
Delivery of position replies alone does not establish their use there.

### Positions used in the five-sample calculation

Run the near scan above with the private series fixture, then repeat
without `--virtual-limit`. The [paired traces](../evidence/xh1-af-series.json)
identify a mismatch inside the guest. The command prints both coordinate
sequences. The comparison matches the five contrast values to a unique
contiguous window of statistics reads and takes the virtual position
from each matching output frame. It does not infer frame identity from
when a lens reply arrived.

| Near scan | Positions at the five frames | Guest inputs | Guest return |
| --- | --- | --- | ---: |
| Original range | 256, 433, 999, 1580, 1792 | 257, 129, 129, 129, 129 | 129 |
| Virtual range | 0, 237, 992, 1767, 2048 | −1, −1, −1, −1, −1 | −1 |

In each scan, all four calls to `0x19f56e0` from `0x19f58b4` had
identical inputs. The first five contrast values matched exactly and
peaked at the third sample. The signed return at `0x19f585c` equalled
the central position field. The same candidate was present by
`0x19fb450` and remained at `0x19fb5cc` before range enforcement.
The flat control had status 2 and candidate zero at the latter point.
The separate three-point routine at `0x19efb28` did not run during
the traced textured AF window.

The comparison assumes the position fields should track virtual lens
travel. A real lens may require a different coordinate conversion.
In both trials the three central position fields were identical despite
motion, so a constant offset alone cannot explain the discrepancy.

The coordinates fixture watched the seven words beginning at
`0x3fd8f1ac` in this replay. In the original range trial the guest
wrote 1 in every slot from PC `0x19f6c0c` during acquisition. It later
rewrote them from `0x19f4600` to 257 followed by six 129s. With the
virtual range both passes wrote seven −1s. For example the virtual
lens transferred 992 at tick 2980084197, then the guest wrote −1 into
slot three at tick 2980100697. This ordering does not prove a data
dependency. Trace the producer of the local array at frame pointer
minus 180 before the first store. Leave the guest table untouched.

All seven replays matched their respective earlier controls in total
instructions, stop tick, lens messages, position transfer delays, green
frame measurements and final image hash. The three private fixtures
only add observations to the existing calibration experiment.

### Position history and the final correction

Use the same near scan with the private history fixture. Repeat with
`--sample frame` omitted for the default reply control. With the rows
and correction fixtures, compare the near scan with and without
`--virtual-limit`. The [results](../evidence/xh1-af-history.json)
separate three stages of the 2.15 guest.

1. During acquisition, only grid index zero contributed to group zero.
   The first signed field copied from the incoming message at
   `0x207421c` reached the cell load and the store at `0x19f6c0c`
   unchanged. This accounts for the seven identical initial writes.
2. The firmware also saved lens positions separately. With the virtual
   range, the callback at `0x1a3de7c` received 237, 992, 1767 and 2048.
   The stores at `0x1a3da08` placed them in slots 2 through 5, numbered
   from one. The default reply control delivered four zeros. Both runs
   still proposed −1. The launcher checks the transfer, callback, slot
   and stored value in order on sampled history traces.
3. Before selection, the seven position arguments at `0x1965a6c`
   exactly matched the seven positions independently associated with
   the contrast reads. The guest added a signed correction at
   `0x1a0d15c`. The first output field at `0x1a0d160` matched the
   revised series used in the five-sample calculation.

| Near scan | Input at contrast peak | Paired model outputs | Correction | Revised coordinate |
| --- | ---: | --- | ---: | ---: |
| Original range | 999 | 256, 0 | −870 | 129 |
| Virtual range | 992 | 0, 0 | −993 | −1 |

The two modeled positions at `0x1a01b0c` enter an average. In these
runs the multiplier was 100 percent. The correction therefore cancelled
the measured position, leaving the average plus a signed one-unit
adjustment. The model outputs explain why changing the sampled reply
alone did not fix the lock. None of these tests establishes the units
or calibration of a physical lens.

In the motion fixture, all 188 calls observed at `0xda4080` and
`0xda3e70` with the model at `0x1dc9938` saw zeros in both leading
halfwords and in the words at offsets 20, 24 and 28. The word at
offset 4 was 98, matching the scan's 0x54 payload. During reconstruction
the guest copied the leading halfwords from offsets 4 and 6 of its
input record at PCs `0xda3d6c` and `0xda3d74`. Both were already zero.
Treat their interpretation as motion endpoints as a hypothesis.

The fixture currently interprets command 0x1200 as travel to the opposite
end even with a zero 0x56 payload. Trace the input record and compare
its endpoints to the command before changing that assumption. Preserve
the firmware's correction and its range enforcement.

### Firmware-driven scan

On the configured Mac, use the private absolute fixture with the local
2.15 update. This runs offline and writes private frames under
`artifacts/`. Pillow is needed to measure the rendered grating.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --scan-limit --travel near
```

Repeat with `--travel far` and `--travel frozen`. For separate near
runs append `--scene flat`, `--scene unreachable` or `--no-press`.
The idle control has no scan or half-press calibration readback.

The [scan traces](../evidence/xh1-af-scan.json) explain the zero
motion model inputs. With only the first synthetic field enabled, the
guest formed a 0 to 2048 interval and extended it to −1 and 2049.
At `0x1a01920` a separate range check limited both ends to zero.
The guest copied those values into the model and calculated the
absolute difference. Simulating a full sweep at this point had
disagreed with the firmware's own scan plan.

The new option supplies 2048 at the observed index-zero lookup of
`0x1a09a2` in volatile emulator RAM. The fixture checks the base pointer
and previous zero value. The launcher verifies readback and both
planned endpoints after the range check. Guest code and comparisons
are unchanged. In this mode the virtual lens treats each post-press
0x56 as an absolute destination bounded to 0 through 2048. The old
forced sweep and initial hold do not apply. This interpretation is a
simulation hypothesis. In particular the frozen trial issued a payload
of 2304 while the lens remained at 256.

| Scene | Guest 0x56 payloads | Green frames | Warning frames | Central contrast on green |
| --- | --- | ---: | ---: | ---: |
| Near, target 1024 | 0, 2048, 930 | 12 | 0 | 75.83 |
| Far, target 1024 | 0, 2048, 930 | 12 | 0 | 75.83 |
| Near, target 640 | 0, 2048, 682 | 12 | 0 | 78.24 |
| Near, target 1408 | 0, 2048, 991 | 0 | 12 | — |
| Flat | 0, 2048, 991 | 0 | 12 | — |
| Frozen | 0, 2304, 0 | 0 | 12 | — |
| Unreachable | 0, 2048, 991 | 0 | 12 | — |
| No half-press | none after startup | 0 | 0 | — |

For both textured starts the five virtual positions were 0, 237,
993, 1767 and 2048. The corrected guest coordinates were −1, 235,
991, 1765 and 2046. Both starts converged on the same forward scan.
Removing the forced sweep preserved the command trace, stop tick,
green frame measurements and final image hash in the near, far and
flat replays.

The launcher measures luminance standard deviation inside the AF
box from numbered frame 111 onward. The sharpest recorded frame
scored 79.10. All 12 green frames and the last frame scored 75.83,
or 95.9% of that peak. This is a near-peak result with a 94-unit
position error. The earlier false lock scored 0.50. The green box
and dot come from guest display output. The image and statistics
share a synthetic blur model, so these results cannot establish
physical lens accuracy or an improvement over a stock camera.


Moving only the target with `--scene early` (640) changed the guest
selection to 682. The green frames held the highest recorded contrast
in that replay, with a 42-unit position error. With `--scene late`
(1408) the peak was 49.75, the final contrast was 34.82 and the guest
showed `!AF`. A final move to 991 also occurred for flat and unreachable
scenes. A move alone does not establish focus. Test scan cadence across
all three distances before drawing conclusions about the miss.

### Scan duration and sustained AF-S

Use the local long-scan fixture. The private patch hash, host, XNE
base commit and [replay measurements](../evidence/xh1-af-cadence.json)
identify the experiment. Each replay runs 950 million instructions
on the strict bus. The virtual lens stays bounded to 0 through 2048.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --scan-limit \
  --travel near --scan-factor 2
```

Use the frame directory containing the printed run log for the pixel
check. For example, from a replay directory under `artifacts/` run
`../../.venv/bin/python ../../tools/check_xh1_lock.py --check-peak .`.
Run the same near command with `--scene early` or `--scene late` for
the two shifted targets. Replace `near` with `far` for the far start.

The factor multiplies the simulated duration and busy interval of
the 0x1200 scan only. At factor 2 this is 5,760,000 virtual ticks.
The initial and final drives retain 2,880,000 ticks each. The guest
sets every destination. No scene distance enters the motion model.
The default remains factor 1. Factor 2 increased position replies
during the scan from four to seven. The first three longer trials
lacked the last history write in the trace. We extended the observation
window and repeated all three. Only complete traces count here.

| Target | Factor 1 result | Factor 2 result | Signed error at factor 2 |
| ---: | --- | ---: | ---: |
| 640 | 682 | 631 | −9 |
| 1024 | 930 | 1022 | −2 |
| 1408 | !AF | 1390 | −18 |

For all three targets the guest showed its green border and dot on
17 consecutive frames. Every central 64 by 48 luminance crop from
the first green frame through the last capture matched the predicted
unblurred grating byte for byte. The check calculates one eight-pixel
period at full amplitude with neutral chroma and integer luma conversion.
It also checks the latest frame. This rejects the earlier 640 result
even though that run held its own highest observed contrast. Pixel
quantization makes multiple nearby positions look identical. The
position error remains measurable. The two-unit difference between
corrected guest coordinates and supplied samples is still visible.

Both starting positions on target 1024 led to the same forward scan.
The interval from the first post-press drive request to final simulated
settling increased from 12,697,858 to 15,145,046 ticks (19.3%).
This measures a simulator accuracy and time tradeoff. It supplies
no hardware timing or evidence of faster autofocus on the body.

At factor 2 the frozen, unreachable and flat controls each showed 17
warning frames and zero green frames. With no press there were no
post-startup moves and neither indicator appeared. Reproduce with
`--travel frozen`, or append `--scene unreachable`, `--scene flat`
or `--no-press` separately to the near command. At factor 3 the near
start on target 1024 reached 1020 in 18,364,653 ticks and held ideal
pixels for 12 green frames. This one additional trial gave no accuracy
advantage over factor 2. No scan factor has been validated on hardware.

## Focus selector and continuous autofocus

The X-H1 2.15 application at 0xcd1514–0xcd1538 reads selectors
0x80007 and 0x80008 into the two bytes at 0x11429a8. Scanner rows
83–85 at 0x10de344 (stride 32) use callbacks 0xccfc94, 0xccfc04
and 0xccfc4c. The translation table at 0xfa36a4 associates those
keys with events 23–25. The local selector fixture sets emulated
GPIO bank 8 pins 7 and 8 before execution. It reads the two bytes
and each scanner row's stable byte at offset 0x19 at S1 transitions.
These are virtual inputs derived from the guest software. Physical
wiring and electrical levels are unmeasured.

| Input pair | Stable rows 83–85 | Guest label on frame 110 |
| --- | --- | --- |
| 1, 0 | 1, 0, 0 | AF-S |
| 1, 1 | 0, 1, 0 | AF-C |
| 0, 1 | 0, 0, 1 | MF |

Reproduce with the private selector fixture and the existing local
registration and firmware inputs. Substitute `s` or `m` for `c` to
compare the same stationary scene. The original default leaves both
inputs low, so the explicit S run is the matched control.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --travel near \
  --scan-limit --scan-factor 2 --selector c
```

The [selector trials](../evidence/xh1-af-selector.json) count all
post-press 0x56 destinations, including moves requested after release.
The stationary AF-C run sampled two drives. Each callback sequence
restarted at index 2. The checker compares staged samples, transferred
values and guest callbacks. The history store probe ends at tick
3,000,000,000, so later memory stores remain unverified. AF-S retains
the single-scan history and selection checks. MF issued one request
to zero, with no sampled scan. Its transfer check starts at the first
drive because an earlier poll predates the first staged position.

For each textured scene, measure absolute error at every rendered
target tick from 2,984,000,000 inclusive through 3,007,800,000
exclusive, after the moving target stops and before S1 release.
Use the same window for stationary controls. Release error uses the
last sample before release. Final error includes subsequent moves.
All distances are synthetic. Green counts use the AF-S box and dot
mask and do not establish accurate continuous tracking.

On target 1024, AF-C arrived at 1022, scanned again to 2048 and
returned to 1022 after release. AF-S reached 1023 and stayed there.
The AF-C mean absolute error during the 30 samples was 816.17 units
versus 172.17 in AF-S. This includes acquisition and subsequent hunting.

Append `--sweep` to move from 256 to 1792 over 6,400,000 ticks
starting at tick 2,977,600,000. Compare with `--scene flat` instead.
Both requested 0, 2048, 0, 2048, 0, 306 and showed no green frames.
The moving run missed by 256 just before release and 1486 at the end.
A brief pass within 29 units does not demonstrate tracking. The next
test should hold S1 longer and move the target after first acquisition
to separate failure to acquire from failure to follow. These results
do not measure real camera performance.

## AF-C after acquisition

With the local track fixture, run each of `fixed`, `move`, `reverse`
and `occluded` in place of the final argument.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --travel near \
  --scan-limit --scan-factor 2 --selector c --track fixed
```

Each [strict run](../evidence/xh1-af-tracking.json) completed 950 million
instructions. S1 was down for 1.2 guest seconds. All four rendered
position sequences matched from the press through tick 2,996,000,000,
when the lens was at 1022 for a target at 1024. This establishes initial
position accuracy for one sample. Sustained acquisition is a separate test.

The grating and contrast output use the same trajectory. Starting at
2,996,800,000 the moving target advances 48 units per 800,000 ticks for
eight intervals to 1408. The reverse trial returns at the same rate from
3,016,000,000. In the occluded trial the grating amplitude is zero during
the first 16 intervals of motion and rest. The extended statistics and
read probes continue through tick 3,100,000,000 or the instruction budget.

Score all 32 rendered samples from reappearance at 3,009,600,000
through the last frame before release at 3,034,800,000. A miss exceeds
32 units of absolute error. Count direction changes in rendered lens
positions from the pre-motion sample through release, ignoring pauses.
The reacquisition metric measures ticks to the first of three consecutive
samples within tolerance from the scoring start, or from completion of
the return ramp for reverse. These thresholds are experimental.

| Trial | Misses | Mean absolute error | Error before release | Reversals |
| --- | ---: | ---: | ---: | ---: |
| Fixed | 26 | 639.41 | 1024 | 4 |
| Move | 31 | 436.03 | 640 | 4 |
| Reverse | 32 | 642.47 | 1024 | 4 |
| Occluded | 31 | 436.03 | 640 | 4 |

Only the stationary control achieved three consecutive samples within
tolerance, after 2,400,000 ticks. All trials ended the hold at 2048.
The seventh post-press destination changed from 1022 to 1278 in all
moving trials, including when the target had already reversed. Hiding
the target changed some timing but left the destination sequence intact.
No moving trial demonstrated sustained tracking.

A descending plan in the stationary run reported endpoints 1022 and 0
with sorted local bounds 0 and 1022. The checker now verifies each
pair against those bounds. The initial full scan used 0x1200 and seven
position callbacks. The three later passes used 0x1210 to request
2048 and each sampled four times. Test the duration of those passes
independently while retaining the guest destinations. Neither command
timing nor the absolute position interpretation is calibrated on hardware.

### Single correction through release

Run `python -m tools.check_xh1_sequence` at `326693e` or later. This
deterministic host replay uses the original [virtual drive timings](../evidence/xh1-af-sequence.csv)
from the four runs above. The [tests](../tests/test_xh1_sequence.py)
check all 1,376 rendered positions against digests from those runs.
Baseline scores match every original tracking metric. The fixture uses
fixed drive durations and cubic interpolation without calibrated lens
speed or acceleration limits.

One watchdog checks both archived ARM returns per run against the
original contrast scans. Dropping either return prevents the correction.
Fixed and reverse keep their original requests. Move and occluded both
change 1278 to 1434 at tick 3,025,107,416. Their scored motion is identical,
so these are two views of one result. The target is at 1408.

| Schedule | In tolerance out of 32 | Mean absolute error | Final held error |
| --- | ---: | ---: | ---: |
| Archived | 1 | 436.03 | 640 |
| One correction | 3 | 437.25 | 640 |

The first of the three consecutive hits occurs at 3,028,000,000.
The original guest queried position at 3,028,121,074, before the third
hit at 3,029,600,000. Its reply would change from 1278 to 1434.
**The guest response to that change is unknown.** The replay retains
the later request for 2048 at 3,029,827,094 and starts it from 1434.
The next frame is at 1497, already outside tolerance. The last held
frame at 3,034,400,000 is at 2048. S1 release follows 400,000 ticks later.

Even with hindsight, none of the 513 integer destinations within 256
units of 1278 gives more than three hits or improves final error with
that later scan intact. Changing the estimate alone cannot solve hunting
on this schedule. Leave the selector experimental. The next useful
evidence is whether updated position and contrast feedback change the
guest's next request, subject to the [firmware review](public-hardware-research.md#x-h1-215-deployment-review).
No guest lock or real-camera improvement was measured.

### Feedback before the next rescan

**All 20 approaches had a fresh contrast read before another request
for 2048.** The archived X-H1 2.15 guest had the opportunity to see
new contrast. A read alone cannot prove that it determined a request.

The [reduced timing table](../evidence/xh1-af-response.csv) covers
the same 11 runs and 20 approaches as the [observer](../evidence/xh1-af-observer.json).
For each approach, match its destination request to the start of
virtual travel from 2048. Between that request and the next drive,
the original fixture logs had exactly one position reply after
settling, one new grating score and eight four-byte reads at the
same tick covering that output. Match the reads to the latest write
in the corresponding statistics buffer half. The next lens mode
was 0x1210 in every case. The table records that mode's timestamp,
the next destination and the rendered positions from three frame
intervals before the contrast output through one interval after.
Raw logs remain local. The reduced data lets others check the timing
and optics, but cannot independently establish completeness of the logs.

The read preceded the mode request by 77,806–112,557 ticks and the
drive by 131,129–166,558 ticks. One frame lasts 800,000 ticks.
The second move and reversal approaches both reported position 1278
at 3,028,121,074. The contrast scores were 90,788 and 72,562.
The reads and mode requests coincided across runs. The next drives
started 343 ticks apart. Neither run tested a reply of 1434.

In eight windows the rendered position was within 32 units throughout
the three samples ending with the fresh score. Only three remained
within tolerance at the next render. This makes a retrospective pick
worth checking even if no lens request changes.

#### Looking back four frames

Run `.venv/bin/python -m tools.check_xh1_response` at `a760268` or later.
For each window, render the four central 64 × 48 grating crops ending
at the contrast output. Use the Mac reviewer's detail ranking with
the same crop throughout. Model a trailing exposure with 64 midpoint
samples of signed grating amplitude along the cubic virtual trajectory.
Average before eight-bit video conversion. For scoring only, compare
the magnitude before pixel conversion with a static grating 32 units
out of focus under the same blur model. These are regenerated crops.
Availability of synchronized images or any camera buffer is unknown.

| Exposure in frame periods | Latest passes / 20 | Selected passes / 20 |
| --- | ---: | ---: |
| Instant | 8 | 10 |
| 1/16 | 8 | 10 |
| 1/8 | 8 | 11 |
| 1/4 | 8 | 9 |
| 1/2 or 1 | 8 | 8 |

All gains came from the oldest frame, during travel. At 1/8 period
the slower rescan also passed as the approach crossed the target
during integration. At 1/2 period and longer the gain disappeared.
Using 256 samples preserved the picks and outcomes. Motion and
occlusion share a trajectory here. These exploratory counts cannot
establish a keeper rate, genuine AF-C lock or a real exposure setting.
See the separate [exported burst test](burst.md#picking-an-action-moment).

## AF-C rescan timing and open-source reuse

Append `--rescan-factor 2` or `--rescan-factor 4` to the preceding
`--track fixed` and `--track move` commands with the private rescan
fixture. The multiplier applies only to 0x1210 travel and busy time.
Factor 1 uses the original 2,880,000 ticks. Initial acquisition keeps
the doubled 0x1200 duration. The [measurements](../evidence/xh1-af-rescan.json)
include the four earlier traces for comparison. Each replay completed
950 million instructions in strict mode.

| Rescan factor | Fixed misses / 32 | Moving misses / 32 | Fixed mean error | Moving mean error |
| --- | ---: | ---: | ---: | ---: |
| 1 | 26 | 31 | 639.41 | 436.03 |
| 2 | 24 | 31 | 535.66 | 371.94 |
| 4 | 28 | 31 | 653.16 | 445.28 |

Doubling the duration reduced mean error while leaving moving misses
unchanged. At factor 4 there were only two reversals during the hold
and fewer completed scans. No timing change demonstrated sustained
moving focus. Keep factor 1 as the rescan default.

### What can transfer from other cameras

- The [Raspberry Pi libcamera AF controller](https://github.com/raspberrypi/libcamera/blob/main/src/ipa/rpi/controller/rpi/af.cpp)
  (BSD-2-Clause) estimates contrast peaks and uses scene changes to
  retrigger continuous scanning. XNE independently implements a
  three-point quadratic estimate with unequal position spacing in
  [the offline observer](../tools/observe_xh1_focus.py). It abstains
  on edge peaks, ties or non-increasing positions. No upstream code
  was copied. Test scene-change gating against fresh samples at rest
  before considering a virtual controller.
- The pinned [FujiMod focus model](https://github.com/justjake/fujimod/blob/f10731754c03ee7ddfe2aa751c7b8d1907c86b92/crates/emulator-imaging/src/focus.rs)
  provides a lens-to-blur and signed phase separation model for the
  X-T5 simulation. Keep reuse inside the separate emulator checkout.
  Establish X-H1 phase input format, sign, confidence and timing from
  evidence before mapping these outputs to guest inputs.
- [libfuji](https://github.com/petabyt/libfuji) (MIT) is a potential
  reference for a host companion. Communication support alone does
  not establish X-H1 lens control or an on-body deployment path.

### Observation-only decisions

Match frame-position callbacks to contrast frames read by the guest.
Consider only data available before the next 0x1211 mode command.
Score against the synthetic target at the following 0x56 request.
The observer sees neither the target nor the requested destination
as inputs to the fit. No proposals are sent back to the emulator.

On the second moving decision at factor 2, the observer estimated 1405
and the guest requested 1278 for 1408. At factor 1, the moving and
reversal trials both yielded 1434 against guest 1278. Reversal had
already brought the target back to 1024, increasing error from 254
to 410. The stationary trials yielded no bracketed estimates.
A scan can go stale before the next decision. These exploratory
point estimates cannot establish an improvement in time in focus.

## Disc optics and phase AF tasks

The local disc fixture calls the pinned FujiMod imaging crate's
`Optics::defocus`, `defocus_kernel` and `defocus_row` inside the
separate emulator checkout. It keeps the eight-pixel grating, its
unblurred amplitude and the same 0x1c0 statistics candidate. At full
virtual travel the blur diameter is 6% of 720 pixels. The reported
phase separation is 2% of the width for positive full travel and
changes sign across the target. Both are X-T5 simulation defaults.
Only blur affects the image and contrast. The phase number is a
diagnostic computed from known scene geometry, never a guest input.

A symmetric blur of a sinusoid can reverse its polarity. The renderer
keeps the sign and the statistics buffer receives the magnitude.
The XNE checker independently integrates a linearly interpolated
grating over a uniform disc, compares each diagnostic with the render
and statistics records, and checks the final 64 by 48 luminance crop
byte for byte. A match tests the fixture. It cannot validate real optics.

Run the following with the local phase fixture and private firmware.
For AF-C use `--selector c --track fixed` instead of `--selector s`
and substitute `move` or `reverse` as needed. The initial factor-2
disc trials used the earlier disc fixture without `--phase-trace`.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --travel near \
  --scan-limit --scan-factor 3 --selector s --disc --phase-trace
```

With factor 2, AF-S requested 306 for target 1024 and showed zero
green frames. All three AF-C trials were at zero immediately before
scheduled motion. The tracking check deliberately rejects these runs
as acquisition failures. The [offline results](../evidence/xh1-af-optics.json)
retain their positions and commands. With factor 3 the AF-S scan
requested 1014 and held 12 green frames at 78.24 central contrast.
The crop matched the simulated defocused image. This falls short of
the earlier unblurred Gaussian reference of 79.1.

With factor 3 both fixed and moving AF-C runs requested 1014 at tick
2,996,311,258 and finished the move at 2,999,191,258. The position
at the last pre-motion frame was still 2048. Both missed the original
deadline and remained excluded from the tracking comparison. Both
alternated between 1014 and 2048 and showed ten green frames. Final
central contrast was 78.24 for fixed and 10.56 for moving. A follow-up
should delay the motion schedule in both profiles to allow acquisition.

### Firmware phase task evidence

In 2.15 the task-name switch compares IDs at 0xb88468 and
0xb885f0–0xb88600. Its branches identify four phase AF labels.
Independently, four descriptors with matching IDs and short names
reference the entry points below. Each calls 0xd36f30 during startup.
Each entry loop calls 0xd381a8 and loads a 16-bit field after return.
The final probe in each row is immediately after that load.

| ID | Task | Registration return PC | Entry PC | Message probe PC |
| --- | --- | --- | --- | --- |
| 87 | main | 0x1ab3984 | 0x1ab2e04 | 0x1ab2e5c |
| 136 | sub0 | 0x1ab3bdc | 0x1ab3a98 | 0x1ab3acc |
| 137 | sub1 | 0x1ab3c60 | 0x1ab3ad8 | 0x1ab3b0c |
| 138 | 2D | 0x1acdd48 | 0x1acdbd8 | 0x1acdc24 |

For the Gaussian controls remove `--disc`, use `--scan-factor 2` and
replace the selector with `--no-press` or `--selector c --track move`.
These controls and the three factor-3 disc replays recorded one entry per
task, all four registration calls returning zero and no message loads.
Sub1 entered on virtual core 1 and the others on core 0. The Gaussian
AF-C run matched the uninstrumented run in lens commands, travel,
rendered positions, contrast, per-core counts and end tick.

The main task dispatches values 0x1725 through 0x172f. Routines at
0x1abfd60 and 0x1abfdbc construct records for 0x1725 and 0x1726 with
destination 87. Trace the callers of these candidate producers before
inferring any sensor format. The probes establish task startup only.
No live phase measurement, message payload semantics or hardware
wiring has been established.

## Delayed motion and phase message dispatch

Use the local dispatch fixture for the following experiment. Repeat with
`delayed-fixed` and `delayed-reverse` in place of `delayed-move`.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --travel near \
  --scan-limit --scan-factor 3 --selector c --disc --phase-trace \
  --track delayed-move
```

These [three strict replays](../evidence/xh1-af-dispatch.json) delay motion
and scoring by five 800,000-tick frames while holding S1 for the same
1.2 guest seconds. At tick 3,000,000,000 the lens reached 1014 for
target 1024. The rendered positions, contrast trace and moves matched
through tick 3,000,800,000 when the motion schedule began. The shared
scoring window starts at 3,013,600,000 and ends before 3,034,800,000.
It has 27 frames. The earlier 32-frame scores use a different window.

| Scene | Misses | Mean absolute error | Error before release |
| --- | ---: | ---: | ---: |
| Fixed | 21 | 572.07 | 486 |
| Moving | 27 | 441.41 | 102 |
| Reversing | 24 | 520.30 | 486 |

All three requested the same destinations, alternating between 1014
and 2048 after the initial scan. The reversing trial briefly met the
three-frame criterion 4,800,000 ticks after the return ramp ended.
The fixed control made the same movements. This is insufficient
evidence of a response to the reversal.

### Which handlers ran

The 2.15 dispatcher at 0x192dbf0 indexes two tables at 0x1bdc7e8
and 0x1bdc640 with the same group number. At 0x192dc7c it loads a
handler pointer from the second table's selected array. The checker
compares the sequences of indices at 0x192dc10 and 0x192dc1c.
There were 4,574 paired reads per run. All three hold intervals
had identical group counts.

Offline analysis traced seven direct call sites for the 0x1725 and
0x1726 producers back to candidate handlers in groups 27, 32 and
38. None of those groups was selected during the hold. Group 27
appeared once after release, group 32 once before and once after
the hold, and group 38 never appeared. The selected slots in those
groups led to 0x194a630 and 0x194c450. The instruction probes saw
no hits at the candidate phase handlers, their seven intermediate
routines or the message constructors. This covers the traced paths
only. Nothing was written to the dispatcher or phase tasks.

Group 28 was selected 92 times during each hold. Two frequent
handler loads used slots 0x1bdb338 and 0x1bdb340 (31 and 28 reads).
Trace the selection of groups 27 and 28 upstream before assigning
either a hardware meaning. The phase-data format remains unknown.

## How firmware selects groups 27 and 28

The [route replays](../evidence/xh1-af-route.json) use X-H1 2.15 with
the local gate fixture on the pinned FujiMod revision. Use the delayed
motion command above for AF-C. For AF-S omit `--track delayed-move` and
switch to `--selector s`. For the existing idle control omit the selector,
disc and tracking options, use `--scan-factor 2` and add `--no-press`.
Idle checks for unsolicited activity only. Its optics and scan settings
differ from the two half-press trials.

Two group 20 handlers at 0x1945c38 and 0x1945d3c call 0x1961334.
Offline analysis of this predicate gives the following decision for
the four guest bytes in the trace.

| Byte | Guest address | Compared at |
| --- | --- | --- |
| A | 0x1ecba74 | 0x1961340 |
| B | 0x1fa4ec6 | 0x196134c |
| C | 0x1f8e00c | 0x1961358 |
| D | 0x1e61884 | 0x1961364 |

The two handlers call the group 27 wrapper when
`A != 0 or B == 1 or (C == 0 and D == 1)`. Otherwise they call the
group 28 wrapper. The checker follows the guest's short-circuit
comparisons, return value, call site and forwarded argument on each
core. Only the group 28 outcome occurred via this predicate. The group
27 outcome has synthetic test coverage only.

In both half-press runs the first call with argument 298 entered with
D equal to 2. The guest wrote zero at 0x196397c before testing the
predicate. All four bytes were then zero. AF-S made this decision once
and showed 12 green frames at peak simulated contrast. AF-C repeated
the call three more times while held and made two more decisions
after release with arguments 291 and 292. On all five subsequent
decisions C was 6, so the guest skipped the D comparison. The idle
control had no calls to either handler.

Of the 92 group 28 dispatches during the AF-C hold, four came through
the predicate and 88 came from the separate call returning to 0x1945e2c.
The observed group 27 call after release came from a different path
that invoked both groups. Forcing the predicate would bypass the
firmware decision and leave the separate calls unexplained.

### Why the first scan cleared D

A fourth run repeated AF-C with the local route fixture. The first scan
returned 0 at 0x1963880, 0 at 0x1963898 and 3 at 0x19638b8. The last
value came from 0x1961bd0. The nonzero branch clears register R2
and skips the remaining checks before the store at 0x196397c. The next
three writes of zero did not visit these comparison sites. The guest
also wrote 2 at 0x19608c0 before each of the four calls.

Static analysis suggests a possible source for the 3. The unsigned
comparison at 0x1961eb0 can lead to a store of 3 at 0x1e61965 and an
immediate return. Trace both operands and the store before assigning
any physical meaning to the value. No physical sensor inputs or phase
measurements have been verified.

Each run matched its prior control in per-core instruction counts,
end tick, ordered lens and scene events and final frame bytes. The
extra probes left the AF-C failure unchanged at 27 misses in 27
scored frames. The emulator fixtures and raw outputs remain local.

## Reduced scene light

Use the local dim fixture with the same AF-S and moving AF-C inputs
as the route experiment. Omit `--dim` for the normal-light control.
For AF-S replace `--selector c --track delayed-move` with `--selector s`.

```sh
.venv/bin/python tools/xh1_live_view.py --registered-lens --bis --late \
  --contrast 1c0 --scan --sample frame --virtual-limit --travel near \
  --scan-limit --scan-factor 3 --selector c --track delayed-move \
  --disc --phase-trace --dim
```

In the separate FujiMod checkout the dim fixture sets the statistics
engine's scene-light factor to 0.125 with zone sums enabled. It divides
the signed disc amplitude by eight before both rendering and contrast
generation. The grating mean falls from 126 to 29.75, preserving video
black at 16. The replay checks the saved light level, the signed blur
response, the final 64 × 48 central crop and the contrast writes matched
to guest reads. This is a deterministic signal reduction. It omits shot
noise, read noise and calibrated sensor response.

[Four strict 950M-instruction runs](../evidence/xh1-af-light.json)
measured the following results. Contrast here is the standard deviation
of luminance in the central crop. The sample column is the maximum
synthetic value matched to a guest read from output 0x1c0.

| Trial | Max sample | Green frames | Peak contrast | Minimum contrast on green | Tracking misses |
| --- | ---: | ---: | ---: | ---: | ---: |
| AF-S normal | 84,992 | 12 | 78.24 | 78.24 | — |
| AF-S dim | 10,624 | 12 | 9.95 | 9.95 | — |
| AF-C normal | 97,015 | 10 | 78.24 | 9.46 | 27/27 |
| AF-C dim | 12,127 | 10 | 9.95 | 1.05 | 27/27 |

The AF-S destination remained 1014 for target 1024. The earlier
difference between virtual positions and guest sample positions
persists. Both AF-C runs alternated between 1014 and 2048 after the
initial scan. Eight of ten green images had less than 15% of their
run's peak contrast in each moving trial. The independent positional
score uses the delayed motion window. The indicator alone cannot
establish tracking.

### Which check produced code 3

The new probes rule out the earlier hypothesis about the comparison
at 0x1961eb0 for these runs. At 0x1961e00 the call to 0x1ac00e4
returned zero, taking the branch straight to 0x1961eb8. The guest
stored 3 at 0x1e61965 from 0x1961ec4 and returned 3 at 0x1962298.
All eight observed calls per AF-C replay and the single call per AF-S
replay followed that path. No calls reached 0x1961eb0.

At the first scan setup, 0x19636dc observed C equal to zero and R0
equal to one. On all three repeat setups in AF-C, C was 6 and R0 was
zero. That earlier check cleared D directly on the repeat path. Other
calls that returned 3 occurred outside this setup path. Neither the
light reduction nor the mode change yielded a phase task message.

## Virtual profile limit and return code 4

Use the local cap fixture with the AF-C command above, omitting
`--dim`. Run once without a profile change, then once each with
`--profile-cap 16` and `--profile-cap 17`. The two bytes bracket the
observed comparison after scaling by ten. Neither is a camera setting
recommendation.

In the baseline the guest requested key 0x1a48d1 eight times at
0x1ac02ac or 0x1ac0254 and received zero. The fixture checked that
the emulated configuration pointer was 0x3268000 and the corresponding
byte at 0x340c8d1 was zero. Only the two opt-in trials supplied one
synthetic byte in volatile emulator memory on the first matching lookup
after S1. Guest instructions and the private update were unchanged.
The checker verifies the original byte, setup, readbacks, comparison
operands and return to the caller.

Across the [three strict runs](../evidence/xh1-af-profile-cap.json)
500 lens and scene events matched before the first lookup. The lower
comparison at 0x1ac03c4 passed with 168 against 50. The upper comparison
at 0x1ac03e4 tested 168 against the smaller of ten times the profile
byte and 1170. Physical units and the origin of the zero are unknown.

| Profile byte | Upper limit | Range passes | Return from 0x1961bd0 | AF-C misses |
| --- | ---: | ---: | --- | ---: |
| Unchanged (0) | 0 | 0/8 | 3 eight times | 27/27 |
| 16 | 160 | 0/8 | 3 eight times | 27/27 |
| 17 | 170 | 8/8 | 4 eight times | 27/27 |

At 16 the lens commands, rendered targets, travel, contrast trace,
per-core counts, end tick and final image matched the baseline. At 17
the guest reached 0x1961eb0 with both operands zero on all eight
calls, then stored code 4 at 0x1961ff4. Both 3 and 4 are nonzero
at 0x19638b8. All runs still selected group 28 through the predicate,
issued the same destinations and had no observed phase task messages.

Leave the profile unchanged by default. The next check is the signed
R7 versus R3 comparison at 0x1961fe0 leading to code 4. Trace the two
operands back to their inputs before varying any more profile fields.

### Code 4 under normal and reduced light

Two [archived AF-C replays](../evidence/xh1-af-code4.json) used the
delayed moving scene, profile byte 17 and the local signed fixture.
One used full light and the other used one eighth. The full-light
run matched the previous profile-17 control in per-core counts, end
tick, ordered lens and scene events, and final frame bytes.

Neither replay reached the proposed comparison at 0x1961fe0. In each
run, the eight observations at 0x1961f68 had signed inputs of −1076,
−1117 or −1159 and two zero byte arguments. Each check returned zero
at 0x1961f6c, taking the earlier path to the code 4 store at 0x1961ff4.
The observed inputs and result were unchanged by the light reduction.
No phase task messages were observed. Both runs missed all 27 scored
frames. This identifies the executed path in these fixtures only.

See the [deployment review](public-hardware-research.md#x-h1-215-deployment-review)
for firmware usage restrictions and unresolved recovery questions.
