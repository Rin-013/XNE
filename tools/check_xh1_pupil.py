"""Ask whether simulated split-pupil pixels could disambiguate a virtual probe."""
import argparse
import csv
from math import floor
from pathlib import Path
import sys

from .check_xh1_bracket import textures
from .check_xh1_crossing import CASES, Crossing, shift


RAYS = [(x/6, y/6) for x in (1, 3, 5) for y in range(-5, 6, 2) if x*x+y*y <= 36]


def valid_pair(pair):
    import numpy as np
    return isinstance(pair, np.ndarray) and pair.shape == (2, 48, 64) and pair.dtype == np.uint8


def complete_pair(pair):
    """Each pupil half must contribute detail in the matcher's support."""
    if not valid_pair(pair):
        return False
    halves = pair.astype("int16").reshape(4, 24, 64)
    changes = halves[:, :, 4:]-halves[:, :, :-4]
    varies = (changes[:, 1:] != changes[:, :1]).any(axis=1)
    return varies[:2, 8:52].any(axis=1).all() and varies[2:].any(axis=1).all()


def disparity(pair, *, refine=False, pool=False, center=False, prior=None, sensitive=False, history=()):
    """Require an unambiguous horizontal shift in both halves of a pair of views."""
    import numpy as np

    if prior is not None:
        history = (*history, prior)
    if not valid_pair(pair) or (history and not all(map(complete_pair, (pair, *history)))):
        return None
    # Compare changes across four pixels to suppress large uniform regions.
    changes = pair[:, :, 4:].astype(float) - pair[:, :, :-4]
    for old in history:
        changes += old[:, :, 4:].astype(float) - old[:, :, :-4]
    if history:
        changes /= len(history)+1
    changes = changes.reshape(2, 2, 24, 60)
    if center:
        # Keep the two half-image checks independent.
        changes -= changes.mean(axis=2, keepdims=True)
    if pool:
        # Average four adjacent rows without smoothing the disparity axis.
        changes = changes.reshape(2, 2, 6, 4, 60).mean(axis=3)
    a, b = changes
    scores = []
    for lag in range(-8, 9):
        # Equal support at all lags. Positive means features moved right.
        x = a[:, :, 8:-8]
        y = b[:, :, 8+lag:52+lag]
        power = (x*x).sum((1, 2)) * (y*y).sum((1, 2))
        scores.append((x*y).sum((1, 2)) / np.sqrt(np.maximum(power, 1)))
    shifts = []
    floor = .35 if sensitive and pool and center else .55
    for row in np.array(scores).T:
        peak = int(row.argmax())
        others = [v for j, v in enumerate(row) if abs(j-peak) >= 2 or (not refine and j == 8)]
        if peak in (0, 16) or row[peak] < floor or row[peak]-max(others) < .12:
            return None
        offset = 0
        if refine:
            left, center, right = row[peak-1:peak+2]
            if center <= max(left, right):
                return None
            offset = float(.5*(right-left)/(2*center-left-right))
        shifts.append(peak-8+offset)
    if not refine and shifts[0]*shifts[1] <= 0:
        return None
    return tuple(shifts)


def direction(pair):
    shifts = disparity(pair)
    if shifts is not None:
        return 1 if shifts[0] > 0 else -1


def render(texture, errors, *, scale=1/16, height=48, rays=RAYS):
    """Average two half discs over the exposure. Geometry is entirely synthetic."""
    import numpy as np

    # A quadrature grid over the right half of a unit disc. Reflect
    # horizontally for the left. Use linear interpolation on both axes.
    weights = {}
    for error in errors:
        radius = error*scale
        for u, v in rays:
            dx, dy = radius*u, radius*v
            for x in (floor(dx), floor(dx)+1):
                for y in (floor(dy), floor(dy)+1):
                    w = (1-abs(x-dx)) * (1-abs(y-dy))
                    weights[x, y] = weights.get((x, y), 0.) + w
    top = (192-height)//2
    if (height not in (48, 96) or texture.shape != (192, 192) or not weights
            or any(abs(x) > 64 or abs(y) > top for x, y in weights)):
        raise ValueError("Invalid pupil simulation geometry")
    pair = np.zeros((2, height, 64))
    for (x, y), weight in weights.items():
        for view, offset in zip(pair, (x, -x)):
            view += weight * texture[top-y:top+height-y, 64+offset:128+offset]
    return pair / (len(errors)*len(rays))


def digitize(pair, seed, frame, gain=1.):
    import numpy as np

    noise = np.random.default_rng([seed, frame]).normal(0, 3, pair.shape)
    return np.clip(np.rint(gain*pair+noise), 0, 255).astype(np.uint8)


def trial(experiment, case, texture, seed):
    """Hold the chart and its delivery fixed. Add a co-focused textured patch."""
    signs = {}
    cache = {}

    def sensor(name):
        def read(frame, samples):
            key = frame, tuple(samples)
            if key not in cache:
                errors = [experiment.scene(t)+shift(case, experiment.offset, t)-x for t, x in samples]
                views = render(texture, errors)
                normal = digitize(views, seed, frame)
                cache[key] = {"paired": normal, "dim": digitize(views, seed, frame, .125),
                              "swapped": normal[::-1]}
            signs[name] = direction(cache[key][name])
            return signs[name]
        return read

    checks = {name: sensor(name) for name in ("paired", "dim", "swapped")}
    traces, _, _ = experiment.run(case, seed, methods=("guided32", "verify_return"), sign_checks=checks)
    reference = traces["verify_return"]
    for name, trace in traces.items():
        if name in checks:
            if len(reference.rechecks) != len(trace.rechecks) or len(trace.rechecks) > 1:
                raise ValueError("Probe eligibility changed")
            if trace.rechecks:
                a, b = reference.rechecks[0], trace.rechecks[0]
                if (a.start, a.origin, abs(a.delta)) != (b.start, b.origin, abs(b.delta)):
                    raise ValueError("Changed probe timing or length")
            if signs.get(name) is None and trace.steps != reference.steps:
                raise ValueError("Missing sign changed the path")
        yield (name, signs.get(name), *experiment.score(case, trace))


def report(folder, output):
    import numpy as np

    experiment = Crossing()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("sample", "patch", "seed", "case", "method", "sign", "trims", "probes",
                     "wrong", "turns", "returns", "wrong_returns", "misses", "mae", "held", "final_three"))
    for index, (sample, pair) in enumerate(textures(folder)):
        for part, image in enumerate(pair):
            texture = np.asarray(image.convert("L"), dtype=float)
            patch = index*2+part
            for repeat in range(4):
                seed = 258000+4*patch+repeat
                for case in CASES:
                    for row in trial(experiment, case, texture, seed):
                        writer.writerow((sample, patch, seed, case, *row))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="public X-H1 sample folder")
    report(parser.parse_args().folder, sys.stdout)
