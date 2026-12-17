"""Offline checks of the public RAF scale. No external image is required."""
import csv
import math
from pathlib import Path
import unittest

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipUnless(np, "requires NumPy")
class VarianceTests(unittest.TestCase):
    def test_same_phase_contrast_rejects_planes_and_preserves_white_noise(self):
        from tools.check_xh1_variance import contrasts
        y, x = np.indices((8, 8))
        planes = np.arange(18)[:, None, None]*32 + 128 + 3*x + y
        self.assertEqual(contrasts(planes)[1:], (0, 0, 0))
        rng = np.random.default_rng(235000)
        values = [contrasts(planes+rng.normal(0, 20, planes.shape)) for _ in range(100)]
        np.testing.assert_allclose(np.mean(values, axis=0)[1:], 400, rtol=.03)

    def test_different_phases_and_regions(self):
        from tools.check_xh1_variance import BLACK, tiles
        rng = np.random.default_rng(235001)
        image = np.full((48, 432), BLACK, dtype=np.uint16)
        for x in (0, 384):
            # Flat tiles in between cannot enter either set.
            tile = image[:, x:x+48]
            tile[:, ::2] = BLACK+500+rng.integers(-30, 31, (48, 24))
            tile[:, 1::2] = BLACK+200+x+rng.integers(-24, 25, (48, 24))
        for partition, level in enumerate((200, 584)):
            a, = tiles(image, partition)
            b, = tiles(image, partition, swap=True)
            self.assertAlmostEqual(a[0], level, delta=2)
            self.assertAlmostEqual(b[0], 500, delta=2)
        image[0, 0] = 0
        image[0, 384] = 16000
        self.assertEqual(list(tiles(image, 0)), [])
        self.assertEqual(list(tiles(image, 1)), [])

    def test_scale_and_validation_match_checked_in_measurements(self):
        from tools.check_xh1_chart import RAF_VARIANCE_RATIO
        path = Path(__file__).resolve().parents[1]/"evidence"/"xh1-iso800-variance.csv"
        with path.open() as source:
            rows = list(csv.DictReader(source))
        fit, = (r for r in rows if r["partition"] == "fit" and r["lower_dn"] == "all")
        self.assertEqual(float(fit["diagonal"]), RAF_VARIANCE_RATIO)
        for name in ("check", "swapped"):
            bands = {int(r["lower_dn"]): float(r["median_absolute_relative_rms"])
                     for r in rows if r["partition"] == name and r["lower_dn"] != "all"
                     and int(r["tiles"]) >= 20}
            self.assertEqual(set(bands), {32, 64, 128, 256, 512, 4096, 8192})
            self.assertLess(max(bands.values()), .15)

    def test_projected_noise_replaces_stress_and_precedes_rounding(self):
        from tools.check_xh1_chart import chart, RAF_VARIANCE_RATIO
        noise = np.linspace(-2, 2, 48*64).reshape(48, 64)
        for light, scale in (("dim", .25), ("normal", 1)):
            mean = 110*298/256*scale
            for gain in (1, 4):
                k = gain*255/15360
                sigma = k*math.sqrt(RAF_VARIANCE_RATIO*mean/k)
                expected = np.rint(mean+sigma*noise).astype("uint8")
                crop = chart(0, False, (0, 0), noise, light, flat=True, raf_gain=gain)
                self.assertEqual(crop, expected.tobytes())
        for kwargs in (dict(raf_gain=2), dict(raf_gain=1, signal_noise=True),
                       dict(raf_gain=4, columns=np.zeros(64))):
            with self.assertRaises(ValueError):
                chart(0, False, (0, 0), noise, "dim", **kwargs)
