"""Offline forecast replay with irregular preview delivery. No device access."""
import argparse
import csv
import sys
from functools import lru_cache

from .check_xh1_forecast import (FRAME, LAG, TRAVEL, observations, scene, scores,
                                 settled_targets, track)


def schedules(seed, count=9):
    import numpy as np

    delays = np.random.default_rng([seed, 2]).integers(25000, 125001, size=count).tolist()
    missing = np.random.default_rng([seed, 3]).random(count-1) < .1
    return {"constant": [LAG]*count, "jitter": delays,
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


def limit_projection(slots, proposal, *, gaps_only=False):
    """Use two agreeing changes as support for a long projection."""
    if proposal is None:
        return None
    readings = [v for v in slots if v is not None]
    if gaps_only and None not in slots[-len(readings):]:
        return proposal
    latest = readings[-1]
    if len(readings) >= 3:
        a, b, c = readings[-3:]
        if a < b < c < proposal or a > b > c > proposal:
            return proposal
    if max(readings) - min(readings) <= 8:
        return latest
    limit = 16 if readings[-2] == latest else 24
    return min(latest + limit, max(latest - limit, proposal))


def turn_projection(slots, horizon, fallback):
    """Refit only from the pivot when two recent changes support a reversal."""
    if fallback is None:
        return None
    pivot = 4
    direction = count = 0
    for i in range(3, -1, -1):
        if slots[i] is None:
            continue
        delta = slots[pivot] - slots[i]
        if abs(delta) < 16 * (pivot - i):
            break
        if direction and direction * delta < 0:
            if count >= 2:
                return fit5([None]*pivot + list(slots[pivot:]), horizon)
            break
        direction = 1 if delta > 0 else -1
        pivot = i
        count += 1
    return fallback


def forecast(samples, delays, start, decision, fixed=None, *, bounded=False,
             clipped=None, lead=0):
    """Compare consecutive and gap-aware fits on the same eligible deliveries."""
    if len(samples) != len(delays) or any(d is not None and not 0 <= d < FRAME for d in delays):
        raise ValueError("Need one sub-frame delay or loss per capture")
    if clipped is not None and len(clipped) != len(samples):
        raise ValueError("Need one clipping flag per capture")
    if lead not in (0, 1):
        raise ValueError("Lead must be zero or one period")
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
    ticks = TRAVEL + (age or 0) + lead*FRAME
    # Existing methods reset on lost slots. The alternative retains prior
    # readings only within the most recent five capture slots.
    for row in track(history, ticks / FRAME, fixed=fixed):
        prediction = row
    slots = ([None]*5 + history)[-5:]
    prediction["spaced"] = fit5(slots, ticks)
    if bounded or clipped is not None:
        prediction["gap_only"] = limit_projection(slots, prediction["spaced"], gaps_only=True)
        prediction["bounded"] = limit_projection(slots, prediction["spaced"])
    if clipped is not None:
        prediction["turn"] = turn_projection(slots, ticks, prediction["bounded"])
        noisy = any(clipped[last-i] for i, v in enumerate(reversed(slots)) if v is not None)
        prediction["clear_turn"] = prediction["bounded" if noisy else "turn"]
    return last, prediction


def trials(scan, model, light, mode, seed, sign, fixed=None, *, stops=False, turn_lead=None):
    row, start, decision, _ = scan
    target, sequence = scene(scan, model, light, sign, seed, mode)
    # Cache the optical estimates once at source. All delivery timing,
    # validity and expiry checks happen separately for each schedule.
    stops = stops or turn_lead is not None
    follow = 12 if stops and mode in ("stop", "slow_stop", "stop4", "stop6") else 0
    clipped = [] if turn_lead is not None else None
    samples = list(sequence(9 + follow, 0, 1, clipped))
    options = dict(bounded=stops, clipped=clipped, lead=turn_lead or 0)
    results = {}
    for schedule, delays in schedules(seed, len(samples)).items():
        if stops and schedule != "loss":
            continue
        last, predictions = forecast(samples, delays, start, decision, fixed, **options)
        after = []
        previous = last
        for i in range(1, follow + 1):
            current, proposal = forecast(samples, delays, start, decision + i*FRAME,
                                         fixed, **options)
            proposal["repeat"] = current == previous and proposal["latest"] is not None
            after.append(proposal)
            previous = current
        results[schedule] = last, {"guest": row["guest"], **predictions}, after
    truth, frames = settled_targets(target, row["tick"])
    return {name: (last, (truth, frames, p, after))
            for name, (last, p, after) in results.items()}


def report(seeds, output, fixed=None, *, stops=False, turn_lead=None):
    writer = csv.writer(output, lineterminator="\n")
    stops = stops or turn_lead is not None
    extra = ["stop_reversals", "stop_accepted", "stop_mae", "stop_within", "repeated"] if stops else []
    turns = ["lead", "changed", "stop_changed"] if turn_lead is not None else []
    writer.writerow(["model", "light", "motion", "schedule", "method", "n", "mae", "p95",
                     "abstained", "worse_than_guest", "three_frames", "possible",
                     "accepted_mae", "both_slow", "slot8", "expired", *extra, *turns])
    modes = ("moving", "stop", "reverse", "late_reverse", "slow", "slow_stop")
    if stops:
        modes += ("stop4", "stop6")
    if turns:
        modes += ("four_reverse", "six_reverse")
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for light in ("normal", "dim"):
            paired = {}
            for mode in modes:
                runs = [trials(scan, model, light, mode, seed, sign, fixed, stops=stops,
                               turn_lead=turn_lead)
                        for sign in (-1, 1) for seed in seeds]
                for schedule in runs[0]:
                    indices, cases = zip(*(r[schedule] for r in runs))
                    fresh = indices.count(8)
                    expired = sum(i is None or 2*(scan[2]-scan[1]-i*FRAME) >= 3*FRAME
                                  for i in indices)
                    for method in cases[0][2]:
                        values = scores(cases, method, paired=paired.setdefault(schedule, {}),
                                        mode=mode)
                        metrics = [""] * len(extra)
                        if stops and cases[0][3] and method != "guest":
                            within = sum(p[method] is not None and abs(p[method]-truth) <= 32
                                         for truth, _, _, after in cases for p in after)
                            repeats = sum(p["repeat"] for _, _, _, after in cases for p in after)
                            metrics = [*values[7:10], within, repeats]
                        if turns:
                            changed = later = ""
                            if method in ("turn", "clear_turn"):
                                changed = sum(p[method] != p["bounded"] for _, _, p, _ in cases)
                                if cases[0][3]:
                                    later = sum(p[method] != p["bounded"]
                                                for _, _, _, after in cases for p in after)
                            metrics.extend([turn_lead, changed, later])
                        writer.writerow([model, light, mode, schedule, method,
                                         *values[:7], *values[-2:], fresh, expired, *metrics])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--stops", action="store_true", help="test limited forecasts after frame loss")
    parser.add_argument("--turn-lead", type=int, choices=(0, 1),
                        help="test turns with this many extra forecast periods, including stops")
    parser.add_argument("--model", help="include fixed-point FocusNet from a local checkpoint")
    args = parser.parse_args()
    predictor = None
    if args.model:
        from xne.export_fixed import checkpoint_layers
        from xne.fixed import predict, quantize
        weights = quantize(checkpoint_layers(args.model))
        # Replaying the same prefix for later polls repeats many identical inputs.
        predictor = lru_cache(maxsize=4096)(lambda f: predict(weights, f))
    base = 86000 if args.turn_lead is not None else 83000 if args.stops else 80000
    start = base + (1000 if args.validation else 0)
    seeds = range(start, start + (250 if args.validation else 50))
    report(seeds, sys.stdout, predictor, stops=args.stops, turn_lead=args.turn_lead)
