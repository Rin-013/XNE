# Public hardware research — 2026-12-02

## Evidence hierarchy
Manufacturer exact-body documentation > measurements on exact body and firmware > related-body measurements > emulator declarations > hypotheses. None of this establishes safe live control, free memory or actual inference throughput.

## Processor
FujiMod's XPP catalog identifies ARM32 Cortex-A7, ARMv7-A, and models two cores. Its configuration calls the core count an unmeasured discovery input. Cache sizes are assumptions borrowed from XP4. Do not set confirmed X-H1 fields yet. NEON is a candidate; verify implementation and runtime support. No CPU clock measured; timer and synthetic emulator ticks are not CPU frequency.

- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/soc/xpp/soc.json
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/configurations/emulator/processors/xpp.json
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/soc/xpp/blocks/clocks.json
- https://support.arm.com/compute-ip/cortex-a7

## Memory
X-T2 4.41 firmware uses a normal-memory address range ending at 1 GiB; X-T20 2.11 MMU evidence supports a similar mapped range. Neither establishes physical population or free memory; GFX 50R synthetic backing is not a measurement. X-H1 IBIS uses two dedicated processors but also increases demand on the main system; an interview reports changes to its memory map and smaller burst buffer. Do not transfer sibling addresses blindly.

- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/bodies/xt2/body.json
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/bodies/xt20/body.json
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/bodies/gfx50r/body.json
- https://old.imaging-resource.com/PRODS/fuji-x-h1/fuji-x-h1TECH.HTM

## Imaging and AF
Fujifilm's 2018 development story describes a default AF frame with roughly 20,000 phase pixels, organized into five overlapping blocks, four subdivisions and three comparison modes evaluated in parallel, producing 60 signals. PDAF usable down to -1 EV and up to f/11 in that account. The manufacturer emphasizes coverage and accuracy, not a lower minimum acquisition time. Candidate model inputs: aggregated signals, confidence, frame age, previous estimates, and lens response (availability unknown). Keep the stock controller and compare against classical prediction.

FujiMod XPP catalog models face detection, imaging statistics, live-view units, JPEG, H.264, DMA and a graphics renderer. X-T20 face-engine timing evidence is a 10.6 ms post-shot measurement, not live-view timing or X-H1 measurement. Emulator stubs for statistics and live-view completion do not calculate real pixel data. No evidence these accelerators execute arbitrary CNNs.

- https://www.fujifilm-x.com/en-gb/stories/x-h1-development-story-6/
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/soc/xpp/blocks/face-detection.json
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/soc/xpp/blocks/imaging-statistics.json
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/soc/xpp/blocks/imaging-unit-0.json
- https://github.com/justjake/fujimod/blob/a4e4a262f0b8d90b01b3bcb4959a3d9571b55ca0/catalog/soc/xpp/blocks/dmp.json

## Tether and emulator
libgphoto2 lists X-H1 capture, live view and configuration; per-property support and timing remain to be measured. Current official Camera Control SDK does not list X-H1; do not assume compatibility. FujiMod status lists X-H1 not started, while a contributor reports SD boot on sibling X-E3. This is not a demonstrated recovery path for X-H1. No flash or live experiments authorized by this report.

- https://gphoto.sourceforge.io/proj/libgphoto2/support.php
- https://www.fujifilm-x.com/global/camera-control-sdk/
- https://fujimod.com/
- https://github.com/justjake/fujimod/issues/82
- https://www.fujifilm-x.com/global/support/download/firmware/cameras/x-h1/

## Next steps
1. Pin upstream code and independently review license/terms; use tools separately rather than copying upstream implementation.
2. Investigate X-H1 2.15 package offline, compare to sibling models and identify exact model discrepancies; add host-only emulation support.
3. Verify CPU architecture, SIMD, clock domains, memory population, available heap, and timing without extrapolating from emulation.
4. Prototype host-side subject overlay with documented live-view API after owner approval; measure end-to-end frame age and jitter. No live actuation until approved.
5. Build scalar fixed-point predictor and optional ARMv7 NEON backend, test numerical parity and worst-case latency. No performance claim until physical measurement.
