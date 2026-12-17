"""Test one mid-drive correction on synthetic chart images. No hardware or firmware I/O."""
import argparse
import csv
import sys
from math import ceil
from statistics import mean

from .check_xh1_delivery import forecast, observations, schedules, settled_targets
from .check_xh1_forecast import FRAME, TRAVEL, chart_scene
from .xh1_feedback import Preview, consensus, correction, protect_drift, read_pair, revise
from .xh1_travel import NOMINAL, PROFILES, UPPER, plan

PROFILE = PROFILES["pause"]
MODES = ("moving", "late_stop", "late_reverse", "blind_reverse", "slow", "stop",
         "slow_stop", "reverse", "random_stop", "random_reverse")


def prior_slots(samples, delays, clipped, start, decision):
    """Retain capture spacing and reset at a rejected delivered measurement."""
    slots = [None]*3
    for i in range(6, 9):
        if delays[i] is None or start + i*FRAME + delays[i] >= decision:
            continue
        if samples[i] is None or clipped[i]:
            slots = [None]*3
        else:
            slots[i-6] = samples[i]
    return slots


def paths(scan, model, light, mode, seed, sign, *, study="feedback"):
    return setup(scan, model, light, mode, seed, sign, study=study)[:3]


def setup(scan, model, light, mode, seed, sign, *, study, noise_profile="constant"):
    row, start, decision, _ = scan
    request = row["tick"]
    target, sequence, render = chart_scene(scan, model, light, 0 if mode == "still" else sign,
                                          seed, mode, noise_profile=noise_profile)
    clipped = []
    samples = list(sequence(9, 0, 1, clipped))
    delays = schedules(seed, 11)["loss"]
    now, ahead = (forecast(samples, delays[:9], start, decision, clipped=clipped,
                           lead=i)[1] for i in (0, 1))
    first, second = now["clear_turn"], ahead["clear_turn"]
    missing = first is None or second is None
    if missing:
        first = second = row["guest"]
    original = plan(first, second, PROFILE, 64)
    deadline = start + 10*FRAME + FRAME//5
    time = (deadline-request)/FRAME
    pair = []
    for i in (9, 10):
        tick = start + i*FRAME
        lens, _ = original.sample((tick-request)/FRAME)
        displayed = None if delays[i] is None else tick+delays[i]
        pair.append(Preview(lens, tick, displayed, render(i, lens)))
    values = None if missing else read_pair(model, pair, deadline)
    noisy = values is not None and any(f.crop.count(0) >= 16 for f in pair)
    capture = (pair[1].captured-request)/FRAME
    options = {"original": None}
    for label in ("all", "selective"):
        update = correction(original, time, capture, values, noisy, PROFILE,
                            selective=label == "selective")
        # Same revision opportunities, with the original forecast unchanged.
        options[label + "_control"] = (revise(original, time, first, original.velocity, PROFILE)
                                        if update else None)
        options[label] = update
    if study != "feedback":
        for label in ("median", "confirmed"):
            options[label] = consensus(original, time, capture, now["latest"], values, noisy,
                                       PROFILE, confirm=label == "confirmed")
        options["confirmed_control"] = options["all_control"] if options["confirmed"] else None
    if study in ("drift", "hold"):
        history = prior_slots(samples, delays, clipped, start, decision)
        options["preserve"], options["refit"] = protect_drift(
            options["confirmed"], capture, values, noisy, history, PROFILE)
    if study == "hold":
        options["hold"], options["early"] = fixed_paths(options["confirmed"], options["refit"])
    return original, options, target, render


def fixed_paths(confirmed, refit):
    """Hold the revised endpoint, or back up the forecast by one period."""
    if refit == confirmed:
        return confirmed, confirmed
    motion = refit.tail
    early = min(UPPER, max(0, motion.endpoint-motion.velocity))
    return (revise(refit.original, refit.time, motion.endpoint, 0, PROFILE),
            revise(refit.original, refit.time, early, 0, PROFILE))


def trial(scan, model, light, mode, seed, sign, *, study="feedback"):
    original, options, target = paths(scan, model, light, mode, seed, sign, study=study)
    request = scan[0]["tick"]
    _, frames = settled_targets(target, request)
    start = NOMINAL + (-(request+TRAVEL) % FRAME)/FRAME
    results = {}
    for name, update in options.items():
        motion = update or original
        tail = update.tail if update else original
        positions = [motion.sample(start+i)[0] for i in range(3)]
        errors = [abs(round(x)-y) for x, y in zip(positions, frames, strict=True)]
        reverse = tail.velocity > 0 and start+2 > tail.restart
        travel = UPPER - positions[-1]
        if reverse:
            travel += 2*(positions[-1]-tail.endpoint)
        results[name] = (errors, travel, reverse, start < tail.duration, update is not None)
    return results


def report(seeds, output, *, study="feedback"):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["light", "motion", "method", "n", "revised", "held", "gained", "lost",
                     "frame_mae", "p95", "travel", "reversals", "unfinished"])
    scans = []
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        scans.append((scan, model))
    modes = (*MODES, "still") if study != "feedback" else MODES
    for light in ("normal", "dim"):
        for mode in modes:
            signs = (0,) if mode == "still" else (-1, 1)
            cases = [trial(scan, model, light, mode, seed, sign, study=study)
                     for scan, model in scans for sign in signs for seed in seeds]
            baseline = [max(c["original"][0]) <= 32 for c in cases]
            for method in cases[0]:
                errors, travel, reverse, late, revised = zip(*(c[method] for c in cases))
                held = [max(e) <= 32 for e in errors]
                pooled = sorted(x for e in errors for x in e)
                gained = sum(ok and not old for ok, old in zip(held, baseline))
                lost = sum(old and not ok for ok, old in zip(held, baseline))
                writer.writerow([light, mode, method, len(cases), sum(revised), sum(held),
                                 gained, lost, round(mean(pooled), 2),
                                 round(pooled[ceil(.95*len(pooled))-1], 2), round(mean(travel), 2),
                                 sum(reverse), sum(late)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    studies = parser.add_mutually_exclusive_group()
    studies.add_argument("--stops", dest="study", action="store_const", const="stops",
                         help="include three-reading stop tests")
    studies.add_argument("--drift", dest="study", action="store_const", const="drift",
                         help="include slow tracking checks")
    studies.add_argument("--hold", dest="study", action="store_const", const="hold",
                         help="include fixed slow forecasts")
    parser.set_defaults(study="feedback")
    args = parser.parse_args()
    start = {"feedback": 94000, "stops": 96000, "drift": 98000, "hold": 100000}[args.study]
    seeds = range(start, start+250) if args.validation else range(93000, 93050)
    report(seeds, sys.stdout, study=args.study)
