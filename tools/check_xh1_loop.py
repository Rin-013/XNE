"""Compare sustained focus on paired synthetic charts. No camera or firmware I/O."""
import argparse
import csv
from dataclasses import dataclass
from math import ceil
from statistics import mean, median
import sys

from .check_xh1_feedback import FRAME, TRAVEL, observations, schedules, setup
from .check_xh1_forecast import CONTINUING_MOTION
from .xh1_loop import LAG, PROFILE, Tracker
from .xh1_feedback import Revision
from .xh1_travel import UPPER, Motion

METHODS = ("single", "range", "immediate", "guarded")
RESTART = ("single", "guarded", "calibrated", "fast")
PERSIST = ("guarded", "calibrated", "persist", "rapid")
FIRST, STOP, END = 12, 20, 35


@dataclass
class Trace:
    positions: list
    steps: list
    previous_sign: int
    ready: float

    def movement(self, end=END):
        """Count travel after the initial path, including partial final moves."""
        sign = self.previous_sign
        travel = turns = after_stop = late = 0
        for step in self.steps:
            moved = step.sample(end)[0]-step.origin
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


@dataclass(frozen=True)
class Approach:
    motion: Motion | Revision
    epoch: float

    @property
    def tail(self):
        return self.motion.tail if isinstance(self.motion, Revision) else self.motion

    def sample(self, frame):
        return self.motion.sample(frame-self.epoch)


def fixture(scan, model, light, mode, seed, sign, *, noise_profile="constant", end=END):
    import numpy as np

    if mode == "mismatch":
        sign = 0
    original, options, target, render = setup(scan, model, light, mode, seed, sign, study="hold",
                                             noise_profile=noise_profile)
    motion = options["hold"] or original
    request = scan[0]["tick"]-scan[1]
    if (request+TRAVEL+FRAME-1)//FRAME != FIRST:
        raise ValueError("Unexpected first scored frame")
    approach = Approach(motion, request/FRAME)
    tail = approach.tail
    initial = [approach.sample(i)[0] for i in range(FIRST, end+1)]
    finish = tail.restart + tail.brake + tail.ramp if tail.velocity else tail.duration
    ready = request/FRAME + finish + PROFILE.pause
    previous_sign = 1 if tail.velocity > 0 else -1 if tail.endpoint < UPPER or tail.velocity else 0
    delays = schedules(seed, end+1)["loss"]
    noise = np.random.default_rng([seed, 5]).normal(size=(end-FIRST+1, 48, 64))

    def scene(t):
        return target(scan[1]+(t if mode in CONTINUING_MOTION else min(t, STOP))*FRAME)

    return initial, ready, previous_sign, delays, noise, render, scene, approach


def trial(scan, model, light, mode, seed, sign, *, methods=METHODS):
    initial, ready, previous_sign, delays, noise, render, scene, _ = fixture(
        scan, model, light, mode, seed, sign)

    def image(i, position):
        # Reuse the exposure geometry after the stop, with new noise every frame.
        return render(min(i, STOP), position, noise=noise[i-FIRST], mismatch=mode == "mismatch")

    traces = {m: replay(initial, ready, previous_sign, model, m, delays, image) for m in methods}
    truth = [scene(i) for i in range(FIRST, END+1)]
    return truth, traces


def scores(cases, method):
    moving, stopped, times, held = [], [], [], []
    steps = probes = turns = after_stop = late = 0
    early = renewed = 0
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
        if any(max(rest[i:i+3]) <= 32 for i in range(6)):
            early += 1
            renewed += final
    def p95(values):
        return sorted(values)[ceil(.95*len(values))-1]
    def percent(errors):
        return round(100*sum(e <= 32 for e in errors)/len(errors), 2)
    return [len(cases), percent(moving), round(mean(moving), 2), percent(stopped),
            round(mean(stopped), 2), round(p95(stopped), 2), len(cases)-len(times),
            median(times) if times else "", p95(times) if times else "", sum(held),
            steps, probes, round(mean(travel), 2), turns, after_stop, late, early, renewed]


def report(seeds, output, *, restart=False, persist=False):
    restart = restart or persist
    writer = csv.writer(output, lineterminator="\n")
    extra = ["model"] if restart else []
    metrics = ["early_success", "renewed"] if restart else []
    writer.writerow(["light", "motion", *extra, "method", "n", "moving_pct", "moving_mae", "stop_pct",
                     "stop_mae", "stop_p95", "failed", "median_delay", "p95_delay", "held",
                     "moves", "probes", "extra_travel", "reversals", "post_stop", "late", *metrics])
    scans = []
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        scans.append((scan, model))
    modes = ("moving", "blind_reverse", "slow", "still")
    methods = PERSIST if persist else RESTART if restart else METHODS
    if restart:
        modes += ("mismatch",)
    for light in ("normal", "dim"):
        for mode in modes:
            signs = (0,) if mode in ("still", "mismatch") else (-1, 1)
            pooled = []
            for scan, model in scans:
                cases = [trial(scan, model, light, mode, seed, sign, methods=methods)
                         for sign in signs for seed in seeds]
                if restart:
                    for method in methods:
                        writer.writerow([light, mode, model, method, *scores(cases, method)])
                else:
                    pooled.extend(cases)
            if not restart:
                for method in methods:
                    writer.writerow([light, mode, method, *scores(pooled, method)[:-2]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    studies = parser.add_mutually_exclusive_group()
    studies.add_argument("--persist", action="store_true", help="require persistent blur near focus")
    studies.add_argument("--restart", action="store_true", help="compare calibrated restart thresholds")
    args = parser.parse_args()
    start = 108000 if args.persist else 106000 if args.restart else 103000
    seeds = range(start, start+100) if args.validation else range(102000, 102020)
    report(seeds, sys.stdout, restart=args.restart, persist=args.persist)
