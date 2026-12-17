"""Compare sustained focus on paired synthetic charts. No camera or firmware I/O."""
import argparse
import csv
from dataclasses import dataclass
from math import ceil
from statistics import mean, median
import sys

from .check_xh1_feedback import FRAME, TRAVEL, observations, schedules, setup
from .xh1_loop import LAG, PROFILE, Tracker
from .xh1_travel import UPPER

METHODS = ("single", "range", "immediate", "guarded")
FIRST, STOP, END = 12, 20, 35


@dataclass
class Trace:
    positions: list
    steps: list
    previous_sign: int
    ready: float

    def movement(self):
        """Count travel after the initial path, including partial final moves."""
        sign = self.previous_sign
        travel = turns = after_stop = late = 0
        for step in self.steps:
            moved = step.sample(END)[0]-step.origin
            if not moved:
                continue
            travel += abs(moved)
            new = 1 if moved > 0 else -1
            if sign and sign != new:
                turns += 1
                after_stop += step.start >= STOP
                late += step.start >= 28
            sign = new
        return travel, turns, after_stop, late


def replay(initial, ready, previous_sign, model, method, delays, image):
    """Only a delivered, settled image can trigger a new move."""
    tracker = None if method == "single" else Tracker(method, model)
    trace = Trace([], [], previous_sign, ready)
    for i in range(FIRST, END+1):
        current = trace.steps[-1] if trace.steps else None
        position = current.sample(i)[0] if current else initial[i-FIRST]
        trace.positions.append(position)
        if not tracker or i < FIRST+2 or i < ready or i == END:
            continue
        delay = delays[i]
        crop = image(i, position) if delay is not None and 0 <= delay < LAG*FRAME else None
        step = tracker.observe(i, position, crop)
        if step:
            trace.steps.append(step)
            ready = step.ready
    return trace


def trial(scan, model, light, mode, seed, sign):
    import numpy as np

    original, options, target, render = setup(scan, model, light, mode, seed, sign, study="hold")
    motion = options["hold"] or original
    tail = options["hold"].tail if options["hold"] else original
    request = scan[0]["tick"]-scan[1]
    if (request+TRAVEL+FRAME-1)//FRAME != FIRST:
        raise ValueError("Unexpected first scored frame")
    initial = [motion.sample(i-request/FRAME)[0] for i in range(FIRST, END+1)]
    finish = tail.restart + tail.brake + tail.ramp if tail.velocity else tail.duration
    ready = request/FRAME + finish + PROFILE.pause
    sign = 1 if tail.velocity > 0 else -1 if tail.endpoint < UPPER or tail.velocity else 0
    delays = schedules(seed, END+1)["loss"]
    noise = np.random.default_rng([seed, 5]).normal(size=(END-FIRST+1, 48, 64))

    def image(i, position):
        # Reuse the exposure geometry after the stop, with new noise every frame.
        return render(min(i, STOP), position, noise=noise[i-FIRST])

    traces = {m: replay(initial, ready, sign, model, m, delays, image) for m in METHODS}
    truth = [target(scan[1]+min(i, STOP)*FRAME) for i in range(FIRST, END+1)]
    return truth, traces


def scores(cases, method):
    moving, stopped, times, held = [], [], [], []
    steps = probes = turns = after_stop = late = 0
    travel = []
    for truth, traces in cases:
        trace = traces[method]
        errors = [abs(round(x)-y) for x, y in zip(trace.positions, truth, strict=True)]
        motion, rest = errors[3:STOP-FIRST], errors[STOP-FIRST:]
        moving.extend(motion)
        stopped.extend(rest)
        held.append(max(rest[-8:]) <= 32)
        for i in range(2, len(rest)):
            if max(rest[i-2:i+1]) <= 32:
                times.append(i)
                break
        distance, changes, post, final = trace.movement()
        travel.append(distance)
        steps += len(trace.steps)
        probes += sum(s.probe for s in trace.steps)
        turns += changes
        after_stop += post
        late += final
    def p95(values):
        return sorted(values)[ceil(.95*len(values))-1]
    def percent(errors):
        return round(100*sum(e <= 32 for e in errors)/len(errors), 2)
    return [len(cases), percent(moving), round(mean(moving), 2), percent(stopped),
            round(mean(stopped), 2), round(p95(stopped), 2), len(cases)-len(times),
            median(times) if times else "", p95(times) if times else "", sum(held),
            steps, probes, round(mean(travel), 2), turns, after_stop, late]


def report(seeds, output):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["light", "motion", "method", "n", "moving_pct", "moving_mae", "stop_pct",
                     "stop_mae", "stop_p95", "failed", "median_delay", "p95_delay", "held",
                     "moves", "probes", "extra_travel", "reversals", "post_stop", "late"])
    scans = []
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        scans.append((scan, model))
    for light in ("normal", "dim"):
        for mode in ("moving", "blind_reverse", "slow", "still"):
            signs = (0,) if mode == "still" else (-1, 1)
            cases = [trial(scan, model, light, mode, seed, sign)
                     for scan, model in scans for sign in signs for seed in seeds]
            for method in METHODS:
                writer.writerow([light, mode, method, *scores(cases, method)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    args = parser.parse_args()
    report(range(103000, 103100) if args.validation else range(102000, 102020), sys.stdout)
