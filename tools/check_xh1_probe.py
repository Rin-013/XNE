"""Compare virtual probe images at matched capture times. No device or firmware I/O."""
import argparse
import csv
import sys
from statistics import mean

from .check_xh1_loop import END, FIRST, FRAME, STOP, Trace, fixture, observations, scores
from .xh1_chart import BAND_SIZE, defocus
from .xh1_loop import LAG, MAX_STEP, Step, Tracker, candidates, match

METHODS = ("settled", "deferred", "queued")
PURSUIT = ("settled", "direct", "follow")
DURATIONS = (.125, .5)


def exposure(frame, duration, position, probe=None):
    """Return physical times and lens positions, without any target information."""
    if duration not in DURATIONS:
        raise ValueError("Unknown virtual exposure")
    times = [frame - duration*(k+.5)/8 for k in reversed(range(8))]
    return [(t, probe.sample(t)[0] if probe else position) for t in times]


def correction(tracker, probe, frame, position, crop, deferred):
    """Try the one moving crop. A rejection preserves the settled fallback."""
    if (not probe.probe or not tracker.pending or tracker.pending[0] != frame-1
            or not probe.start < frame < probe.ready or frame+LAG > probe.ready
            or crop is None or len(crop) != 2*BAND_SIZE):
        return None
    distance = defocus(tracker.model, crop)
    floor = 64 if crop.count(0) >= 16 else 32
    if distance is None or distance <= floor:
        return None
    target = match(tracker.pending[1], candidates(position, distance), 1)
    endpoint = probe.origin + probe.delta
    if target is None or abs(target-endpoint) <= floor:
        return None
    start = frame+1+LAG if deferred else probe.ready
    if start >= END:
        return None
    delta = max(-MAX_STEP, min(MAX_STEP, target-endpoint))
    return Step(start, endpoint, delta)


def continuation(tracker, step, frame, position, crop):
    """Only extend a capped direct move with a unique reachable observation."""
    if (tracker.direct_target is None or step.probe or abs(step.delta) != MAX_STEP
            or step.start != frame-1+LAG or frame+LAG > step.ready
            or crop is None or len(crop) != 2*BAND_SIZE):
        return None
    distance = defocus(tracker.model, crop)
    if distance is None:
        return None
    feasible = [y for y in candidates(position, distance)
                if abs(y-tracker.direct_target) <= 128]
    if len(feasible) != 1:
        return None
    endpoint = step.origin+step.delta
    delta = feasible[0]-endpoint
    floor = 64 if crop.count(0) >= 16 else 32
    if delta*step.delta <= 0 or abs(delta) <= floor or step.ready >= END:
        return None
    return Step(step.ready, endpoint, max(-MAX_STEP, min(MAX_STEP, delta)))


def replay(initial, ready, sign, model, method, delays, image, duration):
    tracker = Tracker("direct" if method in ("direct", "follow") else "guarded", model)
    trace = Trace([], [], sign, ready)
    queued = []
    for i in range(FIRST, END+1):
        current = trace.steps[-1] if trace.steps else None
        position = current.sample(i)[0] if current else initial[i-FIRST]
        trace.positions.append(position)
        if i < FIRST+2 or i == END:
            continue
        during_probe = method in ("queued", "deferred") and current and current.probe
        during_direct = (method == "follow" and tracker.direct_target is not None
                         and current and abs(current.delta) == MAX_STEP)
        moving = (during_probe or during_direct) and current.start < i-duration and i < current.ready
        if not moving and i-duration < ready:
            continue
        delay = delays[i]
        crop = None
        if delay is not None and 0 <= delay < LAG*FRAME:
            samples = exposure(i, duration, position, current if moving else None)
            position = mean(x for _, x in samples)
            crop = image(i, samples)
        if moving:
            if during_direct:
                step = continuation(tracker, current, i, position, crop)
                tracker.direct_target = None
            else:
                step = correction(tracker, current, i, position, crop, method == "deferred")
            if step:
                tracker.pending = None
                queued.append(step)
        else:
            step = tracker.observe(i, position, crop)
        if step:
            trace.steps.append(step)
            ready = step.ready
    return trace, queued


def trial(scan, model, light, mode, seed, sign, *, methods=METHODS):
    initial, ready, previous, delays, noise, render, scene = fixture(
        scan, model, light, mode, seed, sign)
    result = {}
    for duration in DURATIONS:
        # Share pixels only for identical exposure paths in this episode.
        cache = {}
        def image(i, samples):
            key = i, tuple(samples)
            if key not in cache:
                frozen = [(min(t, STOP), x) for t, x in samples]
                cache[key] = render(i, None, noise=noise[i-FIRST], exposure=frozen,
                                    flat=mode == "flat")
            return cache[key]

        paths = {}
        for method in methods:
            paths[method] = replay(initial, ready, previous, model, method, delays, image, duration)
        # Only the scorer sees the independent truth at a command start.
        truth = [scene(i) for i in range(FIRST, END+1)]
        traces = {name: trace for name, (trace, _) in paths.items()}
        starts = {name: [(s.start, s.origin, s.delta, scene(s.start)) for s in queued]
                  for name, (_, queued) in paths.items()}
        result[duration] = truth, traces, starts
    return result


def report(seeds, output, *, pursuit=False):
    methods = PURSUIT if pursuit else METHODS
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["light", "motion", "model", "exposure", "method", "n", "moving_pct",
                     "moving_mae", "stop_pct", "stop_mae", "stop_p95", "failed", "median_delay",
                     "p95_delay", "held", "moves", "probes", "extra_travel", "reversals",
                     "post_stop", "late", "early_success", "renewed", "queued", "wrong_way"])
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for light in ("normal", "dim"):
            for mode in ("moving", "blind_reverse", "slow", "still", "flat"):
                signs = (0,) if mode in ("still", "flat") else (-1, 1)
                cases = [trial(scan, model, light, mode, seed, sign, methods=methods)
                         for sign in signs for seed in seeds]
                for duration in DURATIONS:
                    rows = [case[duration] for case in cases]
                    for method in methods:
                        starts = [s for _, _, moves in rows for s in moves[method]]
                        wrong = sum((y-x)*d <= 0 for _, x, d, y in starts)
                        writer.writerow([light, mode, model, duration, method,
                                         *scores([(y, t) for y, t, _ in rows], method),
                                         len(starts), wrong])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--pursuit", action="store_true", help="test early direct drives")
    args = parser.parse_args()
    start = 114000 if args.pursuit else 111000
    seeds = range(start, start+100) if args.validation else range(start-1000, start-980)
    report(seeds, sys.stdout, pursuit=args.pursuit)
