"""Offline forecast replay with irregular preview delivery. No device access."""
import argparse
import csv
import sys

from .check_xh1_forecast import (FRAME, LAG, TRAVEL, observations, scene, scores,
                                 settled_targets, track)


def schedules(seed):
    import numpy as np

    delays = np.random.default_rng([seed, 2]).integers(25000, 125001, size=9).tolist()
    missing = np.random.default_rng([seed, 3]).random(8) < .1
    return {"constant": [LAG]*9, "jitter": delays,
            "loss": [delays[0]] + [None if drop else t for t, drop in zip(delays[1:], missing)]}


def fit5(slots, horizon, period=FRAME):
    """Project across transport holes. Slot numbers retain the capture spacing."""
    if len(slots) != 5 or period <= 0 or horizon < 0:
        raise ValueError("Expected five slots, positive period and nonnegative horizon")
    points = [(i-4, x) for i, x in enumerate(slots) if x is not None]
    if any(not 0 <= x <= 2048 for _, x in points):
        raise ValueError("Outside virtual range")
    n = len(points)
    if slots[-1] is None or n == 1:
        return slots[-1]
    sx = sum(i for i, _ in points)
    sy = sum(x for _, x in points)
    # Compute the regression line as an exact rational before reflection.
    den = n*sum(i*i for i, _ in points) - sx*sx
    slope = n*sum(i*x for i, x in points) - sx*sy
    y = sy*den*period + slope*(n*horizon - sx*period)
    scale = n*den*period
    folded = 2048*scale - abs(y % (4096*scale) - 2048*scale)
    q, r = divmod(folded, scale)
    return q + int(2*r > scale or (2*r == scale and q % 2))


def forecast(samples, delays, start, decision, fixed=None):
    """Compare consecutive and gap-aware fits on the same eligible deliveries."""
    if len(samples) != len(delays) or any(d is not None and not 0 <= d < FRAME for d in delays):
        raise ValueError("Need one sub-frame delay or loss per capture")
    history = []
    last = None
    for i, delay in enumerate(delays):
        capture = start + i*FRAME
        if capture >= decision:
            break
        if delay is None:
            continue
        if capture + delay >= decision:
            break
        if last is not None:
            history.extend([None]*(i-last-1))
        last = i
        sample = samples[i]
        if sample is None:
            history.clear()  # Delivered, but failed the quality check.
        history.append(sample)

    age = decision - (start + last*FRAME) if last is not None else None
    if age is None or 2*age >= 3*FRAME:
        history = [None]
    ticks = TRAVEL + (age or 0)
    # Existing methods reset on lost slots. The alternative retains prior
    # readings only within the most recent five capture slots.
    for row in track(history, ticks / FRAME, fixed=fixed):
        prediction = row
    prediction["spaced"] = fit5(([None]*5 + history)[-5:], ticks)
    return last, prediction


def trials(scan, model, light, mode, seed, sign, fixed=None):
    row, start, decision, _ = scan
    target, sequence = scene(scan, model, light, sign, seed, mode)
    # Cache the optical estimates once at source. All delivery timing,
    # validity and expiry checks happen separately for each schedule.
    samples = list(sequence(9, 0, 1))
    runs = {}
    for schedule, delays in schedules(seed).items():
        last, predictions = forecast(samples, delays, start, decision, fixed)
        runs[schedule] = last, {"guest": row["guest"], **predictions}
    truth, frames = settled_targets(target, row["tick"])
    return {name: (last, (truth, frames, p, [])) for name, (last, p) in runs.items()}


def report(seeds, output, fixed=None):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["model", "light", "motion", "schedule", "method", "n", "mae", "p95",
                     "abstained", "worse_than_guest", "three_frames", "possible",
                     "accepted_mae", "both_slow", "slot8", "expired"])
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for light in ("normal", "dim"):
            paired = {}
            for mode in ("moving", "stop", "reverse", "late_reverse", "slow", "slow_stop"):
                runs = [trials(scan, model, light, mode, seed, sign, fixed)
                        for sign in (-1, 1) for seed in seeds]
                for schedule in runs[0]:
                    indices, cases = zip(*(r[schedule] for r in runs))
                    fresh = indices.count(8)
                    expired = sum(i is None or 2*(scan[2]-scan[1]-i*FRAME) >= 3*FRAME
                                  for i in indices)
                    for method in cases[0][2]:
                        values = scores(cases, method, paired=paired.setdefault(schedule, {}),
                                        mode=mode)
                        writer.writerow([model, light, mode, schedule, method,
                                         *values[:7], *values[-2:], fresh, expired])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--model", help="include fixed-point FocusNet from a local checkpoint")
    args = parser.parse_args()
    predictor = None
    if args.model:
        from xne.export_fixed import checkpoint_layers
        from xne.fixed import predict, quantize
        weights = quantize(checkpoint_layers(args.model))
        predictor = lambda f: predict(weights, f)
    seeds = range(81000, 81250) if args.validation else range(80000, 80050)
    report(seeds, sys.stdout, predictor)
