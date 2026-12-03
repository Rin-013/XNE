# Sources and open questions

- X-H1 official firmware: https://www.fujifilm-x.com/en-us/support/download/firmware/cameras/x-h1/ — obtain only after reviewing terms; do not commit firmware.
- Official X-H1 manual: https://fujifilm-dsc.com/en/manual/x-h1/
- Fujimod: https://github.com/justjake/fujimod ; https://fujimod.com/ ; https://www.fujimod.com/safety — X-Processor Pro emulator backend exists; exact X-H1 support not established. Check current status and pin upstream commit. Keep separate pending license compatibility review.
- Fujihack: https://fujihack.org/ — demonstrated other models, not evidence of X-H1 code execution.
- libgphoto2: https://github.com/gphoto/libgphoto2 ; https://gphoto.sourceforge.io/proj/libgphoto2/support.php — investigate exact model and installed version.
- MCUNet: https://arxiv.org/abs/2007.10319 — hardware-aware tiny ML motivation, not X-H1 performance evidence.
- License and upstream code: GPL-3.0 project; verify upstream SPDX identifiers and compatibility before copying code (especially GPL-2.0-only). Model weights and datasets need independent licensing/provenance.
