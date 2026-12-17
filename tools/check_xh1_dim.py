"""Low-light host replay with independent outbound and return scores. No device I/O."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_pursuit import (DENOISE, FRAME, LAG, MOVE, PROFILES, RETURN, TIMES, VISIBLE,
                                digitize, follow, generated, run, summary, textures, track_target)
from .check_xh1_sequence import drives, render as archived

METHODS = ("settled", *DENOISE)


def leg(rows, profile, start):
    errors = [abs(x-track_target(profile, t)) for t, x in rows if start < t <= start+8*FRAME]
    if len(errors) != 8:
        raise ValueError("Incomplete motion leg")
    return sum(e <= 32 for e in errors), int(any(max(errors[i:i+3]) <= 32 for i in range(6)))


def metrics(rows, steps, profile):
    _, _, misses, mae, turns, last, _, first = summary(rows, profile)
    # Move and reverse share the outbound samples. Score each direction once.
    sharp, held = (leg(rows, profile, MOVE) if profile == "move" else
                   leg(rows, profile, RETURN) if profile == "reverse" else ("", ""))
    hidden = wrong = 0
    for step in steps:
        captured = TIMES[round(step.start-LAG)]
        if profile == "occluded" and MOVE < captured <= VISIBLE:
            hidden += 1
        launch = TIMES.start+round(step.start*FRAME)
        wrong += step.delta*(track_target(profile, launch)-step.origin) <= 0
    return (len(steps), turns, wrong, hidden, sharp, held, misses, mae, last, first)


def columns(seed, method):
    """Blank stationary scene with a persistent, shifted readout pattern."""
    import numpy as np

    offsets = np.random.default_rng(seed).normal(0, 3, 64)
    shift = 2 if seed % 2 else -2
    bias = np.stack([offsets, np.roll(offsets, shift)])
    views = np.broadcast_to(16+bias[:, None, :], (2, 48, 64))
    return follow(1022, method, lambda frame, _: digitize(views, seed, frame))


def report(folder, validation, output):
    import numpy as np

    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("sample", "patch", "seed", "profile", "method", "moves", "turns", "wrong",
                     "hidden", "sharp", "held", "misses", "mae", "last_error", "first_three_ticks"))
    patches = list(textures(folder) if folder else generated(261000 if validation else 260100))
    for profile in PROFILES:
        initial = dict(archived(drives(profile), {}))[TIMES.start]
        for index, (sample, pair) in enumerate(patches):
            for part, image in enumerate(pair):
                patch = 2*index+part
                seed = 259000+patch if folder else (261100 if validation else 260200)+index
                texture = np.asarray(image.convert("L"), dtype=float)
                for method in METHODS:
                    rows, steps = run(texture, seed, profile, initial, method, gain=.125,
                                      missing=seed%4 if validation else None)
                    writer.writerow((sample, patch, seed, profile, method, *metrics(rows, steps, profile)))
    if validation:
        for seed in range(261200, 261232):
            for method in METHODS:
                rows, steps = columns(seed, method)
                writer.writerow(("blank", "", seed, "columns", method, *metrics(rows, steps, "fixed")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--public", type=Path, help="directory of the two public X-H1 RAFs")
    inputs.add_argument("--validation", action="store_true", help="new textures with losses, then column noise")
    args = parser.parse_args()
    report(args.public, args.validation, sys.stdout)
