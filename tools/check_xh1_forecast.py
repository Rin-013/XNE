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
FAST_LAG = 50000
TRAVEL = 2880000
CONTINUING_MOTION = ("resume", "depart", "turnback", "late_return", "variable_return")


def track(samples, horizon, neural=None, fixed=None, *, motion=False, extended=False):
    """Forecast from consecutive, equally spaced estimates. Reset across gaps."""
    if motion and fixed is None:
        raise ValueError("Motion comparison needs a fixed-point predictor")
    factories = {"linear": WindowVelocity, "alpha_beta": AlphaBeta, "trend": ArrivalTrend}
    if extended:
        factories["linear8"] = lambda: WindowVelocity(8)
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


def scene(scan, model, light, direction, seed, mode):
    return chart_scene(scan, model, light, direction, seed, mode)[:2]


def resume_time(seed):
    import numpy as np

    return np.random.default_rng([seed, 7]).uniform(20, 26)


def chart_scene(scan, model, light, direction, seed, mode, *, noise_profile="constant"):
    """Return the target, endpoint sequence and renderer sharing one noise stream."""
    import numpy as np

    row, frame, decision, (produced, position, _) = scan
    peak = checked_peak(row["points"], row["later"])
    if peak is None or position != 2048 or produced != frame + 6*FRAME:
        raise ValueError("Expected the second scan with verified hold at 2048")
    rng = np.random.default_rng(seed)
    intermediate = np.random.default_rng([seed, 1])
    raf_gain = {"raf_1x": 1, "raf_4x": 4}.get(noise_profile)
    if raf_gain is None and noise_profile not in ("constant", "signal", "signal_before_rounding", "columns"):
        raise ValueError("Unknown chart noise profile")
    columns = (np.random.default_rng([seed, 8]).normal(size=64)
               if noise_profile == "columns" else None)
    slow = mode in ("slow", "slow_stop")
    early_change = mode in ("stop", "stop4", "stop6", "slow_stop", "reverse",
                            "four_reverse", "six_reverse", "random_stop", "random_reverse")
    onset_limit = 2 if early_change or slow else 8
    start = row["read"] + rng.uniform(0, onset_limit)*FRAME
    speed = rng.uniform(2, 12) if slow else rng.uniform(16, 64)
    phases = rng.uniform(0, math.tau, size=2)
    change_frame = {"stop4": 4, "four_reverse": 4, "stop6": 6, "six_reverse": 6}.get(mode, 5)
    if mode in ("random_stop", "random_reverse"):
        change_frame = np.random.default_rng([seed, 4]).uniform(4, 6)
    change = frame + change_frame*FRAME if early_change else math.inf
    if mode.startswith("late_"):
        change = decision
    surprises = ("turn_stop", "double_turn", "variable_stop", "variable_turn", "resume")
    if mode == "blind_reverse" or mode in surprises:
        change = frame + 11*FRAME
    when = (np.random.default_rng([seed, 6]).uniform(13, 17)
            if mode in ("variable_stop", "variable_turn") else 14.25)
    surprise = frame + when*FRAME
    restart = frame + resume_time(seed)*FRAME if mode in CONTINUING_MOTION else None
    return_periods = np.random.default_rng([seed, 9]).uniform(2, 5) if mode == "variable_return" else 3

    def target(tick):
        if mode == "turnback":
            elapsed = max(0, (min(tick, frame+28*FRAME)-restart)/FRAME)
            return 1408 + direction*speed*min(elapsed, 8-elapsed)
        if mode in ("depart", "late_return", "variable_return"):
            stop = frame + 28*FRAME
            y = target_at(tick, restart, speed, direction, stop, mode)
            if mode != "depart" and tick > stop:
                y -= direction*speed*min(return_periods, (tick-stop)/FRAME)
            return y
        if mode in surprises:
            y = target_at(min(tick, surprise), start, speed, direction, change, "blind_reverse")
            if tick <= surprise or mode.endswith("_stop"):
                return y
            end = min(tick, frame + 20*FRAME) if restart is not None else tick
            y = min(1792, max(1024, y + direction*speed*(end-surprise)/FRAME))
            if restart is not None and tick > restart:
                dt = (min(tick, frame + 28*FRAME)-restart)/FRAME
                y = min(1792, max(1024, y-direction*speed*dt))
            return y
        return target_at(tick, start, speed, direction, change, mode)

    def render(i, lens, *, noise=None, mismatch=False, exposure=None, flat=False):
        if noise is None:
            source = intermediate if 0 < i <= 6 else rng
            noise = source.normal(size=(48, 64))
        condition = "dim_mismatch" if mode == "shift" and i else light
        if mismatch:
            condition = "dim_mismatch" if light == "dim" else "mismatch"
        error = (lens - target(frame + i*FRAME) if exposure is None else
                 tuple(x - target(frame + t*FRAME) for t, x in exposure))
        return chart(error, model == "disc", phases, noise, condition, flat=flat,
                     signal_noise=raf_gain is None and noise_profile != "constant", columns=columns,
                     noise_before_rounding=noise_profile == "signal_before_rounding", raf_gain=raf_gain)

    def sequence(end, lag, age, clipped=None):
        for i in range(end):
            tick = frame + i*FRAME
            crop = render(i, position)
            if i == 0:
                reference = crop
            if clipped is not None:
                clipped.append(crop.count(0) >= 16)
            yield estimate_chart(model, reference, peak, crop, position, tick,
                                 tick + lag, tick + age)

    return target, sequence, render


def episode(scan, model, light, direction, seed, mode, neural=None, fixed=None, *,
            motion=False, history_lag=None):
    """Make all observations before looking up any post-decision target."""
    row, frame, decision, _ = scan
    target, sequence = scene(scan, model, light, direction, seed, mode)
    extended = history_lag is not None
    lag = history_lag if extended else LAG
    if lag not in (LAG, FAST_LAG):
        raise ValueError("Unsupported preview delay")
    last = (decision - lag - frame - 1) // FRAME
    age = decision - (frame + last*FRAME)
    horizon = (age + TRAVEL) / FRAME
    # Begin the no-drive comparison after the last possible input at either delay.
    stop_start = (decision - FAST_LAG - frame - 1) // FRAME + 1 if extended else last + 1
    end = stop_start + 12 if mode in ("stop", "slow_stop") else last + 1
    estimates = track(sequence(end, lag, age), horizon, neural, fixed,
                      motion=motion, extended=extended)
    for _ in range(last + 1):
        prediction = next(estimates)
    # Only score the original decision here. Further samples are for a
    # separate no-drive control after a stop.
    truth, frames = settled_targets(target, row["tick"])
    after_stop = list(estimates)[stop_start - last - 1:]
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


def scores(trials, method, *, paired=None, mode=None):
    errors, accepted, held = [], [], []
    possible = missing = worse = 0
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
        if proposal is not None:
            accepted.append(error)
        held.append(all(abs(goal - x) <= 32 for x in frames))
        if stopped and method != "guest":
            values = [p[method] for p in stopped]
            changes.append(reversals(values))
            resting.extend(abs(x - truth) for x in values if x is not None)
    p95 = sorted(errors)[math.ceil(.95 * len(errors)) - 1]
    result = [len(errors), round(mean(errors), 2), round(p95, 2), missing, worse, sum(held),
              possible, round(mean(changes), 3) if changes else "",
              len(resting) if changes else "", round(mean(resting), 2) if resting else ""]
    if paired is not None:
        both = ""
        if mode == "slow":
            paired[method] = held
        elif mode == "slow_stop":
            both = sum(a and b for a, b in zip(held, paired[method], strict=True))
        result.extend([round(mean(accepted), 2) if accepted else "", both])
    return result


def report(seeds, output, neural=None, fixed=None, *, motion=False, history_lag=None):
    writer = csv.writer(output, lineterminator="\n")
    extended = history_lag is not None
    columns = ["model", "light", "motion", "direction", "method", "n", "mae", "p95",
               "abstained", "worse_than_guest", "three_frames", "possible",
               "stop_reversals", "stop_accepted", "stop_mae"]
    writer.writerow(columns + (["accepted_mae", "both_slow"] if extended else []))
    modes = ("moving", "still", "stop", "reverse", "late_stop", "late_reverse", "shift")
    if motion or extended:
        modes += ("slow",)
    if extended:
        modes += ("slow_stop",)
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for light in ("normal", "dim"):
            pairs = {sign: {} for sign in (-1, 0, 1)}
            for mode in modes:
                if mode == "shift" and light != "dim":
                    continue
                for sign in ((0,) if mode == "still" else (-1, 1)):
                    trials = [episode(scan, model, light, sign, seed, mode, neural, fixed,
                                      motion=motion, history_lag=history_lag)
                              for seed in seeds]
                    for method in trials[0][2]:
                        values = scores(trials, method, paired=pairs[sign] if extended else None,
                                        mode=mode)
                        writer.writerow([model, light, mode, sign, method, *values])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--model", help="optional local FocusNet checkpoint")
    parser.add_argument("--motion", action="store_true", help="compare zero-motion corrections")
    parser.add_argument("--history-lag", type=int, choices=(LAG, FAST_LAG),
                        help="compare eight and five readings at this simulated delay in ticks")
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
    base = 77000 if args.history_lag is not None else 74000 if args.motion else 71000
    start = base + (1000 if args.validation else 0)
    seeds = range(start, start + (250 if args.validation else 50))
    report(seeds, sys.stdout, policy, fixed, motion=args.motion, history_lag=args.history_lag)
