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

## X-H1 2.15 deployment review

Reviewed 2026-12-17 using public documentation only. The owner reports
version 2.15. No camera or lens has been queried. Keep deployment closed.

| Interface | Documented capability | Limit for XNE |
| --- | --- | --- |
| [X-H1 USB connection modes](https://fujifilm-dsc.com/en/manual/x-h1/menu_setup/connection_setting/index.html) | AUTO enters tether mode on connection. FIXED can leave no copy on the memory card by default. | A USB connection can change camera behavior. Begin with an owner-operated inventory only after separate approval. |
| [Tether App compatibility](https://www.fujifilm-x.com/global/support/compatibility/software/tether-app/) | X-H1 is listed under footnote 2. Full functionality depends on Tether Shooting Plug-in PRO. | Fujifilm describes [standalone live view for GFX and PRO integration with Lightroom Classic](https://www.fujifilm-x.com/global/products/software/tether-app/). No documented stream for XNE was identified here. |
| [Camera Control SDK](https://www.fujifilm-x.com/global/camera-control-sdk/) | The published model list omits X-H1. Fujifilm warns individuals of warranty loss when using the SDK to connect to or control a compatible body. | Do not infer support from X-H2 or X-H2S. |
| [libgphoto2](https://gphoto.sourceforge.io/proj/libgphoto2/support.php) | The project lists X-H1 capture, live view and configuration. | No test on this body with 2.15. Read-only operations, frame age, cadence and supported focus properties remain unknown. |
| [Capture One](https://support.captureone.com/hc/en-us/articles/360002718118-Supported-Camera-Models-and-RAW-Files-by-Capture-One) and [Lightroom Classic](https://helpx.adobe.com/lightroom-classic/desktop/import-photos/fujifilm-tethered-support.html) | Capture One lists X-H1 tethering and live view. Adobe lists native tethering from 14.4. | These capabilities belong to those applications. XNE has no verified live frame interface. |

The [2.15 download page](https://www.fujifilm-x.com/global/support/download/firmware/cameras/x-h1/)
describes a vendor update. Article 3 restricts reverse engineering,
decompilation and disassembly, including work done by third parties.
The project has no record of vendor permission or a determination that
an exception applies. Keep proprietary material private. Resolve the
applicable rights before further firmware analysis or distribution.

Fujifilm's [update error guide](https://fujifilm-dsc.com/en-int/manual/error_message_recovery/)
treats a same-version or older file as no upgrade. Some failures require
service. The [U.S. software modification notice](https://www.fujifilm-x.com/en-us/news/important-notice-regarding-software-modification-tools/)
warns about update and warranty repair risks. Settings backups cannot
restore executable firmware. These sources provide no independent
demonstration of reverting custom code on an X-H1 running 2.15.

**Practical route now.** Process owner-exported JPEG or PNG bursts on
the Mac with the [offline tools](../README.md#offline-focus-tools).
Live overlays would require a verified frame source and latency
measurements. Replacing the internal AF controller would additionally
require supported execution, validated lens limits and recovery.
Neither raw phase measurements nor safe motor control are established.

## Next steps
1. Pin upstream code and independently review license/terms; use tools separately rather than copying upstream implementation.
2. Investigate X-H1 2.15 package offline, compare to sibling models and identify exact model discrepancies; add host-only emulation support.
3. Verify CPU architecture, SIMD, clock domains, memory population, available heap, and timing without extrapolating from emulation.
4. Prototype host-side subject overlay with documented live-view API after owner approval; measure end-to-end frame age and jitter. No live actuation until approved.
5. Build scalar fixed-point predictor and optional ARMv7 NEON backend, test numerical parity and worst-case latency. No performance claim until physical measurement.
