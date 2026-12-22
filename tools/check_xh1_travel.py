"""Score synthetic lens motion at fixed render times. No camera or firmware I/O."""
import argparse
import csv
import sys
from math import ceil
from statistics import mean

from .check_xh1_path import FRAME, MODES, batches, load_predictor, methods, path
from .xh1_travel import NOMINAL, PROFILES, UPPER, plan

MOTIONS = (*MODES, "random_stop", "random_reverse")
OPTIONS = ("arrival", "lead", "rate32", "rate64", "compensated")


def simulate(first, second, offset, profile, option):
    """Return rendered positions, travel, direction change and late approach."""
    limit = {"arrival": 0, "lead": 0, "rate32": 32, "rate64": 64, "compensated": 64}[option]
    if option == "lead":
        first = second
    if profile is None:
        positions = tuple(path(first, second, offset+i*FRAME, limit) for i in range(3))
        movement = min(limit, max(-limit, second-first)) * (2 + offset/FRAME)
        end = min(UPPER, max(0, first + movement))
        return positions, UPPER - first + abs(end-first), end > first, False

    motion = plan(first, second, profile, limit, compensate=option == "compensated")
    start = NOMINAL + offset/FRAME
    positions = tuple(round(motion.sample(start+i)[0]) for i in range(3))
    reversed_drive = motion.velocity > 0 and start+2 > motion.restart
    return positions, motion.travel(start+2), reversed_drive, start < motion.duration


def scores(cases, method, profile, option):
    held, errors, distances = [], [], []
    reversals = late = missing = 0
    for (a, b), guest, offset, frames in cases:
        first, second = a[method], b[method]
        if first is None or second is None:
            first = second = guest
            missing += 1
        positions, distance, reverse, unfinished = simulate(first, second, offset, profile, option)
        delta = [abs(p-t) for p, t in zip(positions, frames, strict=True)]
        held.append(max(delta) <= 32)
        errors.extend(delta)
        distances.append(distance)
        reversals += reverse
        late += unfinished
    p95 = sorted(errors)[ceil(.95*len(errors))-1]
    return held, (round(mean(errors), 2), round(p95, 2), round(mean(distances), 2),
                  reversals, late, missing)


def report(seeds, output, fixed=None):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["light", "motion", "method", "profile", "path", "n", "held", "gained",
                     "lost", "frame_mae", "p95", "travel", "reversals", "unfinished", "abstained"])
    for light, mode, cases in batches(seeds, fixed, MOTIONS):
        for method in methods(fixed):
            for name, profile in {"ideal": None, **PROFILES}.items():
                for option in OPTIONS[:-1] if profile is None else OPTIONS:
                    held, metrics = scores(cases, method, profile, option)
                    if option == "arrival":
                        baseline = held
                    gained = sum(ok and not old for ok, old in zip(held, baseline))
                    lost = sum(old and not ok for ok, old in zip(held, baseline))
                    writer.writerow([light, mode, method, name, option, len(cases), sum(held),
                                     gained, lost, *metrics])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--model", help="include fixed FocusNet from a local checkpoint")
    args = parser.parse_args()
    seeds = range(91000, 91250) if args.validation else range(90000, 90050)
    report(seeds, sys.stdout, load_predictor(args.model))
