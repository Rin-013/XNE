import os
import random
import shlex
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from tools.check_xh1_delivery import (FRAME, fit5, forecast, limit_projection,
                                      observations, schedules, trials, turn_projection)
from tools.check_xh1_forecast import episode, scene

ROOT = Path(__file__).resolve().parents[1]


def exact_line(slots, period, horizon):
    points = [(i, y) for i, y in enumerate(slots) if y is not None]
    if len(points) == 1:
        return slots[4]
    t, x = (Fraction(sum(values), len(points)) for values in zip(*points))
    slope = sum((i-t)*(y-x) for i, y in points) / sum((i-t)**2 for i, _ in points)
    y = x + slope*(4 + Fraction(horizon, period) - t)
    return round(2048 - abs(y % 4096 - 2048))


class DeliveryTests(unittest.TestCase):
    def test_turn_refit_requires_a_pivot_and_preserves_spacing(self):
        for sign in (-1, 1):
            def values(*offsets):
                return [None if x is None else 1000 + sign*x for x in offsets]
            # The pivot is the second sample, with a lost slot just after it.
            x = values(0, 16, None, -16, -32)
            self.assertEqual(turn_projection(x, 4*FRAME, 999), 1000 - sign*96)
            self.assertEqual(turn_projection(values(0, 16, None, -15, -32), 4*FRAME, 999), 999)
            self.assertEqual(turn_projection(values(0, 16, 32, 48, 32), 4*FRAME, 999), 999)
            self.assertEqual(turn_projection(values(0, 16, 32, 32, 32), 4*FRAME, 999), 999)
            self.assertEqual(turn_projection(values(0, 16, 32, 48, 64), 4*FRAME, 999), 999)

    def test_clipping_only_matters_on_delivered_slots(self):
        samples = [500, 532, 520, 484, 460, 800]
        delays = [0, 0, None, 0, 0, 0]
        for lead in (0, 1):
            def replay(flags):
                return forecast(samples, delays, 0, 4*FRAME + 320000,
                                clipped=flags, lead=lead)[1]
            p = replay([False, False, True, False, False, True])
            self.assertEqual(p["turn"], 364 - lead*24)
            self.assertEqual(p["clear_turn"], p["turn"])
            self.assertNotEqual(p["bounded"], p["turn"])
            for i in (0, 1, 3, 4):
                veto = replay([j == i for j in range(6)])
                self.assertEqual(veto["clear_turn"], p["bounded"])
                self.assertEqual(veto["turn"], p["turn"])
        with self.assertRaises(ValueError):
            forecast(samples, delays, 0, FRAME, clipped=[])

    def test_turns_match_stops_through_pivot_and_hidden_inputs_are_identical(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for sign in (-1, 1):
                args = scan, model, "normal", sign, 86000
                for i, turn, stop in ((4, "four_reverse", "stop4"), (5, "reverse", "stop"),
                                      (6, "six_reverse", "stop6")):
                    target, a = scene(*args, turn)
                    held, b = scene(*args, stop)
                    self.assertEqual(list(a(i+1, 0, 1)), list(b(i+1, 0, 1)))
                    t = scan[1]+i*FRAME
                    self.assertEqual(target(t), held(t))
                    self.assertEqual(held(t+FRAME), held(t))
                    self.assertGreater(sign*(target(t)-target(t+FRAME)), 0)
                    self.assertAlmostEqual(target(t-FRAME), target(t+FRAME))
                for lead in (0, 1):
                    def decision(mode):
                        return trials(scan, model, "normal", mode, 86000, sign,
                                      turn_lead=lead)["loss"][1]
                    original, hidden = decision("moving"), decision("late_reverse")
                    self.assertEqual(original[2], hidden[2])
                    self.assertNotEqual(original[0], hidden[0])

    def test_limit_requires_two_changes_in_the_forecast_direction(self):
        for sign in (-1, 1):
            def value(x):
                return None if x is None else 1000 + sign*x
            def limited(xs, raw=100, gaps_only=False):
                return limit_projection(list(map(value, xs)), value(raw), gaps_only=gaps_only)
            self.assertEqual(limited([0, 10, None, 20, 30]), value(100))
            self.assertEqual(limited([0, 10, None, 20, 30], -100), value(6))
            self.assertEqual(limited([0, 10, None, 20, 20]), value(36))
            self.assertEqual(limited([0, 10, None, 20, 15]), value(39))
            self.assertEqual(limited([None, 0, None, 8, 8]), value(8))
            self.assertEqual(limited([None, 0, None, 9, 9]), value(25))
            self.assertEqual(limited([None, None, 0, 20, 20], gaps_only=True), value(100))
            self.assertEqual(limited([None, 0, None, 20, 20], gaps_only=True), value(36))

    def test_late_then_double_delivery_uses_each_capture_once(self):
        samples = [800, 820, 840, 860]
        delays = [50000, 100000, 50000, None]
        indices = []
        for i in range(4):
            decision = 67744 + i*FRAME
            k, p = forecast(samples, delays, 0, decision, bounded=True)
            indices.append(k)
            self.assertEqual((k, p), forecast(samples[:k+1], delays[:k+1], 0, decision, bounded=True))
            if i == 1:
                self.assertEqual(p["bounded"], 800)
            if i == 2:
                self.assertEqual(p["bounded"], 914)
        self.assertEqual(indices, [0, 0, 2, 2])

    def test_stop_schedules_and_shifted_endpoints(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for seed in (83000, 83001):
                self.assertEqual(schedules(seed, 21)["loss"][:9], schedules(seed)["loss"])
                endpoints = []
                for mode in ("stop4", "stop", "stop6"):
                    args = scan, model, "normal", mode, seed, 1
                    i, (truth, frames, p, after) = trials(*args, stops=True)["loss"]
                    j, (_, _, original, _) = trials(*args)["loss"]
                    self.assertEqual(i, j)
                    self.assertEqual({key: p[key] for key in original}, original)
                    self.assertEqual(len(after), 12)
                    self.assertEqual(frames, (truth,)*3)
                    endpoints.append(truth)
                a, b, c = endpoints
                self.assertTrue(16 <= b-a <= 64)
                self.assertAlmostEqual(b-a, c-b)

    def test_last_deadline_and_gaps(self):
        samples = [0]*4 + [100, 110, 120, 130, 140]
        delays = [125000]*8 + [67744]
        decision = 8*FRAME + 67744
        index, p = forecast(samples, delays, 0, decision)
        self.assertEqual((index, p["latest"]), (7, 130))
        delays[8] -= 1
        self.assertEqual(forecast(samples, delays, 0, decision)[0], 8)
        delays[7] = None
        _, p = forecast(samples, delays, 0, 8*FRAME + 320000)
        self.assertEqual((p["linear"], p["spaced"]), (140, 180))
        delays[7] = 125000
        samples[7] = None
        _, p = forecast(samples, delays, 0, 8*FRAME + 320000)
        self.assertTrue(all(x == 140 for x in p.values()))
        samples[8] = None
        self.assertTrue(all(x is None for x in forecast(samples, delays, 0, decision)[1].values()))

    def test_no_stale_or_undelivered_readings(self):
        for age, valid in ((1199999, True), (1200000, False)):
            _, p = forecast([600, 700], [100000, None], 0, age)
            self.assertEqual(p["spaced"], 600 if valid else None)
        for delays in ([None, None], [100000, 100000]):
            self.assertTrue(all(x is None for x in forecast([500, 600], delays, 0, 100000)[1].values()))
        for delays in ([FRAME], [-1], []):
            with self.assertRaises(ValueError):
                forecast([500], delays, 0, FRAME)

    def test_constant_delay_matches_prior_trials(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for seed in range(80000, 80005):
                for mode in ("moving", "slow_stop"):
                    runs = trials(scan, model, "dim", mode, seed, -1)
                    for schedule in ("constant", "jitter"):
                        index, (truth, frames, p, _) = runs[schedule]
                        lag = 50000 if index == 8 else 100000
                        prior = episode(scan, model, "dim", -1, seed, mode, history_lag=lag)
                        self.assertEqual((truth, frames), prior[:2])
                        for method, value in p.items():
                            self.assertEqual(value, prior[2]["linear" if method == "spaced" else method])

    def test_native_and_exact_rational_fit(self):
        rng = random.Random(80015)
        limit = 2**32 - 1
        vectors = []
        for mask in range(16):
            for period, horizon in ((1, limit), (limit, limit), (limit, 0), (FRAME, 3134119),
                                    (2, 1), (FRAME, 3747744)):
                for _ in range(10):
                    slots = [rng.randrange(2049) if mask & (1 << i) else None for i in range(4)]
                    slots.append(rng.randrange(2049))
                    vectors.append((period, horizon, slots))
        for x in (0, 1, 2047, 2048):
            vectors.append((2, 1, [None]*3 + [x, x+1 if x in (0, 2047) else x-1]))
        # Half ties across both reflection points, including a carry into
        # the next period. Exercise negative slopes and >32-bit quotients.
        for a, b in ((0, 1), (1, 0)):
            for horizon in (4091, 4093, 4095, 4097, 8187, 8189, 8191, 8193, 8195, limit):
                vectors.append((2, horizon, [None]*3 + [a, b]))
        for a, b in ((0, 2048), (2048, 0), (0, 0)):
            vectors.append((1, limit, [None]*3 + [a, b]))
        expected, cases = [], []
        for period, horizon, slots in vectors:
            y = exact_line(slots, period, horizon)
            self.assertEqual(fit5(slots, horizon, period), y)
            expected.append(y)
            cases.append(" ".join(str(v if v is not None else -1) for v in [period, horizon, *slots]))
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            self.skipTest("no C compiler")
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / ("fit.exe" if os.name == "nt" else "fit")
            obj = Path(tmp) / "fit5.o"
            flags = [cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-Iruntime"]
            for mode in ("-fhosted", "-ffreestanding"):
                with self.subTest(mode=mode):
                    # Only the predictor is freestanding. Keep stdin and assertions
                    # available to the driver in both builds.
                    subprocess.run([*flags, mode, "-c", "runtime/fit5.c", "-o", str(obj)],
                                   cwd=ROOT, check=True)
                    subprocess.run([*flags, "tests/fit_replay.c", str(obj), "runtime/observer.c",
                                    "-o", str(exe)], cwd=ROOT, check=True)
                    result = subprocess.run(shlex.split(os.environ.get("XNE_RUNNER", "")) + [str(exe)],
                                            input="\n".join(cases), text=True, check=True, capture_output=True)
                    self.assertEqual(list(map(int, result.stdout.splitlines())), expected)
