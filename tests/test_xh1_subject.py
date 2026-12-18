"""The measured depth must follow a visible selection, including around a stop."""
import unittest

from tools.check_xh1_probe import exposure
from tools.check_xh1_pupil import render
from tools.check_xh1_subject import (DepthCheck, INITIAL, LAG, RotationSelection, Selection, TIMES, generated,
                                     hidden, metrics, offset, scene, target, trial)
from tools.xh1_loop import Step


class SubjectTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        self.np = np
        pairs = generated(262000)
        self.pictures = [np.asarray(next(pairs)[1][0], dtype=float) for _ in range(2)]

    def replay(self, case):
        return {name: (rows, steps, locations) for name, rows, steps, locations
                in trial(case, *self.pictures, 262200, 1.)}

    def test_identical_history_until_turn_and_exact_cropped_views(self):
        a, b = [scene(c, *self.pictures, -1, 48) for c in ("stop", "turn")]
        for i in (0, 5, 10, 11):
            samples = exposure(i, .125, INITIAL)
            image = a(i, samples)
            self.assertEqual(image.shape, (2, 96, 64))
            self.assertEqual(self.np.array_equal(image, b(i, samples)), i <= 10)
            y = 24+offset(i, -1)
            errors = [target("stop", t)-x for t, x in samples]
            from tools.check_xh1_pursuit import DISC
            self.np.testing.assert_array_equal(image[:, y:y+48],
                                                render(self.pictures[0], errors, scale=DISC))
        stop, turn = self.replay("stop"), self.replay("turn")
        for name in stop:
            self.assertEqual(stop[name][0][:11], turn[name][0][:11])
            def launched(path):
                return [s for s in path[1] if s.start <= 10+LAG]
            self.assertEqual(launched(stop[name]), launched(turn[name]))

    def test_unseen_template_never_anchors_to_a_later_object(self):
        selector = Selection()
        self.assertIsNone(selector.locate(0, self.np.full((2, 96, 64), 16, self.np.uint8)))
        image = self.np.random.default_rng(9).integers(0, 256, (2, 96, 64), dtype=self.np.uint8)
        self.assertIsNone(selector.locate(1, image))

    def test_rotating_detail_is_rendered_before_defocus_and_steers_focus(self):
        from PIL import Image
        from tools.check_xh1_pursuit import DISC
        pairs = generated(262100)
        textures = [self.np.asarray(next(pairs)[1][0], float) for _ in range(2)]
        view = scene("stop", *textures, 1, 32, spin=4)
        samples = exposure(10, .125, INITIAL)
        turned = Image.fromarray(textures[0].astype("float32")).rotate(28, Image.Resampling.BILINEAR)
        expected = render(self.np.asarray(turned, float),
                          [target("stop", t, 32)-x for t, x in samples], scale=DISC)
        self.np.testing.assert_array_equal(view(10, samples)[:, 48:96], expected)
        runs = trial("stop", *textures, 262300, 1., loss=True, speed=32, spin=4,
                     selectors={"rotate": RotationSelection})
        results = {name: metrics("stop", rows, steps, loc, 1, 32)
                   for name, rows, steps, loc in runs}
        self.assertEqual(results["tracked"][-2], 0)
        self.assertEqual(results["rotate"][-2], 1)
        self.assertLess(results["rotate"][9], results["tracked"][9])

    def test_depth_jump_refusal_keeps_reference_and_caps_gap(self):
        check = DepthCheck()
        self.assertTrue(check(0, 1024))
        self.assertFalse(check(1, 1121))
        self.assertEqual(check.last, (0, 1024))
        self.assertFalse(check(10, 1249))
        self.assertTrue(check(11, 1248))

    def test_early_obstruction_and_late_identical_replacement(self):
        early = self.replay("early_cover")
        self.assertFalse(early["guard"][1])
        rows, steps, locations = early["rejoin"]
        self.assertTrue(steps)
        self.assertTrue(all(s.start >= 16+LAG for s in steps))
        self.assertEqual(metrics("early_cover", rows, steps, locations, 1)[-2], 1)
        twin = self.replay("twin")
        self.assertGreater(metrics("twin", *twin["tracked"], 1)[6], 0)
        self.assertEqual(metrics("twin", *twin["rejoin"], 1)[6], 0)
        # A matching impostor after an actual appearance gap can fool the reset.
        late = self.replay("late_twin")
        self.assertGreater(metrics("late_twin", *late["rejoin"], 1)[6], 0)

    def test_shutter_and_occlusion_windows_are_not_motion_evidence(self):
        rows = [(t, INITIAL) for t in TIMES]
        self.assertEqual(metrics("turn", rows, [], {}, 1)[8], 1)
        self.assertEqual(metrics("turn", rows, [], {}, 1)[-2], 1)
        self.assertEqual(metrics("stop", rows, [], {}, 1)[-2], 0)
        for i, obscured in ((7, False), (8, True), (15, True), (16, False)):
            self.assertEqual(hidden("cover", i), obscured)
            step = Step(i+LAG, INITIAL, 120)
            self.assertEqual(metrics("cover", rows, [step], {}, 1)[6], int(obscured))
        with self.assertRaises(ValueError):
            metrics("turn", rows[1:], [], {}, 1)

    def test_expiry_requires_a_fresh_observation_to_move(self):
        check = DepthCheck(expire=True)
        self.assertTrue(check(0, 1024))
        for frame in (1, 2, 3):
            self.assertFalse(check(frame, 1312))
        self.assertEqual(check.last, (0, 1024))
        self.assertTrue(check(4, 1312))
        with self.assertRaises(ValueError):
            check(4, 1312)
        from tools.check_xh1_pursuit import follow
        rows, steps = follow(INITIAL, "temporal", lambda *_: None, accept=check)
        self.assertFalse(steps)
        self.assertEqual(rows, [(t, INITIAL) for t in TIMES])
        late = self.replay("late_twin")
        self.assertEqual(metrics("late_twin", *late["rejoin"], 1)[-2], 0)
        self.assertEqual(metrics("late_twin", *late["expire"], 1)[-2], 1)

    def test_crossing_depth_excludes_coincident_positions(self):
        rows = [(t, target("stop", i, -40)) for i, t in enumerate(TIMES)]
        self.assertEqual(rows[8][1], 864)
        self.assertEqual(metrics("stop", rows, [], {}, 1, -40)[7], 0)
