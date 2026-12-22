"""Check when different virtual focus distances yield identical chart inputs."""
import argparse
import csv
import math
from pathlib import Path
import sys

import numpy as np

from .check_xh1_chart import chart
from .check_xh1_spatial import mosaic, pairs
from .check_xh1_temporal import prefixes


def compare(phases, noise, light, before):
    def image(error):
        return chart(error, False, phases, noise, light, signal_noise=True,
                     fine_period=4, noise_before_rounding=before)

    first, edge = image(0), image(32)
    for distance in (32, 40, 48):
        second = edge if distance == 32 else image(distance)
        arms = prefixes((first, second))
        yield (distance, int(second == edge), int(bool(arms["single"])),
               int(len(arms["single"]) == 2), int(len(arms["margin"]) == 2))


def trials(bank=None):
    seeds = range(230000, 231024) if bank is None else (228038, 228105)
    for seed in seeds:
        rng = np.random.default_rng(seed)
        phases = rng.uniform(0, math.tau, 2)
        noise = rng.standard_normal((48, 64)) if bank is None else bank[seed-228000, 0]
        for light in ("normal", "dim"):
            for before in (False, True):
                for values in compare(phases, noise, light, before):
                    yield seed, light, "before" if before else "after", *values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, help="replay the two changed cases from 2538.RAF")
    sample = parser.parse_args().sample
    try:
        data = np.stack(list(pairs(mosaic(sample)))) if sample else None
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(("seed", "light", "noise", "distance", "same_as_edge",
                      "entered", "single", "margin"))
        out.writerows(trials(data))
    except (ValueError, OSError) as error:
        parser.error(str(error))
