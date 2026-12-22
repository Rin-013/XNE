"""Test early ends to a virtual AF-C hold using only the selected chart crop."""
import argparse
import csv
import math
from pathlib import Path
import sys

import numpy as np

from .check_xh1_chart import chart
from .check_xh1_spatial import centered_interval, evaluate, fine_score, mosaic, pairs
from .check_xh1_stationary import LIMITS, qualifies
from .xh1_chart import BAND_SIZE

DROP = 96*1024 - LIMITS[4]


def comparison(first, current):
    """Return a score allowance, or None if the two fine stripes are incomparable."""
    def stripe(image):
        signal = np.frombuffer(image, dtype=np.uint8, count=BAND_SIZE).reshape(-1, 4)
        levels = signal.mean(axis=0)
        wave = complex(levels[0]-levels[2], levels[1]-levels[3])
        return levels.mean(), wave, signal-levels

    dc, wave, a = stripe(first)
    other, now, b = stripe(current)
    if not wave or not now or abs(other-dc) > .02*dc:
        return None
    delta = now*wave.conjugate()
    if abs(math.atan2(delta.imag, delta.real)) > .05:
        return None
    scale = math.sqrt((a*a).sum()*(b*b).sum())
    if not scale or (a*b).sum() < .90*scale:
        return None
    stderr = math.sqrt(2*np.mean((a-b)**2)/BAND_SIZE)
    return (1+3*stderr)*110*1024/dc


def prefixes(images):
    """Advance all three rules together. No rule can restart after stopping."""
    scores = []
    ends = {}
    for image in images:
        score = fine_score(image)
        if not qualifies(score, None, False, "fine", 4):
            break
        if not scores:
            first = image
        elif scores[0]-score > DROP and "margin" not in ends:
            extra = comparison(first, image)
            if extra is not None:
                ends.setdefault("drop", len(scores))
                if scores[0]-score > DROP+extra:
                    ends["margin"] = len(scores)
        scores.append(score)
    return {rule: scores[:ends.get(rule)] for rule in ("single", "drop", "margin")}


def sequences(noise, phases, light, position):
    n = len(noise)
    offset = position-1408
    paths = {
        "still": [offset]*n,
        "slow": [offset-8*i for i in range(n)],
        "fast": [offset-48*i for i in range(n)],
        "edge": [offset]+[offset-32]*(n-1),
        "sideways": [offset]*n,
        "cross": [offset+26-8*i for i in range(n)],
    }
    for scene, errors in paths.items():
        def images():
            for i, error in enumerate(errors):
                shift = .01*i if scene == "sideways" else 0.
                angles = (phases[0]+shift, phases[1]+shift/8)
                yield chart(error, False, angles, noise[i], light,
                            signal_noise=True, fine_period=4)
        yield scene, errors, prefixes(images())


def compare(bank=None):
    row, position, n = centered_interval()
    if bank is not None and bank.shape != (108, 2, 48, 64):
        raise ValueError("Expected the public sample's 108 pairs")
    for first in range(108):
        seed = (228000 if bank is not None else 229000)+first
        rng = np.random.default_rng(seed)
        phases = rng.uniform(0, math.tau, 2)
        if bank is None:
            fresh = rng.standard_normal((n, 48, 64))
        else:
            others = np.delete(np.arange(len(bank)), first)
            order = [first, *rng.choice(others, n-1, replace=False)]
            fresh = bank[order, 0]
        fixed = np.broadcast_to(fresh[0], fresh.shape)
        mixed = fresh.copy()
        mixed[1:] = math.sqrt(.95)*fixed[1:]+math.sqrt(.05)*fresh[1:]
        for timing, noise in (("fixed", fixed), ("mixed", mixed), ("fresh", fresh)):
            for light in ("normal", "dim"):
                for scene, errors, arms in sequences(noise, phases, light, position):
                    for rule, scores in arms.items():
                        result = evaluate(row, scores, errors)
                        yield seed, timing, light, scene, rule, *result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, help="use public 2538.RAF instead of Gaussian draws")
    sample = parser.parse_args().sample
    try:
        data = np.stack(list(pairs(mosaic(sample)))) if sample else None
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(("seed", "timing", "light", "scene", "rule",
                      "full", "kept", "sharp", "wrong", "outside"))
        out.writerows(compare(data))
    except (ValueError, OSError) as error:
        parser.error(str(error))
