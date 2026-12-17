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

    def test_hold_requires_three_consecutive_estimates_and_expires(self):
        def armed(history):
            tracker = Tracker("direct", "disc", finish="after_hold", exposure=.125, local=True)
            for frame, distance, position in history+[(23, 88, 1408), (24, 152, 1408)]:
                with patch.object(tracker, "distance", return_value=distance):
                    step = tracker.observe(frame, position, CROP if distance is not None else None)
            self.assertTrue(step.probe)
            return tracker.held_probe

        sharp = [(i, 32, 1408) for i in (18, 19, 20)]
        self.assertTrue(armed(sharp))
        self.assertFalse(armed(sharp[:2]))
        self.assertFalse(armed(sharp+[(21, None, 1408)]))
        self.assertFalse(armed([(17, 0, 1408), *sharp[1:]]))
        self.assertFalse(armed([(18, 0, 1409), *sharp[1:]]))
        self.assertFalse(armed([(i-1, d, p) for i, d, p in sharp]))

    def test_turnback_reverses_after_four_periods_and_freezes_at_28(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_xh1_forecast import chart_scene, FRAME, resume_time
        from tools.check_xh1_extend import observations
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        for sign in (-1, 1):
            rng_seed = 234000
            start = resume_time(rng_seed)
            target, _, _ = chart_scene(scan, "gaussian", "normal", sign, rng_seed, "turnback")
            def travel(i):
                return sign*(target(scan[1]+i*FRAME)-1408)
            self.assertEqual(travel(start), 0)
            self.assertGreater(travel(start+4), travel(start+3))
            self.assertAlmostEqual(travel(start+5), travel(start+3))
            self.assertEqual(travel(28), travel(35))

    def test_late_turn_can_lose_sustained_recovery_despite_lower_final_error(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_xh1_extend import cases, observations
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        args = scan, "gaussian", "normal", "raf_1x", 238024
        parent = dict(cases(*args, after_hold=True))
        base, extra = parent["depart", -1]
        self.assertEqual((base[0], extra[0]), (1, 0))
        late = dict(cases(*args, late=True))
        self.assertEqual(late, dict(cases(*args, after_hold=True, late=True)))
        base, extra = late["late_return", -1]
        self.assertEqual((base[0], extra[0]), (0, 1))
        self.assertEqual((base[-2], extra[-2]), (1, 0))
        self.assertLess(extra[-1], base[-1])
