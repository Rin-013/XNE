"""First-frame departure and surprise-stop controls on the simulated paired views."""
import argparse
import csv
from math import ceil
from pathlib import Path
import sys

from .check_xh1_pursuit import DISC, FRAME, RAYS, follow, generated, render
from .check_xh1_residuals import correlated, read_pair, samples
from .check_xh1_response import rescans
from .integer_pursuit import IntegerPursuit
from .xh1_loop import LAG, MAX_STEP, Step, UPPER

RULES = ("native", "short", "lead", "cap")
CAPS = {"cap": 33, "cap34": 34}


class Departure:
    """Supplement a native hold only after consecutive centered views."""

    def __init__(self, rule):
        if rule not in RULES and rule not in CAPS:
            raise ValueError("Unknown departure rule")
        self.rule = rule
        self.native = IntegerPursuit()
        self.cancel()

    def cancel(self):
        self.quiet = 0
        self.previous = self.forecast = None
        self.clipped = False
        self.measurement = None

    def __call__(self, frame, pose, position, duration, pair):
        delta, used = self.native(frame, pose, position, duration, pair)
        if self.rule == "native" or used != 1:
            self.cancel()
            return delta, used

        data = pair.tobytes()
        phase = self.native.phase(data)
        fine = self.native.fine(data)
        quiet = self.quiet if self.previous == (frame-1, pose, position) else 0
        prior = self.forecast
        self.cancel()
        if phase is not None:
            self.measurement = phase, fine
        if self.rule in CAPS and delta and quiet and duration == .5:
            limit = CAPS[self.rule]
            self.clipped = abs(delta) > limit
            return max(-limit, min(limit, delta)), used
        if phase is None:
            return delta, used
        if prior is not None:
            expected, old_time, old_target, direction, last = prior
            if expected != (frame, pose, position):
                return delta, used
            now = frame-duration/2
            speed = (position+phase-old_target)/(now-old_time)
            # Require receding motion. Never change a native reversal.
            if direction*speed < 20 or direction*delta < 0 or direction*phase <= 0:
                return delta, used
            if last:
                if delta or abs(phase) > 32:
                    return delta, used
            elif not delta or abs(phase) <= 32:
                return delta, used
            lead = (1 if last else 2.5)+duration/2
            distance = round(phase+lead*max(-64, min(64, speed)))
        else:
            if delta or duration != .5 or abs(phase) > 32 or fine is None:
                return delta, used
            if abs(fine) <= 8:
                self.previous = frame, pose, position
                self.quiet = quiet+1
            if self.rule in CAPS or quiet < 2 or abs(fine) < 28 or phase*fine <= 0:
                return delta, used
            distance = 33 if fine > 0 else -33
            last = False

        distance = max(-MAX_STEP, -position, min(MAX_STEP, UPPER-position, distance))
        if abs(distance) <= 32:
            return delta, used
        if self.rule == "lead" and not last:
            # Only the first available settled observation can continue.
            ready = Step(frame+LAG, position, distance).ready
            expected = ceil(ready+.125), pose+1, position+distance
            target = position+(fine if prior is None else phase)
            direction = 1 if distance > 0 else -1
            self.forecast = expected, frame-duration/2, target, direction, prior is not None
        return distance, used


def scene(texture, sensors, speed, stop, lateral, *, scale=DISC, rays=RAYS):
    """Output one is at frame two. Reserve a separate noise tile for a short extra view."""
    import numpy as np

    def target(t):
        return 1024+speed*max(0, min(stop or 8, t-1))

    def read(frame, points):
        if frame > 8:
            return None
        views = render(texture, [target(t)-x for t, x in points], scale=scale, rays=rays)
        if lateral:
            whole, fraction = divmod(lateral*max(0, frame-1), 1)
            views = np.roll(views, int(whole), axis=2)
            if fraction:
                views = (1-fraction)*views+fraction*np.roll(views, 1, axis=2)
        sensor = sensors[int(points[0][0] < frame-.125)]
        index = int(frame) if int(frame) == frame else 9+int(frame)
        return sensor(views, None, index, .125)

    return target, read


def trial(texture, sensors, rule, speed, stop, warning, lateral=0, *, initial=1022):
    """Render eight scored outputs. Neither the target nor the read enters the estimator."""
    tracker = Departure(rule)
    target, read = scene(texture, sensors, speed, stop, lateral)

    def decide(frame, *args):
        result = tracker(frame, *args)
        # The one ordinary warning follows collection on output two.
        # Its pause ends before the next half-period exposure starts.
        if warning and frame == 3:
            tracker.cancel()
            return 0, result[1]
        return result

    rows, steps = follow(initial, "temporal", read, weak="six", integrate=True,
                         anchor=True, controller=decide)
    first = [s for s in steps if s.start <= 2+LAG]
    return first, scores(steps, target, speed, stop, [x for _, x in rows[2:10]])


def scores(steps, target, speed, stop, positions):
    errors = [abs(x-target(i)) for i, x in enumerate(positions, 2)]
    held = int(any(max(errors[i:i+3]) <= 32 for i in range(5)))
    turns = sum(a.delta*b.delta < 0 for a, b in zip(steps, steps[1:]))
    wrong = sum(s.delta*(target(s.start)-s.origin) <= 0 for s in steps)
    excess = ""
    if stop:
        sign = 1 if speed > 0 else -1
        excess = round(max([0]+[sign*(s.origin+s.delta-target(1+stop)) for s in steps]), 4)
    return len(steps), turns, wrong, sum(errors), held, int(max(errors[-3:]) <= 32), excess


def report(output, start, renders, *, boundary=None):
    import numpy as np

    noise = read_pair(renders) if renders else correlated(start+200)
    noise *= 3/noise.std()
    rows = [r for _, _, r in rescans()]
    read = min(r["read"]-r["frame"] for r in rows)
    mode = min(r["mode"]-r["frame"] for r in rows)
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("seed contrast rule speed lateral warning stop early busy_read busy_mode "
                     "moves turns wrong error held final_three overshoot").split())
    rules = RULES if boundary is None else ("native", *CAPS)
    speeds = (-64, -56, -48, -40, -32, 32, 40, 48, 56, 64) if boundary is None else (-64, 64)
    for seed, pair in generated(start):
        sensors = [samples(bank, seed+100, False) for bank in (noise, noise*.5)]
        for contrast, image in zip((32, 8), pair):
            if boundary is not None and contrast != 32:
                continue
            for rule in rules:
                args = np.asarray(image, float), sensors, rule
                for speed in speeds:
                    prefix = None
                    for warning in (0, 1):
                        for stop in (0, 1):
                            first, metrics = trial(*args, speed, stop, warning, initial=boundary or 1022)
                            if prefix is not None and first != prefix:
                                raise ValueError("Anticipated a stop or warning")
                            prefix = first
                            ready = ceil((first[-1].ready-3)*FRAME) if first else 0
                            writer.writerow((seed, contrast, rule, speed, 0, warning, stop, len(first),
                                             int(ready > read), int(ready > mode), *metrics))
                if boundary is not None:
                    continue
                for shift in (-2, -1, 0, 1, 2):
                    first, metrics = trial(*args, 0, False, False, shift)
                    writer.writerow((seed, contrast, rule, 0, shift, 0, 0, len(first), "", "", *metrics))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=434000)
    parser.add_argument("--renders", type=Path, nargs=2)
    parser.add_argument("--boundary", type=int, choices=(1022, 1024, 1026),
                        help="compare native and capped launches at speed 64 from this position")
    args = parser.parse_args()
    report(sys.stdout, args.seed, args.renders, boundary=args.boundary)
