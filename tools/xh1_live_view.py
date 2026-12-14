"""Replay English X-H1 setup and a virtual half-press using the local FujiMod fixture."""
import argparse
import json
import math
import os
import re
from pathlib import Path
import subprocess
import sys


# Command, optional request data, original reply, test reply.
FEEDBACK = {
    "status20": (0x20, None, 0x300, 0x400),
    "status26": (0x26, None, 0x1c, 0x20),
    "query21": (0x21, None, 0, 0x400),
    "query01": (0x21, 1, 0, 0x400),
    "query10": (0x21, 0x10, 0, 0x400),
    "query01low": (0x21, 1, 0, 0x100),
}


def check_feedback(log, variant):
    """Verify the exact intervention from the lens trace."""
    command, selector, old, new = FEEDBACK[variant]
    drives = 0
    expected = []
    for tick, cmd, data in re.findall(r"XH1 lens tick=(\d+) id=(0x[0-9a-f]+) data=(0x[0-9a-f]+)", log):
        if int(cmd, 16) in (0x40, 0x56):
            drives += 1
        if drives >= 2 and int(cmd, 16) == command and (selector is None or int(data, 16) == selector):
            expected.append(f"XH1 feedback tick={tick} id={command:#x} old={old:#x} new={new:#x}")
    actual = [line for line in log.splitlines() if line.startswith("XH1 feedback ")]
    if not expected or actual != expected:
        raise ValueError("Lens feedback changes do not match the requested experiment")
    return len(actual)


def check_travel(log, mode, no_press=False):
    """Check virtual motion and both consumers against the guest command trace."""
    start = end = 0
    origin = goal = 1792 if mode == "far" else 256
    direction = extent = 0
    expected = []
    pressed = False
    targets = replies = drives = 0
    rendered_after_drive = False
    for line in log.splitlines():
        match = re.match(r"XH1 (lens|S1|target|position|travel) tick=(\d+) (.*)", line)
        if not match:
            continue
        kind, tick, data = match.groups()
        tick = int(tick)
        value = goal
        if tick < end:
            t = (tick - start) / (end - start)
            delta = (goal - origin) * t * t * (3 - 2*t)
            # Match Rust f64::round at half units.
            value = origin + int(math.copysign(math.floor(abs(delta) + 0.5), delta))
        if kind == "S1":
            pressed |= "level=Some(false)" in data
        elif kind == "lens" and pressed:
            cmd, arg = (int(field.split("=")[1], 16) for field in data.split()[:2])
            if cmd == 0x54:
                extent = min(arg, 768)
            elif cmd == 0x55:
                direction = {0x12: 1, 0x11: -1}.get(arg >> 8, 0)
            elif cmd == 0x56:
                drives += 1
                start, end = tick, tick + 2880000
                origin = value
                step = 0 if mode == "frozen" else direction * extent
                goal = min(2048, max(0, origin + step))
                direction = extent = 0
                expected.append(f"XH1 travel tick={tick} from={origin} to={goal} end={end}")
            elif cmd == 0x21 and arg == 1 and drives:
                replies += 1
                expected.append(f"XH1 position tick={tick} value={value}")
        elif kind == "target":
            targets += 1
            rendered_after_drive |= drives > 0
            expected.append(f"XH1 target tick={tick} position={value}")
    actual = [line for line in log.splitlines() if line.startswith(
        ("XH1 travel ", "XH1 position ", "XH1 target "))]
    if (actual != expected or not targets or pressed == no_press
            or (pressed and (not replies or not rendered_after_drive))):
        raise ValueError("Virtual travel, feedback or target mismatch")
    return drives, replies, targets


def focus_summary(log):
    """Separate lens initialization from requests after the scheduled input."""
    commands = re.findall(r"XH1 lens tick=(\d+) id=(0x[0-9a-f]+) data=(0x[0-9a-f]+)", log)
    if not commands:
        return "Lens command tracing unavailable"
    press = re.search(r"XH1 S1 tick=(\d+) level=Some\(false\)", log)
    focus = [int(t) for t, cmd, _ in commands if int(cmd, 16) == 0x56]
    if not press:
        return f"Focus commands (0x56): {len(focus)}. No S1 press recorded."
    after = sum(tick >= int(press[1]) for tick in focus)
    return (f"Focus commands (0x56): {len(focus) - after} before S1, "
            f"{after} after S1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-press", action="store_true", help="run the startup control")
    parser.add_argument("--registered-lens", action="store_true", help="try synthetic registration")
    parser.add_argument("--bis", action="store_true", help="test synthetic stabilizer handshake")
    parser.add_argument("--late", action="store_true", help="run 950M instructions with S1 scheduled at 55s")
    parser.add_argument("--feedback", choices=FEEDBACK,
                        help="change one synthetic lens reply after the second drive")
    parser.add_argument("--travel", choices=("near", "far", "frozen"),
                        help="model bounded synthetic travel and render a contrast target")
    args = parser.parse_args()
    if args.travel and (args.feedback or not (args.late and args.bis and args.registered_lens)):
        parser.error("--travel requires --registered-lens --bis --late without --feedback")
    if args.feedback and (args.no_press or not (args.late and args.bis and args.registered_lens)):
        parser.error("--feedback requires --registered-lens --bis --late and a half-press")
    root = Path(__file__).resolve().parents[1]
    target = root / "artifacts/fujimod-native-target"
    env = {k: v for k, v in os.environ.items() if not k.startswith("XNE_XH1_")}
    for switch in ("IDLE_PROBE", "DMA_WORD_PROBE", "DMA_COMPLETION_PROBE", "FLASH_TRACE",
                   "DISPLAY_LANDMARKS", "LANGUAGE_PROBE", "KEY_CALIBRATION_PROBE"):
        env["XNE_XH1_" + switch] = "1"
    if args.travel:
        env["XNE_XH1_TRAVEL"] = args.travel
    if args.feedback:
        env["XNE_XH1_FEEDBACK"] = args.feedback
    if args.late:
        env["XNE_XH1_LATE"] = "1"
    if args.bis:
        env["XNE_XH1_BIS"] = "1"
    if not args.no_press:
        env["XNE_XH1_HALF_PRESS"] = "1"
    print("Running X-H1 2.15 offline. Allow up to four minutes.", flush=True)
    output = subprocess.check_output([
        sys.executable, root / "tools/xh1_board_probe.py", target / "release/fujimod-emulator",
        "--candidate-callback", target / "debug/fujimod-decompress",
        "--update-flash", "--raw-sections", "--capture-frames", "--budget", "950000000" if args.late else "750000000",
        *(["--registered-lens"] if args.registered_lens else []),
        "--wall-seconds", "240" if args.late else "180", "--trace-limit", "16384",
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
    if args.feedback:
        try:
            print("Verified synthetic replies:", check_feedback(receipt["stderr"], args.feedback))
        except ValueError as error:
            raise SystemExit(str(error)) from error
    if args.travel:
        try:
            counts = check_travel(receipt["stderr"], args.travel, args.no_press)
            print("Verified drives, replies and targets:", counts)
        except ValueError as error:
            raise SystemExit(str(error)) from error
    devices = state["bus"]["devices"]
    if args.bis and not any(d["kind"] == "xh1-bis" for d in devices):
        raise SystemExit("This FujiMod build lacks the X-H1 stabilizer fixture.")
    if args.registered_lens and not any(d["kind"] == "xpp-lens-port" for d in devices):
        raise SystemExit("This FujiMod build lacks the X-H1 lens fixture.")
    if not args.no_press:
        tick = 2970000000 if args.late else 2835000000
        if f"XH1 S1 tick={tick} level=Some(false)" not in receipt["stderr"]:
            raise SystemExit("Scheduled S1 input was not delivered at the expected tick.")
    for device in devices:
        if device["kind"] == "xpp-lens-port":
            print("Simulated lens drives:", device["state"]["line"]["drives"])
    print(focus_summary(receipt["stderr"]))
    frame = folder / "latest-bank0.png"
    if not frame.exists():
        raise SystemExit("No frame captured.")
    print(f"Last frame: {frame}")


if __name__ == "__main__":
    main()
