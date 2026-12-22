"""Verify a saved X-H1 AF failure replay and no-press control against local evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_run(folder, expected):
    receipt, = json.loads((folder / "run.json").read_text())
    if receipt["exit_code"]:
        raise ValueError("incomplete replay")
    report = json.loads(receipt["stdout"])
    if receipt["budget"] != sum(report["instructions"]):
        raise ValueError("instruction budget mismatch")
    state = report["state"]
    if state["failure"] or state["bus"]["mode"] != "strict" or report["cpu_backend"] != "unicorn":
        raise ValueError("expected a successful strict Unicorn replay")
    lens, = [d["state"]["line"] for d in state["bus"]["devices"] if d["kind"] == "xpp-lens-port"]
    log = receipt["stderr"]
    if "XH1 feedback tick=" in log or "XH1 target tick=" in log:
        raise ValueError("feedback variant supplied as baseline")
    scanner = re.findall(r"XH1 S1 tick=(\d+) level=\S+ stable=(\d+) raw=(\d+)", log)
    drives = re.findall(r"XH1 lens tick=(\d+) id=0x56 data=\S+ released=true", log)
    observed = {
        "instructions_by_core": report["instructions"],
        "stop_tick": report["now"],
        "s1_tick_stable_raw": [list(map(int, row)) for row in scanner],
        "focus_command_ticks": list(map(int, drives)),
        "simulated_drives": lens["drives"],
        "drive_pending": lens["drive_until"] is not None,
        "frames": json.loads((folder / "bank0-publication.json").read_text())["frames"],
        "final_png_sha256": digest(folder / "latest-bank0.png"),
    }
    changed = [key for key, value in observed.items() if value != expected[key]]
    if changed:
        raise ValueError(f"{folder.name} differs in {', '.join(changed)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("half_press", type=Path)
    parser.add_argument("control", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    evidence = json.loads((root / "evidence/xh1-lens-drives.json").read_text())
    fixture = root / "artifacts/native-bringup-2026-12-03" / evidence["local_fixture"]
    update = root / "data/local/firmware/xh1/2.15/FWUP0015.DAT"
    try:
        if digest(fixture) != evidence["fixture_sha256"] or digest(update) != evidence["update_sha256"]:
            raise ValueError("local fixture or firmware hash mismatch")
        check_run(args.half_press, evidence["half_press"])
        check_run(args.control, evidence["control"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print("Both saved traces and final frames match the known !AF and idle references.")


if __name__ == "__main__":
    main()
