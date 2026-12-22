"""Replay English X-H1 setup and a virtual half-press using the local FujiMod fixture."""
import argparse
from bisect import bisect_right
from collections import Counter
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


def travel_position(at, start, origin, goal, end):
    """Sample one fixture drive, rounding the signed displacement as in Rust."""
    if at >= end:
        return goal
    t = max(0, at - start) / (end - start)
    delta = (goal - origin) * t * t * (3 - 2*t)
    return origin + int(math.copysign(math.floor(abs(delta) + 0.5), delta))


def check_travel(log, mode, no_press=False, scan=False, sample=None, absolute=False,
                 scan_factor=1, manual=False, rescan_factor=1):
    """Check virtual motion and both consumers against the guest command trace."""
    start = end = 0
    origin = goal = 1792 if mode == "far" else 256
    direction = extent = command = 0
    expected = []
    pressed = False
    targets = replies = drives = samples = 0
    rendered_after_drive = False
    for line in log.splitlines():
        match = re.match(r"XH1 (lens|S1|target|position|travel|sample|contrast) tick=(\d+) (.*)", line)
        if not match:
            continue
        kind, tick, data = match.groups()
        tick = int(tick)
        at = tick
        if kind == "lens" and pressed:
            cmd, arg = (int(field.split("=")[1], 16) for field in data.split()[:2])
            if cmd == 0x21 and arg == 0x10 and sample == "frame":
                at -= at % 800000
        value = travel_position(at, start, origin, goal, end)
        if kind == "S1":
            pressed |= "level=Some(false)" in data
        elif kind == "lens" and pressed:
            if cmd == 0x54:
                extent = min(arg, 768)
            elif cmd == 0x55:
                command = arg
                direction = {0x12: 1, 0x11: -1}.get(arg >> 8, 0)
            elif cmd == 0x56:
                drives += 1
                duration = 2880000 * {0x1200: scan_factor, 0x1210: rescan_factor}.get(command, 1)
                start, end = tick, tick + duration
                origin = value
                step = 0 if mode == "frozen" else direction * extent
                goal = min(2048, max(0, origin + step))
                if scan and mode != "frozen":
                    if absolute:
                        goal = min(2048, arg)
                        expected.append(f"XH1 absolute tick={tick} target={goal}")
                    elif command == 0x1203 and drives == 1:
                        goal = origin
                    elif command == 0x1200:
                        goal = 2048 - origin
                    else:
                        goal = min(2048, arg)
                direction = extent = command = 0
                expected.append(f"XH1 travel tick={tick} from={origin} to={goal} end={end}")
            elif cmd == 0x21 and arg == 0x10 and drives and sample:
                samples += 1
                expected.append(f"XH1 sample tick={tick} value={value}")
            elif cmd == 0x21 and arg == 1 and drives:
                replies += 1
                expected.append(f"XH1 position tick={tick} value={value}")
        elif kind == "contrast":
            if f" pos={value} " not in data:
                raise ValueError("Statistics position disagrees with virtual motion")
        elif kind == "target":
            targets += 1
            rendered_after_drive |= drives > 0
            expected.append(f"XH1 target tick={tick} position={value}")
    actual = [line for line in log.splitlines() if line.startswith(
        ("XH1 travel ", "XH1 absolute ", "XH1 position ", "XH1 target ", "XH1 sample "))]
    if (actual != expected or not targets or pressed == no_press
            or (pressed and (not replies or not rendered_after_drive or (sample and not manual and not samples)))):
        raise ValueError("Virtual travel, feedback or target mismatch")
    return drives, replies, targets


def check_transfers(log):
    """Pair staged 0x21 replies with completed lens-port transfers in sampled runs."""
    pending = None
    delays = []
    for line in log.splitlines():
        staged = re.fullmatch(r"XH1 (?:sample|position) tick=(\d+) value=(\d+)", line)
        if staged:
            if pending is not None:
                raise ValueError("Previous position reply was never transferred")
            pending = tuple(map(int, staged.groups()))
        elif line.startswith("XH1 transfer "):
            sent = re.fullmatch(r"XH1 transfer tick=(\d+) bytes=4 reply=(\d+)", line)
            if not sent or pending is None:
                raise ValueError("Unexpected or incomplete position transfer")
            tick, value = map(int, sent.groups())
            if tick <= pending[0] or value != pending[1]:
                raise ValueError("Position transfer disagrees with staged reply")
            delays.append(tick - pending[0])
            pending = None
    if pending is not None or not delays:
        raise ValueError("Missing position transfer")
    return delays


def check_position_history(log):
    """Follow each sampled reply through the 2.15 lens callback and history store."""
    pending = None
    saved = []
    for line in log.splitlines():
        if line.startswith("XH1 sample "):
            if pending is not None:
                raise ValueError("Previous position sample missing from guest history")
            sample = re.fullmatch(r"XH1 sample tick=\d+ value=(\d+)", line)
            if not sample:
                raise ValueError("Malformed position sample")
            pending = int(sample[1])
            stage = "transfer"
        elif line.startswith("XH1 transfer ") and pending is not None:
            if stage != "transfer" or not line.endswith(f" bytes=4 reply={pending}"):
                raise ValueError("Unexpected position transfer")
            stage = "callback"
        elif line.startswith("XH1 callback "):
            if pending is None:
                raise ValueError("Unexpected guest position callback")
            if stage == "callback" and line.endswith(f" pc=0x1a3de7c a=0 b={pending}"):
                stage = "index"
            elif stage == "index" and line.endswith(f" pc=0x1a3de9c a={pending} b={len(saved)+2}"):
                stage = "store"
            else:
                raise ValueError("Guest callback position or index mismatch")
        elif pending is not None and " pc=0x1a3da08 " in line and line.startswith("XH1 source "):
            address = 0x1f8e106 + 2 * len(saved)
            if stage != "store" or f" addr={address:#x} size=2 value={pending:#x} " not in line:
                raise ValueError("Guest position history store mismatch")
            saved.append(pending)
            pending = None
    if pending is not None or not saved:
        raise ValueError("Missing guest position history")
    return saved


def check_virtual_limit(log):
    """Require the guest to read the same synthetic calibration that was supplied."""
    setup = None
    reads = 0
    for line in log.splitlines():
        if line.startswith("XH1 virtual limit "):
            supplied = re.fullmatch(r"XH1 virtual limit tick=(\d+) key=0x1a0572 value=2048", line)
            if setup is not None or not supplied:
                raise ValueError("Expected one virtual lens calibration")
            setup = int(supplied[1])
        elif line.startswith("XH1 lookup "):
            read = re.fullmatch(r"XH1 lookup tick=(\d+) pc=0xd9d918 a=(0x[0-9a-f]+) "
                                r"base=0x1a0572 extra=-?\d+ index=0", line)
            if read:
                if setup is None or int(read[1]) < setup or int(read[2], 16) != 2048:
                    raise ValueError("Virtual lens calibration readback failed")
                reads += 1
    if not reads:
        raise ValueError("No guest readback of virtual lens calibration")
    return reads


def check_scan_limit(log, continuous=False):
    """Require the second virtual bound to survive the guest's scan planner."""
    events = [line for line in log.splitlines() if line.startswith("XH1 scan ")]
    if len(events) != 2:
        raise ValueError("Expected scan limit setup and readback")
    setup = re.fullmatch(r"XH1 scan limit tick=(\d+) key=0x1a09a2 value=2048", events[0])
    read = re.fullmatch(r"XH1 scan read tick=(\d+) index=0 value=2048", events[1])
    if not setup or not read or int(read[1]) < int(setup[1]):
        raise ValueError("Invalid virtual scan limit readback")
    plans = re.findall(r"XH1 plan tick=(\d+) pc=0x1a05ee0 addr=0x1da2c84 "
                       r"fields=\[(?:-?\d+, ){4}(-?\d+), (-?\d+),", log)
    if continuous:
        # The guest can plan a descending pass. Its local bounds stay sorted.
        bounds = re.findall(r"XH1 plan tick=\d+ pc=0x1a05ee0 [^\n]* local=\[(-?\d+), (-?\d+),", log)
        if len(bounds) != len(plans):
            raise ValueError("Missing continuous scan bounds")
        for (_, a, b), (low, high) in zip(plans, bounds):
            if not 0 <= int(low) <= int(high) <= 2048 or sorted((int(a), int(b))) != [int(low), int(high)]:
                raise ValueError("Out-of-range continuous scan")
        plans = plans[:1]
    if len(plans) != 1 or int(plans[0][0]) < int(read[1]) or plans[0][1:] != ("0", "2048"):
        raise ValueError("Guest did not plan the full virtual scan")
    return 0, 2048


def check_selection(log, virtual_limit=False):
    """Verify the signed upper/lower comparisons taken by the 2.15 guest."""
    pattern = (r"XH1 range tick=\d+ pc=(0x[0-9a-f]+) "
               r"a=(-?\d+) b=(-?\d+) c=(-?\d+) d=(-?\d+)")
    events = [(int(pc, 16), *map(int, registers))
              for pc, *registers in re.findall(pattern, log)]
    if not events or events[0][0] != 0x19fb7d8 or events[-1][0] != 0x19fb848:
        raise ValueError("Missing selection input or output")
    _, _, _, status, candidate = events[0]
    selected = events[-1][3]
    expected = candidate
    upper = lower = None
    if len(events) > 2:
        pc, operand, upper, _, _ = events[1]
        if status not in (0, 1) or pc != 0x19fb814 or operand != candidate:
            raise ValueError("Unexpected upper comparison")
        expected = min(candidate, upper)
        if candidate <= upper:
            if len(events) != 4 or events[2][0] != 0x19fb82c or events[2][1] != candidate:
                raise ValueError("Missing lower comparison")
            lower = events[2][3]
            expected = max(candidate, lower)
        elif len(events) != 3:
            raise ValueError("Unexpected lower comparison")
    if virtual_limit and status in (0, 1):
        if upper != 2048 or (candidate <= upper and lower != 0):
            raise ValueError("Guest did not apply the virtual lens range")
    if selected != expected:
        raise ValueError("Guest selection disagrees with traced comparisons")
    return status, candidate, upper, lower, selected


def stats_reads(log, state):
    """Group X-H1 CPU loads by programmed output, reader and offset within a half."""
    devices = state["bus"]["devices"]
    engine, = [d["state"] for d in devices if d["kind"] == "xpp-imaging-statistics"]
    words = engine["words"]
    stride = words["16"]
    base = 0x3f480000
    if stride != 0x3690:
        raise ValueError("Unexpected X-H1 statistics stride")
    outputs = {}
    for reg in range(0x1b8, 0x1e8, 4):
        addr = words[str(reg)]
        if not base <= addr < base + 2 * stride:
            raise ValueError("Unprogrammed statistics output")
        outputs[(addr - base) % stride] = reg
    if len(outputs) != 12 or 0 not in outputs:
        raise ValueError("Ambiguous statistics layout")
    offsets = sorted(outputs)
    pattern = (r"XH1 stats tick=(\d+) core=(\d+) pc=(0x[0-9a-f]+) "
               r"addr=(0x[0-9a-f]+) size=(\d+)")
    for match in re.finditer(pattern, log):
        tick, core, pc, addr, size = (int(field, 0) for field in match.groups())
        half, offset = divmod(addr - base, stride)
        index = bisect_right(offsets, offset) - 1
        end = offsets[index + 1] if index + 1 < len(offsets) else stride
        if half not in (0, 1) or size <= 0 or offset + size > end:
            raise ValueError("Statistics read outside one output")
        start = offsets[index]
        yield tick, core, pc, outputs[start], half, offset - start, size


FRAME = 800_000
MOVE = 2_996_800_000
VISIBLE = MOVE + 16 * FRAME
RETURN = MOVE + 24 * FRAME
RELEASE = 3_034_800_000


def track_delay(profile):
    return 5 * FRAME if profile.startswith("delayed-") else 0


def track_target(profile, tick):
    """Independent target trajectory in virtual lens units."""
    tick -= track_delay(profile)
    profile = profile.removeprefix("delayed-")
    if profile == "fixed":
        return 1024
    advance = min(8 * FRAME, max(0, tick - MOVE))
    retreat = min(8 * FRAME, max(0, tick - RETURN)) if profile == "reverse" else 0
    return 1024 + (advance - retreat) * 48 // FRAME


def measure_tracking(log, profile):
    """Score the common visible interval. Require three frames for reacquisition."""
    if f"XH1 S1 tick={RELEASE} level=Some(true) stable=1 raw=1" not in log.splitlines():
        raise ValueError("Missing extended S1 hold")
    check_selector(log, "c", RELEASE)
    rows = [(int(t), int(x)) for t, x in re.findall(
        r"^XH1 target tick=(\d+) position=(\d+)$", log, re.MULTILINE)]
    return score_tracking(rows, profile)


def score_tracking(rows, profile):
    """Compare rendered virtual positions with the original held target."""
    delay = track_delay(profile)
    held = [(t, x) for t, x in rows if MOVE + delay - FRAME <= t < RELEASE]
    if [t for t, _ in held] != list(range(MOVE + delay - FRAME, RELEASE, FRAME)):
        raise ValueError("Missing or reordered tracking frames")
    if abs(held[0][1] - 1024) > 32:
        raise ValueError("Initial target missed before motion")
    errors = [(t, abs(x - track_target(profile, t))) for t, x in held if t >= VISIBLE + delay]
    # Count changes in actual travel direction, ignoring repeated positions.
    directions = [b > a for (_, a), (_, b) in zip(held, held[1:]) if a != b]
    start = delay + (RETURN + 8 * FRAME if profile.endswith("reverse") else VISIBLE)
    settled = next((t - start for i, (t, _) in enumerate(errors[:-2])
                    if t >= start and all(e <= 32 for _, e in errors[i:i+3])), None)
    return dict(initial_position=held[0][1], visible_frames=len(errors),
                mean_absolute_error=round(sum(e for _, e in errors) / len(errors), 2),
                missed_frames=sum(e > 32 for _, e in errors),
                first_three_in_tolerance_ticks=settled,
                reversals=sum(a != b for a, b in zip(directions, directions[1:])),
                release_position=held[-1][1], release_error=errors[-1][1])


def disc_amplitude(error, period=8):
    """Integrate a linearly interpolated sinusoid over a uniform disc."""
    radius = abs(error) * 720 * 0.06 / (2 * 2048)
    if not radius:
        return 96.0

    # Integrals of the half chord and its first moment on the unit circle.
    def integrals(u):
        height = math.sqrt(1 - u * u)
        return (math.asin(u) + u * height) / 2, -(height ** 3) / 3

    result = 0.0
    area, moment = integrals(0)
    for x in range(math.ceil(radius)):
        end_area, end_moment = integrals(min(1, (x + 1) / radius))
        start = math.cos(x * math.tau / period)
        slope = math.cos((x + 1) * math.tau / period) - start
        result += (start - slope * x) * (end_area - area) + slope * radius * (end_moment - moment)
        area, moment = end_area, end_moment
    return 96 * 4 * result / math.pi


def scene_target(tick, track, scene, sweep):
    if track:
        return track_target(track, tick)
    if sweep:
        return 256 + max(0, min(tick - 2977600000, 6400000)) * 1536 // 6400000
    return {"early": 640, "late": 1408, "unreachable": 2816}.get(scene, 1024)


def check_disc(log, track=None, scene=None, sweep=False, *, dim=False):
    """Verify both consumers of the virtual disc model, including signed polarity."""
    expected = Counter()
    actual = Counter()
    negative = 0
    for line in log.splitlines():
        event = re.fullmatch(r"XH1 (target|contrast|disc) tick=(\d+) (.*)", line)
        if not event:
            continue
        kind, tick, fields = event.groups()
        tick = int(tick)
        row = dict(field.split("=") for field in fields.split())
        pos = int(row["position" if kind == "target" else "pos"])
        if kind != "disc":
            if scene != "flat" and not (track == "occluded" and MOVE <= tick < VISIBLE):
                expected[tick, pos] += 1
            continue
        target = scene_target(tick, track, scene, sweep)
        error = pos - target
        amplitude = disc_amplitude(error) / (8 if dim else 1)
        values = (abs(error) * 43.2 / 2048, error * 14.4 / 2048, amplitude)
        for key, value in zip(("diameter", "phase", "amp"), values):
            if not math.isclose(float(row[key]), value, abs_tol=1e-8):
                raise ValueError(f"Unexpected virtual disc {key}")
        actual[tick, pos] += 1
        negative += values[-1] < 0
    if actual != expected or not actual:
        raise ValueError("Missing or unmatched virtual disc observations")
    return sum(actual.values()), negative


def check_disc_frame(path, log, track=None, scene=None, sweep=False, *, dim=False):
    """Compare the last central 64x48 luminance crop with a settled signed grating."""
    from PIL import Image

    frames = re.findall(r"XH1 target tick=(\d+) position=(\d+)", log)
    tick, pos = map(int, frames[-1])
    amplitude = disc_amplitude(pos - scene_target(tick, track, scene, sweep))
    # Scale signal above video black, including the DC component.
    scale = 1 / 8 if dim else 1
    luma = [math.floor(16.5 + scale * (110 + amplitude * math.cos(x * math.pi / 4)))
            for x in range(8)]
    period = bytes((298 * (y - 16) + 128) >> 8 for y in luma)
    with Image.open(path) as image:
        if image.crop((328, 216, 392, 264)).convert("L").tobytes() != period * (8 * 48):
            raise ValueError("Final image disagrees with disc grating")


def grating_score(error, *, disc=False, dim=False):
    """Contrast magnitude of the simulator's eight-pixel grating."""
    if disc:
        return round(abs(disc_amplitude(error)) * 1024 / (8 if dim else 1))
    sigma = abs(error) / 256
    return round(96 * 1024 * math.exp(-0.5 * (sigma * math.pi / 4)**2))


def check_contrast(log, state, output, sweep=False, scene=None, *, with_positions=False,
                   track=None, read_frames=None, disc=False, dim=False):
    """Match each candidate load to a preceding synthetic frame in the same half."""
    if dim:
        levels = [d["state"].get("light") for d in state["bus"]["devices"]
                  if d["kind"] == "xpp-imaging-statistics"]
        if not disc or levels != [125] or "XH1 dim zones=true scale=125" not in log.splitlines():
            raise ValueError("Unverified dim scene light")
    offset, length = {"1bc": (0x310, 80), "1c0": (0x2c70, 32), "1c8": (0x1568, 4)}[output]
    writes = {}
    pattern = (r"XH1 contrast tick=(\d+) reg=(0x[0-9a-f]+) addr=(0x[0-9a-f]+) "
               r"pos=(\d+) value=(\d+)")
    for match in re.finditer(pattern, log):
        tick, reg, addr, pos, value = (int(field, 0) for field in match.groups())
        half, start = divmod(addr - 0x3f480000, 0x3690)
        target = scene_target(tick, track, scene, sweep)
        expected = grating_score(pos - target, disc=disc, dim=dim)
        if scene == "flat" or (track == "occluded" and MOVE <= tick < VISIBLE):
            expected = 0
        if (reg != int(output, 16) or half not in (0, 1) or start != offset
                or not 2970000000 <= tick <= (3100000000 if track else 3020000000) or not 0 <= pos <= 2048
                or value != expected):
            raise ValueError("Unexpected synthetic contrast output")
        writes[tick] = (half, (value, pos) if with_positions else value)
    if not writes:
        raise ValueError("No synthetic contrast frames")
    samples = {}
    for tick, _, _, reg, half, start, size in stats_reads(log, state):
        if reg != int(output, 16) or tick < 2970000000:
            continue
        frame = max((t for t in writes if t <= tick and writes[t][0] == half), default=None)
        if frame is None or start + size > length:
            raise ValueError("Unmatched contrast read")
        samples[frame] = writes[frame][1]
        if read_frames is not None:
            score = samples[frame][0] if with_positions else samples[frame]
            read_frames.setdefault(frame, (tick, score))
    return list(samples.values())


def focus_windows(log, samples):
    """Match the guest's five contrast values to a unique run of sampled frames."""
    series = "XH1 series "
    field = r"(-?\d+(?:,-?\d+){4})"
    pattern = rf"{series}tick=\d+ pc=0x19f56e0 caller=0x19f58b8 y={field} x={field}"
    windows = []
    for line in log.splitlines():
        if not line.startswith(series) or " pc=0x19f56e0 " not in line:
            continue
        match = re.fullmatch(pattern, line)
        if not match:
            raise ValueError("Malformed guest focus series")
        contrast, guest = (tuple(map(int, group.split(","))) for group in match.groups())
        matches = [samples[i:i+5] for i in range(len(samples) - 4)
                   if tuple(y for y, _ in samples[i:i+5]) == contrast]
        if len(matches) != 1:
            raise ValueError("Expected one matching contrast window")
        windows.append((guest, tuple(x for _, x in matches[0])))
    if not windows:
        raise ValueError("Missing guest focus series")
    return windows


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


def check_continuous_callbacks(log):
    """Check callback pairs per drive. The store probe stops before S1 release."""
    groups = []
    pending = None
    for line in log.splitlines():
        if line.startswith("XH1 travel "):
            if pending is not None:
                raise ValueError("Incomplete callback before next drive")
            groups.append([])
        elif line.startswith("XH1 sample "):
            if not groups or pending is not None:
                raise ValueError("Unpaired continuous sample")
            pending = int(line.split("value=")[1])
            stage = 0
        elif line.startswith("XH1 callback "):
            if pending is None:
                raise ValueError("Unexpected continuous callback")
            pair = (f" pc=0x1a3de7c a=0 b={pending}",
                    f" pc=0x1a3de9c a={pending} b={len(groups[-1]) + 2}")
            if not line.endswith(pair[stage]):
                raise ValueError("Continuous position or index mismatch")
            stage += 1
            if stage == 2:
                groups[-1].append(pending)
                pending = None
    if pending is not None or not any(groups):
        raise ValueError("Missing continuous callbacks")
    return [group for group in groups if group]


def tracking_error(log, target):
    """Compare 30 rendered positions after the sweep to the final target."""
    positions = [(int(t), int(x)) for t, x in re.findall(
        r"^XH1 target tick=(\d+) position=(\d+)$", log, re.MULTILINE)]
    held = [(t, abs(x - target)) for t, x in positions if 2984000000 <= t < 3007800000]
    if [t for t, _ in held] != list(range(2984000000, 3007800000, 800000)):
        raise ValueError("Missing or reordered tracking frames")
    if positions[-1][0] <= 3007800000:
        raise ValueError("Missing post-release position")
    errors = [e for _, e in held]
    return dict(held_samples=len(errors), mean_absolute_error=round(sum(errors) / len(errors), 2),
                minimum_absolute_error=min(errors), release_error=errors[-1],
                final_error=abs(positions[-1][1] - target))


def check_selector(log, mode, tick):
    """Verify both guest input bytes and debounced scanner rows 83–85 at S1."""
    pins, stable = {
        "s": ("1, 0", "1,0,0"),
        "c": ("1, 1", "0,1,0"),
        "m": ("0, 1", "0,0,1"),
    }[mode]
    prefix = f"XH1 selector tick={tick} "
    rows = [line for line in log.splitlines() if line.startswith(prefix)]
    if rows != [f"{prefix}pins=[{pins}] stable={stable}"]:
        raise ValueError(f"Unverified focus selector {mode} at S1")


# X-H1 2.15 registration return, entry and post-receive message load.
PHASE_TASKS = {
    "main": (0x1ab3984, 0x1ab2e04, 0x1ab2e5c),
    "sub0": (0x1ab3bdc, 0x1ab3a98, 0x1ab3acc),
    "sub1": (0x1ab3c60, 0x1ab3ad8, 0x1ab3b0c),
    "2d": (0x1acdd48, 0x1acdbd8, 0x1acdc24),
}


def phase_activity(log):
    """Summarize guest execution only. A message ID does not establish phase data."""
    probes = {pc: (name, kind) for name, pcs in PHASE_TASKS.items()
              for kind, pc in zip(("registration", "entry", "message"), pcs)}
    events = {name: Counter() for name in PHASE_TASKS}
    for line in log.splitlines():
        if not line.startswith("XH1 phase "):
            continue
        match = re.fullmatch(r"XH1 phase tick=(\d+) core=\d+ pc=(0x[0-9a-f]+) value=(\d+)", line)
        if not match or int(match[2], 16) not in probes:
            raise ValueError("Unrecognized phase task trace")
        name, kind = probes[int(match[2], 16)]
        tick, value = int(match[1]), int(match[3])
        if kind == "message":
            if not events[name]["entry"] or value > 65535:
                raise ValueError("Invalid phase task message")
            kind = f"{'early' if tick < 2970000000 else 'late'}_{value:#x}"
        elif kind == "registration":
            kind = f"return_{value:#x}"
        events[name][kind] += 1
    for name, counts in events.items():
        if counts["entry"] != 1 or counts["return_0x0"] != 1:
            raise ValueError(f"Unverified phase task startup for {name}")
    return {name: dict(counts) for name, counts in events.items()}


def phase_dispatch(log):
    """Check the two indexed table loads in the X-H1 2.15 dispatcher."""
    tables = {0x192dc10: (0x1bdc7e8, []), 0x192dc1c: (0x1bdc640, [])}
    selected = Counter()
    for line in log.splitlines():
        if not line.startswith("XH1 table "):
            continue
        event = re.fullmatch(r"XH1 table tick=(\d+) pc=(0x[0-9a-f]+) addr=(0x[0-9a-f]+)", line)
        if not event:
            raise ValueError("Invalid dispatch trace")
        tick, pc, addr = (int(x, 0) for x in event.groups())
        if pc in tables:
            base, groups = tables[pc]
            group, offset = divmod(addr - base, 4)
            if offset or not 0 <= group < 42:
                raise ValueError("Invalid dispatch group")
            groups.append(group)
            if pc == 0x192dc1c and 2970000000 <= tick < RELEASE:
                selected[group] += 1
    (_, first), (_, second) = tables.values()
    if not first or first != second or not selected:
        raise ValueError("Missing or mismatched dispatch tables")
    return {"paired_reads": len(first), "during_hold": dict(sorted(selected.items())),
            "path_hits": sum(line.startswith("XH1 path ") for line in log.splitlines())}


def profile_intervals(log, cap=None):
    """Verify lookup and both executed comparisons for the index-zero disc trials."""
    expected = (0x1ac03c4, 0x1ac03dc, 0x1ac03e4, 0x1ac03f4, 0x1961e00)
    events = []
    setup = None
    byte = cap or 0
    for line in log.splitlines():
        if not line.startswith(("XH1 cap ", "XH1 interval ", "XH1 bound ")):
            continue
        if line.startswith("XH1 cap setup "):
            m = re.fullmatch(r"XH1 cap setup tick=(\d+) key=0x1a48d1 value=(\d+)", line)
            if not m or int(m[2]) != cap or setup is not None or events:
                raise ValueError("Unexpected virtual profile setup")
            setup = int(m[1])
            continue
        row = {k: int(v, 0) for k, v in (pair.split("=") for pair in line.split()[2:])}
        if not {"pc", "core", "tick"} <= row.keys():
            raise ValueError("Missing profile observation")
        if row["tick"] >= 2970000000 and (line.startswith("XH1 cap ") or row["pc"] in expected):
            if events and row["tick"] < events[-1]["tick"]:
                raise ValueError("Unordered profile observations")
            events.append(row)
    if not events or len(events) % 7 or (setup is None) != (cap is None):
        raise ValueError("Incomplete profile trace")
    results = Counter()
    for i in range(0, len(events), 7):
        group = events[i:i + 7]
        lookup, read, lower, limits, upper, result, caller = group
        try:
            pc = lookup["pc"]
            if (pc not in (0x1ac0254, 0x1ac02ac) or len({r["core"] for r in group}) != 1
                    or tuple(r["pc"] for r in group[1:]) != (pc + 4, *expected)):
                raise ValueError("Out-of-order profile observations")
            if (lookup["value"] != 0x1a48d1 or lookup["prior"] != (byte if i else 0)
                    or (not i and cap and lookup["tick"] != setup)
                    or read["prior"] != byte or read["value"] != byte):
                raise ValueError("Unexpected profile lookup or readback")
            limit = min(limits["r5"], limits["r6"])
            value = limits["r0"]
            if (lower["r0"] < lower["r7"] or limits["r5"] != 10 * byte
                    or upper["r5"] != limit or upper["r0"] != value
                    or result["r0"] != int(limit >= value) or caller["r0"] != result["r0"]):
                raise ValueError("Inconsistent profile comparison")
            results[limit, value] += 1
        except KeyError as exc:
            raise ValueError("Missing profile observation") from exc
    return dict(results)


def phase_routes(log):
    """Check the two X-H1 2.15 callers of 0x1961334 against the observed guest calls."""
    # Handler entry -> predicate return PC, group 27 LR, group 28 LR.
    handlers = {0x1945c38: (0x1945c58, 0x1945c6c, 0x1945c90),
                0x1945d3c: (0x1945d50, 0x1945d64, 0x1945d88)}
    checks = {0x1961340, 0x196134c, 0x1961358, 0x1961364, 0x1945c58, 0x1945d50}
    wrappers = {0x19336f0: 27, 0x193395c: 28}
    pending, routes = {}, Counter()
    for line in log.splitlines():
        if not line.startswith("XH1 gate "):
            continue
        m = re.fullmatch(r"XH1 gate tick=(\d+) core=(\d+) pc=(0x[0-9a-f]+) lr=(0x[0-9a-f]+) "
                         r"value=(\d+) flags=\[(\d+), (\d+), (\d+), (\d+)\]", line)
        if not m:
            raise ValueError("Malformed AF route observation")
        tick, core, pc, lr, value, *flags = (int(x, 0) for x in m.groups())
        if max(flags) > 255:
            raise ValueError("Invalid AF route byte")
        if pc in handlers:
            if core in pending:
                raise ValueError("Overlapping AF handlers")
            pending[core] = (tick, value, handlers[pc], None, [])
            continue
        if pc in wrappers and not any(lr in h[1:] for h in handlers.values()):
            continue  # Other callers can invoke either or both groups directly.
        if pc not in checks and pc not in wrappers and pc != 0x1961334:
            continue
        if core not in pending or tick < pending[core][0]:
            raise ValueError("Unpaired AF route observation")
        _, message, handler, snapshot, expected = pending[core]
        result_pc, lr27, lr28 = handler
        if pc == 0x1961334:
            if snapshot is not None or lr != result_pc:
                raise ValueError("Unexpected AF predicate caller")
            # Earlier setup in the handler can change D before this snapshot.
            a, b, c, d = flags
            expected.append((0x1961340, int(a == 0)))
            if a == 0:
                expected.append((0x196134c, b))
                if b != 1:
                    expected.append((0x1961358, int(c == 0)))
                    if c == 0:
                        expected.append((0x1961364, int(d == 1)))
            select27 = a != 0 or b == 1 or (c == 0 and d == 1)
            expected.append((result_pc, int(select27)))
            expected.append((0x19336f0 if select27 else 0x193395c, message))
            snapshot = flags
        elif flags != snapshot or not expected or expected.pop(0) != (pc, value):
            raise ValueError("AF route diverged from predicate or message")
        if pc in wrappers:
            group = wrappers[pc]
            if lr != (lr27 if group == 27 else lr28):
                raise ValueError("Wrong AF wrapper caller")
            routes[group] += 1
            del pending[core]
        else:
            pending[core] = (tick, message, handler, snapshot, expected)
    if pending:
        raise ValueError("Incomplete AF route trace")
    return dict(routes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-press", action="store_true", help="run the startup control")
    parser.add_argument("--registered-lens", action="store_true", help="try synthetic registration")
    parser.add_argument("--bis", action="store_true", help="test synthetic stabilizer handshake")
    parser.add_argument("--selector", choices=("s", "c", "m"), help="virtual focus switch at startup")
    parser.add_argument("--late", action="store_true", help="run 950M instructions with S1 scheduled at 55s")
    parser.add_argument("--feedback", choices=FEEDBACK,
                        help="change one synthetic lens reply after the second drive")
    parser.add_argument("--travel", choices=("near", "far", "frozen"),
                        help="model bounded synthetic travel and render a contrast target")
    parser.add_argument("--stats-reads", action="store_true", help="trace guest reads of statistics buffers around S1")
    parser.add_argument("--contrast", choices=("1bc", "1c0", "1c8"),
                        help="test one synthetic contrast output during the S1 window")
    parser.add_argument("--sweep", action="store_true",
                        help="move the virtual target through focus during the sampling window")
    parser.add_argument("--scan", action="store_true",
                        help="scan the virtual range and use the guest's final 0x56 destination")
    parser.add_argument("--sample", choices=("frame", "live"),
                        help="reply to 0x21 selector 0x10 with frame or instantaneous position")
    parser.add_argument("--phase-trace", action="store_true", help="observe phase AF task entries and message IDs")
    parser.add_argument("--disc", action="store_true", help="use FujiMod disc blur on the virtual grating")
    parser.add_argument("--dim", action="store_true", help="reduce simulated scene light and disc signal to 1/8")
    parser.add_argument("--profile-cap", type=int, choices=(16, 17),
                        help="test adjacent synthetic profile bytes at the AF range comparison")
    parser.add_argument("--track", choices=("fixed", "move", "reverse", "occluded",
                                            "delayed-fixed", "delayed-move", "delayed-reverse"),
                        help="hold S1 for 1200 ms. Delayed profiles shift motion and scoring by five frames")
    parser.add_argument("--scene", choices=("flat", "unreachable", "early", "late"),
                        help="choose a fixed grating distance or a flat scene with --scan")
    parser.add_argument("--virtual-limit", action="store_true",
                        help="test a 2048-unit calibration entry on the local scan fixture")
    parser.add_argument("--scan-limit", action="store_true",
                        help="supply the same 2048-unit upper limit to the virtual scan planner")
    parser.add_argument("--scan-factor", type=int, choices=(1, 2, 3), default=1,
                        help="multiply virtual 0x1200 travel and busy time only")
    parser.add_argument("--rescan-factor", type=int, choices=(1, 2, 4), default=1,
                        help="multiply only the virtual 0x1210 drive and busy interval during tracking")
    args = parser.parse_args()
    if args.phase_trace and not args.scan:
        parser.error("--phase-trace requires --scan")
    if args.dim and not args.disc:
        parser.error("--dim requires --disc")
    if args.profile_cap and not (args.phase_trace and args.disc and args.scan_limit and not args.no_press):
        parser.error("--profile-cap needs --phase-trace --disc --scan-limit with a half-press")
    if args.disc and (not args.scan or args.scene == "flat"):
        parser.error("--disc requires --scan and a textured target")
    if args.rescan_factor != 1 and not args.track:
        parser.error("--rescan-factor requires --track")
    if args.track and (args.selector != "c" or not args.scan_limit or args.sample != "frame"
                       or args.sweep or args.scene):
        parser.error("--track requires --selector c --scan-limit --sample frame without --sweep or --scene")
    if args.selector and args.no_press:
        parser.error("--selector needs a half-press to check the guest scanner")
    if args.scan_factor != 1 and not args.scan_limit:
        parser.error("--scan-factor requires --scan-limit")
    if args.scan_limit and not args.virtual_limit:
        parser.error("--scan-limit requires --virtual-limit")
    if args.virtual_limit and not args.scan:
        parser.error("--virtual-limit requires --scan")
    if args.scene and (not args.scan or args.sweep):
        parser.error("--scene requires --scan without --sweep")
    if (args.scan or args.sample) and args.contrast != "1c0":
        parser.error("--scan and --sample require --contrast 1c0")
    if args.sweep:
        args.stats_reads = True
    if args.contrast:
        args.stats_reads = True
    if args.stats_reads and not args.travel:
        parser.error("--stats-reads requires --travel")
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
    if args.phase_trace:
        env["XNE_XH1_PHASE_TRACE"] = "1"
    if args.disc:
        env["XNE_XH1_DISC"] = "1"
    if args.dim:
        env["XNE_XH1_DIM"] = "1"
    if args.profile_cap:
        env["XNE_XH1_PROFILE_CAP"] = str(args.profile_cap)
    if args.track:
        env["XNE_XH1_TRACK"] = args.track.removeprefix("delayed-")
        if track_delay(args.track):
            env["XNE_XH1_DELAY"] = "1"
        env["XNE_XH1_RESCAN_FACTOR"] = str(args.rescan_factor)
    if args.selector:
        env["XNE_XH1_SELECTOR"] = args.selector
    if args.virtual_limit:
        env["XNE_XH1_VIRTUAL_LIMIT"] = "1"
    if args.scan_limit:
        env["XNE_XH1_SCAN_LIMIT"] = "1"
        env["XNE_XH1_SCAN_FACTOR"] = str(args.scan_factor)
    if args.scene:
        env["XNE_XH1_SCENE"] = args.scene
    if args.scan:
        env["XNE_XH1_SCAN"] = "1"
    if args.sample:
        env["XNE_XH1_SAMPLE"] = args.sample
    if args.sweep:
        env["XNE_XH1_SWEEP"] = "1"
    if args.contrast:
        env["XNE_XH1_CONTRAST"] = args.contrast
    if args.stats_reads:
        env["XNE_XH1_STATS_READS"] = "1"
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
    print("Running X-H1 2.15 offline.", flush=True)
    output = subprocess.check_output([
        sys.executable, root / "tools/xh1_board_probe.py", target / "release/fujimod-emulator",
        "--candidate-callback", target / "debug/fujimod-decompress",
        "--update-flash", "--raw-sections", "--capture-frames", "--budget", "950000000" if args.late else "750000000",
        *(["--registered-lens"] if args.registered_lens else []),
        "--wall-seconds", "320" if args.track or args.disc or args.phase_trace else "240" if args.late else "180", "--trace-limit", "16384",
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
    if args.selector:
        try:
            check_selector(receipt["stderr"], args.selector, 2970000000 if args.late else 2835000000)
        except ValueError as error:
            raise SystemExit(str(error)) from error
        print("Verified guest selector at S1:", args.selector)
    if args.feedback:
        try:
            print("Verified synthetic replies:", check_feedback(receipt["stderr"], args.feedback))
        except ValueError as error:
            raise SystemExit(str(error)) from error
    if args.phase_trace:
        if args.profile_cap or "XH1 cap " in receipt["stderr"]:
            print("Profile comparisons (upper, input):", profile_intervals(receipt["stderr"], args.profile_cap))
        print("Phase task observations:", phase_activity(receipt["stderr"]))
        if args.track and "XH1 table " in receipt["stderr"]:
            print("AF dispatch:", phase_dispatch(receipt["stderr"]))
        if "XH1 gate " in receipt["stderr"] or "XH1 set " in receipt["stderr"]:
            print("AF groups selected by predicate:", phase_routes(receipt["stderr"]))
    if args.disc:
        print("Disc observations and negative amplitudes:",
              check_disc(receipt["stderr"], args.track, args.scene, args.sweep, dim=args.dim))
        check_disc_frame(folder / "latest-bank0.png", receipt["stderr"], args.track, args.scene,
                         args.sweep, dim=args.dim)
    manual = args.selector == "m"
    continuous = args.selector == "c"
    if args.travel:
        try:
            counts = check_travel(receipt["stderr"], args.travel, args.no_press, args.scan, args.sample,
                                  absolute=args.scan_limit, scan_factor=args.scan_factor, manual=manual,
                                  rescan_factor=args.rescan_factor)
            print("Verified drives, replies and targets:", counts)
            if not args.track and args.selector and args.scan and args.scene != "flat":
                target = {"early": 640, "late": 1408, "unreachable": 2816}.get(
                    args.scene, 1792 if args.sweep else 1024)
                print("Virtual position errors:", tracking_error(receipt["stderr"], target))
            if args.sample and not args.no_press and "XH1 transfer " in receipt["stderr"]:
                log = receipt["stderr"]
                if manual:
                    # MF polls before any virtual position has been staged.
                    log = log[log.index("XH1 travel "):]
                print("Position transfer delays in ticks:", check_transfers(log))
            if args.sample and "XH1 callback " in receipt["stderr"]:
                if continuous:
                    print("Verified AF-C callbacks by drive:", check_continuous_callbacks(receipt["stderr"]))
                else:
                    print("Verified guest position history:", check_position_history(receipt["stderr"]))
            if args.virtual_limit and not args.no_press:
                print("Verified guest calibration reads:", check_virtual_limit(receipt["stderr"]))
            if args.scan_limit and not args.no_press and not manual:
                print("Verified guest scan bounds:", check_scan_limit(receipt["stderr"], continuous))
            if args.scan and not (manual or continuous) and ("XH1 range " in receipt["stderr"] or (args.virtual_limit and not args.no_press)):
                print("Guest status, candidate, upper, lower, selected:",
                      check_selection(receipt["stderr"], virtual_limit=args.virtual_limit))
        except ValueError as error:
            raise SystemExit(str(error)) from error
    if args.stats_reads:
        counts = Counter(hex(row[3]) for row in stats_reads(receipt["stderr"], state)
                         if row[0] >= 2970000000)
        if not counts and not manual:
            raise SystemExit("No statistics reads captured during the S1 window")
        print("Statistics reads by output:", dict(sorted(counts.items())))
    if args.contrast:
        reads = {}
        samples = check_contrast(receipt["stderr"], state, args.contrast, args.sweep, args.scene,
                                 with_positions=True, track=args.track, read_frames=reads,
                                 disc=args.disc, dim=args.dim)
        if args.track:
            if __package__:
                from .observe_xh1_focus import checked_peak, contrast_peak, rescan_observations
            else:
                from observe_xh1_focus import checked_peak, contrast_peak, rescan_observations
            for at, guest, points, later in rescan_observations(receipt["stderr"], reads, FRAME):
                print(f"Rescan at {at}, guest {guest}, observer {contrast_peak(points)}, "
                      f"checked {checked_peak(points, later)}, target {track_target(args.track, at)}")
        if not args.no_press and not manual and not samples:
            raise SystemExit("No reads of the contrast candidate")
        print("Synthetic contrast at sampled frames:", [value for value, _ in samples])
        if not (manual or continuous) and "XH1 series " in receipt["stderr"]:
            for (guest, virtual), count in Counter(focus_windows(receipt["stderr"], samples)).items():
                print(f"{count} focus windows, guest {guest}, virtual {virtual}")
                if guest != virtual:
                    print("Position mismatch at the focus calculation")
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
    if args.scan_limit:
        if __package__:
            from .check_xh1_lock import scan_contrast
        else:
            from check_xh1_lock import scan_contrast
        green, peak, held, last = scan_contrast(folder)
        print(f"Green frames {green}, central contrast peak {peak}, minimum on green {held}, final {last}")
        if green and peak:
            print(f"Minimum indicated contrast relative to replay peak {held / peak:.1%}")
    print(f"Last frame: {frame}")
    if args.track:
        try:
            print("AF-C tracking:", measure_tracking(receipt["stderr"], args.track))
        except ValueError as error:
            raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
