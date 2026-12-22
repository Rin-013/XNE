# Hardware safety

> [!WARNING]
> **Fujifilm may refuse repairs on cameras running custom software.** Installing unofficial camera software can void your warranty, permanently damage the camera, erase images or prevent future firmware updates.
>
> Fujifilm’s [U.S. notice of December 14, 2026](https://www.fujifilm-x.com/en-us/news/important-notice-regarding-software-modification-tools/) warns that even cameras within the warranty period may be refused warranty service. [Fujifilm Japan](https://www.fujifilm-x.com/ja-jp/news/important-notice-regarding-software-modification-tools/) also warns of possible repair refusal. Check the terms for your region. Do not count on paid repair or recovery.
>
> **Keep XNE offline. Do not install or flash it on a camera.**

G0: host code and public documentation. G1: authorized offline static analysis and emulation; respect applicable terms and law. G2: separately owner-approved passive USB observation and documented read-only tether discovery. G3: reversible temporary execution only after model/version-specific recovery has been independently demonstrated and owner explicitly authorizes the experiment. G4: control integration only with calibrated physical bounds, rate limits, fallback, watchdog, abort and telemetry.

No firmware flashing or persistent changes are authorized. Even SD boot can change internal state. A backup is not a proven recovery path. No service commands, raw vendor command fuzzing, guessed memory writes, or disabling electrical, thermal or mechanical protections. No automatic driver replacement or administrator escalation. Stop on instability, unexpected actuation, excessive temperature or errors.

Use a charged battery, data-capable cable, backed-up photos and one device operator. Keep captures local: they can contain identifiers and images. Review vendor terms before reverse engineering. Do not distribute proprietary firmware or copyrighted code.
