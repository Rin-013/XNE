"""Compare silent transport loss with an explicit missing-pair notification."""
import argparse
import csv
from pathlib import Path
import sys

from tools.check_xh1_integration import (PROFILES, TIMES, archived, correlated, drives,
                                         metrics, moving_scores, read_pair, run, samples, scenes)
from tools.integer_pursuit import IntegerPursuit, UNIT


def replay(texture, seed, profile, initial, short, long, missing, *, silent):
    tracker = IntegerPursuit()
    replies = []

    def receive(frame, pose, position, duration, pair):
        if silent and pair is None:
            delta, used = 0, 0
        else:
            delta, used = tracker(frame, pose, position, duration, pair)
        replies.append((frame, pose, round(position*UNIT), duration, used, round(delta*UNIT)))
        return delta, used

    rows, steps = run(texture, seed, profile, initial, "temporal", gain=.125,
                      missing=missing, sample=short, weak="six", longer=long,
                      anchor=True, controller=receive)
    return replies, rows, steps


def report(start, renders, output):
    import numpy as np

    noise = read_pair(renders) if renders else correlated(start+200)
    noise *= 3/noise.std()
    initial = {p: dict(archived(drives(p), {}))[TIMES.start] for p in PROFILES}
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow("seed contrast profile drop silent mismatch moves turns wrong hidden sharp held "
                    "misses mae last first_three moving_error moving_hold".split())
    differences = 0
    for seed, contrast, image in scenes(start, None):
        texture = np.asarray(image, float)
        short, long = (samples(bank, seed+100, False) for bank in (noise, noise*.5))
        for profile in PROFILES:
            for missing in (None, 0, 1, 2, 3):
                args = texture, seed+100, profile, initial[profile], short, long, missing
                explicit = replay(*args, silent=False)
                for silent in (False, True):
                    trial = replay(*args, silent=True) if silent else explicit
                    changed = trial != explicit
                    differences += changed
                    _, rows, steps = trial
                    writer.writerow((seed, contrast, profile, missing, int(silent), int(changed),
                                     *metrics(rows, steps, profile), *moving_scores(rows, profile)))
    if differences:
        raise ValueError(f"{differences} silent runs differed from explicit loss")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=454000)
    parser.add_argument("--renders", type=Path, nargs=2)
    args = parser.parse_args()
    report(args.seed, args.renders, sys.stdout)
