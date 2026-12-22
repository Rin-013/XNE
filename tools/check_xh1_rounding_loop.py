"""Trace virtual lens hunting under different chart noise assumptions."""
import argparse
import csv
import sys

from .check_xh1_forecast import resume_time
from .check_xh1_loop import FIRST, observations
from .check_xh1_resume import episode, near_probes, score

METHODS = ("local_guard", "stable")
ROUNDING = (("after", "signal"), ("before", "signal_before_rounding"))
ISO800 = (("stress", "signal_before_rounding"), ("linear", "raf_1x"), ("gain4", "raf_4x"))


def before(trace, restart):
    return ([step for step in trace.steps if step.start < restart],
            [x for t, x in enumerate(trace.positions, FIRST) if t <= restart])


def paired(scan, model, light, seed, sign, profiles):
    restart = resume_time(seed)
    truth0 = None
    for label, profile in profiles:
        mode = "depart" if sign else "still"
        truth, traces, _ = episode(scan, model, light, mode, seed, sign, profile, methods=METHODS)
        if truth0 is not None and truth != truth0:
            raise ValueError("Renderer altered target trajectory")
        truth0 = truth
        for method, trace in traces.items():
            _, error, _, failed, held, late, *_ = score(truth, trace)
            yield (label, method), (near_probes(truth, trace), late, held, failed, error), (
                [x for t, x in enumerate(truth, FIRST) if t <= restart], before(trace, restart))


def trials(seeds, profiles=ROUNDING):
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = (s for s in observations() if s[0]["run"] == name)
        for light in ("normal", "dim"):
            for seed in seeds:
                control = {}
                for sign in (0, -1, 1):
                    for key, values, prefix in paired(scan, model, light, seed, sign, profiles):
                        if not sign:
                            control[key] = prefix
                        elif prefix != control[key]:
                            raise ValueError("Stationary and departing histories differ before motion")
                        yield seed, model, light, sign, *key, *values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso800", action="store_true", help="compare two public RAF noise projections")
    args = parser.parse_args()
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("seed", "model", "light", "direction", "noise", "method", "near_probes",
                  "late_reversals", "held", "failed", "active_mae"))
    if args.iso800:
        out.writerows(trials(range(234000, 234100), ISO800))
    else:
        out.writerows(trials(range(233000, 233100)))
