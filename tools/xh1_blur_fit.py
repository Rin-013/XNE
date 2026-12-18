"""Estimate defocus from four simulated paired views at a single lens position."""
from collections import deque
from functools import lru_cache
from math import floor

from .check_xh1_pupil import RAYS, valid_pair
from .check_xh1_pursuit import DISC

GRID = range(-220, 221, 2)


@lru_cache(maxsize=1)
def kernels():
    """Both half-disc responses on a shared five-by-five support."""
    import numpy as np

    left = np.zeros((len(GRID), 5, 5))
    for i, error in enumerate(GRID):
        for u, v in RAYS:
            x, y = error*DISC*u, error*DISC*v
            for dx in (floor(x), floor(x)+1):
                for dy in (floor(y), floor(y)+1):
                    left[i, 2-dy, 2+dx] += (1-abs(dx-x))*(1-abs(dy-y))/len(RAYS)
    result = np.stack((left, left[:, :, ::-1]), axis=1).reshape(len(GRID), 2, 25)
    result.flags.writeable = False
    return result


def fit(reference, views):
    """Score the product of residuals from two separately noisy templates.

    The score for observed z and predictions a, b is (z-a) dot (z-b).
    Drop constant z dot z and compute the remaining terms from patch
    correlations, without rendering a new pair at every grid point.
    """
    import numpy as np

    if len(views) != 3 or not all(valid_pair(v) for v in (reference, *views)):
        return None

    def centered(pair):
        return pair-pair.mean(axis=1, keepdims=True)

    patches = np.lib.stride_tricks.sliding_window_view(centered(reference), (5, 5), axis=(1, 2))
    a, b = patches.reshape(2, -1, 25)
    k = kernels()
    power = ((k @ (a.T @ b))*k).sum(axis=(1, 2))
    total = a+b
    errors = []
    for pair in views:
        z = centered(pair)[:, 2:-2, 2:-2].reshape(2, -1)
        cross = (k*(z @ total)).sum(axis=(1, 2))
        i = int((power-cross).argmin())
        if i in (0, len(GRID)-1) or power[i] <= 0 or cross[i] <= 0:
            return None
        if cross[i] < 2*.75*np.sqrt(power[i]*(z*z).sum()):
            return None
        errors.append(GRID[i])
    return errors


class BlurCheck:
    """One chance to remove excess lead after a canceled proposal."""

    def __init__(self, ratio):
        self.ratio = ratio
        self.history = deque(maxlen=3)
        self.previous = self.direction = None
        self.eligible = self.matched = self.shortened = 0

    def observe(self, frame, pose, position, duration, pair, measurement, delta, veto):
        if self.previous != (frame-1, pose, position):
            self.history.clear()
            self.direction = None
        self.previous = frame, pose, position
        direction, self.direction = self.direction, None
        if duration != .5 or measurement is None or not valid_pair(pair):
            self.history.clear()
            return delta

        phase, fine = measurement
        if (not veto and direction and len(self.history) == 3 and self.history[0][1]
                and phase*direction > 32 and (delta-phase)*direction > 0):
            self.eligible += 1
            ref, first, middle = (entry[0] for entry in self.history)
            result = fit(ref, (first, middle, pair))
            if result is not None:
                self.matched += 1
                x, y, z = (value*direction for value in result)
                if min(x, y, z) > 0 and y-x >= 20 and z-y < self.ratio*(y-x):
                    self.shortened += 1
                    delta = phase

        if delta and not veto:
            self.history.clear()
        else:
            centered = fine is not None and abs(fine) <= 8 and abs(phase) <= 32
            self.history.append((pair.copy(), centered))
            if veto and delta:
                self.direction = 1 if delta > 0 else -1
        return delta
