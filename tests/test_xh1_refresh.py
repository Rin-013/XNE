"""Causal timing, controls and stop costs of offline AF-C refresh proposals."""
import os
import shutil
import unittest

from tools.check_xh1_departure import trial
from tools.check_xh1_refresh import (FRAME, LAG, READ_PAUSE, RECOVERY, SELECTIVE, WARNING,
                                     correlated, generated, limit_lead, project, samples,
                                     scene, scores, simulate, slowing)

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


class RefreshTests(unittest.TestCase):
    def test_slowdown_requires_direction_support_and_a_strict_drop(self):
        for sign in (-1, 1):
            history = sign*40, sign*80, sign
            for ratio in (.75, .875):
                tied = 80+40*ratio
                delta = sign*202
                self.assertEqual(slowing(delta, (sign*tied, None), history, ratio), delta)
                slower = sign*(tied-1), None
                self.assertEqual(slowing(delta, slower, history, ratio), slower[0])
                self.assertEqual(slowing(-delta, slower, history, ratio), -delta)
                self.assertEqual(slowing(delta, None, history, ratio), delta)
                weak = sign*61, sign*80, sign
                self.assertEqual(slowing(delta, (sign*84, None), weak, ratio), delta)

    def test_midpoint_prediction_and_conflicts(self):
        for sign in (-1, 1):
            a = (.75, 1024+sign*48, sign)
            x = 1024+sign*34
            self.assertEqual(project(a, x, sign*122, 2.4375, .125), sign*256)
            for phase in (None, 0, sign*64, -sign*122):
                self.assertEqual(project(a, x, phase, 2.4375, .125), 0)
            self.assertEqual(project(a, x, sign*122, .75, .125), 0)
            b = (2.4375, 1024+sign*156, sign)
            y = 1024+sign*290
            self.assertEqual(project(b, y, sign*26, 4.9375, .125, follow=True), sign*126)
            self.assertEqual(project(b, y, -sign*26, 4.9375, .125, follow=True), 0)

    def test_only_shorten_a_projection(self):
        for sign in (-1, 1):
            for limit in (16, 32):
                view = sign*80, None
                self.assertEqual(limit_lead(sign*184, view, limit), sign*(80+limit))
                for delta in (-sign*184, 0, sign*90):
                    self.assertEqual(limit_lead(delta, view, limit), delta)
                for missing in (None, (sign*32, 42)):
                    self.assertEqual(limit_lead(sign*42, missing, limit), sign*42)


@unittest.skipUnless(np and shutil.which(os.environ.get("CC", "cc")), "requires NumPy, Pillow and C")
class ReplayTests(unittest.TestCase):
    def inputs(self, start, index=0):
        noise = correlated(start+200)
        noise *= 3/noise.std()
        seed = start+index
        sensors = [samples(n, seed+100, False) for n in (noise, noise*.5)]
        return np.asarray(dict(generated(start))[seed][0], float), sensors

    def test_ordinary_grid_matches_original_and_preserves_uninterrupted_inputs(self):
        texture, sensors = self.inputs(442000)
        for speed in (-64, 48):
            for warning in (False, True):
                for stop in (0, 1, 2.5):
                    target, read = scene(texture, sensors, speed, stop, 0)
                    for rule in ("native", "cap34"):
                        first, expected = trial(texture, sensors, rule, speed, stop, warning)
                        positions, steps, extra = simulate(read, rule, warning)
                        self.assertEqual(first, [s for s in steps if s.start <= 2+LAG])
                        self.assertEqual(expected, scores(steps, target, speed, stop, positions))
                        self.assertEqual(extra, (0, 0, 0))
                    if not warning:
                        for rule in (*RECOVERY[2:], *SELECTIVE[3:]):
                            self.assertEqual(simulate(read, rule, False), (positions, steps, extra))

    def test_stop_on_shutter_close_has_the_same_post_veto_move(self):
        texture, sensors = self.inputs(444000)
        for rule in SELECTIVE:
            moves = []
            for stop in (0, 3):
                _, read = scene(texture, sensors, 48, stop, 0)
                _, steps, _ = simulate(read, rule, True)
                moves.append([s for s in steps if s.start <= 4+LAG])
            self.assertTrue(moves[0])
            self.assertEqual(*moves)

    def test_fresh_shutter_after_warning_and_missing_view(self):
        texture, sensors = self.inputs(440000, 12)
        for speed, rule in ((64, "refresh"), (48, "retry")):
            _, read = scene(texture, sensors, speed, 0, 0)
            _, stop_read = scene(texture, sensors, speed, 2.5, 0)
            _, steps, extra = simulate(read, rule, True)
            self.assertEqual(extra[:2], (1, 1))
            self.assertIn(3.5+LAG, [s.start for s in steps])
            _, stopped, _ = simulate(stop_read, rule, True)
            self.assertEqual(*[[s for s in path if s.start <= 3.5+LAG] for path in (steps, stopped)])
            seen = []

            def lose(frame, points):
                if frame == 3.5:
                    seen.append(frame)
                    self.assertGreater((frame-.125-3)*FRAME, WARNING+READ_PAUSE)
                    if rule == "refresh":
                        self.assertGreater(frame-.125, steps[0].ready)
                    return None
                return read(frame, points)

            positions, fallback, extra = simulate(lose, rule, True)
            self.assertEqual(seen, [3.5])
            self.assertEqual(extra, (1, 0, 0))
            self.assertEqual((positions, fallback), simulate(read, "cap34", True)[:2])
