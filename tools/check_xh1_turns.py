"""Compare virtual lens reversal rules on paired simulated views."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_moving import stops
from .check_xh1_pursuit import PAUSE_RULES
from .check_xh1_subject import metrics, scenes, target, trial


def schedules(folder, holdout):
    if folder:
        for scene in scenes(folder, False, False):
            yield scene, 6, None
    elif holdout:
        # Change texture, duration, speed and direction. Sweep loss independently
        # without changing pixel noise, direction or the selected detail.
        for start, sign in ((263400, 1), (263600, -1)):
            speeds = tuple(sign*v for v in (36, -44, 52, -60, -36, 44, -52, 60))
            for scene in stops(start, speeds):
                i = scene[0] - (start+100)
                duration = (4, 6, 8, 10)[(i//2 + 2*(i%2) + (sign < 0)) % 4]
                for phase in (None, 0, 1, 2, 3):
                    yield scene, duration, phase
    else:
        for scene in stops(263200, (32, -40, 56, -64, -32, 40, -56, 64)):
            for duration in (3, 5, 7, 9):
                for phase in (None, scene[0] % 4):
                    yield scene, duration, phase


def report(output, *, folder=None, holdout=False):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("seed", "light", "case", "duration", "loss", "method", "moves", "turns",
                     "sharp", "misses", "finish", "speed", "wrong", "recovery", "last",
                     "phase", "hidden_moves", "other_frames", "near_turns"))
    for scene, duration, phase in schedules(folder, holdout):
        seed, light, case, speed, subject, other, gain, sign = scene
        runs = trial(case, subject, other, seed, gain, sign=sign, loss_phase=phase, speed=speed,
                     duration=duration, moving=dict.fromkeys(PAUSE_RULES))
        for method, rows, steps, locations in runs:
            scores = metrics(case, rows, steps, locations, sign, speed, duration)
            (_, _, _, moves, turns, wrong, hidden, other_frames, sharp, misses,
             recovery, finish, last) = scores
            # Score against the true depth only after the trial.
            near = sum(a.delta*b.delta < 0 and
                       abs(target(case, b.start, speed, duration)-b.origin) <= 32
                       for a, b in zip(steps, steps[1:]))
            writer.writerow((seed, light, case, duration, phase is not None, method, moves, turns,
                             sharp, misses, finish, speed, wrong, recovery, last, phase,
                             hidden, other_frames, near))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--public", type=Path)
    inputs.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    report(sys.stdout, folder=args.public, holdout=args.holdout)
