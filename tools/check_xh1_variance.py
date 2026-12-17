"""Measure a spatial variance proxy in public ISO 800 X-H1 sample 2538 only."""
import argparse
import csv
from pathlib import Path
import sys

import numpy as np

from .check_xh1_spatial import mosaic

BLACK = 1023
Y, X = np.indices((8, 8)) - 3.5


def smooth(phases):
    """Screen with one set of CFA sites, independent of the contrast calculation."""
    residual = phases - phases.mean(axis=(1, 2), keepdims=True)
    for axis in (X, Y):
        slope = (residual*axis).sum(axis=(1, 2), keepdims=True)/(axis*axis).sum()
        residual -= axis*slope
    power = (residual**2).mean()
    if not 0 < power**.5 <= .28*phases.mean():
        return False
    horizontal = (residual[:, :, 1:]*residual[:, :, :-1]).mean()
    vertical = (residual[:, 1:]*residual[:, :-1]).mean()
    return max(abs(horizontal), abs(vertical)) <= .10*power


def contrasts(phases):
    """Signal and three estimates of local variance in black-subtracted units."""
    first = phases[:, ::2] - phases[:, 1::2]
    diagonal = (first[:, :, ::2] - first[:, :, 1::2])/2
    return (phases.mean(), (diagonal**2).mean(),
            (np.diff(phases, 2, axis=1)**2).mean()/6,
            (np.diff(phases, 2, axis=2)**2).mean()/6)


def tiles(image, partition, *, swap=False):
    """Keep each 384 x 384 region entirely on one side of the split."""
    for y in range(image.shape[0]//48):
        for x in range(image.shape[1]//48):
            if (y//8+x//8) % 2 != partition:
                continue
            tile = image[y*48:(y+1)*48, x*48:(x+1)*48]
            if tile.min() == 0 or tile.max() >= 16000:
                continue
            phases = tile.reshape(8, 6, 8, 6).transpose(1, 3, 0, 2).reshape(36, 8, 8)
            phases = phases.astype(float) - BLACK
            if smooth(phases[int(swap)::2]):
                values = contrasts(phases[int(not swap)::2])
                if values[0] > 0 and values[1] > 0:
                    yield values


def ratios(rows):
    return np.median(rows[:, 1:]/rows[:, :1], axis=0)


def bands(rows, scale):
    """Report signed bias and absolute error relative to measured tile RMS."""
    for low in (2**i for i in range(14)):
        group = rows[(rows[:, 0] >= low) & (rows[:, 0] < low*2)]
        if not len(group):
            yield low, 0, *([None]*5)
            continue
        error = np.sqrt(scale*group[:, 0]/group[:, 1])-1
        yield low, len(group), *ratios(group), np.median(error), np.median(abs(error))


def report(image, out):
    fit = np.array(list(tiles(image, 0)))
    scale = ratios(fit)[0]
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("partition", "lower_dn", "tiles", "diagonal", "vertical", "horizontal",
                     "median_relative_rms", "median_absolute_relative_rms"))
    for name, data in (("fit", fit), ("check", np.array(list(tiles(image, 1)))),
                       ("swapped", np.array(list(tiles(image, 1, swap=True))))):
        writer.writerow((name, "all", len(data), *np.round(ratios(data), 6), "", ""))
        for low, n, *values in bands(data, scale):
            writer.writerow((name, low, n, *(round(v, 6) if v is not None else "" for v in values)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path, help="local copy of public 2538.RAF")
    try:
        report(mosaic(parser.parse_args().sample), sys.stdout)
    except (ValueError, OSError) as error:
        parser.error(str(error))
