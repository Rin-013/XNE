"""Independent checks for the low-light host experiment."""
import unittest
from unittest.mock import patch

from tools.check_xh1_dim import (FRAME, LAG, MOVE, RETURN, TIMES, VISIBLE, columns,
                                follow, leg, metrics, track_target)
from tools.check_xh1_pupil import disparity
from tools.xh1_loop import Step


class DimTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        self.np = np

    def test_opposite_halves_and_common_columns_are_not_direction_evidence(self):
        np = self.np
        rng = np.random.default_rng(35)
        a = rng.integers(0, 256, (48, 64), dtype=np.uint8)
        pair = np.stack([a, np.roll(a, 2, axis=1)])
        self.assertEqual(disparity(pair, center=True, pool=True), (2, 2))
        pair[1, :24] = np.roll(a[:24], -2, axis=1)
        self.assertIsNone(disparity(pair, center=True, pool=True))
        # Real vertical edges constant down each half are also discarded.
        pair = np.repeat(pair[:, ::24, :], 24, axis=1)
        self.assertIsNone(disparity(pair, center=True, pool=True))
        self.assertIsNone(disparity(pair, prior=pair[:, :23]))

    def test_column_artifact_can_launch_a_false_probe(self):
        for seed in (260500, 260501):
            _, raw = columns(seed, "pooled")
            self.assertTrue(raw)
            rows, steps = columns(seed, "temporal")
            self.assertEqual(steps, [])
            self.assertEqual(rows, [(t, 1022) for t in TIMES])

    def test_two_rejections_need_live_adjacent_pixels_and_no_forecast(self):
        pair = self.np.zeros((2, 48, 64), dtype=self.np.uint8)
        for frames, delta, count in [((0, 1), 100, 1), ((0, 2), 100, 0), ((0, 1), 64, 0)]:
            def estimate(current, scale, *, prior=None, **kwargs):
                return delta if prior is not None else None
            with patch("tools.check_xh1_pursuit.estimate", estimate):
                _, steps = follow(1022, "temporal", lambda i, _: pair if i in frames else None)
            self.assertEqual(len(steps), count)
            if steps:
                self.assertEqual(steps[0], Step(1+LAG, 1022, delta))

    def test_return_does_not_get_credit_for_an_outbound_hold(self):
        rows = [(t, track_target("reverse", t) if t <= RETURN else 1408) for t in TIMES]
        self.assertEqual(leg(rows, "reverse", MOVE), (8, 1))
        self.assertEqual(metrics(rows, [], "reverse")[4:6], (0, 0))
        self.assertEqual(metrics(rows, [], "move")[4:6], (8, 1))
        with self.assertRaises(ValueError):
            leg(rows[:-20], "reverse", RETURN)

    def test_exposure_ending_at_reappearance_is_still_hidden(self):
        rows = [(t, 1022) for t in TIMES]
        for tick, hidden in [(MOVE, 0), (MOVE+FRAME, 1), (VISIBLE, 1), (VISIBLE+FRAME, 0)]:
            step = Step((tick-TIMES.start)/FRAME+LAG, 1022, 48)
            self.assertEqual(metrics(rows, [step], "occluded")[3], hidden)

    def test_replay_with_one_missing_frame_in_four(self):
        from tools.check_xh1_pursuit import generated, run
        _, images = next(generated(261000))
        for image, recovered in zip(images, (True, False)):
            texture = self.np.asarray(image, dtype=float)
            rows, steps = run(texture, 261100, "occluded", 1022, "temporal", gain=.125, missing=0)
            score = metrics(rows, steps, "occluded")
            self.assertEqual(score[3], 0)
            self.assertEqual(score[-1] is not None, recovered)
            self.assertEqual(bool(steps), recovered)
            self.assertTrue(all(round(s.start-LAG) % 4 for s in steps))
