"""First-frame timing, forecast history and matched stop controls."""
from math import ceil
import os
import shutil
import unittest
from unittest.mock import Mock, patch

from tools.check_xh1_departure import Departure, FRAME, LAG, Step, rescans, trial

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


class DepartureTests(unittest.TestCase):
    def setUp(self):
        fake = patch("tools.check_xh1_departure.IntegerPursuit")
        self.worker = fake.start().return_value
        self.addCleanup(fake.stop)
        self.view = Mock()

    def observe(self, c, i, phase, fine, delta=0, *, used=1, pose=1, x=1022, duration=.5):
        self.worker.return_value = delta, used
        self.worker.phase.return_value = phase
        self.worker.fine.return_value = fine
        return c(i, pose, x, duration, self.view)[0]

    def start(self, rule="lead"):
        c = Departure(rule)
        for i in (0, 1):
            self.assertEqual(self.observe(c, i, 1, 2), 0)
        return c

    def test_short_step_needs_consecutive_matching_observations(self):
        for change in ({"pose": 2}, {"x": 1023}, {"duration": .125}, {"used": 2}, {"used": 0}):
            self.assertEqual(self.observe(self.start(), 2, 20, 35, **change), 0)
        for phase, fine in ((-20, 35), (20, 27), (20, None), (0, 38)):
            self.assertEqual(self.observe(self.start(), 2, phase, fine), 0)
        self.assertEqual(self.observe(self.start(), 3, 20, 35), 0)
        self.assertEqual(self.observe(self.start("short"), 2, -20, -35), -33)
        self.assertEqual(self.observe(self.start("native"), 2, 20, 35), 0)

    def test_forecast_requires_fresh_arrival_and_stops_after_one_near_view(self):
        for change in ("ok", "lost", "pose", "time", "position", "reverse", "veto"):
            c = self.start()
            self.assertEqual(self.observe(c, 2, 20, 36), 33)
            if change == "veto":
                c.cancel()
            if change == "lost":
                self.observe(c, 4, None, None, used=0)
            delta = -96 if change == "reverse" else 200
            result = self.observe(c, 4+int(change in ("lost", "time")), 99, None, delta,
                                  pose=2+int(change == "pose"), x=1055+int(change == "position"))
            if change == "ok":
                self.assertEqual(result, 231)
                self.assertEqual(self.observe(c, 7, 12, 20, pose=3, x=1286), 72)
                self.assertIsNone(c.forecast)
            else:
                self.assertEqual(result, delta)
                self.assertIsNone(c.forecast)

    def test_cap_only_shortens_a_native_move_from_a_centered_pose(self):
        for delta in (-128, -32.5, 0, 32.5, 128):
            self.assertEqual(self.observe(self.start("cap"), 2, 20, 35, delta),
                             max(-33, min(33, delta)))
            self.assertEqual(self.observe(self.start("cap34"), 2, 20, 35, delta),
                             max(-34, min(34, delta)))
        for change in ({"pose": 2}, {"x": 1023}, {"duration": .125}, {"used": 2}):
            self.assertEqual(self.observe(self.start("cap"), 2, 70, None, 128, **change), 128)
        c = self.start("cap")
        self.observe(c, 2, 20, 35)
        self.assertEqual(self.observe(c, 3, 70, None, 128), 128)

    def test_shifted_read_clearance_includes_pause(self):
        def ready(step):
            return ceil((Step(1+LAG, 1022, step).ready-2)*FRAME)
        rows = [r for _, _, r in rescans()]
        self.assertEqual(len(rows), 20)
        earliest = min(r["read"]-r["frame"] for r in rows)
        self.assertEqual(earliest-ready(34), 4633)
        self.assertGreater(ready(35), earliest)
        for r in rows:
            self.assertLess(ready(33), r["read"]-r["frame"])
            self.assertGreater(ready(40), r["read"]-r["frame"])
            self.assertLess(ready(40), r["mode"]-r["frame"])


@unittest.skipUnless(np and shutil.which(os.environ.get("CC", "cc")), "requires NumPy, Pillow and C")
class NativeDepartureTests(unittest.TestCase):
    def test_real_estimates_and_stop_prefix(self):
        from tools.check_xh1_departure import generated, correlated, samples
        from tools.integer_pursuit import IntegerPursuit
        from tests.test_pursuit_watchdog import pulse
        native = IntegerPursuit()
        self.assertIsNone(native.phase(pulse()*2))
        self.assertIsNone(native.phase(bytes(len(pulse()))))
        self.assertEqual(native.phase(pulse(lag=1)), 103)
        self.assertEqual(native.phase(pulse(lag=-1)), -103)
        bank = correlated(434200)
        bank *= 3/bank.std()
        sensors = [samples(data, 434102, False) for data in (bank, bank*.5)]
        texture = np.asarray(dict(generated(434000))[434002][0], float)
        first, _ = trial(texture, sensors, "native", 64, False, False)
        self.assertGreater(first[0].delta, 33)
        for stop in (True, False):
            for warning in (True, False):
                first, _ = trial(texture, sensors, "cap", 64, stop, warning)
                self.assertEqual(first, [Step(2+LAG, 1022, 33)])
