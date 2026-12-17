"""Compare one fresh forward correction after a capped virtual return."""
import argparse
import csv
from statistics import mean
import sys

from .check_xh1_resume import episode, near_probes, observations, resume_time, score
from .check_xh1_rounding_loop import before

PROFILES = ("signal_before_rounding", "raf_1x", "raf_4x", "columns")
METHODS = ("local_guard", "extend")
METRICS = ("failed", "held", "late", "near_probes", "moves", "wrong_finishes",
           "extensions", "wrong_extensions", "wrong_returns", "active_mae")


def results(truth, trace):
    _, error, _, failed, held, late, moves, _, wrong, *_ = score(truth, trace)
    wrong_extensions = sum(s.start in trace.wrong_starts for s in trace.extensions)
    return (failed, held, late, near_probes(truth, trace), moves, wrong,
            len(trace.extensions), wrong_extensions, trace.wrong_returns, error)


def cases(scan, model, light, profile, seed, *, after_hold=False):
    restart = resume_time(seed)
    methods = ("local_guard", "after_hold") if after_hold else METHODS
    modes = ("still", "flat", "depart", "resume") + (("turnback",) if after_hold else ())
    for mode in modes:
        for sign in ((0,) if mode in ("still", "flat") else (-1, 1)):
            truth, traces, _ = episode(scan, model, light, mode, seed, sign, profile, methods=methods)
            base, trial = (traces[m] for m in methods)
            if mode == "still":
                stationary = [before(t, restart) for t in (base, trial)]
            if mode in ("depart", "turnback") and stationary != [before(t, restart) for t in (base, trial)]:
                raise ValueError("Changed trajectory before departure")
            start = trial.extensions[0].start if trial.extensions else float("inf")
            if before(base, start) != before(trial, start):
                raise ValueError("Paths differ before the first extension")
            yield (mode, sign), (results(truth, base), results(truth, trial))


def report(seeds, profiles, out, *, raw=False, after_hold=False):
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("noise", "model", "light", "motion", "direction", "seed" if raw else "n",
                     *(m+"_"+field for m in METHODS for field in METRICS),
                     "recoveries_gained", "recoveries_lost", "holds_lost"))
    for profile in profiles:
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = (s for s in observations() if s[0]["run"] == name)
            for light in ("normal", "dim"):
                groups = {}
                for seed in seeds:
                    for key, (baseline, new) in cases(scan, model, light, profile, seed, after_hold=after_hold):
                        change = baseline[0]-new[0]
                        values = (*baseline, *new, int(change > 0), int(change < 0),
                                  int(baseline[1] > new[1]))
                        if raw:
                            writer.writerow((profile, model, light, *key, seed, *values))
                        else:
                            groups.setdefault(key, []).append(values)
                for key, rows in groups.items():
                    summary = [round(mean(column), 3) if i in (len(METRICS)-1, 2*len(METRICS)-1)
                               else sum(column) for i, column in enumerate(zip(*rows, strict=True))]
                    writer.writerow((profile, model, light, *key, len(rows), *summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--after-hold", action="store_true", help="require three focused readings before a probe")
    parser.add_argument("--raw", action="store_true", help="one row per paired seed")
    parser.add_argument("--profile", choices=PROFILES)
    args = parser.parse_args()
    start = 238000 if args.after_hold else 237000
    seeds = range(start, start+100) if args.validation else range(236000, 236020)
    report(seeds, [args.profile] if args.profile else PROFILES, sys.stdout,
           raw=args.raw, after_hold=args.after_hold)
