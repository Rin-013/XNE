"""Run the local, scoped X-H1 board fixture with hash-checked firmware."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory



def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, help="FujiMod CLI built with the scoped X-H1 fixture")
    parser.add_argument("--budget", action="append", type=int, help="instruction limit, repeatable")
    args = parser.parse_args()
    budgets = args.budget or [1, 1, 128]
    if any(not 1 <= count <= 10_000_000 for count in budgets):
        parser.error("budget must be between 1 and 10,000,000 instructions")
    evidence = json.loads((root / "evidence/xh1-215-analysis.json").read_text())
    raw = evidence["raw_header_candidates"][0]
    update = root / "data/local/firmware/xh1/2.15/FWUP0015.DAT"
    with update.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != evidence["sha256"]:
            raise ValueError("wrong update")
        source.seek(raw["dat_offset"])
        image = source.read(raw["size"]).translate(bytes(range(255, -1, -1)))
    if hashlib.sha256(image).hexdigest() != raw["sha256"]:
        raise ValueError("wrong image")
    exe = args.executable.resolve()
    receipts = []
    with TemporaryDirectory(dir=root / "artifacts", prefix="xh1-board-") as tmp:
        local = Path(tmp)
        (local / "raw.bin").write_bytes(image)
        (local / "erased.bin").write_bytes(b"\xff" * 4096)
        entry = [["Pc", raw["declared_entry"]], ["Pstate", 0xd3]]
        plan = {
            "configuration_id": "xh1-215", "flash": "erased.bin",
            "images": [{"address": raw["declared_base"], "file": "raw.bin", "sha256": raw["sha256"]}],
            "board": {"kind": "xpp", "registers": [entry, entry]},
        }
        (local / "plan.json").write_text(json.dumps(plan))
        camera = {
            "body": "xh1", "firmware": "2.15", "execution_policy": "exact",
            "firmware_files": {"update": str(update)},
            "application_plan": str(local / "plan.json"),
        }
        for count in budgets:
            result = subprocess.run(
                [str(exe), "boot", "--camera", json.dumps(camera), "--instruction-limit", str(count),
                 "--wall-seconds", "2", "--cpu-backend", "unicorn", "--trace", str(local / "trace.json"),
                 "--trace-limit", "32"], capture_output=True, text=True, timeout=20)
            trace = local / "trace.json"
            receipts.append({"budget": count, "exit_code": result.returncode, "stdout": result.stdout,
                             "stderr": result.stderr, "trace": trace.read_text() if trace.exists() else None})
            trace.unlink(missing_ok=True)
    print(json.dumps(receipts, indent=2))


if __name__ == "__main__":
    main()
