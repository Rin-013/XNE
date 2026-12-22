"""Observation-only focus hints before archived AF-C rescans. No device or guest I/O."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_integration import correlated, read_pair, samples, scenes
from .check_xh1_pursuit import DISC, TIMES, render
from .check_xh1_response import events
from .integer_pursuit import IntegerPursuit, UNIT, near_focus
from .xh1_live_view import FRAME, track_target


def level(delta, used, fine):
    """A zero correction can also mean waiting for a second reading."""
    if used != 1 or delta:
        return 0
    if fine is None or abs(fine) > 32:
        return 1
    return 3 if abs(fine) <= 16 else 2


def observe(position, earlier, latest):
    """Two half-period pairs at one confirmed pose. No scene labels or timing hints."""
    tracker = IntegerPursuit()
    readings = []
    for sequence, data in enumerate((earlier, latest), 1):
        delta, used = tracker.observe(sequence, 1, position*UNIT, 4, data)
        readings.append(level(delta, used, tracker.fine(data)))
    first, last = near_focus(earlier), near_focus(latest)
    repeated = first is not None and last is not None
    if repeated != (readings == [3, 3]):
        raise ValueError("Stateless check disagrees with two confirmed readings")
    return readings[1] + int(repeated) + int(repeated and abs(first-last) <= 8)


def timely(frame, reply, mode, delay):
    """The earliest exposure must follow confirmation. A tie misses mode."""
    return reply < frame-3*FRAME//2 and delay >= 0 and frame+delay < mode


def windows(validation=False):
    """The archive supplies positions and timing. Only the renderer sees the target."""
    archive = list(events())
    for index, (profile, row) in enumerate(archive):
        tick, origin = row["frame"], row["position"]
        if not timely(tick, row["reply"], row["mode"], 0):
            raise ValueError("Unconfirmed or late exposure")
        # Eight midpoint samples per trailing half-period exposure.
        views = tuple(tuple(track_target(profile, t-(2*k+1)*FRAME//32)-origin
                            for k in range(8)) for t in (tick-FRAME, tick))
        error = track_target(profile, row["mode"])-origin
        delays = tuple((d, timely(tick, row["reply"], row["mode"], d))
                       for d in (FRAME//8, FRAME//5))
        yield f"{index:02d}_{profile}", TIMES.index(tick), origin, views, error, delays

    # Controls have no guest deadline. Reuse the same noise for opposite signs.
    for i, size in enumerate((32, 33, 48, 64), 1):
        for error in (-size, size):
            yield f"static{error:+}", 2*i, 1024, ((error,), (error,)), error, ((0, True),)
    for error in (-48, 48):
        yield f"jump{error:+}", 10, 1024, ((0,), (error,)), error, ((0, True),)
    yield "blank", 12, 1024, ((), ()), None, ((0, True),)
    if validation:
        # Counterfactual departures with the first recorded mode deadline.
        row = archive[0][1]
        gap = row["mode"]-row["frame"]
        timing = ((FRAME//8, timely(row["frame"], row["reply"], row["mode"], FRAME//8)),)
        for sign in (-1, 1):
            for i, speed in enumerate((56, 64)):
                # Motion begins at the start of the final exposure.
                last = tuple(sign*(speed*(2*k+1)//32) for k in range(8))
                error = sign*(speed*(gap+FRAME//2)//FRAME)
                yield f"depart{sign*speed:+}", 14+2*i, row["position"], ((0,), last), error, timing
            # Identical exposures. Only the second target moves after capture.
            offset = sign*22
            views = ((offset,), (offset,))
            yield f"still{offset:+}", 18, row["position"], views, offset, timing
            error = offset+sign*(64*gap//FRAME)
            yield f"late{offset:+}", 18, row["position"], views, error, timing


def report(bank, start, public, output, *, validation=False):
    import numpy as np

    bank = bank*(1.5/bank.std())
    cases = list(windows(validation))
    totals = {}
    for seed, _, image in scenes(start, public):
        texture = np.asarray(image, float)
        sample = samples(bank, seed+100, False)
        cache = {(): np.full((2, 48, 64), 128.)}
        for name, frame, position, views, error, deadlines in cases:
            for offsets in views:
                if offsets not in cache:
                    cache[offsets] = render(texture, offsets, scale=DISC)
            for gain in (1., .125):
                pair = [sample(cache[v], seed, i, gain).tobytes()
                        for v, i in zip(views, (frame-1, frame))]
                result = observe(position, *pair)
                for delay, on_time in deadlines:
                    key = (name, error, gain, delay)
                    counts = totals.setdefault(key, [0]*7)
                    counts[0] += 1
                    counts[1] += int(not on_time)
                    if on_time:
                        for j in range(result):
                            counts[j+2] += 1
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("case", "error", "gain", "delay", "trials", "late",
                     "zero", "gradient", "margin", "repeat", "stable"))
    for key, counts in totals.items():
        writer.writerow((*key, *counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--public", type=Path, help="two verified public RAF previews")
    inputs.add_argument("--renders", type=Path, nargs=2, help="two local XNE TIFFs for noise")
    runs = parser.add_mutually_exclusive_group()
    runs.add_argument("--motion", action="store_true", help="exploratory motion controls")
    runs.add_argument("--validation", action="store_true", help="repeat motion controls on new seeds")
    args = parser.parse_args()
    start = 386000 if args.renders else 385000 if args.public else 384000
    start += 6000 if args.validation else 3000 if args.motion else 0
    noise = read_pair(args.renders) if args.renders else correlated(start+200)
    report(noise, start, args.public, sys.stdout, validation=args.motion or args.validation)
