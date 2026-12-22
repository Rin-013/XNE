"""Early departure estimates for the Mac paired-view simulator only."""
from collections import deque
from functools import lru_cache
from statistics import mean

from .check_xh1_moving import Extension, Moving
from .check_xh1_probe import exposure, intercept
from .check_xh1_pupil import valid_pair
from .check_xh1_pursuit import DISC, SEPARATION
from .integer_pursuit import IntegerPursuit
from .xh1_loop import LAG, MAX_STEP, Step, UPPER

RULES = ("six", "direct", "arrival", "later", "midpoint")
PREVIEW = ("direct", "midpoint", "cap", "extend", "preview")
# The distance and velocity grid use eighths of a pixel of disparity.
UNIT = 1/(8*DISC*SEPARATION)


@lru_cache(maxsize=1)
def _grid():
    import numpy as np

    # The two views move in opposite directions by half the disparity.
    # Index a correlation table for every pair of views out of six.
    distance = np.arange(-24, 25)[:, None, None]
    speed = np.arange(-6, 7)[None, :, None]
    shifts = distance + speed*np.arange(-2, 1)
    signed = np.stack((shifts, -shifts), axis=-1).reshape(-1, 6)
    i, j = np.triu_indices(6, 1)
    lag = signed[:, i]-signed[:, j]
    limit = abs(lag).max()
    omega = np.arange(1, 21)*(2*np.pi/64)
    phase = np.exp(-1j*np.arange(-limit, limit+1)[:, None]*omega/16)
    return i, j, phase, lag+limit


def _spectra(pairs):
    import numpy as np

    # Keep the two independent halves separate. Omit the vertical DC bin
    # to reject fixed column offsets. Use both signs of vertical frequency.
    images = np.stack(pairs).reshape(-1, 2, 24, 64).astype(float)
    images -= images.mean(axis=2, keepdims=True)
    z = np.fft.rfft2(images)[..., 1:21]
    return np.concatenate((z[:, :, 1:9], z[:, :, -8:]), axis=2)


def _fit(pairs):
    """Score constant velocities by the mean of 15 normalized correlations."""
    import numpy as np

    z = _spectra(pairs)
    i, j, phase, lookup = _grid()
    power = (abs(z)**2).sum(axis=(2, 3))
    cross = (z[i]*z[j].conj()).sum(axis=2)
    cross /= np.maximum(1., np.sqrt(power[i]*power[j]))[..., None]
    correlations = (cross @ phase.T).real
    scores = correlations[np.arange(len(i)), :, lookup].mean(axis=1).T.reshape(2, 49, 13)

    def peak(table):
        pos = np.unravel_index(table.argmax(), table.shape)
        return (np.array(pos)-[24, 6])*UNIT

    halves = np.array([peak(h) for h in scores])
    return halves, scores.max(axis=(1, 2)), peak(scores.mean(axis=0))


def continuing(pairs, fit, travel, pair):
    """Compare the new moving exposure to the same six prior views for both futures."""
    import numpy as np

    if len(pairs) != 3 or not valid_pair(pair) or not all(map(valid_pair, pairs)):
        return False
    z = _spectra((*pairs, pair))
    z /= np.maximum(1., np.linalg.norm(z, axis=(2, 3), keepdims=True))
    error, speed = fit
    # Shift each half-pupil back to the same center. All exposures are
    # half a period long. A stop at the last shutter close adds .25*speed.
    omega = np.arange(1, 21)*(np.pi*DISC*SEPARATION/64)

    def align(views, distances):
        shift = np.outer(distances, [1, -1]).reshape(-1, 1, 1, 1)
        return (views*np.exp(-1j*shift*omega)).mean(axis=0)

    template = align(z[:6], error+speed*np.arange(-2, 1))

    def score(elapsed):
        now = align(z[6:], [error+elapsed*speed-travel])
        return (now*template.conj()).real.sum(axis=(1, 2))

    stop, moving = score(.25), score(1)
    return bool(np.all((moving > stop) & (moving >= .12)))


def departure(pairs):
    """Estimate signed error and speed only for a recent departure from focus."""
    import numpy as np

    if len(pairs) != 3 or not all(map(valid_pair, pairs)):
        return None

    def center(x):
        h = x.reshape(2, 24, 64)
        return h-h.mean(axis=1, keepdims=True)

    # Independent direction evidence from the newest difference against
    # a smoothed brightness template made from the first two pairs.
    a, b = np.mean(pairs[:2], axis=0)
    old = center(a+b)
    old = old[:, :, 2:]+2*old[:, :, 1:-1]+old[:, :, :-2]
    old = old[:, 2:]+2*old[:, 1:-1]+old[:, :-2]
    g = old[:, :, 4:]-old[:, :, :-4]
    left, right = pairs[-1].astype(float)
    live = center(left-right)[:, 1:-1, 3:-3]
    power = (g*g).sum(axis=(1, 2))*(live*live).sum(axis=(1, 2))
    support = (g*live).sum(axis=(1, 2))/np.sqrt(np.maximum(1, power))
    if support.prod() <= 0 or abs(support.mean()) < .08:
        return None

    halves, scores, (error, speed) = _fit(pairs)
    if (min(scores) < .12 or abs(error-2*speed) > 32 or not 52 <= abs(error) <= 144
            or error*speed <= 0 or abs(speed) < 20 or error*support[0] <= 0
            or np.any(halves*[error, speed] <= 0)
            or np.any(abs(halves[1]-halves[0]) > [64, 40])):
        return None
    return float(error), float(np.clip(speed, -64, 64))


def aim(rule, frame, position, distance, speed):
    """Choose a target within the same simulated travel and step limits."""
    def bound(value):
        return max(-MAX_STEP, -position, min(value, MAX_STEP, UPPER-position))

    direct = bound(distance)
    if abs(direct) <= 32:
        return 0
    if rule == "direct":
        return direct
    # A half-period exposure ended at frame.
    later = bound(distance+speed*2.75)
    if rule == "later":
        return later
    move = Step(frame+LAG, position, direct)
    arrival = intercept(move, speed, frame-.25, limits=(0, UPPER)).delta
    if rule == "arrival":
        return arrival
    if rule == "midpoint":
        return (arrival+later)/2
    raise ValueError("Unknown forecast")


class Flow:
    """Only supplement an abstention. One simulated subject per run."""
    def __init__(self, rule):
        if rule not in RULES:
            raise ValueError("Unknown flow rule")
        self.rule = rule
        self.native = IntegerPursuit()
        self.pairs = deque(maxlen=3)
        self.previous = None
        self.extra = 0

    def __call__(self, frame, pose, position, duration, pair):
        delta, used = self.native(frame, pose, position, duration, pair)
        if self.previous != (frame-1, pose, position):
            self.pairs.clear()
        self.previous = frame, pose, position
        if used or self.rule == "six" or duration != .5 or not valid_pair(pair):
            self.pairs.clear()
            return delta, used
        self.pairs.append(pair.copy())
        fit = departure(tuple(self.pairs))
        if fit is None:
            return 0, 0
        distance = self.forecast(frame, position, fit)
        if not distance:
            return 0, 0
        self.pairs.clear()
        self.extra += 1
        return distance, 3

    def forecast(self, frame, position, fit):
        return aim(self.rule, frame, position, *fit)


class Preview(Flow):
    """Start short and optionally resume acceleration one period after launch."""
    def __init__(self, rule):
        if rule not in ("cap", "extend", "preview"):
            raise ValueError("Unknown preview rule")
        super().__init__("midpoint")
        self.check = rule == "preview"
        self.moving = Moving("short" if rule == "cap" else "always")
        self.history = None
        self.decisions = []

    def forecast(self, frame, position, fit):
        full = super().forecast(frame, position, fit)
        if not full:
            return 0
        direct = aim("direct", frame, position, *fit)
        first = self.moving.launch(Step(frame+LAG, position, direct),
                                   Step(frame+LAG, position, full))
        if self.check and self.moving.pending:
            self.history = tuple(self.pairs), fit
        return first.delta

    def update_move(self, first, frame, read):
        history, self.history = self.history, None
        longer = self.moving.update(first, frame, read)
        if self.moving.eligible > len(self.decisions):
            self.decisions.append(frame)
        if not self.check or longer is first:
            return longer
        points = exposure(frame, .5, None, first)
        travel = mean(x-first.origin for _, x in points)
        if history and continuing(*history, travel, read(frame, points)):
            return longer
        return first


def challenge(texture, seed, noise, rule, speed, *, stop=False, lateral=0, preview=False):
    """Score the first eight samples. Only the renderer sees the trajectory."""
    import numpy as np
    from .check_xh1_pursuit import FRAME, MOVE, follow, render
    from .check_xh1_residuals import samples

    short = samples(noise, seed, False)
    long = samples(noise*.5, seed, False)
    controller = Flow(rule) if rule in RULES else Preview(rule)

    def target(frame):
        return 1024+speed*max(0, min(2 if stop else 8, frame-1))

    def read(frame, points):
        if frame > 8:
            return None
        errors = [target(t)-x for t, x in points]
        views = render(texture, errors, scale=DISC)
        if lateral:
            views = np.roll(views, lateral*max(0, frame-1), axis=2)
        sensor = long if points[0][0] < frame-.125 else short
        return sensor(views, seed, frame, .125)

    rows, steps = follow(1022, "temporal", read, weak="six", integrate=True,
                         anchor=True, controller=controller)
    errors = [abs(x-target(i)) for i, (t, x) in enumerate(rows) if MOVE < t <= MOVE+8*FRAME]
    # An extension decided from frame four was unknown at frame three.
    early = [s.first if isinstance(s, Extension) and s.decision > 3+LAG else s
             for s in steps if s.start <= 3+LAG]
    hold = int(any(max(errors[i:i+3]) <= 32 for i in range(5)))
    scores = (len(steps), controller.extra, len(early), sum(errors), hold, errors[-1])
    if preview:
        decisions = controller.decisions if isinstance(controller, Preview) else []
        extended = [int(s.start)+1 for s in steps if isinstance(s, Extension)]
        # Include between-frame endpoints. Overshoot is relative to the
        # stopped subject in the direction it was travelling.
        excess = ""
        if stop:
            sign = 1 if speed > 0 else -1
            excess = round(max([0]+[sign*(s.origin+s.delta-target(3)) for s in steps]), 4)
        scores += (len(decisions), len(extended), excess, int(max(errors[-3:]) <= 32),
                   int(4 in decisions), int(4 in extended))
    return early, scores


def controls(start, output, *, preview=False, renders=()):
    import csv
    import numpy as np
    from .check_xh1_pursuit import generated
    from .check_xh1_residuals import correlated, read_pair

    noise = read_pair(renders) if renders else correlated(start+200)
    noise *= 3/noise.std()
    writer = csv.writer(output, lineterminator="\n")
    header = ("seed", "rule", "speed", "stop", "lateral", "moves", "extra",
              "early_moves", "error", "hold", "last")
    if preview:
        header += ("eligible", "extended", "overshoot", "final_three", "paired", "paired_extended")
    writer.writerow(header)
    for seed, (_, faint) in generated(start):
        for rule in PREVIEW if preview else RULES:
            args = np.asarray(faint, float), seed+100, noise, rule
            for speed in (-64, -60, -52, -48, -44, -36, -32, 32, 36, 44, 48, 52, 60, 64):
                first, moving = challenge(*args, speed, preview=preview)
                second, stopped = challenge(*args, speed, stop=True, preview=preview)
                if first != second or (preview and moving[-2] != stopped[-2]):
                    raise ValueError("Prediction anticipated an unobserved stop")
                writer.writerow((seed, rule, speed, 0, 0, *moving))
                writer.writerow((seed, rule, speed, 1, 0, *stopped))
            for shift in (-2, -1, 0, 1, 2):
                _, scores = challenge(*args, 0, lateral=shift, preview=preview)
                writer.writerow((seed, rule, 0, 0, shift, *scores))


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=421000)
    parser.add_argument("--preview", action="store_true", help="test a moving half-period exposure")
    parser.add_argument("--renders", type=Path, nargs=2, help="two local TIFFs for noise patterns")
    args = parser.parse_args()
    controls(args.seed, sys.stdout, preview=args.preview, renders=args.renders)
