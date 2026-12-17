"""Paired synthetic focus scores up to the next archived guest command."""
import argparse
import csv
from math import ceil, tau
import socket
from statistics import mean
import sys
from typing import NamedTuple

from .check_xh1_chart import chart
from .check_xh1_delivery import schedules as delivery
from .check_xh1_forecast import TRAVEL
from .check_xh1_interrupt import FRAME, PROFILES, launch
from .check_xh1_tail import replay_guest, schedules
from .xh1_chart import defocus, measure
from .xh1_loop import Reachable, candidates
from .xh1_travel import interrupt

METHODS = ("hold", "long", "short", "wait")
TREND = ("hold", "wait", "drift", "lead")
DEFERRED = ("delay", "growth", "fine")
LATER = ("hold", "wait", "lead", *DEFERRED)
APPROACH = ("hold", "wait", "brake", "project")
MIDDLE = ("hold", "wait", "project", "middle")
CAPPED = ("hold", "wait", "project", "cap")
FORECAST_TIME = {"brake": None, "project": TRAVEL/FRAME, "middle": TRAVEL/FRAME+1,
                 "cap": TRAVEL/FRAME}
MODES = ("still", "moving", "stop", "reverse", "flat")


class Preview(NamedTuple):
    capture: float
    arrival: float
    rate: int
    drift: int
    distance: int
    history: Reachable
    fine: float | None


def target(time, velocity, onset, mode):
    if mode in ("still", "flat"):
        return 1408.
    end = time if mode == "moving" else min(time, 3.75)
    back = max(0., time-3.75) if mode == "reverse" else 0.
    return 1408 + velocity * (max(0., end-onset) - back)


def rate_for(history, endpoint):
    """Require the entire reachable range to lie beyond the same side of focus."""
    if history is None or not history.choices:
        return 0
    lower, upper = min(history.choices)-endpoint, max(history.choices)-endpoint
    if lower > history.uncertainty:
        return min(64, round(lower))
    if upper < -history.uncertainty:
        return max(-64, round(upper))
    return 0


def drift_rate(window, endpoint):
    """Predict from three earlier positions only while the latest crop is near focus."""
    if len(window) != 4 or window[-1].frame - window[0].frame != 3:
        return 0
    if any(h.uncertainty != 32 or not h.choices for h in window):
        return 0
    if any(abs(y-endpoint) > 64 for y in window[-1].choices):
        return 0
    if any(len(h.choices) != 1 for h in window[:-1]):
        return 0
    a, b, c = (next(iter(h.choices)) for h in window[:-1])
    if (b-a)*(c-b) <= 0 or min(abs(b-a), abs(c-b)) <= 8:
        return 0
    return max(-32, min(32, round((c-a)/2)))


def updates(motion, times, seed, truth, model, light, flat, *, later=False):
    """Render the uncorrected approach. Each arm reads only until its first move."""
    import numpy as np

    rng = np.random.default_rng([seed, 9])
    phases = rng.uniform(0, tau, size=2)
    columns = np.random.default_rng([seed, 8]).normal(size=64)
    delays = delivery(seed, len(times))["loss"]
    history = None
    window = []
    for i, t in enumerate(times):
        delay = delays[i]
        noise = rng.normal(size=(48, 64))
        if delay is None:
            yield None
            continue
        exposure = [t - (k+.5)/64 for k in range(8)]
        positions = [motion.sample(u)[0] for u in exposure]
        error = tuple(x-truth(u) for x, u in zip(positions, exposure))
        crop = chart(error, model == "disc", phases, noise, light, flat=flat,
                     signal_noise=True, columns=columns)
        distance = defocus(model, crop, local=True, columns="shared")
        if distance is None:
            yield None
            continue
        floor = 64 if crop.count(0) >= 16 else 32
        possible = candidates(mean(positions), distance)
        history = (Reachable(i, possible, floor) if history is None
                   else history.advance(i, possible, floor))
        window = window[-3:] + [history]
        fine = measure(crop)[0] if later and floor == 32 and t >= motion.duration else None
        yield Preview(t, t + delay/FRAME, rate_for(history, motion.endpoint),
                      drift_rate(window, motion.endpoint), distance, history, fine)


def decision(motion, times, readings, wait, multiplier=0):
    """Use the last scheduled capture, without substituting an older lost frame."""
    start = motion.restart
    if wait:
        index = next(i for i, t in enumerate(times) if t >= motion.duration)
    else:
        index = max(i for i, t in enumerate(times) if t < start)
    update = readings[index]
    if update is None:
        return None
    capture, arrival, rate, drift = update[:4]
    rate = rate or multiplier * drift
    if wait:
        start = max(start, arrival + 1/FRAME)
    if not rate or not start-1 < capture <= arrival < start:
        return None
    return capture, arrival, rate, start


def deferred(motion, first, later, method):
    """Check a motion hypothesis against a fresh preview before launching once."""
    if (first is None or first.rate or not first.drift or later is None
            or first.fine is None or later.fine is None
            or later.history.frame != first.history.frame + 1
            or not first.capture <= first.arrival < later.capture <= later.arrival
            or not any((y-motion.endpoint)*first.drift > 0 for y in later.history.choices)):
        return None
    if method == "growth" and later.distance <= first.distance:
        return None
    if method == "fine" and later.fine >= first.fine:
        return None
    start = max(motion.restart, later.arrival + 1/FRAME)
    if start >= later.capture + 1:
        return None
    return later.capture, later.arrival, 2*first.drift, start


def capped_tick(motion, profile, earliest, deadline):
    """First optional chart stop within 32 units. Never schedule a fault abort."""
    # On this descending approach, the full-brake stop moves monotonically
    # toward the endpoint because the approach respects the acceleration bound.
    lo = ceil(earliest * FRAME)
    hi = ceil(deadline * FRAME)
    while lo < hi:
        mid = (lo + hi)//2
        if interrupt(motion, mid/FRAME, profile).position > motion.endpoint + 32:
            lo = mid + 1
        else:
            hi = mid
    return lo/FRAME if lo/FRAME < deadline else None


def brake_time(motion, profile, previous, current, *, project_to=None, capped=False):
    """Cancel only if a bounded stop is closer to every estimated position."""
    if current is None or current.history.uncertainty != 32 or not current.history.choices:
        return None
    now = current.arrival + 1/FRAME
    deadline = min(current.capture+1, TRAVEL/FRAME, motion.duration)
    if not 0 <= current.capture <= current.arrival < now < deadline:
        return None
    stop = interrupt(motion, now, profile)
    if stop.position <= motion.endpoint:
        return None
    lower = min(current.history.choices)
    if (project_to is not None and previous is not None and previous.history.uncertainty == 32
            and len(previous.history.choices) == len(current.history.choices) == 1
            and previous.history.frame+1 == current.history.frame
            and previous.capture <= previous.arrival < current.capture):
        change = lower - min(previous.history.choices)
        if abs(change) > 12:
            lower += max(-64, min(64, change))*(project_to-current.capture)
    if lower > max(motion.endpoint+32, (motion.endpoint+stop.position)/2):
        return capped_tick(motion, profile, now, deadline) if capped else now
    return None


def trial(record, row, profile, model, light, mode, seed, sign, *, methods=METHODS):
    import numpy as np

    rng = np.random.default_rng(seed)
    onset, speed = rng.uniform(.25, 3), rng.uniform(8, 48)

    def truth(t):
        return target(t, sign*speed, onset, mode)

    request = record[0]["tick"]
    offset = (-request % FRAME)/FRAME
    first = ceil(TRAVEL/FRAME - offset)
    renders = [offset+i for i in range(first, first+3)]
    later = any(name in DEFERRED for name in methods)
    results = {}
    for method in methods:
        channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with channel, peer:
            drive = launch(channel, peer, record, profile)
            if not drive.substituted:
                raise ValueError("Expected an independently verified approach")
            if method == "hold":
                last = ceil(drive.motion.duration - offset)
                end = max(first+1, last) if later else last
                times = [offset+i for i in range(end+1)]
                readings = list(updates(drive.motion, times, seed, truth, model, light,
                                        mode == "flat", later=later))
            if method in FORECAST_TIME:
                now = brake_time(drive.motion, profile, readings[first-2], readings[first-1],
                                 project_to=FORECAST_TIME[method], capped=method == "cap")
                if now is not None:
                    drive.owner.abort()
                    drive.poll(now)
            if method != "hold" and drive.halt is None:
                multiplier = {"drift": 1, "lead": 2}.get(method, 0)
                update = decision(drive.motion, times, readings,
                                  method not in ("long", "short"), multiplier)
                if update is None and method in DEFERRED and last == first:
                    update = deferred(drive.motion, readings[last], readings[last+1], method)
                if update is not None:
                    capture, arrival, rate, start = update
                    drive.start_tracking(rate, capture=capture, arrival=arrival,
                                         limit_to_feedback=method != "long", start=start)
            m = drive.motion
            # Passive observation cannot trigger an expiry poll.
            if renders[-1] >= (int(row["next_tick"])-request)/FRAME:
                raise ValueError("Scoring window crosses a guest command")
            path = drive.halt or m
            errors = [abs(round(path.sample(t)[0])-truth(t)) for t in renders]
            held = max(errors) <= 32
            delta = truth(m.restart)-m.endpoint
            wrong = m.velocity*delta < 0 and abs(delta) > 32
            moved = abs(path.sample(renders[-1])[0]-m.endpoint)
            braked = drive.halt is not None
            busy = replay_guest(drive, row) != "next"
            late = not busy and drive.returned.duration*FRAME > TRAVEL
            results[method] = (held and not busy, held, errors[-1] <= 32, errors[-1],
                               bool(m.velocity), wrong, busy, moved, late)
            if methods in (APPROACH, MIDDLE, CAPPED):
                results[method] += (errors[0] <= 32, braked)
    return results


def report(seeds, output, *, methods=METHODS):
    record, row = next(pair for pair in schedules() if pair[1]["run"] == "move_1")
    writer = csv.writer(output, lineterminator="\n")
    header = ["profile", "model", "light", "mode", "method", "n", "held_and_ready",
              "held", "last_sharp", "last_mae", "launched", "wrong", "busy", "travel", "late"]
    if methods in (APPROACH, MIDDLE, CAPPED):
        header[10:14] = ["tracking", "wrong_tracking", "busy", "endpoint_offset"]
        header.extend(["first_sharp", "braked"])
    writer.writerow(header)
    for name, profile in PROFILES.items():
        for model in ("gaussian", "disc"):
            for light in ("normal", "dim"):
                for mode in MODES:
                    signs = (0,) if mode in ("still", "flat") else (-1, 1)
                    cases = [trial(record, row, profile, model, light, mode, seed, sign, methods=methods)
                             for sign in signs for seed in seeds]
                    for method in methods:
                        metrics = zip(*(case[method] for case in cases), strict=True)
                        writer.writerow([name, model, light, mode, method, len(cases),
                                         *(round(mean(c), 5) if i in (3, 7) else sum(c)
                                           for i, c in enumerate(metrics))])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--trend", action="store_true", help="test anticipation on separate seeds")
    group.add_argument("--later", action="store_true", help="check drift with a later preview")
    group.add_argument("--approach", action="store_true", help="test braking before arrival")
    group.add_argument("--middle", action="store_true", help="compare braking forecast horizons")
    group.add_argument("--cap", action="store_true", help="limit the braking position change")
    args = parser.parse_args()
    if args.cap:
        report(range(211000, 211100) if args.validation else range(210000, 210010),
               sys.stdout, methods=CAPPED)
    elif args.middle:
        report(range(208000, 208100) if args.validation else range(207000, 207010),
               sys.stdout, methods=MIDDLE)
    elif args.approach:
        report(range(205000, 205100) if args.validation else range(204000, 204010),
               sys.stdout, methods=APPROACH)
    elif args.later:
        report(range(202000, 202100) if args.validation else range(201000, 201010),
               sys.stdout, methods=LATER)
    elif args.trend:
        report(range(199000, 199100) if args.validation else range(198000, 198010),
               sys.stdout, methods=TREND)
    else:
        report(range(196000, 196100) if args.validation else range(195000, 195010), sys.stdout)
