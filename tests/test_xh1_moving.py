"""A real-time decision must preserve the path up to delivery and respect stopping distance."""
from math import sqrt
import unittest
from unittest.mock import patch

from tools.check_xh1_moving import Extension, Moving
from tools.check_xh1_pursuit import TIMES, follow
from tools.check_xh1_subject import Selection, metrics, target
from tools.xh1_loop import LAG, MAX_STEP, PROFILE, Step


class MovingTests(unittest.TestCase):
    def test_early_read_requires_rest_and_preserves_pause(self):
        for distance, early, next_frame in ((210, False, 3), (210, True, 2), (256, True, 3)):
            seen = []
            def read(frame, samples):
                seen.append((frame, samples))
                return distance if frame == 0 else 50 if len(seen) == 2 else None
            with patch("tools.check_xh1_pursuit.estimate", side_effect=lambda pair, *a, **kw: pair):
                _, steps = follow(1024, "lead", read, predict=False, capture="early" if early else "settled")
            first, second = steps
            frame, samples = seen[1]
            self.assertEqual(frame, next_frame)
            self.assertGreaterEqual(frame-.125, first.ready-PROFILE.pause)
            self.assertGreaterEqual(second.start, first.ready)
            self.assertEqual(second.start, frame+LAG)
            for t, x in samples:
                self.assertEqual(first.sample(t), (x, 0))
            if next_frame == 2:
                self.assertLess(frame-.125, first.ready)
            if distance == 256:
                self.assertLess(2-.125, first.ready-PROFILE.pause)

    def test_only_shorten_recent_repeated_direction(self):
        for method in ("repeat", "repeat_short"):
            rule = Moving(method)
            for frame, sign, distance in ((28, 1, 240), (32, 1, 160), (35, -1, 240),
                                          (40, -1, 240), (43, -1, 160)):
                direct = Step(frame+LAG, 1024, sign*128)
                full = Step(frame+LAG, 1024, sign*240)
                self.assertEqual(rule.launch(direct, full).delta, sign*distance)
            self.assertEqual(rule.shortened, 2)

    def test_extension_must_settle_before_release(self):
        # Both forecasts fit. Only the earlier one still fits after braking.
        for launch in (45, 46):
            full = Step(launch+LAG, 1024, 240)
            with patch("tools.check_xh1_pursuit.intercept", return_value=full), \
                    patch("tools.check_xh1_pursuit.estimate", side_effect=lambda pair, *a, **kw: pair):
                _, steps = follow(1024, "lead", lambda f, _: 68 if f == launch else None,
                                  moving=Moving("always"))
            step, = steps
            self.assertEqual(step.delta, 240 if launch == 45 else 100)
            self.assertEqual(isinstance(step, Extension), launch == 45)

    def test_turn_scores_only_the_return_leg(self):
        for duration in (2, 4, 8, 12):
            peak = 4+duration
            self.assertEqual(target("turn", peak, 48, duration), 1024+48*duration)
            self.assertEqual(target("turn", peak+duration, 48, duration), 1024)
            rows = [(t, 0 if i <= peak else target("turn", i, 48, duration))
                    for i, t in enumerate(TIMES)]
            result = metrics("turn", rows, [], {}, 1, 48, duration)
            self.assertEqual(result[8:11], (duration, peak+1, 0))

    def test_no_possible_earlier_braking_on_the_original_profile(self):
        self.assertLess(sqrt(MAX_STEP/PROFILE.acceleration), 1)
        for distance in (33, 90, 91, 160, 256):
            step = Step(4+LAG, 1024, distance)
            x, v = step.sample(5+LAG)
            self.assertAlmostEqual(x+v*v/(2*PROFILE.acceleration), 1024+distance)
            self.assertEqual(v > 0, distance > 90)

    def test_extension_matches_prefix_velocity_and_bounds_in_both_directions(self):
        for sign in (-1, 1):
            first = Step(4+LAG, 1024, sign*160)
            full = Step(4+LAG, 1024, sign*240)
            change = Extension(full.start, full.origin, full.delta, first=first)
            when = change.decision
            for t in (4, first.start, 5, when):
                self.assertEqual(first.sample(t), change.sample(t))
            self.assertAlmostEqual(change.sample(when)[0], 1024+sign*140)
            self.assertAlmostEqual(change.sample(when)[1], sign*120)
            self.assertGreater(change.ready, full.ready)
            self.assertEqual(change.sample(change.ready), (1024+sign*240, 0))
            self.assertEqual(change.sample(change.ready-PROFILE.pause), (1024+sign*240, 0))
            x, v = change.sample(when)
            for i in range(1, 201):
                y, w = change.sample(when+i/100)
                self.assertGreaterEqual((y-x)*sign, -1e-9)
                self.assertLessEqual(abs(y-x), PROFILE.speed/100+1e-9)
                self.assertLessEqual(abs(w), PROFILE.speed)
                self.assertLessEqual(abs(w-v), PROFILE.acceleration/100+1e-9)
                x, v = y, w

    def test_no_relaunch_during_pause_or_reversal(self):
        first = Step(4+LAG, 1024, 90)
        with self.assertRaises(ValueError):
            Extension(first.start, 1024, 240, first=first)
        rule = Moving("always")
        self.assertEqual(rule.launch(Step(first.start, 1024, 58), Step(first.start, 1024, 240)), first)
        self.assertIs(rule.update(first, 5, None), first)
        for delta in (-256, 100, 160, 257):
            with self.assertRaises(ValueError):
                Extension(first.start, 1024, delta, first=Step(first.start, 1024, 160))

    def test_moving_observation_uses_exposure_mean_and_one_fresh_read(self):
        for sign in (-1, 1):
            for error, extended in ((None, False), (32, False), (80, True)):
                rule = Moving("feedback")
                first = rule.launch(Step(4+LAG, 1024, sign*128), Step(4+LAG, 1024, sign*240))
                reads = []
                def read(frame, samples, *, preview_only):
                    self.assertTrue(preview_only)
                    self.assertEqual(frame, 5)
                    self.assertEqual(len(samples), 8)
                    for t, x in samples:
                        self.assertTrue(4.875 < t < 5)
                        self.assertEqual(first.sample(t)[0], x)
                    reads.append(frame)
                result = None if error is None else sign*error
                with patch("tools.check_xh1_moving.estimate", return_value=result):
                    decided = rule.update(first, 5, read)
                    self.assertIs(rule.update(first, 6, read), first)
                self.assertEqual(reads, [5])
                self.assertEqual(isinstance(decided, Extension), extended)
                self.assertEqual(rule.measured, int(error is not None))

    def test_tracker_snapshot_is_read_only(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        selector = Selection()
        full = np.random.default_rng(109).integers(0, 256, (2, 96, 64), dtype=np.uint8)
        selector.locate(0, full)
        old = selector.tracker.box
        shifted = np.roll(full, 8, axis=1)
        self.assertEqual(selector.locate(1, shifted, preview_only=True), 32)
        self.assertIsNone(selector.locate(2, np.zeros_like(full), preview_only=True))
        self.assertEqual(selector.tracker.box, old)
        self.assertEqual(selector.tracker.velocity, (0., 0.))
        self.assertEqual(selector.tracker.missed, 0)
