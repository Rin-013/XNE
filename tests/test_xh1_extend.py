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

    def test_first_settled_reverse_only(self):
        def run(*, end=1760, delta=256, frame=31, position=None, crop=CROP,
                distance=144, exposure=.125):
            t = Tracker("direct", "disc", finish="recheck", exposure=exposure, local=True)
            t.extension = Step(28.2, end-delta, delta)
            with patch.object(t, "distance", return_value=distance):
                step = t.observe(frame, end if position is None else position, crop)
            self.assertIsNone(t.extension)
            return t, step

        for end, delta, result in ((1760, 256, -144), (1056, -256, 144)):
            t, step = run(end=end, delta=delta)
            self.assertEqual(step, Step(31.2, end, result))
            self.assertTrue(t.rechecked)
            self.assertFalse(t.finished or t.extended_return)
            with patch.object(t, "distance", return_value=144):
                self.assertIsNone(t.observe(33, end+result, CROP))
            self.assertFalse(t.rechecked)
        for params in (dict(frame=30), dict(frame=32), dict(position=1759),
                       dict(crop=None), dict(crop=CROP[:-1]), dict(distance=None),
                       dict(end=1408), dict(end=1056), dict(distance=112),
                       dict(distance=136, exposure=.5), dict(crop=bytes(16)+CROP[16:]),
                       dict(frame=30, delta=200)):  # exposure straddles ready
            with self.subTest(**params):
                t, step = run(**params)
                self.assertIsNone(step)
                self.assertFalse(t.rechecked)
        self.assertTrue(run(distance=160)[0].rechecked)
        t, step = run(distance=168)
        self.assertEqual(step.delta, -168)
        self.assertFalse(t.rechecked)  # already handled by direct mode

    def test_settled_recheck_recovers_without_changing_parent_launch(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_xh1_extend import RECHECK, cases, episode, observations
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        rows = dict(cases(scan, "gaussian", "normal", "raf_1x", 238024,
                          late=True, recheck=True))
        base, hold, revised = rows["late_return", -1]
        self.assertEqual((base[0], hold[0], revised[0]), (0, 1, 0))
        self.assertEqual(revised[10:13], (1, 0, 1))
        self.assertIn(("variable_return", 1), rows)
        _, traces, _ = episode(scan, "gaussian", "normal", "late_return", 238024,
                               -1, "raf_1x", methods=RECHECK)
        t = traces["recheck"]
        self.assertEqual(t.extensions, traces["after_hold"].extensions)
        self.assertEqual(t.rechecks[0].start, 31.2)
        self.assertLess(t.extensions[0].ready, 31-.125)
        self.assertEqual(t.rechecks[0].delta, 144)

    def test_retreat_veto_needs_last_frame_and_one_direction(self):
        for sign in (-1, 1):
            for age, offsets, veto in ((1, (112,), True), (1, (104,), False),
                                       (2, (112,), False), (1, (112, 120), False)):
                t = Tracker("direct", "disc", finish="retreat", exposure=.125, local=True)
                end = 1408+sign*96
                t.held_probe = True
                t.remainder = Step(26.2, end-sign*256, sign*256), end+sign*48
                t.reachable = Reachable(29-age, {end+sign*d for d in offsets}, 32)
                with patch.object(t, "distance", return_value=96):
                    step = t.observe(29, end, CROP)
                self.assertEqual(t.retreated, veto)
                self.assertEqual(t.extended_return, not veto)
                self.assertEqual(step is None, veto)
                self.assertEqual(t.extension, step)

    def test_retreat_veto_preserves_stopped_departure(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_xh1_extend import cases, observations
        _, scan = (s for s in observations() if s[0]["run"] == "delayed-move")
        args = scan, "disc", "normal", "raf_1x", 239019
        for late, mode, failures in ((False, "depart", [1, 0, 0]),
                                     (True, "variable_return", [0, 1, 0])):
            runs = dict(cases(*args, late=late, retreat=True))[mode, 1]
            self.assertEqual([run[0] for run in runs], failures)
            self.assertEqual(runs[-1][12], int(late))
