"""Stress virtual recovery when motion resumes. Synthetic crops and archived timing only."""
import argparse
import csv
from statistics import mean
import sys

from .check_xh1_forecast import resume_time
from .check_xh1_loop import FIRST, STOP
from .check_xh1_probe import (ANCHOR, CLIPPING, COLUMNS, EARLY, GUARDS, LENGTHS, RECOVER, VETO,
                              observations, trial)

LAST_STOP = 28
WIDTH = .125
PROFILES = ("constant", "signal", "columns")


def episode(scan, model, light, mode, seed, sign, profile, *, methods=RECOVER):
    return trial(scan, model, light, mode, seed, sign, methods=methods,
                 noise_profile=profile, durations=(WIDTH,))[WIDTH]


def score(truth, trace, restart=None):
    """Use the common scoring windows even on the frozen branch."""
    errors = [abs(round(x)-y) for x, y in zip(trace.positions, truth, strict=True)]
    active = errors[STOP-FIRST:LAST_STOP-FIRST]
    rest = errors[LAST_STOP-FIRST:]
    recovered = any(max(rest[i:i+3]) <= 32 for i in range(len(rest)-2))
    finishes = getattr(trace, "finishes", ())
    moving = [s for s in finishes if restart is not None and restart <= s.start < LAST_STOP]
    wrong = getattr(trace, "wrong_starts", ())
    return (100*sum(e <= 32 for e in active)/len(active), mean(active), mean(rest),
            int(not recovered), int(max(rest) <= 32), trace.movement()[3], len(trace.steps),
            len(finishes), len(wrong), len(moving), sum(s.start in wrong for s in moving))


def near_probes(truth, trace):
    """Count probes requested on frames 20+ already within focus tolerance."""
    return sum(step.probe and step.start >= STOP
               and abs(round(step.origin)-truth[int(step.start)-FIRST]) <= 32
               for step in trace.steps)


def report(seeds, output, *, guards=False, clipping=False, anchor=False, lengths=False, veto=False,
           shared=False, early=False):
    methods = CLIPPING if clipping else GUARDS if guards else RECOVER
    modes = ("double_turn", "resume", "still", "flat")
    extra = []
    movement = lengths or shared or early
    departure = anchor or movement or veto
    if departure:
        methods = LENGTHS if lengths else VETO if veto else ANCHOR
        if early or shared:
            methods = EARLY if early else COLUMNS
        modes += ("depart",)
        extra.append("near_probes")
    if movement:
        extra.extend(("probes", "returns", "wrong_returns", "travel_mean"))
    if veto:
        extra.extend(("withheld", "wrong_withheld"))
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["noise", "light", "model", "motion", "method", "n", "active_pct",
                     "active_mae", "rest_mae", "failed", "held", "late", "moves", "finishes",
                     "wrong_finish", "in_motion", "wrong_in_motion"] + extra)
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for profile in PROFILES:
            for light in ("normal", "dim"):
                for mode in modes:
                    signs = (0,) if mode in ("still", "flat") else (-1, 1)
                    metrics = {key: [] for key in methods}
                    for sign in signs:
                        for seed in seeds:
                            truth, traces, _ = episode(scan, model, light, mode, seed, sign,
                                                       profile, methods=methods)
                            restart = resume_time(seed) if mode in ("resume", "depart") else None
                            for key, trace in traces.items():
                                values = score(truth, trace, restart)
                                if departure:
                                    values += (near_probes(truth, trace),)
                                if movement:
                                    values += (sum(s.probe for s in trace.steps), len(trace.returns),
                                               trace.wrong_returns, trace.movement()[0])
                                if veto:
                                    values += (len(trace.withheld), trace.wrong_withheld)
                                metrics[key].append(values)
                    for method, results in metrics.items():
                        columns = list(zip(*results, strict=True))
                        averages = (0, 1, 2, len(columns)-1) if movement else (0, 1, 2)
                        writer.writerow([profile, light, model, mode, method, len(results),
                                         *(round(mean(c), 3) if i in averages else sum(c)
                                           for i, c in enumerate(columns))])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--guards", action="store_true", help="check both defocus directions")
    group.add_argument("--clipping", action="store_true", help="estimate noise at each chart phase")
    group.add_argument("--anchor", action="store_true", help="test contrast loss before restarting")
    group.add_argument("--lengths", action="store_true", help="shorten ambiguous dim probes near focus")
    group.add_argument("--veto", action="store_true", help="check a disputed finishing move")
    group.add_argument("--shared", action="store_true", help="compare shared column corrections")
    group.add_argument("--early", action="store_true", help="allow one strong reading to restart tracking")
    args = parser.parse_args()
    start = 147000 if args.anchor else 143000 if args.clipping else 139000 if args.guards else 136000
    if args.lengths:
        start = 161000
    if args.veto:
        start = 163000
    if args.shared:
        start = 166000
    if args.early:
        start = 170000
    dev_count = 30 if args.early else 20
    seeds = range(start, start+100) if args.validation else range(start-1000, start-1000+dev_count)
    report(seeds, sys.stdout, guards=args.guards, clipping=args.clipping,
           anchor=args.anchor, lengths=args.lengths, veto=args.veto, shared=args.shared, early=args.early)
