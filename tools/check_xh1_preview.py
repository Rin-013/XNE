"""Check synthetic display timing against the two archived moving AF-C decisions."""
import re
from typing import NamedTuple

from .check_xh1_contrast_age import EVIDENCE, observations, retreat, summary
from .xh1_live_view import FRAME


class Preview(NamedTuple):
    captured: int
    displayed: int
    position: int
    contrast: int


def previews(lines):
    """Match bank 0 scanout to the last completed draw in its video buffer.

    Require a single ordered trace. Never infer age from a PNG or sequence ID.
    Re-scanning the same draw cannot refresh it. Different draws may be identical.
    """
    slots = {}
    now = sequence = last_capture = -1
    previous = None
    for line in lines:
        if not line.startswith("XNE "):
            continue
        event = re.fullmatch(r"XNE (render|display) (\d+) (\d+) (\d+) ([0-9a-f]{16}|-)", line.strip())
        if not event:
            raise ValueError("Malformed preview event")
        tick, slot, value = map(int, event.group(2, 3, 4))
        period = event[5]
        if tick < now:
            raise ValueError("Reordered preview trace")
        now = tick
        if event[1] == "render":
            if value > 2048 or period == "-" or (slot in slots and slots[slot][0] == tick):
                raise ValueError("Invalid or ambiguous grating render")
            slots[slot] = tick, value, period
            continue
        if slot not in slots or period == "-" or slots[slot][2] != period:
            raise ValueError("Missing render or obscured grating")
        captured, position, _ = slots[slot]
        if value < sequence or (value == sequence and period != previous):
            raise ValueError("Inconsistent display sequence")
        sequence, previous = value, period
        if captured <= last_capture:
            continue
        last_capture = captured
        gray = bytes.fromhex(period)
        yield Preview(captured, tick, position, max(gray) - min(gray))


def control(model):
    """One stationary endpoint, nine steps of a simulated retreat."""
    with (EVIDENCE / f"xh1-af-preview-{model}.txt").open() as events:
        frames = list(previews(events))
    if len(frames) != 9 or any(
            p.position != 2048 or p.captured != 3016000000 + i * FRAME
            or p.displayed - p.captured != 100000 for i, p in enumerate(frames)):
        raise ValueError("Incomplete synthetic preview control")
    return frames


def replay(scan, frames, delay, *, extra_lag=0):
    """Shift the synthetic retreat onset only. Never create or redate an estimate."""
    if extra_lag < 0:
        raise ValueError("Negative delivery delay")
    guest, target, original, filtered = retreat(*scan, delay)
    _, frame, decision, output = scan
    shift = frame + delay * FRAME - frames[0].captured
    baseline = frames[0].contrast
    for p in frames:
        if p.displayed + shift + extra_lag >= decision:
            break
        if p.captured + shift <= output[0]:
            continue
        if p.position != output[1] or not baseline or (
                10 * abs(p.contrast - baseline) > max(p.contrast, baseline)):
            filtered = None
            break
    return guest, target, original, filtered


if __name__ == "__main__":
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        frames = control(model)
        print(model, "contrast", [p.contrast for p in frames])
        for lag in (0, FRAME, 2 * FRAME):
            results = [replay(scan, frames, i, extra_lag=lag) for i in range(9)]
            kept, worse, error = summary(results, 3)
            print(f"  lag {lag + 100000} ticks, vetoed {9-kept}/9, worse {worse}, mean error {error:.2f}")
