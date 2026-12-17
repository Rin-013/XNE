"""Counterfactual focus crossings during a simulated return. No device access."""
import argparse
import csv
from statistics import mean
import sys

from .check_xh1_probe import FIRST, FRAME, LAG, exposure, fixture, observations, replay
from .check_xh1_restart_fit import FOLLOW
from .xh1_chart import defocus

CASES = ("stopped", "early", "late", "along32", "against32", "along48", "against48",
         "mirror", "fast_mirror", "reflected")
WIDTH = .125
METHODS = ("guided32", "checked32", "pause32", "verify_return")


def shift(case, offset, t):
    """Displace only the synthetic subject. The controller receives pixels."""
    if case == "stopped":
        return 0.
    if case in ("early", "late"):
        start = 31 if case == "early" else 32
        return -2*offset*min(1., max(0., (t-start)/(32.875-start)))
    if case in ("mirror", "fast_mirror"):
        # Move twice the trim distance, ending opposite the late crossing.
        duration = 1.875 if case == "mirror" else 1.
        return -64*min(1., max(0., (t-34)/duration))
    if case == "reflected":
        # At 34.875 the fast departure has traveled 56. Reach its
        # reflection about the new stop, then mirror the final 8 units.
        first = 56-2*(offset+32)
        return first*min(1., max(0., (t-34)/.875))+64*min(.125, max(0., t-34.875))
    if case not in CASES:
        raise ValueError("Unknown motion")
    velocity = int(case[-2:]) * (-1 if case.startswith("along") else 1)
    return velocity*min(1.875, max(0., t-34))


class Crossing:
    def __init__(self):
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        initial, ready, sign, delays, noise, render, scene, approach = fixture(
            scan, "gaussian", "normal", "late_return", 251082, 1,
            noise_profile="columns", end=FOLLOW)
        self.initial = initial, ready, sign, "gaussian"
        self.delays, self.noise, self.render = delays, noise, render
        self.scene, self.approach = scene, approach
        # Fix the branch geometry once, using the unmodified reference path.
        def image(i, samples):
            return render(i, None, noise=noise[i-FIRST], exposure=samples)
        trace, _ = replay(*self.initial, "guided32", delays, image, WIDTH, approach, end=FOLLOW)
        self.drive, = trace.shortened
        trim, = trace.trims
        if (self.drive.start, trim.start, trim.delta) != (30.2, 34.2, -32):
            raise ValueError("Unexpected reference trajectory")
        self.offset = scene(31)-trim.origin

    def run(self, case, seed=None, *, methods=METHODS, sign_checks=None):
        import numpy as np

        noise = self.noise.copy()
        if seed is not None:
            tail = noise[32-FIRST:]
            tail[:] = np.random.default_rng([seed, 32]).normal(size=tail.shape)
        cache = {}
        def image(i, samples):
            key = i, tuple(samples)
            if key not in cache:
                path = [(t, x-shift(case, self.offset, t)) for t, x in samples]
                cache[key] = self.render(i, None, noise=noise[i-FIRST], exposure=path)
            return cache[key]

        traces, inputs = {}, {}
        checks = sign_checks or {}
        for method in (*methods, *checks):
            received = {}
            def delivered(i, samples):
                received[i] = image(i, samples)
                return received[i]
            controller = "verify_return" if method in checks else method
            traces[method], _ = replay(*self.initial, controller, self.delays, delivered,
                                       WIDTH, self.approach, end=FOLLOW, probe_sign=checks.get(method))
            inputs[method] = received
        # Render the skipped exposure separately, after the controllers finish.
        gap = None
        if self.delays[32] is not None and 0 <= self.delays[32] < LAG*FRAME:
            gap = image(32, exposure(32, WIDTH, None, self.drive))
        return traces, inputs, gap

    def score(self, case, trace):
        def target(t):
            return self.scene(t)+shift(case, self.offset, t)
        errors = [abs(round(trace.positions[i-FIRST])-target(i)) for i in range(35, FOLLOW+1)]
        wrong = sum((target(s.start)-s.origin)*s.delta <= 0 for s in trace.rechecks)
        returns = [s for s in trace.returns if s.start >= 35]
        wrong_returns = sum((target(s.start)-s.origin)*s.delta <= 0 for s in returns)
        return (len(trace.trims), len(trace.rechecks), wrong, trace.movement(FOLLOW)[-1],
                len(returns), wrong_returns,
                sum(e > 32 for e in errors), round(mean(errors), 4),
                int(max(errors[1:]) <= 32), int(max(errors[-3:]) <= 32))


def report(seeds, output):
    experiment = Crossing()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("case", "seed", "method", "gap_distance", "trims", "rechecks",
                     "wrong_rechecks", "late_turns", "returns", "wrong_returns",
                     "misses", "mae", "held", "final_three"))
    for seed in seeds:
        for case in CASES:
            traces, _, gap = experiment.run(case, seed)
            distance = defocus("gaussian", gap, local=True) if gap else None
            for method, trace in traces.items():
                writer.writerow((case, seed, method, distance, *experiment.score(case, trace)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true", help="resample temporal noise")
    args = parser.parse_args()
    report(range(255000, 255200) if args.validation else (None,), sys.stdout)
