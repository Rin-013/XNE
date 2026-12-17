"""Use synthetic tiles only. The public RAF is optional and never required in CI."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipUnless(np, "requires NumPy")
class SpatialTests(unittest.TestCase):
    def setUp(self):
        from tools import check_xh1_spatial
        self.sim = check_xh1_spatial
        self.rng = np.random.default_rng(41)

    def test_wrong_sample_rejected_before_decoding(self):
        with TemporaryDirectory() as folder:
            sample = Path(folder)/"test.RAF"
            sample.write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "2538"):
                self.sim.mosaic(sample)

    def test_phase_normalization_preserves_adjacent_crops(self):
        y, x = np.indices((288, 384))
        offsets = 4000 + 200*(x % 6) + 100*(y % 6)
        tile = (offsets + x + 2*y + self.rng.integers(-50, 51, x.shape)).astype("<u2")
        with redirect_stderr(StringIO()):
            pairs = np.stack(list(self.sim.pairs(tile)))
        self.assertEqual(pairs.shape, (18, 2, 48, 64))
        native = pairs.reshape(6, 6, 48, 64).transpose(0, 2, 1, 3).reshape(288, 384)
        for i, j in ((0, 0), (1, 1), (5, 4)):
            values = tile[i::6, j::6].ravel()
            design = np.column_stack((np.ones(values.size), x[i::6, j::6].ravel(),
                                      y[i::6, j::6].ravel()))
            diff = values-design @ np.linalg.lstsq(design, values, rcond=None)[0]
            np.testing.assert_allclose(native[i::6, j::6].ravel(), diff/diff.std(), atol=1e-10)
        for bad in (0, 16000):
            tile[0, 0] = bad
            self.assertEqual(list(self.sim.pairs(tile)), [])
        self.assertEqual(list(self.sim.pairs(offsets)), [])
        self.assertEqual(list(self.sim.pairs(offsets+500*(x//192))), [])

    def test_paired_permutations_and_time_models(self):
        bank = self.rng.normal(size=(10, 2, 48, 64))
        result = {(pattern, mode): data for pattern, mode, data
                  in self.sim.patterns(bank, 2, 7, self.rng)}
        self.assertEqual(len(result), 4)
        data = result["intact", "changing"]
        np.testing.assert_array_equal(data[0], bank[2])
        self.assertEqual(len(set(data[:, 0, 0, 0])), 7)
        for layout in ("intact", "shuffled"):
            fixed = result[layout, "fixed"]
            np.testing.assert_array_equal(fixed, np.broadcast_to(result[layout, "changing"][0],
                                                                fixed.shape))
        shuffled = result["shuffled", "changing"]
        self.assertFalse(np.array_equal(data, shuffled))
        for a, b in zip(data.reshape(14, -1), shuffled.reshape(14, -1)):
            np.testing.assert_array_equal(np.sort(a), np.sort(b))

    def test_missing_score_stops_and_sharp_background_can_hide_departure(self):
        sim = self.sim
        row = next(r for profile, r in sim.events()
                   if profile == "move" and r["request"] == 3025107416)
        errors = [8*i for i in range(7)]
        scores = [98304]*5+[96000, 94000]
        self.assertEqual(sim.evaluate(row, scores, errors), (0, 5, 5, 0, 2))
        self.assertEqual(sim.evaluate(row, map(sim.pooled, scores, [98304]*7), errors),
                         (0, 5, 5, 1, 2))
        scores[1] = None
        self.assertEqual(sim.evaluate(row, map(sim.pooled, scores, [98304]*7), errors),
                         (0, 1, 5, 0, 2))
