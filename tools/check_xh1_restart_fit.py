"""Replay short virtual corrections with a second hold window. Offline only."""
import argparse
import csv
from statistics import mean
import sys

from .check_xh1_loop import END, FIRST, STOP
from .check_xh1_probe import GUIDED, RESTART_CHECK, observations, trial
from .check_xh1_probe_trend import MODES, PROFILES, check_shortening
from .check_xh1_resume import LAST_STOP
from .check_xh1_rounding_loop import before

FOLLOW = 43


def metrics(truth, trace, baseline):
    first = trace.trims[0].start if trace.trims else float("inf")
    if before(trace, first) != before(baseline, first):
        raise ValueError("History changed before replacing a probe")
    if trace.trims and not any(s.probe and s.start == first for s in baseline.steps):
        raise ValueError("Expected a probe at the same time")
    errors = [abs(round(x)-y) for x, y in zip(trace.positions, truth, strict=True)]
    if len(errors) != FOLLOW-FIRST+1:
        raise ValueError("Incomplete follow-up")
    active = errors[STOP-FIRST:LAST_STOP-FIRST]
    rest = errors[LAST_STOP-FIRST:END+1-FIRST]
    follow = errors[END+1-FIRST:]
    travel, _, _, late = trace.movement(FOLLOW)
    return (len(trace.shortened), len(trace.trims), trace.wrong_trims,
            sum(s.probe for s in trace.steps), trace.near_launches, trace.wrong_probes,
            trace.wrong_returns, len(trace.steps), late, travel, mean(active),
            int(any(max(rest[i:i+3]) <= 32 for i in range(len(rest)-2))),
            int(max(rest) <= 32), int(max(follow) <= 32), int(max(follow[-3:]) <= 32))


def report(seeds, profiles, output, *, methods=RESTART_CHECK):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("noise", "model", "light", "motion", "seed", "direction", "method",
                     "shortened", "trims", "wrong_trims", "probes", "near_launches",
                     "wrong_probes", "wrong_returns", "moves", "late", "travel",
                     "active_mae", "recovered", "held", "follow_held", "final_three"))
    for profile in profiles:
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = (s for s in observations() if s[0]["run"] == name)
            for light in ("normal", "dim"):
                for mode in MODES:
                    for seed in seeds:
                        for sign in ((0,) if mode in ("still", "flat") else (-1, 1)):
                            truth, traces, _ = trial(scan, model, light, mode, seed, sign,
                                methods=methods, noise_profile=profile,
                                durations=(.125,), end=FOLLOW)[.125]
                            base = traces["unclipped"]
                            check_shortening(traces["local_guard"], base)
                            for method, trace in traces.items():
                                parent = trace if method == "local_guard" else base
                                writer.writerow((profile, model, light, mode, seed, sign, method,
                                                 *metrics(truth, trace, parent)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--guided", action="store_true")
    group.add_argument("--verify-return", action="store_true")
    parser.add_argument("--profile", choices=PROFILES)
    args = parser.parse_args()
    start, methods = (251000, GUIDED) if args.guided else (249000, RESTART_CHECK)
    if args.verify_return:
        start, methods = 256000, ("local_guard", "unclipped", "guided32", "verify_return")
    seeds = range(start, start+100) if args.validation else range(240000, 240020)
    report(seeds, [args.profile] if args.profile else PROFILES, sys.stdout, methods=methods)
