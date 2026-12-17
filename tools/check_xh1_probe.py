"""Compare virtual probe images at matched capture times. No device or firmware I/O."""
import argparse
import csv
import sys
from statistics import mean

from .check_xh1_loop import END, FIRST, FRAME, STOP, Trace, fixture, observations, scores
from .xh1_chart import BAND_SIZE, defocus
from .xh1_loop import LAG, MAX_STEP, Step, Tracker, candidates, match

METHODS = ("settled", "deferred", "queued")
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


def replay(initial, ready, sign, model, method, delays, image, duration):
    tracker = Tracker("guarded", model)
    trace = Trace([], [], sign, ready)
    queued = []
    for i in range(FIRST, END+1):
        current = trace.steps[-1] if trace.steps else None
        position = current.sample(i)[0] if current else initial[i-FIRST]
        trace.positions.append(position)
        if i < FIRST+2 or i == END:
            continue
        moving = (method != "settled" and current is not None and current.probe
                  and current.start < i-duration and i < current.ready)
        if not moving and i-duration < ready:
            continue
        delay = delays[i]
        crop = None
        if delay is not None and 0 <= delay < LAG*FRAME:
            samples = exposure(i, duration, position, current if moving else None)
            position = mean(x for _, x in samples)
            crop = image(i, samples)
        if moving:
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


def trial(scan, model, light, mode, seed, sign):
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
        for method in METHODS:
            paths[method] = replay(initial, ready, previous, model, method, delays, image, duration)
        # Only the scorer sees the independent truth at a command start.
        truth = [scene(i) for i in range(FIRST, END+1)]
        traces = {name: trace for name, (trace, _) in paths.items()}
        starts = {name: [(s.start, s.origin, s.delta, scene(s.start)) for s in queued]
                  for name, (_, queued) in paths.items()}
        result[duration] = truth, traces, starts
    return result


def report(seeds, output):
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
                cases = [trial(scan, model, light, mode, seed, sign)
                         for sign in signs for seed in seeds]
                for duration in DURATIONS:
                    rows = [case[duration] for case in cases]
                    for method in METHODS:
                        starts = [s for _, _, moves in rows for s in moves[method]]
                        wrong = sum((y-x)*d <= 0 for _, x, d, y in starts)
                        writer.writerow([light, mode, model, duration, method,
                                         *scores([(y, t) for y, t, _ in rows], method),
                                         len(starts), wrong])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    args = parser.parse_args()
    report(range(111000, 111100) if args.validation else range(110000, 110020), sys.stdout)
