"""Only bounded simulated corrections after a probe return can be extended."""
import unittest
from unittest.mock import patch

from tools.xh1_loop import MAX_STEP, Reachable, Step, Tracker

CROP = bytes([120])*3072


class ExtendTests(unittest.TestCase):
    def correction(self, *, method="extend", prior=1672, distance=288, reachable=(1672,),
                   frame=29, position=1504, reverse=False):
        tracker = Tracker("direct", "disc", finish=method, exposure=.125, local=True)
        def coord(x):
            return 2816-x if reverse else x
        tracker.remainder = Step(26.2, coord(1248), -256 if reverse else 256), coord(prior)
        tracker.reachable = Reachable(26, {coord(x) for x in reachable}, 32)
        with patch.object(tracker, "distance", return_value=distance):
            step = tracker.observe(frame, coord(position), CROP)
        return tracker, step

    def test_both_directions_bounded_and_no_repeat(self):
        for reverse in (False, True):
            t, step = self.correction(reverse=reverse)
            self.assertEqual(step, Step(29.2, 1312 if reverse else 1504,
                                        -MAX_STEP if reverse else MAX_STEP))
            self.assertTrue(t.finished and t.extended_return)
            self.assertIsNone(t.remainder)
            self.assertIsNone(t.reachable)
            self.assertIsNone(t.observe(32, step.origin+step.delta, None))
            self.assertFalse(t.extended_return)
        self.assertIsNone(self.correction(method="interim")[1])

    def test_expiry_ambiguity_and_sign_controls(self):
        for params in (dict(frame=30), dict(frame=28), dict(position=1503),
                       dict(reachable=()), dict(reachable=(1672, 1216)),
                       dict(reachable=(1216,)), dict(distance=100)):
            with self.subTest(params=params):
                t, step = self.correction(**params)
                self.assertFalse(t.finished or t.extended_return)
                self.assertIsNone(step)
        # The old correction still applies at exactly 32 beyond the estimate.
        t, step = self.correction(distance=200)
        self.assertTrue(t.finished)
        self.assertFalse(t.extended_return)
        self.assertEqual(step.delta, 168)

    def test_recovery_after_departure(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_xh1_extend import cases, observations
        _, scan = (s for s in observations() if s[0]["run"] == "delayed-move")
        rows = dict(cases(scan, "disc", "dim", "raf_1x", 234000))
        self.assertEqual(rows["still", 0][0], rows["still", 0][1])
        control, extended = rows["depart", 1]
        self.assertEqual((control[0], extended[0]), (1, 0))
        self.assertEqual(extended[6:8], (1, 0))
