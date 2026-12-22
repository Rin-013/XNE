"""Controls for simulated AF-C with spatially correlated rendered noise."""
import unittest

from tools.check_xh1_pupil import disparity
from tools.check_xh1_residuals import TIMES, residuals, samples


class ResidualTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        self.np = np

    def test_native_blocks_and_rejections(self):
        np = self.np
        # Repeated balanced pattern has zero mean in every eight-pixel cell.
        a = np.full((480, 704), 80., dtype=float)
        b = a.copy()
        b[:, ::2] += 2
        a[0, 0] = 0
        b[0, 64] = 255
        b[:48, 128:192] += 8
        a[:24, 192:256] += 12
        tiles = residuals(a, b)
        self.assertEqual(tiles.shape, (106, 48, 64))
        np.testing.assert_allclose(tiles[:, :, ::2], -1/np.sqrt(2))
        np.testing.assert_allclose(tiles[:, :, 1::2], 1/np.sqrt(2))
        for pair in ((a, b[:-1]), (a[:48], b[:48]), (a, a)):
            with self.assertRaises(ValueError):
                residuals(*pair)

    def test_no_reuse_and_same_values_when_shuffled(self):
        np = self.np
        tiles = np.zeros((2*len(TIMES), 64, 48)).transpose(0, 2, 1)
        tiles[:, :, ::2] = np.arange(1, len(tiles)+1)[:, None, None]
        tiles[:, :, 1::2] = -tiles[:, :, ::2]
        pair = np.full((2, 48, 64), 128.)
        native = samples(tiles, 42, False)
        shuffled = samples(tiles, 42, True)
        seen = set()
        # Read out of order. Skipping a frame cannot move the noise schedule.
        for i in reversed(range(len(TIMES))):
            a, b = native(pair, 42, i, 1), shuffled(pair, 42, i, 1)
            self.assertFalse(np.array_equal(a, b))
            np.testing.assert_array_equal(a, native(pair, 42, i, 1))
            for x, y in zip(a, b):
                seen.add(int(x.max())-128)
                np.testing.assert_array_equal(np.sort(x.ravel()), np.sort(y.ravel()))
        self.assertEqual(seen, set(range(1, len(tiles)+1)))

    def test_weaker_peak_still_needs_independent_half_agreement(self):
        from tools.check_xh1_pursuit import DISC, estimate
        np = self.np
        rng = np.random.default_rng(0)
        a = rng.standard_normal((48, 64))
        b = np.roll(a, 2, axis=1)*.48 + rng.standard_normal(a.shape)*.88
        pair = np.rint(128+np.stack([a, b])*16).astype(np.uint8)
        options = dict(center=True, pool=True, refine=True)
        self.assertIsNone(disparity(pair, **options))
        shifts = disparity(pair, sensitive=True, **options)
        self.assertTrue(all(abs(offset-2) < .2 for offset in shifts))
        pair[1, 24:] = np.roll(pair[0, 24:], -2, axis=1)
        self.assertIsNone(estimate(pair, DISC, sensitive=True, **options))
        self.assertIsNone(estimate(None, DISC, sensitive=True, **options))
        self.assertIsNone(estimate(np.zeros_like(pair), DISC, sensitive=True, **options))

    def test_weak_retry_needs_adjacent_pairs_and_large_error(self):
        from unittest.mock import patch
        from tools.check_xh1_pursuit import follow, LAG

        pair = self.np.zeros((2, 48, 64), dtype=self.np.uint8)
        # Give each pupil half detail so the mock exercises retry timing.
        pair[:, (5, 29), 24] = 16
        for rule, frames, error, expected in (
            ("never", (0, 1), 96, []), ("paired", (0,), 96, []),
            ("paired", (0, 2), 96, []), ("paired", (0, 1), 64, []),
            ("paired", (0, 1), 96, [1+LAG]), ("pooled", (0,), 96, [LAG]),
        ):
            def fake(current, scale, *, sensitive=False, **kwargs):
                return error if current is not None and sensitive else None
            with patch("tools.check_xh1_pursuit.estimate", fake):
                _, steps = follow(1022, "temporal", lambda j, _: pair if j in frames else None, weak=rule)
            self.assertEqual([step.start for step in steps], expected)

    def test_generated_control_matches_only_short_range_correlation(self):
        from tools.check_xh1_residuals import correlated
        a = correlated(344200)
        for axis in (1, 2):
            v = a.swapaxes(axis, 2)
            for lag, expected in ((1, .31), (2, 0.)):
                value = (v[:, :, :-lag]*v[:, :, lag:]).mean()/v.var()
                self.assertAlmostEqual(value, expected, delta=.01)
