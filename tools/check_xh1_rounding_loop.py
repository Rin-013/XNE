"""Trace virtual lens hunting under two orders of chart quantization and noise."""
import csv
import sys

from .check_xh1_forecast import resume_time
from .check_xh1_loop import FIRST, observations
from .check_xh1_resume import episode, near_probes, score

METHODS = ("local_guard", "stable")


def before(trace, restart):
    return ([step for step in trace.steps if step.start < restart],
            [x for t, x in enumerate(trace.positions, FIRST) if t <= restart])


def paired(scan, model, light, seed, sign):
    restart = resume_time(seed)
    truth0 = None
    for timing, profile in (("after", "signal"), ("before", "signal_before_rounding")):
        mode = "depart" if sign else "still"
        truth, traces, _ = episode(scan, model, light, mode, seed, sign, profile, methods=METHODS)
        if truth0 is not None and truth != truth0:
            raise ValueError("Renderer altered target trajectory")
        truth0 = truth
        for method, trace in traces.items():
            _, error, _, failed, held, late, *_ = score(truth, trace)
            yield (timing, method), (near_probes(truth, trace), late, held, failed, error), (
                [x for t, x in enumerate(truth, FIRST) if t <= restart], before(trace, restart))


def trials(seeds):
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = (s for s in observations() if s[0]["run"] == name)
        for light in ("normal", "dim"):
            for seed in seeds:
                control = {}
                for sign in (0, -1, 1):
                    for key, values, prefix in paired(scan, model, light, seed, sign):
                        if not sign:
                            control[key] = prefix
                        elif prefix != control[key]:
                            raise ValueError("Stationary and departing histories differ before motion")
                        yield seed, model, light, sign, *key, *values


if __name__ == "__main__":
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("seed", "model", "light", "direction", "noise", "method", "near_probes",
                  "late_reversals", "held", "failed", "active_mae"))
    out.writerows(trials(range(233000, 233100)))
