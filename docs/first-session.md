# XNE first hardware evidence session

Status: host tooling only. No X-H1 hardware has been connected to the authors' development environment.

## A. macOS inventory (owner-operated, separate G2 approval required)

Use a charged battery, a data cable and backed-up photos. Close tether and
photo import apps. Keep other USB devices unchanged. From the repository
root with the camera disconnected, use a fresh local directory per session.

```sh
ioreg -a -r -c IOUSBHostDevice -d 1 | .venv/bin/python -m xne.macos_inventory before data/local/usb/mac-01
```

Only during the approved session, connect the camera in the agreed USB mode
and wait for macOS to recognize it. Record that mode separately.

```sh
ioreg -a -r -c IOUSBHostDevice -d 1 | .venv/bin/python -m xne.macos_inventory after data/local/usb/mac-01
.venv/bin/python -m xne.usb_inventory data/local/usb/mac-01/{before,after}.json
```

Pipe directly because the raw registry contains private identifiers. The
filter saves only VID/PID counts and session metadata. Compare snapshots
from the same Mac. An added ID is a candidate to confirm independently in
System Information under USB. This cannot establish tether capabilities,
lens movement or AF timing. Tested with synthetic plists only.

## A. Windows inventory

Owner operates camera. Back up photos, use a charged battery and data cable. Close other tether applications. Avoid connecting/disconnecting other USB devices during the two snapshots.

In PowerShell at repository root with the camera disconnected:
```powershell
.\tools\usb_inventory.ps1 -Stage before
```
Set camera PC CONNECTION MODE to USB TETHER SHOOTING AUTO (documented mode), connect, wait for Windows to enumerate, then:
```powershell
.\tools\usb_inventory.ps1 -Stage after
python -m xne.usb_inventory data/local/usb/before.json data/local/usb/after.json
```
If script execution is restricted, do not weaken policy automatically: use USBView manually or have the owner review local policy. Use USBView to confirm device descriptors and interfaces, recording VID/PID, interface classes, endpoint directions and transfer types; omit serials, machine names and physical location paths. PnP inventory does not itself read endpoints or prove camera identity. For another run, pass a new -Directory to both snapshots. Keep original files local.

## B. Passive trace metadata

Only after separate owner approval, install official Wireshark/USBPcap through normal user-reviewed installation and capture ordinary official tether software activity. Do not initiate undocumented traffic. USBPcap can capture other devices, including private data; isolate camera traffic, keep capture private and avoid collecting unrelated traffic. Identify USB bus and current device address from Wireshark, confirm it belongs to X-H1, then stop capture. Export metadata only from the existing capture (example bus 1, address 3; replace with observed values):
```powershell
tshark -r data/local/camera.pcapng -Y "usb.bus_id == 1 && usb.device_address == 3" -T fields -E header=y -E separator=, -E occurrence=f -e frame.time_epoch -e frame.cap_len -e usb.bus_id -e usb.device_address -e usb.endpoint_address -e usb.transfer_type > data/local/trace.csv
python -m xne.trace_summary data/local/trace.csv --bus 1 --address 3
```
Use PowerShell 7+ for UTF-8 redirection or explicitly save CSV as UTF-8. Check field availability in installed tshark using -G fields; stop if missing. Do not export packet payloads or replay commands. The report counts frames, not commands or successful transfers; request/response latency requires later validated correlation. Record tool version, mode, firmware version, session notes, and human approval locally.

## C. Offline firmware fingerprint

After reviewing vendor terms and applicable law, acquire the appropriate official package locally. No firmware binaries in Git. Run:
```sh
python -m xne.firmware_inventory vendor/official-firmware.dat
```
This yields SHA-256, file size and per-window byte entropy. It does not establish instruction set, encryption, memory addresses, or code execution. Compare only independently sourced exact-model/version evidence. Never upload raw data, dumps, or proprietary files.

## D. Parallel swarm tasks

Once sanitized evidence is reviewed: USB agent inventories interfaces; firmware agent records package provenance and maps supported offline toolchains; emulator agent investigates exact-model support; AF agent improves synthetic baseline; QA independently checks all claims. No agents receive raw live device access. Mark unresolved claims unknown. Submit separate PRs with commands, evidence, limitations and tests.

## References
- https://fujifilm-dsc.com/en/manual/x-h1/menu_setup/connection_setting/index.html
- https://learn.microsoft.com/en-us/powershell/module/pnpdevice/get-pnpdevice
- https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/usbview
- https://wiki.wireshark.org/CaptureSetup/USB
- https://www.wireshark.org/docs/dfref/u/usb.html
