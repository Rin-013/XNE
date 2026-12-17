import os
import random
import shlex
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from tools.check_xh1_delivery import FRAME, fit5, forecast, observations, trials
from tools.check_xh1_forecast import episode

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
            subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-Iruntime",
                            "tests/fit_replay.c", "runtime/fit5.c", "runtime/observer.c",
                            "-o", str(exe)], cwd=ROOT, check=True)
            result = subprocess.run(shlex.split(os.environ.get("XNE_RUNNER", "")) + [str(exe)],
                                    input="\n".join(cases), text=True, check=True, capture_output=True)
        self.assertEqual(list(map(int, result.stdout.splitlines())), expected)
