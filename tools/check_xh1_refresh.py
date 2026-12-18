"""Offline AF-C replay with one additional settled view after a short step or veto."""
import argparse
import csv
from math import ceil
from pathlib import Path
import sys

from .check_xh1_departure import Departure, scene, scores
from .check_xh1_pursuit import DISC, RAYS, exposure, generated, valid_pair
from .check_xh1_residuals import correlated, read_pair, samples
from .check_xh1_response import rescans
from .pursuit_watchdog import FRAME, READ_PAUSE
from .xh1_blur_fit import BlurCheck
from .xh1_loop import LAG, MAX_STEP, Step, UPPER

RULES = ("native", "cap34", "refresh", "retry")
LIMITS = {"limit16": 16, "limit32": 32}
RECOVERY = ("native", "cap34", "reset", *LIMITS)
RATIOS = {"slow": .875, "strict": .75}
SELECTIVE = ("native", "cap34", "reset", *RATIOS)
FITS = {"fit80": .8, "fit75": .75}
OPTICAL = ("native", "cap34", "slow", *FITS)
ALIGNED = {"align80": .8, "align75": .75}
ALIGNMENT = ("native", "cap34", "fit80", *ALIGNED)
WARNING = 60536  # Simulated delivery after output two.


def project(anchor, position, phase, midpoint, duration, *, follow=False):
    """Estimate from absolute positions and actual midpoint times, never frame IDs."""
    then, old_target, direction = anchor
    if phase is None or midpoint <= then or phase*direction <= (0 if follow else 64):
        return 0
    velocity = (position+phase-old_target)/(midpoint-then)
    if velocity*direction < 20:
        return 0
    lead = (1.5 if follow else 2.5)+duration/2
    distance = round(phase + lead*max(-64, min(64, velocity)))
    distance = max(-MAX_STEP, -position, min(MAX_STEP, UPPER-position, distance))
    return distance if abs(distance) > 32 else 0


def limit_lead(delta, measurement, limit):
    """Shorten a projected move. Never replace a native hold or fine correction."""
    if measurement is None:
        return delta
    phase, _ = measurement
    if abs(phase) <= 32 or phase*delta <= 0:
        return delta
    bound = abs(phase)+limit
    return max(-bound, min(bound, delta))


def slowing(delta, measurement, history, ratio):
    """Remove lead only for a continuing proposal with a drop in measured velocity."""
    first, middle, direction = history
    previous = direction*(middle-first)
    if measurement is None or direction*delta <= 0 or previous < 20:
        return delta
    if direction*(measurement[0]-middle) >= ratio*previous:
        return delta
    return limit_lead(delta, measurement, 0)


def simulate(read, rule, warning, *, initial=1022):
    """Run through output eight. No target, stop time or speed enters the controller."""
    if rule not in (*RULES, *RECOVERY, *RATIOS, *FITS, *ALIGNED):
        raise ValueError("Unknown refresh rule")
    tracker = Departure("native" if rule == "native" else "cap34")
    check = BlurCheck(FITS[rule]) if rule in FITS else None
    if rule in ALIGNED:
        check = BlurCheck(ALIGNED[rule], align=True)
    steps, positions = [], []
    anchor = pending = follow = None
    limited = history = None
    attempted = launched = continued = 0
    pause_until = -1
    for frame in range(10):
        last = steps[-1] if steps else None
        x = last.sample(frame)[0] if last else initial
        if frame >= 2:
            positions.append(round(x))
        if frame == 9:
            break
        ready = last.ready if last else -1
        veto = warning and frame == 3
        if frame-.125 >= ready:
            duration = .5 if frame-.5 >= ready else .125
            pair = read(frame, exposure(frame, duration, x))
            delta, _ = tracker(frame, len(steps)+1, x, duration, pair)
            measurement = tracker.measurement
            if check:
                delta = check.observe(frame, len(steps), x, duration, pair, measurement, delta, veto)
            if limited == (frame, len(steps), x):
                if rule in LIMITS:
                    delta = limit_lead(delta, measurement, LIMITS[rule])
                elif duration == .5:
                    delta = slowing(delta, measurement, history, RATIOS[rule])
            limited = history = None
            if follow is not None and measurement is not None:
                phase, _ = measurement
                proposal = project(follow, x, phase, frame-duration/2, duration, follow=True)
                if proposal and proposal*delta >= 0:
                    delta = proposal
                    continued = 1
            follow = None
            current = None
            if measurement is not None:
                phase, fine = measurement
                current = (frame-duration/2, x+(phase if fine is None else fine))
            if veto:
                # The canceled observation never moves the lens. Use the
                # earlier view as the velocity reference for a new exposure.
                if (delta and anchor is not None and current is not None
                        and anchor[:3] == (frame-1, len(steps), x)):
                    direction = 1 if delta > 0 else -1
                    if rule == "retry":
                        pending = frame, (*anchor[3:], direction)
                    if rule in RATIOS and duration == .5 and anchor[3] == frame-1.25:
                        limited = frame+1, len(steps), x
                        history = anchor[4]-x, measurement[0], direction
                if delta and rule in LIMITS:
                    limited = frame+1, len(steps), x
                if delta and rule == "reset":
                    tracker = Departure("cap34")
                else:
                    tracker.cancel()
                delta = 0
            elif delta:
                steps.append(Step(frame+LAG, x, delta))
                if rule in ("refresh", "retry") and tracker.clipped and current is not None:
                    pending = frame+1, (*current, 1 if delta > 0 else -1)
            anchor = None if delta or current is None or veto else (frame, len(steps), x, *current)

        if veto:
            pause_until = frame*FRAME+WARNING+READ_PAUSE
        if attempted or pending is None or pending[0] != frame:
            continue
        _, reference = pending
        pending = None
        end = frame+.5
        start = end-.125
        last = steps[-1] if steps else None
        if (end > 8 or start*FRAME <= pause_until or
                (last is not None and start < last.ready)):
            continue
        attempted = 1
        position = last.sample(start)[0] if last else initial
        pair = read(end, exposure(end, .125, position))
        if not valid_pair(pair):
            continue
        phase = tracker.native.phase(pair.tobytes())
        midpoint = end-.0625
        delta = project(reference, position, phase, midpoint, .125)
        if delta:
            steps.append(Step(end+LAG, position, delta))
            # Fractional observations do not belong on the integer clock.
            tracker = Departure("cap34")
            anchor = None
            follow = midpoint, position+phase, reference[2]
            launched = 1
    if check:
        return positions, steps, (check.eligible, check.matched, check.shortened)
    return positions, steps, (attempted, launched, continued)


def stress(output, start, noise, *, align=False):
    """Perturb the rendered scene while keeping the fit kernels frozen."""
    import numpy as np

    square = [(x/6, y/6) for x in (1, 3, 5) for y in range(-5, 6, 2)]
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("seed case rule speed stop eligible matched shortened "
                     "moves turns wrong error held final_three overshoot").split())
    cases = [("disc", 1, RAYS, 0), ("clean", 1, RAYS, 0),
             ("smaller", .9, RAYS, 0), ("larger", 1.1, RAYS, 0),
             ("square", 1, square, 0), ("drift", 1, RAYS, .25), ("lateral", 1, RAYS, 1)]
    if align:
        cases += [("left-quarter", 1, RAYS, -.25), ("left", 1, RAYS, -1),
                  ("half", 1, RAYS, .5), ("left-half", 1, RAYS, -.5)]
    rules = ALIGNMENT[1:] if align else ("cap34", "slow", *FITS)
    for seed, (image, _) in generated(start):
        texture = np.asarray(image, float)
        sensors = [samples(bank, seed+100, False) for bank in (noise, noise*.5)]
        clean = [samples(noise*0, seed+100, False)]*2
        for name, scale, rays, drift in cases:
            for speed in (-64, -48, -32, 32, 48, 64):
                for rule in rules:
                    prefix = None
                    for stop in (0, 2.5):
                        target, read = scene(texture, clean if name == "clean" else sensors,
                                             speed, stop, drift, scale=scale*DISC, rays=rays)
                        positions, steps, extra = simulate(read, rule, True)
                        early = [s for s in steps if s.start <= 3.5+LAG]
                        if prefix is not None and early != prefix:
                            raise ValueError("Anticipated an unseen stop")
                        prefix = early
                        writer.writerow((seed, name, rule, speed, stop, *extra,
                                         *scores(steps, target, speed, stop, positions)))


def report(output, start, renders, *, rules=RULES):
    import numpy as np

    noise = read_pair(renders) if renders else correlated(start+200)
    noise *= 3/noise.std()
    if rules in ("stress", "drift"):
        return stress(output, start, noise, align=rules == "drift")
    earliest = min(row["read"]-row["frame"] for _, _, row in rescans())
    writer = csv.writer(output, lineterminator="\n")
    optical = rules in (OPTICAL, ALIGNMENT)
    stats = "eligible matched shortened" if optical else "attempts launched continued"
    writer.writerow((f"seed contrast rule speed lateral warning stop busy {stats} "
                     "moves turns wrong error held final_three overshoot").split())
    for seed, pair in generated(start):
        sensors = [samples(bank, seed+100, False) for bank in (noise, noise*.5)]
        for contrast, image in zip((32, 8), pair):
            texture = np.asarray(image, float)
            for rule in rules:
                def run(speed, stop, warning, lateral=0):
                    target, read = scene(texture, sensors, speed, stop, lateral)
                    positions, steps, extra = simulate(read, rule, warning)
                    early = [s for s in steps if s.start <= 2+LAG]
                    busy = int(bool(early) and ceil((early[-1].ready-3)*FRAME) > earliest)
                    writer.writerow((seed, contrast, rule, speed, lateral, warning, stop, busy,
                                     *extra, *scores(steps, target, speed, stop, positions)))
                    return steps

                for speed in (-64, -56, -48, -40, -32, 32, 40, 48, 56, 64):
                    first = None
                    for warning in (0, 1):
                        moving = run(speed, 0, warning)
                        prefix = [s for s in moving if s.start <= 2+LAG]
                        if first is not None and first != prefix:
                            raise ValueError("Anticipated a warning")
                        first = prefix
                        for stop in ((1, 2.5, 3) if optical or rules == SELECTIVE else (1, 2.5)):
                            stopped = run(speed, stop, warning)
                            a, b = [[s for s in path if s.start <= 1+stop+LAG]
                                    for path in (moving, stopped)]
                            if a != b:
                                raise ValueError("Anticipated an unseen stop")
                for shift in (-2, -1, 0, 1, 2):
                    run(0, 0, 0, shift)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=440000)
    parser.add_argument("--renders", type=Path, nargs=2)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--recovery", action="store_const", const=RECOVERY, dest="rules",
                      help="compare post-veto forecast limits")
    mode.add_argument("--selective", action="store_const", const=SELECTIVE, dest="rules",
                      help="test the response to declining speed")
    mode.add_argument("--optical", action="store_const", const=OPTICAL, dest="rules",
                      help="recheck motion against a previously centered pair")
    mode.add_argument("--stress", action="store_const", const="stress", dest="rules",
                      help="challenge blur fits with motion and mismatched optics")
    mode.add_argument("--aligned", action="store_const", const=ALIGNMENT, dest="rules",
                      help="check motion after horizontal registration")
    mode.add_argument("--drift", action="store_const", const="drift", dest="rules",
                      help="challenge horizontal registration with lateral drift")
    args = parser.parse_args()
    report(sys.stdout, args.seed, args.renders, rules=args.rules or RULES)
