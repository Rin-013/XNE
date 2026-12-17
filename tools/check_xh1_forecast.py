"""Compare offline forecasts on synthetic chart observations. No device interface."""
import argparse
import csv
import math
import sys
from statistics import mean

from xne.fixed import Q, motion_q, qinput
from xne.sim import AlphaBeta, ArrivalTrend, WindowVelocity, features
from .check_xh1_chart import chart, observations, settled_targets
from .observe_xh1_focus import checked_peak
from .xh1_chart import estimate_chart
from .xh1_live_view import FRAME

LAG = 100000
TRAVEL = 2880000


def track(samples, horizon, neural=None, fixed=None, *, motion=False):
    """Forecast from consecutive, equally spaced estimates. Reset across gaps."""
    if motion and fixed is None:
        raise ValueError("Motion comparison needs a fixed-point predictor")
    factories = {"linear": WindowVelocity, "alpha_beta": AlphaBeta, "trend": ArrivalTrend}
    if neural is not None:
        factories["neural"] = lambda: neural
    if fixed is not None:
        factories["fixed"] = lambda: fixed
    methods = ("latest", *factories) + (("exact", "ramp") if motion else ())
    history = []
    for sample in samples:
        if sample is None:
            history.clear()
            yield dict.fromkeys(methods)
            continue
        if not history:
            policies = {name: make() for name, make in factories.items()}
        history.append(sample / 2048)
        history = history[-3:]
        f = features(history, len(history)-1, horizon)
        predictions = {name: policy(f) for name, policy in policies.items()}
        if motion:
            x = qinput(f)
            raw = round(Q * predictions["fixed"])
            predictions["exact"] = (x[0] if x[1] == x[2] == 0 else raw) / Q
            predictions["ramp"] = motion_q(x, raw) / Q
        yield {"latest": sample, **{k: round(2048 * v) for k, v in predictions.items()}}


def target_at(tick, start, speed, direction, change, mode):
    distance = speed * max(0, min(tick, change) - start) / FRAME
    distance = min(384, distance)
    if mode.endswith("reverse"):
        distance = max(-384, distance - speed * max(0, tick - change) / FRAME)
    return 1408 + direction * distance


def episode(scan, model, light, direction, seed, mode, neural=None, fixed=None, *, motion=False):
    """Make all observations before looking up any post-decision target."""
    import numpy as np

    row, frame, decision, (produced, position, _) = scan
    peak = checked_peak(row["points"], row["later"])
    if peak is None or position != 2048 or produced != frame + 6*FRAME:
        raise ValueError("Expected the second scan with verified hold at 2048")
    rng = np.random.default_rng(seed)
    intermediate = np.random.default_rng([seed, 1])
    early_change = mode in ("stop", "reverse")
    onset_limit = 2 if early_change or mode == "slow" else 8
    start = row["read"] + rng.uniform(0, onset_limit)*FRAME
    speed = rng.uniform(2, 12) if mode == "slow" else rng.uniform(16, 64)
    phases = rng.uniform(0, math.tau, size=2)
    change = frame + 5*FRAME if early_change else math.inf
    if mode.startswith("late_"):
        change = decision

    def target(tick):
        return target_at(tick, start, speed, direction, change, mode)

    last = (decision - LAG - frame - 1) // FRAME
    age = decision - (frame + last*FRAME)
    horizon = (age + TRAVEL) / FRAME

    def sequence():
        for i in range(last + 1 + (12 if mode == "stop" else 0)):
            tick = frame + i*FRAME
            source = intermediate if 0 < i <= 6 else rng
            condition = "dim_mismatch" if mode == "shift" and i else light
            crop = chart(position - target(tick), model == "disc", phases,
                         source.normal(size=(48, 64)), condition)
            if i == 0:
                reference = crop
            yield estimate_chart(model, reference, peak, crop, position, tick,
                                 tick + LAG, tick + age)

    estimates = track(sequence(), horizon, neural, fixed, motion=motion)
    for _ in range(last + 1):
        prediction = next(estimates)
    # Only score the original decision here. Further samples are for a
    # separate no-drive control after a stop.
    truth, frames = settled_targets(target, row["tick"])
    after_stop = list(estimates)
    return truth, frames, {"guest": row["guest"], **prediction}, after_stop


def reversals(proposals):
    count = 0
    previous = sign = None
    for value in proposals:
        if value is None:
            sign = None
        elif previous is not None and value != previous:
            new = value > previous
            count += sign is not None and new != sign
            sign = new
        previous = value
    return count


def scores(trials, method):
    errors = []
    held = possible = missing = worse = 0
    changes, resting = [], []
    for truth, frames, predictions, stopped in trials:
        # Only integer destinations in the virtual range are admissible.
        possible += math.ceil(max(frames) - 32) <= math.floor(min(frames) + 32)
        proposal = predictions[method]
        missing += proposal is None
        goal = predictions["guest"] if proposal is None else proposal
        error = abs(goal - truth)
        errors.append(error)
        worse += error > abs(predictions["guest"] - truth)
        held += all(abs(goal - x) <= 32 for x in frames)
        if stopped and method != "guest":
            values = [p[method] for p in stopped]
            changes.append(reversals(values))
            resting.extend(abs(x - truth) for x in values if x is not None)
    p95 = sorted(errors)[math.ceil(.95 * len(errors)) - 1]
    return [len(errors), round(mean(errors), 2), round(p95, 2), missing, worse, held, possible,
            round(mean(changes), 3) if changes else "", len(resting) if changes else "",
            round(mean(resting), 2) if resting else ""]


def report(seeds, output, neural=None, fixed=None, *, motion=False):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["model", "light", "motion", "direction", "method", "n", "mae", "p95",
                     "abstained", "worse_than_guest", "three_frames", "possible",
                     "stop_reversals", "stop_accepted", "stop_mae"])
    modes = ("moving", "still", "stop", "reverse", "late_stop", "late_reverse", "shift")
    if motion:
        modes += ("slow",)
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for light in ("normal", "dim"):
            for mode in modes:
                if mode == "shift" and light != "dim":
                    continue
                for sign in ((0,) if mode == "still" else (-1, 1)):
                    trials = [episode(scan, model, light, sign, seed, mode, neural, fixed, motion=motion)
                              for seed in seeds]
                    for method in trials[0][2]:
                        writer.writerow([model, light, mode, sign, method, *scores(trials, method)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--model", help="optional local FocusNet checkpoint")
    parser.add_argument("--motion", action="store_true", help="compare zero-motion corrections")
    args = parser.parse_args()
    if args.motion and not args.model:
        parser.error("--motion requires --model")
    policy = fixed = None
    if args.model:
        from xne.export_fixed import checkpoint_layers
        from xne.fixed import predict, quantize
        from xne.model import load_policy
        policy = load_policy(args.model)
        weights = quantize(checkpoint_layers(args.model))
        fixed = lambda f: predict(weights, f)
    start = (74000 if args.motion else 71000) + (1000 if args.validation else 0)
    seeds = range(start, start + (250 if args.validation else 50))
    report(seeds, sys.stdout, policy, fixed, motion=args.motion)
