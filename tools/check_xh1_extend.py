"""Compare one fresh forward correction after a capped virtual return."""
import argparse
import csv
from itertools import chain
from statistics import mean
import sys

from .check_xh1_resume import episode, near_probes, observations, resume_time, score
from .check_xh1_rounding_loop import FIRST, before
from .xh1_loop import LAG

PROFILES = ("signal_before_rounding", "raf_1x", "raf_4x", "columns")
METHODS = ("local_guard", "extend")
RECHECK = ("local_guard", "after_hold", "recheck")
RETREAT = ("local_guard", "recheck", "retreat")
METRICS = ("failed", "held", "late", "near_probes", "moves", "wrong_finishes",
           "extensions", "wrong_extensions", "wrong_returns", "active_mae")


def results(truth, trace):
    _, error, _, failed, held, late, moves, _, wrong, *_ = score(truth, trace)
    wrong_extensions = sum(s.start in trace.wrong_starts for s in trace.extensions)
    return (failed, held, late, near_probes(truth, trace), moves, wrong,
            len(trace.extensions), wrong_extensions, trace.wrong_returns, error)


def cases(scan, model, light, profile, seed, *, after_hold=False, late=False, recheck=False,
          retreat=False):
    restart = resume_time(seed)
    recheck = recheck or retreat
    after_hold = after_hold or recheck or late
    methods = RECHECK[:2] if after_hold else METHODS
    if recheck:
        methods = RETREAT if retreat else RECHECK
    modes = ("still", "flat", "depart", "resume") + (("turnback",) if after_hold else ())
    if late:
        modes = ("late_return", "variable_return") if recheck else ("late_return",)
        parents = {}
    for mode in modes:
        for sign in ((0,) if mode in ("still", "flat") else (-1, 1)):
            truth, traces, _ = episode(scan, model, light, mode, seed, sign, profile, methods=methods)
            base, trial = traces[methods[0]], traces[methods[-1]]
            if late:
                if sign not in parents:
                    parents[sign] = episode(scan, model, light, "depart", seed, sign,
                                            profile, methods=methods)
                original, parent, _ = parents[sign]
                stop = 31 if mode == "late_return" else 33
                if (original[:29-FIRST] != truth[:29-FIRST] or truth[stop-FIRST] == truth[28-FIRST]
                        or len(set(truth[stop-FIRST:])) != 1):
                    raise ValueError("Incorrect second departure")
                # Include the drive queued from the last common observation.
                through_launch = 28+LAG+.001
                for method in methods:
                    if before(traces[method], through_launch) != before(parent[method], through_launch):
                        raise ValueError("Changed trajectory before second departure")
            if mode == "still":
                stationary = [before(t, restart) for t in traces.values()]
            if mode in ("depart", "turnback") and stationary != [before(t, restart) for t in traces.values()]:
                raise ValueError("Changed trajectory before departure")
            start = trial.extensions[0].start if trial.extensions else float("inf")
            if before(base, start) != before(trial, start):
                raise ValueError("Paths differ before the first extension")
            if retreat:
                veto = trial.retreats[0]+LAG if trial.retreats else float("inf")
                if before(traces["recheck"], veto) != before(trial, veto):
                    raise ValueError("Paths differ before the first veto")
            elif recheck:
                reverse = trial.rechecks[0].start if trial.rechecks else float("inf")
                if before(traces["after_hold"], reverse) != before(trial, reverse):
                    raise ValueError("Paths differ before the first settled reversal")

            def metrics(trace):
                values = results(truth, trace)
                if recheck:
                    values += (len(trace.rechecks), trace.wrong_rechecks)
                if retreat:
                    values += (len(trace.retreats),)
                if not late:
                    return values
                errors = [abs(round(x)-y) for x, y in zip(trace.positions[-3:], truth[-3:])]
                return (*values, int(max(errors) <= 32), errors[-1])

            yield (mode, sign), tuple(metrics(traces[m]) for m in methods)


def report(seeds, profiles, out, *, raw=False, after_hold=False, late=False, recheck=False,
           retreat=False):
    writer = csv.writer(out, lineterminator="\n")
    recheck = recheck or retreat
    labels = RETREAT if retreat else RECHECK if recheck else METHODS
    metrics = METRICS + (("rechecks", "wrong_rechecks") if recheck else ())
    metrics += ("vetoes",) if retreat else ()
    metrics += ("final_three", "final_mae") if late else ()
    averages = {i for i, name in enumerate(metrics*len(labels)) if name.endswith("_mae")}
    comparison = "recheck" if retreat else "hold"
    writer.writerow(("noise", "model", "light", "motion", "direction", "seed" if raw else "n",
                     *(m+"_"+field for m in labels for field in metrics),
                     "recoveries_gained", "recoveries_lost", "holds_lost",
                     *(("gained_vs_"+comparison, "lost_vs_"+comparison) if recheck else ())))
    for profile in profiles:
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = (s for s in observations() if s[0]["run"] == name)
            for light in ("normal", "dim"):
                groups = {}
                for seed in seeds:
                    for key, runs in cases(scan, model, light, profile, seed,
                                           after_hold=after_hold, late=late, recheck=recheck,
                                           retreat=retreat):
                        baseline, new = runs[0], runs[-1]
                        change = baseline[0]-new[0]
                        values = (*chain.from_iterable(runs), int(change > 0), int(change < 0),
                                  int(baseline[1] > new[1]))
                        if recheck:
                            delta = runs[1][0]-new[0]
                            values += (int(delta > 0), int(delta < 0))
                        if raw:
                            writer.writerow((profile, model, light, *key, seed, *values))
                        else:
                            groups.setdefault(key, []).append(values)
                for key, rows in groups.items():
                    summary = [round(mean(column), 3) if i in averages
                               else sum(column) for i, column in enumerate(zip(*rows, strict=True))]
                    writer.writerow((profile, model, light, *key, len(rows), *summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--after-hold", action="store_true", help="require three focused readings before a probe")
    parser.add_argument("--late", action="store_true", help="turn back after frame 28 with the hold check")
    parser.add_argument("--recheck", action="store_true", help="test one settled reverse after an extension")
    parser.add_argument("--retreat", action="store_true", help="skip extensions on a visible retreat")
    parser.add_argument("--raw", action="store_true", help="one row per paired seed")
    parser.add_argument("--profile", choices=PROFILES)
    args = parser.parse_args()
    start = 238000 if args.after_hold or args.late else 237000
    if args.retreat:
        start = 240000
    elif args.recheck:
        start = 239000
    seeds = range(start, start+100) if args.validation else range(236000, 236020)
    report(seeds, [args.profile] if args.profile else PROFILES, sys.stdout,
           raw=args.raw, after_hold=args.after_hold, late=args.late, recheck=args.recheck,
           retreat=args.retreat)
