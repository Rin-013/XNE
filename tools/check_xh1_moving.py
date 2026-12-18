"""Test an optional moving exposure during a forecast in the host lens model."""
import argparse
import csv
from dataclasses import dataclass, field, replace
from math import ceil, isfinite, sqrt
from pathlib import Path
from statistics import mean
import sys

from .check_xh1_probe import exposure
from .check_xh1_pursuit import DISC, estimate, generated
from .check_xh1_subject import hidden, metrics, scenes, target, trial
from .xh1_loop import PROFILE, Step

METHODS = ("short", "always", "feedback", "repeat_short", "repeat")


@dataclass(frozen=True)
class Extension(Step):
    """Reaccelerate from the actual braking state, then brake to the original goal."""
    first: Step = field(kw_only=True)

    @property
    def decision(self):
        return self.start+1

    @property
    def peak(self):
        x, v = self.first.sample(self.decision)
        return sqrt(PROFILE.acceleration*abs(self.origin+self.delta-x)+v*v/2)

    @property
    def ready(self):
        _, v = self.first.sample(self.decision)
        return self.decision+(2*self.peak-abs(v))/PROFILE.acceleration+PROFILE.pause

    def __post_init__(self):
        super().__post_init__()
        if (self.first.origin != self.origin or self.first.start != self.start
                or not 0 < self.first.delta/self.delta < 1
                or not .5 < self.first.ramp < 1 or self.peak > PROFILE.speed):
            raise ValueError("Expected a shorter move still braking at the decision")

    def sample(self, time):
        if not isfinite(time):
            raise ValueError("Invalid sample time")
        if time <= self.decision:
            return self.first.sample(time)
        x, v = self.first.sample(self.decision)
        a = PROFILE.acceleration if self.delta > 0 else -PROFILE.acceleration
        elapsed = time-self.decision
        if elapsed < (self.peak-abs(v))/PROFILE.acceleration:
            return x+v*elapsed+.5*a*elapsed**2, v+a*elapsed
        left = max(0., self.ready-PROFILE.pause-time)
        return self.origin+self.delta-.5*a*left**2, a*left


class Moving:
    def __init__(self, method):
        if method not in METHODS:
            raise ValueError("Unknown moving exposure rule")
        self.method = method
        self.pending = None
        self.previous = None
        self.shortened = self.eligible = self.measured = 0

    def launch(self, direct, forecast):
        self.pending = None
        previous, self.previous = self.previous, direct
        if self.method in ("repeat", "repeat_short"):
            # Keep the first intercept and every fresh change in direction.
            if (previous is None or int(direct.start)-int(previous.start) > 4
                    or previous.delta*direct.delta <= 0):
                return forecast
        if abs(forecast.delta) <= abs(direct.delta)+32:
            return forecast
        self.shortened += 1
        first = replace(direct, delta=direct.delta+(32 if direct.delta > 0 else -32))
        if first.ramp > .5:
            self.pending = forecast
        return first

    def update(self, first, frame, read):
        forecast, self.pending = self.pending, None
        if forecast is None or forecast.start != first.start or frame != int(first.start)+1:
            return first
        self.eligible += 1
        if self.method in ("short", "repeat_short"):
            return first
        if self.method in ("feedback", "repeat"):
            samples = exposure(frame, .125, None, first)
            pair = read(frame, samples, preview_only=True)
            error = estimate(pair, DISC, refine=True, center=True)
            if error is None:
                error = estimate(pair, DISC, refine=True, center=True, pool=True)
            if error is None:
                return first
            self.measured += 1
            observed = mean(x for _, x in samples)+error
            if (observed-first.origin-first.delta)*first.delta <= 0:
                return first
        return Extension(forecast.start, forecast.origin, forecast.delta, first=first)


def evaluate(case, images, seed, gain, sign, loss, speed, duration=6):
    moving = {name: Moving(name) for name in METHODS}
    for method, rows, steps, locations in trial(case, *images, seed, gain, sign=sign, loss=loss,
                                                speed=speed, moving=moving, duration=duration):
        rule = moving.get(method)
        events = (rule.shortened, rule.eligible, rule.measured) if rule else (0, 0, 0)
        extensions = [s for s in steps if isinstance(s, Extension)]
        late = sum(ceil(s.ready+.125) > ceil(s.start+2*s.ramp+PROFILE.pause+.125) for s in extensions)
        covered = sum(hidden(case, int(s.start)+1) for s in extensions)
        # Include actual endpoints between sampled frames when scoring overshoot.
        excess = ""
        if case in ("stop", "alone", "turn"):
            stops = [s.origin+s.delta for s in steps if s.ready-PROFILE.pause >= 4+duration]
            stops.append(rows[4+duration][1])
            peak = target(case, 4+duration, speed, duration)
            excess = round(max([0]+[(x-peak)*(1 if speed > 0 else -1) for x in stops]), 4)
        yield (method, *events, len(extensions), late, covered, excess,
               *metrics(case, rows, steps, locations, sign, speed, duration))


def stops(start=263000, speeds=(48,)):
    """Use each speed with both directions of vertical image translation."""
    import numpy as np
    images = [np.asarray(pair[0], float) for _, pair in generated(start)]
    for i, subject in enumerate(images):
        speed = speeds[(i//2) % len(speeds)]
        for case in ("stop", "turn"):
            for light, gain in (("normal", 1.), ("dim", .125)):
                yield start+100+i, light, case, speed, subject, images[(i+1)%len(images)], gain, (-1)**i


def pause_report(output):
    """Compare two capture times with the same motion and mandatory dwell."""
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("seed", "light", "case", "duration", "loss", "method", "moves", "turns",
                     "sharp", "misses", "finish", "speed"))
    fresh = stops(263200, (32, -40, 56, -64, -32, 40, -56, 64))
    for sceneset, durations in ((stops(), (2, 4, 6, 8, 12)), (fresh, (3, 5, 7, 9))):
        for seed, light, case, speed, subject, other, gain, sign in sceneset:
            for duration in durations:
                for loss in (False, True):
                    pair = trial(case, subject, other, seed, gain, sign=sign, speed=speed,
                                 duration=duration, loss=loss, moving={"early": None})
                    for method, rows, steps, locations in pair:
                        scores = metrics(case, rows, steps, locations, sign, speed, duration)
                        _, _, _, moves, turns, _, _, _, sharp, misses, _, finish, _ = scores
                        writer.writerow((seed, light, case, duration, loss, method, moves, turns,
                                         sharp, misses, finish, speed))


def report(folder, validation, challenge, output, *, durations=False):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("seed", "light", "case", "speed", "duration", "method", "shortened", "eligible", "measured",
                     "extended", "late", "covered", "excess", "anchor", "located", "off_center",
                     "moves", "turns", "wrong", "hidden_moves", "other_frames", "sharp_ramp",
                     "misses", "recovery", "final_three", "last_error"))
    trials = stops() if durations else scenes(folder, validation, challenge)
    for seed, light, case, speed, subject, other, gain, sign in trials:
        for duration in ((2, 4, 8, 12) if durations else (6,)):
            for row in evaluate(case, (subject, other), seed, gain, sign, validation, speed, duration):
                writer.writerow((seed, light, case, speed, duration, *row))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--public", type=Path)
    inputs.add_argument("--validation", action="store_true")
    inputs.add_argument("--challenge", action="store_true")
    inputs.add_argument("--durations", action="store_true")
    inputs.add_argument("--pause", action="store_true", help="expose after braking during the pause")
    args = parser.parse_args()
    if args.pause:
        pause_report(sys.stdout)
    else:
        report(args.public, args.validation, args.challenge, sys.stdout, durations=args.durations)
