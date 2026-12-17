"""Check simulated tracking through the recorded AF-C motion window."""
import unittest
from unittest.mock import patch

from tools.check_xh1_pursuit import (DISC, FRAME, LAG, MAX_STEP, RELEASE, TIMES, VISIBLE,
                                    estimate, follow, run, summary)
from tools.check_xh1_pupil import digitize, render


class PursuitTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        self.texture = np.random.default_rng(22).integers(0, 256, (192, 192)).astype(float)

    def test_fractional_shift_and_rejections(self):
        for error in (-186, -64, 0, 64, 186):
            pair = digitize(render(self.texture, [error], scale=DISC), 260001, 3)
            self.assertLess(abs(estimate(pair, DISC, refine=True)-error), 24)
        self.assertIsNone(estimate(None, DISC, refine=True))
        with patch("tools.check_xh1_pursuit.disparity", return_value=(1.5, 2.1)):
            self.assertIsNone(estimate(pair, DISC, refine=True))

    def test_loss_clears_velocity_and_missing_frames_never_launch(self):
        rows, steps = follow(1022, "lead", lambda *args: None)
        self.assertEqual(rows, [(t, 1022) for t in TIMES])
        self.assertFalse(steps)
        with patch("tools.check_xh1_pursuit.estimate", side_effect=lambda x, *a, **k: x):
            for gap, predict in ((None, False), (10, True)):
                _, steps = follow(1022, "lead", lambda f, _: {0: 0, 1: gap, 2: 100}.get(f))
                first, = steps
                self.assertEqual(first.start, 2+LAG)
                self.assertEqual(first.delta > 100, predict)

    def test_generated_texture_reversal_and_bounds(self):
        def replay(method):
            rows, steps = run(self.texture, 260001, "reverse", 1022, method)
            for a, b in zip(steps, steps[1:]):
                self.assertLessEqual(a.ready, b.start-LAG-.125)
                self.assertAlmostEqual(a.origin+a.delta, b.origin)
            self.assertTrue(all(abs(step.delta) <= MAX_STEP for step in steps))
            self.assertLessEqual(steps[-1].ready, (RELEASE-TIMES.start)/FRAME)
            self.assertTrue(all(0 <= pos <= 2048 for _, pos in rows))
            return summary(rows, "reverse")
        direct, lead = replay("fraction"), replay("lead")
        self.assertEqual(lead[0], 16)
        self.assertGreater(lead[1], direct[1])
        self.assertEqual(direct[-2], 0)
        self.assertIn(lead[-2], (1, 2))
        self.assertLessEqual(lead[5], 32)
        self.assertEqual(lead[4], 1)

    def test_blank_until_visible_and_static_controls(self):
        for profile in ("fixed", "occluded"):
            rows, steps = run(self.texture, 260001, profile, 1022, "lead")
            if profile == "fixed":
                self.assertFalse(steps)
            else:
                self.assertGreater(steps[0].start, (VISIBLE-TIMES.start)/FRAME)
                self.assertTrue(all(x == 1022 for t, x in rows if t <= VISIBLE))
                self.assertIsNotNone(summary(rows, profile)[-1])

    def test_residual_is_bounded_and_requires_two_live_matches(self):
        from tools.check_xh1_pursuit import residual
        pair = digitize(render(self.texture, [40], scale=DISC), 260001, 3)
        self.assertTrue(32 < residual(pair) <= 64)
        self.assertLess(estimate(pair, DISC, refine=True), 32)
        for frames, moves in (((0, 2), 0), ((0, 1), 1)):
            _, steps = follow(1022, "settled", lambda i, _: pair if i in frames else None)
            self.assertEqual(len(steps), moves)
            if moves:
                self.assertEqual(steps[0].start, 1+LAG)
                self.assertEqual(steps[0].delta, residual(pair))

    def test_generated_pairs_share_detail_but_change_contrast(self):
        import numpy as np
        from tools.check_xh1_pursuit import generated
        pairs = list(generated())
        self.assertEqual([seed for seed, _ in pairs], list(range(260100, 260116)))
        for _, (high, low) in pairs:
            self.assertEqual(high.size, (192, 192))
            self.assertGreater(np.std(high), 3*np.std(low))
            self.assertGreater(np.corrcoef(np.asarray(high).ravel(), np.asarray(low).ravel())[0, 1], .99)
