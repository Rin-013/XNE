"""Replay English X-H1 setup and a virtual half-press using the local FujiMod fixture."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-press", action="store_true", help="run the startup control")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    target = root / "artifacts/fujimod-native-target"
    env = {k: v for k, v in os.environ.items() if not k.startswith("XNE_XH1_")}
    for switch in ("IDLE_PROBE", "DMA_WORD_PROBE", "DMA_COMPLETION_PROBE", "FLASH_TRACE",
                   "DISPLAY_LANDMARKS", "LANGUAGE_PROBE", "KEY_CALIBRATION_PROBE"):
        env["XNE_XH1_" + switch] = "1"
    if not args.no_press:
        env["XNE_XH1_HALF_PRESS"] = "1"
    print("Running X-H1 2.15 offline. Allow up to three minutes.", flush=True)
    output = subprocess.check_output([
        sys.executable, root / "tools/xh1_board_probe.py", target / "release/fujimod-emulator",
        "--candidate-callback", target / "debug/fujimod-decompress",
        "--update-flash", "--raw-sections", "--capture-frames", "--budget", "750000000",
        "--wall-seconds", "180", "--trace-limit", "16384",
    ], env=env, cwd=root)
    receipt, = json.loads(output)
    folder = Path(receipt["frame_directory"])
    (folder / "run.json").write_bytes(output)
    print(f"Run log: {folder / 'run.json'}")
    if receipt["exit_code"]:
        raise SystemExit(f"FujiMod exited with code {receipt['exit_code']}")
    report = json.loads(receipt["stdout"])
    state = report["state"]
    if state["failure"] or sum(report["instructions"]) != receipt["budget"]:
        raise SystemExit("Incomplete emulation. Check the run log.")
    for device in state["bus"]["devices"]:
        if device["kind"] == "xpp-lens-port":
            print("Simulated lens drives:", device["state"]["line"]["drives"])
    frame = folder / "latest-bank0.png"
    if not frame.exists():
        raise SystemExit("No frame captured.")
    print(f"Last frame: {frame}")


if __name__ == "__main__":
    main()
