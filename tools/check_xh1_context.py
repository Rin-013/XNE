"""Check whether pixels outside a selected detail help reject a virtual replacement."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_pursuit import DISC, estimate
from .check_xh1_subject import COVERS, INITIAL, RotationSelection, Selection, metrics, scenes, trial


def strips(pair):
    """Normalized 4 by 4 block averages above and below the initial selection."""
    import numpy as np
    edges = np.stack((pair[:, :24], pair[:, -24:]))
    blocks = edges.reshape(2, 2, 6, 4, 16, 4).mean(axis=(1, 3, 5)).reshape(2, -1)
    blocks -= blocks.mean(axis=1, keepdims=True)
    return blocks / np.maximum(np.linalg.norm(blocks, axis=1, keepdims=True), 1e-9)


class Surround(Selection):
    """Require one surrounding strip to match before updating the tracker."""
    def __init__(self, *, refresh=False):
        super().__init__()
        self.reference = None
        self.refresh = refresh

    def locate(self, frame, pair, *, preview_only=False):
        if pair is None:
            return None
        observed = strips(pair)
        if frame and (self.reference is None or
                      (observed*self.reference).sum(axis=1).max() < .65):
            return None
        y = super().locate(frame, pair, preview_only=preview_only)
        if y is not None and not preview_only and (not frame or self.refresh):
            self.reference = observed
        return y


class Background(Selection):
    """Veto abrupt returns to the original surrounding depth."""
    def __init__(self, *, after_gap=False, retry=False):
        super().__init__()
        self.after_gap = after_gap or retry
        self.retry = retry
        self.background = self.last = self.rejected = None

    def locate(self, frame, pair, *, preview_only=False):
        if frame == 0 and pair is not None and not preview_only:
            import numpy as np
            outer = np.concatenate((pair[:, :24], pair[:, -24:]), axis=1)
            for pool in (False, True):
                error = estimate(outer, DISC, refine=True, center=True, pool=pool)
                if error is not None:
                    self.background = INITIAL+error
                    break
        return super().locate(frame, pair, preview_only=preview_only)

    def accept(self, frame, depth):
        if self.last is not None and self.background is not None:
            when, previous = self.last
            age = frame-when
            if age <= 0:
                raise ValueError("Expected a fresh depth observation")
            limit = 96 if self.after_gap and age > 3 else 32+64*min(age, 3)
            if abs(depth-previous) > limit and abs(depth-self.background) <= 64:
                # A string of rejected readings cannot extend the deadline.
                if self.rejected is None:
                    self.rejected = frame
                if not self.retry or frame-self.rejected < 3:
                    return False
        self.rejected = None
        self.last = frame, depth
        return True


def inputs(folder, holdout):
    if holdout:
        from .check_xh1_moving import stops
        source = stops(263800, (40, -48, 56, -64, -40, 48, -56, 64))
    else:
        source = scenes(folder, False, False)
    for seed, light, base, speed, subject, other, gain, sign in source:
        if base != "stop":
            continue
        for case in ("stop", "pan", "twin", "late_twin", "band", "cover", "cross", "masked",
                     "arrival", "late_band", "through", "short_band", "long_band"):
            crossing = case in ("cross", "masked", "arrival", "through")
            duration = 4 if case in ("cross", "arrival") else 6
            yield (seed, light, case, -40 if crossing else speed, duration,
                   subject, other, gain, sign)


class RotatingBackgroundCheck(Background):
    rotate = True


def report(output, *, folder=None, holdout=False, rotate=False):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("seed", "light", "case", "speed", "method", "moves", "turns", "hidden_moves",
                     "other_frames", "sharp", "misses", "recovery", "finish", "clean", "last"))
    for seed, light, case, speed, duration, subject, other, gain, sign in inputs(folder, holdout):
        methods = {"outer": Surround, "recent": lambda: Surround(refresh=True),
                   "plane": Background, "gap": lambda: Background(after_gap=True),
                   "retry": lambda: Background(retry=True)}
        if rotate:
            methods = {"rotate": RotationSelection, "plane": RotatingBackgroundCheck,
                       "gap": lambda: RotatingBackgroundCheck(after_gap=True)}
        runs = trial(case, subject, other, seed, gain, sign=sign, loss=holdout,
                     speed=speed, duration=duration, selectors=methods, spin=4*sign if rotate else 0)
        for method, rows, steps, loc in runs:
            scores = metrics(case, rows, steps, loc, sign, speed, duration)
            (_, _, _, moves, turns, _, triggered, near, sharp, misses, recovery, finish, last) = scores
            clean = ""
            if case in COVERS:
                clean = int(not triggered and recovery is not None and finish)
            writer.writerow((seed, light, case, speed, method, moves, turns, triggered, near, sharp,
                             misses, recovery, finish, clean, last))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs_group = parser.add_mutually_exclusive_group()
    inputs_group.add_argument("--public", type=Path)
    inputs_group.add_argument("--holdout", action="store_true")
    parser.add_argument("--rotate", action="store_true", help="test depth checks with rotating details")
    args = parser.parse_args()
    report(sys.stdout, folder=args.public, holdout=args.holdout, rotate=args.rotate)
