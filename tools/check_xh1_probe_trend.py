"""Does carrying motion across a virtual probe help focus after a turn?"""
import argparse
import csv
from statistics import mean
import sys

from .check_xh1_extend import PROFILES
from .check_xh1_probe import DURATIONS, observations, trial
from .check_xh1_resume import score
from .check_xh1_rounding_loop import before

METHODS = ("local_guard", "trend", "corroborated", "probe_lead")
MATCHED = ("local_guard", "corroborated", "matched")
MODES = ("still", "flat", "depart", "resume", "turnback", "late_return", "variable_return")
FIELDS = ("returns", "wrong", "redirects", "wrong_redirects", "failed", "held",
          "late", "moves", "final_three", "travel", "active_mae", "rest_mae",
          "gained", "lost", "fewer_wrong", "more_wrong", "arrived", "farther", "holds_lost")


def metrics(truth, trace, baseline, base_score):
    _, active, rest, failed, held, late, moves, *_ = score(truth, trace)
    sharp = all(abs(round(x)-y) <= 32 for x, y in zip(trace.positions[-3:], truth[-3:]))
    start = trace.redirects[0].start if trace.redirects else float("inf")
    if before(baseline, start) != before(trace, start):
        raise ValueError("Paths changed before the first redirected return")
    if trace.redirects:
        old = next(s for s in baseline.returns if s.start == start)
        if old.delta*trace.redirects[0].delta >= 0:
            raise ValueError("Expected a change of direction")
    change = base_score[3]-failed
    wrong = trace.wrong_returns
    return (len(trace.returns), wrong, len(trace.redirects), trace.wrong_redirects,
            failed, held, late, moves, int(sharp), trace.movement()[0], active, rest,
            int(change > 0), int(change < 0), int(wrong < baseline.wrong_returns),
            int(wrong > baseline.wrong_returns), trace.arrived, trace.farther,
            int(base_score[4] > held))


def report(seeds, profiles, out, *, raw=False, duration=.125, methods=METHODS):
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("noise", "model", "light", "motion", "duration", "method",
                     *(("direction", "seed") if raw else ("n",)), *FIELDS))
    for profile in profiles:
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = (s for s in observations() if s[0]["run"] == name)
            for light in ("normal", "dim"):
                for mode in MODES:
                    key = profile, model, light, mode, duration
                    runs = {m: [] for m in methods}
                    for seed in seeds:
                        for sign in ((0,) if mode in ("still", "flat") else (-1, 1)):
                            truth, traces, _ = trial(scan, model, light, mode, seed, sign,
                                                     methods=methods, noise_profile=profile,
                                                     durations=(duration,))[duration]
                            base = traces["local_guard"]
                            base_score = score(truth, base)
                            for method, trace in traces.items():
                                values = metrics(truth, trace, base, base_score)
                                if raw:
                                    writer.writerow((*key, method, sign, seed, *values))
                                else:
                                    runs[method].append(values)
                    if not raw:
                        for method, rows in runs.items():
                            totals = [round(mean(v), 3) if f in ("travel", "active_mae", "rest_mae")
                                      else sum(v) for f, v in zip(FIELDS, zip(*rows), strict=True)]
                            writer.writerow((*key, method, len(rows), *totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--raw", action="store_true")
    parser.add_argument("--matched", action="store_true", help="require agreement at both steps of the probe")
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--duration", type=float, choices=DURATIONS, default=.125)
    args = parser.parse_args()
    start = 242000 if args.matched else 241000
    seeds = range(start, start+100) if args.validation else range(240000, 240020)
    report(seeds, [args.profile] if args.profile else PROFILES, sys.stdout,
           raw=args.raw, duration=args.duration, methods=MATCHED if args.matched else METHODS)
