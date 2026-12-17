"""Run the local, scoped X-H1 board fixture with hash-checked firmware."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp


def registered_lens(flash, asset):
    """Synthetic X-T2 layout with X-H1 internal version 1.90."""
    if hashlib.sha256(asset).hexdigest() != "ccdc3b259cbd98da3775cce77c7f8ee4a15a116f6ed8b4ec3740f79c21052318":
        raise ValueError("wrong lens fixture")
    data = bytearray(asset)
    data[0x50:0x52] = bytes.fromhex("0190")
    backed = bytearray(flash.ljust(0x3820088, b"\xff"))
    offset = 0
    for start, size in ((0x3820000, 136), (0x3320000, 10049), (0x3330000, 17940)):
        backed[start:start + size] = data[offset:offset + size]
        offset += size
    return backed


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, help="FujiMod CLI built with the scoped X-H1 fixture")
    parser.add_argument("--budget", action="append", type=int, help="instruction limit, repeatable")
    parser.add_argument("--trace-limit", type=int, default=32, help="PC entries saved per run")
    parser.add_argument("--wall-seconds", type=int, default=2, help="emulator wall limit per run")
    parser.add_argument("--capture-frames", action="store_true", help="keep frames under ignored artifacts")
    parser.add_argument("--actions", type=Path, help="FujiMod JSON file with timed virtual inputs")
    parser.add_argument(
        "--candidate-callback", type=Path, metavar="DECOMPRESSOR",
        help="test the first Method-4 image entry as R0 using the pinned decompression CLI",
    )
    parser.add_argument("--update-flash", action="store_true", help="use the descriptor-derived update slice as virtual flash backing")
    parser.add_argument(
        "--raw-sections", action="store_true",
        help="load verified raw sections 1 through 4 and their descriptor block",
    )
    parser.add_argument("--registered-lens", action="store_true",
                        help="overlay synthetic lens data on the temporary emulator backing")
    args = parser.parse_args()
    if args.registered_lens and not args.update_flash:
        parser.error("--registered-lens requires --update-flash")
    if not 1 <= args.trace_limit <= 10_000_000:
        parser.error("trace limit must be between 1 and 10,000,000 entries")
    budgets = args.budget or [1, 1, 128]
    if any(not 1 <= count <= 950_000_000 for count in budgets):
        parser.error("budget must be between 1 and 950,000,000 instructions")
    if not 1 <= args.wall_seconds <= 320:
        parser.error("wall limit must be between 1 and 320 seconds")
    action_args = []
    if args.actions is not None:
        if not args.actions.is_file():
            parser.error("actions must be an existing JSON file")
        action_args = ["--actions", str(args.actions.resolve())]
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
        flash_name = "erased.bin"
        flash = b"\xff" * 4096
        if args.update_flash:
            descriptors = json.loads((root / "evidence/xh1-215-section-probe.json").read_text())
            if descriptors["update_sha256"] != evidence["sha256"]:
                raise ValueError("flash mapping evidence does not match the update")
            bias = descriptors["flash_to_dat_bias"]
            with update.open("rb") as source:
                source.seek(bias)
                flash = source.read().translate(bytes(range(255, -1, -1)))
            if args.registered_lens:
                asset = root / "artifacts/fujimod-identity-test/configurations/emulator/assets/xt2-441-lens-registration.bin"
                flash = registered_lens(flash, asset.read_bytes())
            flash_name = "update-flash.bin"
        (local / flash_name).write_bytes(flash)
        entry = [["Pc", raw["declared_entry"]], ["Pstate", 0xd3]]
        images = [{"address": raw["declared_base"], "file": "raw.bin", "sha256": raw["sha256"]}]
        if args.raw_sections:
            manifest = json.loads((root / "evidence/xh1-raw-sections.json").read_text())
            if manifest["update_sha256"] != evidence["sha256"]:
                raise ValueError("raw section manifest does not match the update")
            with update.open("rb") as source:
                for section in manifest["sections"]:
                    source.seek(section["dat_offset"])
                    data = source.read(section["declared_extent"]).translate(bytes(range(255, -1, -1)))
                    if hashlib.sha256(data).hexdigest() != section["sha256"]:
                        raise ValueError(f"raw section {section['id']} differs from its inventory")
                    name = f"raw-section-{section['id']}.bin"
                    (local / name).write_bytes(data)
                    images.append({"address": section["declared_base"], "file": name,
                                   "sha256": section["sha256"]})
        if args.candidate_callback:
            streams = evidence["validated_method4_streams"]
            for index, stream in enumerate(streams):
                with update.open("rb") as source:
                    source.seek(stream["dat_offset"])
                    packed = source.read(stream["packed_size"]).translate(bytes(range(255, -1, -1)))
                decoded = subprocess.run(
                    [str(args.candidate_callback.resolve())], input=packed,
                    capture_output=True, check=True, timeout=10,
                ).stdout
                if hashlib.sha256(decoded).hexdigest() != stream["decoded_sha256"]:
                    raise ValueError("decoded stream does not match the verified inventory")
                name = f"method4-{index}.bin"
                (local / name).write_bytes(decoded)
                images.append({"address": stream["inner_header"]["base"], "file": name,
                               "sha256": stream["decoded_sha256"]})
            entry.append([{"Arm32": {"R": 0}}, streams[0]["inner_header"]["entry"]])
        plan = {
            "configuration_id": "xh1-215", "flash": flash_name,
            "images": images,
            "board": {"kind": "xpp", "registers": [entry, entry]},
        }
        (local / "plan.json").write_text(json.dumps(plan))
        camera = {
            "body": "xh1", "firmware": "2.15", "execution_policy": "exact",
            "firmware_files": {"update": str(update)},
            "application_plan": str(local / "plan.json"),
        }
        for count in budgets:
            frame_dir = None
            output_args = []
            if args.capture_frames:
                frame_dir = Path(mkdtemp(dir=root / "artifacts", prefix="xh1-frames-"))
                output_args = ["--output", str(frame_dir)]
            result = subprocess.run(
                [str(exe), "boot", "--camera", json.dumps(camera), "--instruction-limit", str(count),
                 "--wall-seconds", str(args.wall_seconds), "--cpu-backend", "unicorn",
                 "--trace", str(local / "trace.json"), "--trace-limit", str(args.trace_limit),
                 *output_args, *action_args], capture_output=True, text=True,
                timeout=args.wall_seconds + 18)
            trace = local / "trace.json"
            receipts.append({"budget": count, "exit_code": result.returncode, "stdout": result.stdout,
                             "stderr": result.stderr, "trace": trace.read_text() if trace.exists() else None,
                             "frame_directory": str(frame_dir) if frame_dir is not None else None})
            trace.unlink(missing_ok=True)
    print(json.dumps(receipts, indent=2))


if __name__ == "__main__":
    main()
