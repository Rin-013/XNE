"""Synthetic identity controls for the virtual focus tracker."""
import unittest

from tools.check_xh1_context import Background, Surround
from tools.check_xh1_probe import exposure
from tools.check_xh1_subject import INITIAL, generated, hidden, metrics, offset, scene, trial


class BackgroundTests(unittest.TestCase):
    def test_time_limit_requires_a_fresh_read_and_does_not_slide(self):
        check = Background(retry=True)
        check.background = 864
        self.assertTrue(check.accept(3, 1024))
        for frame in (10, 11, 12):
            self.assertFalse(check.accept(frame, 864))
            self.assertEqual(check.last, (3, 1024))
        self.assertTrue(check.accept(13, 872))
        self.assertEqual(check.last, (13, 872))
        self.assertIsNone(check.rejected)
        self.assertTrue(check.accept(14, 1100))
        self.assertFalse(check.accept(15, 864))
        self.assertTrue(check.accept(16, 1110))
        self.assertIsNone(check.rejected)
        self.assertFalse(check.accept(17, 864))
        self.assertTrue(check.accept(22, 880))
        self.assertEqual(check.last, (22, 880))

    def test_estimate_is_required_and_depth_rejection_does_not_replace_history(self):
        check = Background()
        self.assertTrue(check.accept(0, 1000))
        self.assertTrue(check.accept(1, 1400))
        check.background = 1000
        self.assertFalse(check.accept(2, 1064))
        self.assertEqual(check.last, (1, 1400))
        self.assertTrue(check.accept(3, 1065))
        with self.assertRaises(ValueError):
            check.accept(3, 1065)

    def test_abrupt_jump_and_real_crossing(self):
        for gap in (False, True):
            check = Background(after_gap=gap)
            check.background = 864
            self.assertTrue(check.accept(0, 1024))
            self.assertFalse(check.accept(1, 864))
            self.assertEqual(check.accept(8, 864), not gap)
            check = Background(after_gap=gap)
            check.background = 864
            for frame in range(7):
                self.assertTrue(check.accept(frame, 1024-40*frame))


class ContextTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        self.np = np
        pairs = generated(262000)
        self.pictures = [np.asarray(next(pairs)[1][0], float) for _ in range(2)]

    def test_same_detail_with_and_without_surrounding_change(self):
        for sign in (-1, 1):
            def view(name):
                return scene(name, *self.pictures, sign, 48)(8, exposure(8, .125, INITIAL))
            wide, narrow, visible = (view(case) for case in ("twin", "band", "stop"))
            start = 24+offset(8, sign)
            crop = slice(start, start+48)
            self.np.testing.assert_array_equal(wide[:, crop], narrow[:, crop])
            self.assertFalse(self.np.array_equal(visible[:, crop], narrow[:, crop]))
            outside = slice(0, 24) if sign > 0 else slice(-24, None)
            self.np.testing.assert_array_equal(visible[:, outside], narrow[:, outside])
            self.assertFalse(self.np.array_equal(wide[:, outside], narrow[:, outside]))

    def test_strip_rejection_preserves_appearance_and_history(self):
        rng = self.np.random.default_rng(101)
        image = rng.integers(0, 256, (2, 96, 64), dtype=self.np.uint8)
        selector = Surround(refresh=True)
        self.assertEqual(selector.locate(0, image), 24)
        original = selector.reference.copy()
        altered = 255-image
        altered[:, 24:72] = image[:, 24:72]
        self.assertIsNone(selector.locate(1, altered))
        self.assertEqual(selector.tracker.missed, 0)
        self.np.testing.assert_array_equal(selector.reference, original)
        altered[:, :24] = image[:, :24]
        self.assertEqual(selector.locate(2, altered, preview_only=True), 24)
        self.np.testing.assert_array_equal(selector.reference, original)
        self.assertEqual(selector.locate(3, altered), 24)

    def test_indistinguishable_inputs_force_identical_decisions(self):
        selectors = {"outer": Surround, "recent": lambda: Surround(refresh=True),
                     "plane": Background, "gap": lambda: Background(after_gap=True),
                     "retry": lambda: Background(retry=True)}
        for front, replacement, speed, end in (("cross", "masked", -40, 16),
                                               ("arrival", "short_band", 48, 12),
                                               ("arrival", "late_band", 48, 16),
                                               ("arrival", "long_band", 48, 20)):
            a = scene(front, *self.pictures, 1, -40, 4)
            b = scene(replacement, *self.pictures, 1, speed, 6)
            for frame in range(end+1):
                samples = exposure(frame, .125, 900+7*frame)
                self.assertEqual(self.np.array_equal(a(frame, samples), b(frame, samples)), frame < end)
            self.assertFalse(hidden(front, 10))
            self.assertTrue(hidden(replacement, 10))
            def run(case, velocity, duration):
                return trial(case, *self.pictures, 262200, 1., speed=velocity, duration=duration,
                             selectors=selectors)
            for left, right in zip(run(front, -40, 4), run(replacement, speed, 6), strict=True):
                self.assertEqual(left[0], right[0])
                self.assertEqual(left[1][:end], right[1][:end])
                self.assertEqual([s for s in left[2] if s.start < end],
                                 [s for s in right[2] if s.start < end])

    def test_clean_recovery_requires_movement_for_the_hidden_stop(self):
        for method, rows, steps, loc in trial("band", *self.pictures, 262200, 1.,
                                              selectors={"plane": Background}):
            result = metrics("band", rows, steps, loc, 1)
            self.assertTrue(steps)
            if method == "tracked":
                self.assertGreater(result[6], 0)
            else:
                self.assertEqual(result[6], 0)
                self.assertIsNotNone(result[10])
                self.assertEqual(result[11], 1)
