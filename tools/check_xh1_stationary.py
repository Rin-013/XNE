"""Compare a separate stationary virtual lens schedule with the archived AF-C runs.

No guest commands are modified. Stop scoring the alternate path on loss of
feedback or focus. There is no recorded recovery trajectory after divergence.
"""
from contextlib import closing
import argparse
import csv
import math
import sys

from .check_xh1_response import events
from .check_xh1_sequence import decisions, drives, render, selection
from .xh1_live_view import FRAME, RELEASE, grating_score, score_tracking, track_target

PROFILES = ("fixed", "move", "reverse", "occluded")
# A four-pixel Gaussian stripe doubles the spatial frequency.
LIMITS = {8: grating_score(32), 4: grating_score(64)}


def coarse(error):
    """Hypothetical second grating at 32 pixels, same gain and Gaussian blur."""
    return round(96 * 1024 * math.exp(-.5*(error*math.pi/4096)**2))


def qualifies(fine, reference, clipped, rule, period=8):
    """Known full-light chart. The optional coarse reading must be simultaneous."""
    limit = LIMITS[period]
    if type(fine) is not int or not 0 < fine <= 2*96*1024:
        return False
    if rule == "fine":
        return fine >= limit
    if rule not in ("ratio", "guard"):
        raise ValueError("Unknown chart rule")
    if type(reference) is not int or not 48*1024 <= reference <= 2*96*1024:
        return False
    # Reject black clipping or implausible excess fine contrast on this chart.
    if rule == "guard" and (clipped or reference*coarse(32) < limit*fine):
        return False
    return fine*coarse(32) >= limit*reference


def windows(profile, rows):
    starts = {move[0] for move in rows}
    pending = [r for p, r in events() if p == profile and r["request"] in starts]
    if len(pending) != 2:
        raise ValueError("Missing original feedback windows")
    with closing(decisions(profile, rows)) as choices:
        for r, (tick, guest, chosen) in zip(pending, choices):
            if (tick, guest) != (r["request"], r["position"]):
                raise ValueError("Mismatched approach")
            yield r, chosen


def observe(row, readings, *, rule="fine", period=8):
    """One fresh, timely observation per period, starting before rescan mode.

    Only the first mode deadline is archived. Repeat that phase until S1
    release. Never extend a recommendation on a missing, late or stale score.
    """
    stream = iter(readings)
    for i, frame in enumerate(range(row["frame"], RELEASE, FRAME)):
        deadline = row["mode"] + i*FRAME
        if deadline >= RELEASE:
            break
        reading = next(stream, None)
        if reading is None:
            return deadline, "unavailable"
        captured, read, fine, reference, clipped = reading
        if (type(captured) is not int or type(read) is not int
                or captured != frame or not frame <= read < deadline):
            return deadline, "unavailable"
        if not qualifies(fine, reference, clipped, rule, period):
            return deadline, "contrast"
    return RELEASE, "release"


def simulated(row, position, target, *, gain=1, texture=1):
    """Generate new feedback at the original read latency after a branch."""
    for i, frame in enumerate(range(row["frame"], RELEASE, FRAME)):
        error = position - target(frame)
        fine = round(grating_score(error)*gain*texture)
        yield frame, row["read"] + i*FRAME, fine, round(coarse(error)*gain), False


def replay(profile, *, correction=True, monitor=True):
    """Try the first qualifying approach, with no access to the next scan."""
    rows = drives(profile)
    if not monitor:
        changes = selection(profile, rows) if correction else {}
        return score_tracking(render(rows, changes), profile), 0
    changes = {}
    with closing(windows(profile, rows)) as candidates:
        for row, chosen in candidates:
            if correction and chosen != row["position"]:
                changes[row["request"]] = chosen
            else:
                chosen = row["position"]
            stream = simulated(row, chosen, lambda t: track_target(profile, t))
            stop, reason = observe(row, stream)
            if stop == row["mode"]:
                continue
            if reason != "release":
                raise ValueError("No full-sequence score after monitoring ends")
            retained = [move for move in rows if move[0] < row["mode"]]
            skipped = sum(row["mode"] <= t < RELEASE for t, *_ in rows)
            return score_tracking(render(retained, changes), profile), skipped
    return score_tracking(render(rows, changes), profile), 0


def sequences():
    for name in PROFILES:
        for adjust in (False, True):
            for watch in (False, True):
                result, skipped = replay(name, correction=adjust, monitor=watch)
                print(name, adjust, watch, skipped, result)


def noisy(row, position, rate, seed, condition, period=8):
    """Generate two-band images after a stop or renewed movement at the read frame."""
    import numpy as np
    from .check_xh1_chart import chart
    from .xh1_chart import measure

    rng = np.random.default_rng(seed)
    phases = rng.uniform(0, math.tau, 2)
    columns = rng.standard_normal((1, 64))
    readings = []
    for i, frame in enumerate(range(row["frame"], RELEASE, FRAME)):
        # Target starts moving just after the initial observation.
        error = position - (1408 + rate*i)
        crop = chart(error, False, phases, rng.standard_normal((48, 64)), condition,
                     signal_noise=True, columns=columns, fine_period=period)
        bands = measure(crop, correct=True, local=True, columns="shared", fine_period=period)
        # Convert modulation into the nominal fixture units, not real lens data.
        fine, ref = (None, None) if bands is None else (round(x*110*1024) for x in bands)
        readings.append((frame, row["read"] + i*FRAME, fine, ref, crop.count(0) >= 16))
    return readings


def stress(seeds, validation=False, period=8):
    """Score initial eligibility, early exits and renewals after focus was lost."""
    row, position = list(windows("move", drives("move")))[-1]
    rates = (0, -48, 48, -8, 8) if validation else (0, -48, 48)
    rules = ("fine", "ratio", "guard") if validation else ("fine", "ratio")
    for seed in seeds:
        for light in ("normal", "dim", "mismatch"):
            for rate in rates:
                readings = noisy(row, position, rate, seed, light, period)
                for rule in rules:
                    stop, reason = observe(row, readings, rule=rule, period=period)
                    accepted = sum(row["mode"]+i*FRAME < stop for i in range(len(readings)))
                    wrong = sum(abs(position-(1408+rate*i)) > 32 for i in range(accepted))
                    yield seed, light, rate, rule, accepted, wrong, reason


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--noise", action="store_true")
    group.add_argument("--validation", action="store_true")
    group.add_argument("--periods", action="store_true")
    args = parser.parse_args()
    if args.noise or args.validation or args.periods:
        out = csv.writer(sys.stdout, lineterminator="\n")
        fields = ("seed", "light", "rate", "rule", "accepted", "wrong", "stop")
        if args.periods:
            out.writerow(("period", *fields))
            for period in (8, 4):
                for result in stress(range(223000, 223100), True, period):
                    out.writerow((period, *result))
        else:
            out.writerow(fields)
            start = 222000 if args.validation else 221000
            out.writerows(stress(range(start, start+100), args.validation))
    else:
        sequences()
