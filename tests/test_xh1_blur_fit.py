"""Agreement, freshness and sign checks for the offline blur fit."""
import unittest

from tools.xh1_blur_fit import BlurCheck, DISC, GRID, fit, kernels
from tools.check_xh1_pupil import render

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipUnless(np, "requires NumPy")
class BlurTests(unittest.TestCase):
    def setUp(self):
        self.texture = np.random.default_rng(518).uniform(40, 216, (192, 192))
        self.ref = self.view(0)

    def view(self, error):
        return np.rint(render(self.texture, [error], scale=DISC)).astype(np.uint8)

    def test_kernels_match_rendered_views_including_sign(self):
        k = kernels()
        np.testing.assert_allclose(k.sum(axis=2), 1)
        for error in (-202, -122, -18, 0, 22, 100, 204):
            patch = self.texture[94:99, 94:99]
            np.testing.assert_allclose(k[GRID.index(error)] @ patch.ravel(),
                                       render(self.texture, [error], scale=DISC)[:, 24, 32])
        for sign in (-1, 1):
            distances = [sign*d for d in (28, 86, 144)]
            self.assertEqual(fit(self.ref, [self.view(d) for d in distances]), distances)

    def test_bad_or_unmatched_views_fail_closed(self):
        for invalid in (None, self.ref[:, :, :-1], self.ref.astype(float),
                        np.zeros_like(self.ref), self.view(220), np.roll(self.ref, 8, axis=2)):
            self.assertIsNone(fit(self.ref, (self.ref, self.ref, invalid)))
        self.assertIsNone(fit(self.ref, (self.ref, self.ref)))

    def test_only_shorten_once_from_a_centered_reference(self):
        for sign in (-1, 1):
            for change in ("ok", "moving", "lost", "short", "pose", "position", "reference",
                           "gap", "no veto", "reverse", "hold", "fine", "no lead"):
                c = BlurCheck(.8)
                # Model a producer that reuses its input buffer.
                buf = self.ref.copy()
                c.observe(1, 1, 1022, .5, buf, (0, 9 if change == "reference" else 0), 0, False)
                buf[:] = self.view(sign*36)
                c.observe(2, 1, 1022, .125 if change == "short" else .5, buf,
                          None if change == "lost" else (sign*20, sign*36), 0, False)
                buf[:] = self.view(sign*84)
                delta = sign*192
                c.observe(3, 1, 1022, .5, buf, (sign*84, None), delta, change != "no veto")
                buf[:] = self.view(sign*(132 if change == "moving" else 120))
                proposal = {"reverse": -delta, "hold": 0, "no lead": sign*120}.get(change, delta)
                value = sign*(32 if change == "fine" else 120)
                answer = c.observe(4+int(change == "gap"), 1+int(change == "pose"),
                                   1022+int(change == "position"), .5, buf, (value, None),
                                   proposal, False)
                self.assertEqual(answer, value if change == "ok" else proposal, change)
                self.assertEqual(c.shortened, int(change == "ok"))
                self.assertEqual(c.observe(5, 1, 1022, .5, buf, (value, None), delta, False), delta)
