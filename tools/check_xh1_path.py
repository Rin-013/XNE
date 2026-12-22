"""Explore short open-loop paths after simulated travel. No camera or firmware I/O."""
import argparse
import csv
import sys
from functools import lru_cache
from statistics import mean

from .check_xh1_delivery import FRAME, TRAVEL, forecast, observations, scene, schedules
from .check_xh1_forecast import settled_targets


def path(first, second, elapsed, limit):
    """Advance from arrival at a constant bounded rate for at most three periods."""
    if not (0 <= first <= 2048 and 0 <= second <= 2048 and 0 <= elapsed < 3*FRAME
            and 0 <= limit <= 64):
        raise ValueError("Outside virtual path bounds")
    rate = max(-limit, min(limit, second - first))
    return min(2048, max(0, round((first*FRAME + rate*elapsed) / FRAME)))


def trial(scan, model, light, mode, seed, sign, fixed):
    row, start, decision, _ = scan
    target, sequence = scene(scan, model, light, sign, seed, mode)
    clipped = []
    samples = list(sequence(9, 0, 1, clipped))
    delays = schedules(seed)["loss"]
    proposals = [forecast(samples, delays, start, decision, fixed, clipped=clipped, lead=i)[1]
                 for i in (0, 1)]
    # Only the scorer sees the simulated arrival tick and future target positions.
    _, frames = settled_targets(target, row["tick"])
    offset = -(row["tick"] + TRAVEL) % FRAME
    return proposals, row["guest"], offset, frames


def errors(case, method):
    (a, b), guest, offset, frames = case
    missing = a[method] is None or b[method] is None
    first, second = (guest, guest) if missing else (a[method], b[method])
    options = [(first,)*3, (second,)*3]
    for limit in (32, 64):
        options.append(tuple(path(first, second, offset+i*FRAME, limit) for i in range(3)))
    for positions in options:
        delta = [abs(p-t) for p, t in zip(positions, frames, strict=True)]
        yield max(delta) <= 32, sum(delta)/3, abs(positions[-1]-positions[0]), missing


MODES = ("moving", "stop", "reverse", "late_reverse", "slow", "slow_stop",
         "stop4", "stop6", "four_reverse", "six_reverse")


def methods(fixed):
    names = ("linear", "alpha_beta", "trend", "bounded", "turn", "clear_turn")
    return names if fixed is None else (*names, "fixed")


def load_predictor(model):
    if model is None:
        return None
    from xne.export_fixed import checkpoint_layers
    from xne.fixed import predict, quantize
    weights = quantize(checkpoint_layers(model))
    return lru_cache(maxsize=4096)(lambda f: predict(weights, f))


def batches(seeds, fixed, modes=MODES):
    scans = []
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        scans.append((scan, model))
    for light in ("normal", "dim"):
        for mode in modes:
            cases = [trial(scan, model, light, mode, seed, sign, fixed)
                     for scan, model in scans for sign in (-1, 1) for seed in seeds]
            yield light, mode, cases


def report(seeds, output, fixed=None):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["light", "motion", "method", "path", "n", "held", "gained", "lost",
                     "frame_mae", "travel_between_renders", "abstained"])
    for light, mode, cases in batches(seeds, fixed):
        for method in methods(fixed):
            rows = list(zip(*(errors(case, method) for case in cases), strict=True))
            for label, values in zip(("arrival", "lead", "rate32", "rate64"), rows, strict=True):
                held, err, movement, missing = zip(*values)
                gained = sum(ok and not old[0] for ok, old in zip(held, rows[0]))
                lost = sum(old[0] and not ok for ok, old in zip(held, rows[0]))
                writer.writerow([light, mode, method, label, len(held), sum(held), gained,
                                 lost, round(mean(err), 2), round(mean(movement), 2), sum(missing)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="include fixed FocusNet from a local checkpoint")
    args = parser.parse_args()
    report(range(87000, 87250), sys.stdout, load_predictor(args.model))
