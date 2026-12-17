"""Test the hypothetical paired input independently of any physical sensor."""
import unittest

from tools.check_xh1_crossing import Crossing
from tools.check_xh1_probe import FRAME, LAG
from tools.check_xh1_pupil import digitize, direction, render, trial


class PupilTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        self.np = np
        self.texture = np.random.default_rng(22).integers(0, 256, (192, 192)).astype(float)

    def test_same_full_image_opposite_sign_and_mixed_exposure(self):
        a, b = [render(self.texture, [d]*8) for d in (-58, 58)]
        self.np.testing.assert_allclose(a, b[::-1])
        mixed = render(self.texture, [-58, 58]*4)
        self.np.testing.assert_allclose(mixed, (a+b)/2)
        for views, expected in ((a, -1), (b, 1), (mixed, None)):
            self.assertEqual(direction(digitize(views, 51, 36)), expected)

    def test_missing_ambiguous_or_opposed_samples_abstain(self):
        np = self.np
        pair = digitize(render(self.texture, [56]), 42, 36)
        self.assertEqual(direction(pair), 1)
        pair[:, :24] = pair[::-1, :24].copy()
        periodic = np.tile(np.array([0, 255, 255, 0, 0, 0, 255, 0], np.uint8), (48, 8))
        for views in (None, b"", pair, pair[:, :23], pair.astype(float),
                      np.zeros_like(pair), np.stack([periodic, np.roll(periodic, 3, axis=1)]),
                      digitize(render(self.texture, [0]), 42, 36)):
            self.assertIsNone(direction(views))

    def test_only_sign_changes_on_the_mirrored_pair(self):
        scene = Crossing()
        for case, expected in (("fast_mirror", -1), ("reflected", 1)):
            rows = {name: (sign, *scores) for name, sign, *scores in
                    trial(scene, case, self.texture, 254000)}
            self.assertEqual(rows["paired"][:4], (expected, 1, 1, 0))
            self.assertEqual(rows["swapped"][:4], (-expected, 1, 1, 1))
            self.assertEqual(rows["paired"][-1], 1)
            self.assertEqual(rows["paired"][-4], 2)
            self.assertEqual(rows["dim"], rows["verify_return"])

    def test_only_an_eligible_probe_can_request_a_sign(self):
        scene = Crossing()
        for delay in (None, -1, LAG*FRAME, 0):
            scene.delays[36] = delay
            calls = []
            paths, _, _ = scene.run("fast_mirror", 254000, methods=("verify_return",),
                                    sign_checks={"unknown": lambda i, samples: calls.append((i, samples))})
            self.assertEqual(paths["verify_return"], paths["unknown"])
            if delay == 0:
                (frame, samples), = calls
                self.assertEqual((frame, len(samples)), (36, 8))
                self.assertTrue(all(35.875 < t < 36 for t, _ in samples))
            else:
                self.assertEqual(calls, [])
