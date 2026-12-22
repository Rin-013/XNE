"""Generate noise floors for the two synthetic chart models. No camera interface."""
import csv
import math
import sys
from functools import lru_cache

from .check_xh1_chart import chart
from .xh1_chart import defocus


@lru_cache
def calibration(model):
    import numpy as np

    groups = {False: [], True: []}
    for seed in range(105000, 105128):
        rng = np.random.default_rng(seed)
        for light in ("normal", "dim"):
            for distance in (0, 8, 16, 24, 32):
                crop = chart(distance, model == "disc", rng.uniform(0, math.tau, size=2),
                             rng.normal(size=(48, 64)), light)
                groups[crop.count(0) >= 16].append(defocus(model, crop))
    result = {}
    for clipped, values in groups.items():
        valid = sorted(x for x in values if x is not None)
        p99 = valid[math.ceil(.99*len(valid))-1]
        result[clipped] = len(values), len(valid), p99, max(64 if clipped else 32, p99)
    return result


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["model", "clipped", "crops", "valid", "p99", "floor"])
    for name in ("gaussian", "disc"):
        for key, row in calibration(name).items():
            writer.writerow([name, int(key), *row])
