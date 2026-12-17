"""Restart decisions on delivered charts after a shortened virtual move."""
import unittest
from unittest.mock import patch

from tools.check_xh1_probe import (END, FIRST, FRAME, GUIDED, LAG, RESTART_CHECK, Step, fixture,
                                   guide_trim, observations, replay, trial)
from tools.check_xh1_restart_fit import FOLLOW, metrics


class RestartFitTests(unittest.TestCase):
    def scripted(self, method, *, gap=None, delay=None, override=None, clipped=None):
        delays = [None]*(END+1)
        delays[17:28] = [0]*11
        if gap is not None:
            delays[gap] = delay

        def image(i, samples):
            d = {17: 120, 18: 152, 19: 200, 20: 216}.get(i, 40)
            if override and i == override[0]:
                d = override[1]
            zeros = 16 if i == clipped else 0
            return bytes(zeros)+bytes([d])*(3072-zeros)

        with patch("tools.check_xh1_probe.early_move", return_value=None), \
             patch("tools.check_xh1_probe.calibration", return_value={False: (40,)}), \
             patch("tools.xh1_loop.defocus", side_effect=lambda m, c, **kw: c[-1]):
            return replay([1638]*24, 13, -1, "gaussian", method, delays, image, .125)[0]

    def test_first_weak_pair_only_and_no_pending_return(self):
        base = self.scripted("unclipped")
        self.assertEqual(base.steps[2], Step(24.2, 1670, -160, True))
        for method, delta in (("finish_trim", 24), ("center_trim", -24)):
            trace = self.scripted(method)
            self.assertEqual(trace.steps[:2], base.steps[:2])
            self.assertEqual(trace.trims, [Step(24.2, 1670, delta)])
            self.assertEqual(trace.steps[2], trace.trims[0])
            self.assertEqual(trace.steps[3], Step(27.2, 1670+delta, -160, True))

    def test_gaps_clipping_and_stronger_warnings_preserve_the_search(self):
        for i in (23, 24):
            for opts in (dict(gap=i), dict(gap=i, delay=LAG*FRAME), dict(clipped=i),
                         dict(override=(i, 48)), dict(override=(i, 32))):
                with self.subTest(opts=opts):
                    base = self.scripted("unclipped", **opts)
                    changed = self.scripted("finish_trim", **opts)
                    self.assertFalse(changed.trims)
                    self.assertEqual(changed.steps, base.steps)

    def test_in_flight_sign_and_inclusive_uncertainty_margin(self):
        for delta in (-24, 24):
            residual = 23, delta
            for distance in (None, 72, 80, 88):
                self.assertIsNone(guide_trim(residual, 80, distance, fixed=False))
            self.assertEqual(guide_trim(residual, 80, 96, fixed=False), residual)
            self.assertEqual(guide_trim(residual, 80, 64, fixed=False), (23, -delta))

    def test_use_only_a_delivered_clean_in_flight_frame(self):
        base = self.scripted("unclipped")
        for opts in (dict(gap=21), dict(gap=21, delay=LAG*FRAME), dict(clipped=21)):
            trace = self.scripted("guided32", **opts)
            self.assertEqual(trace.steps, base.steps)
        for method, delta in (("guided_trim", 24), ("guided32", 32)):
            for measured, direction in ((40, -1), (128, 1)):
                trace = self.scripted(method, override=(21, measured))
                self.assertEqual(trace.steps[:2], base.steps[:2])
                self.assertEqual(trace.trims, [Step(24.2, 1670, direction*delta)])

    def test_two_known_restarts_recover_only_in_original_direction(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        for seed, light, profile in ((247067, "dim", "raf_4x"), (247017, "normal", "columns")):
            truth, traces, _ = trial(scan, "gaussian", light, "late_return", seed, -1,
                methods=RESTART_CHECK, noise_profile=profile, end=FOLLOW)[.125]
            local, base, center, finish = traces.values()
            self.assertEqual(finish.positions[-1], local.positions[-1])
            self.assertEqual(finish.trims, [Step(34.2, base.steps[-2].origin,
                                                -22 if seed == 247067 else -16)])
            self.assertEqual((finish.wrong_trims, center.wrong_trims), (0, 1))
            self.assertEqual(metrics(truth, finish, base)[-4:], (1, 0, 1, 1))
            self.assertEqual(metrics(truth, center, base)[-4:], (0, 0, 0, 1))
            _, guided, _ = trial(scan, "gaussian", light, "late_return", seed, -1,
                methods=GUIDED[2:], noise_profile=profile, durations=(.125,), end=FOLLOW)[.125]
            for trace in guided.values():
                self.assertEqual(trace.wrong_trims, 0)
                self.assertEqual(metrics(truth, trace, base)[-4:], (1, 0, 1, 1))

    def test_crossing_after_guide_can_be_invisible_until_the_next_move(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        initial, ready, sign, delays, noise, render, scene, approach = fixture(
            scan, "gaussian", "normal", "late_return", 251082, 1, noise_profile="columns")

        def run(shift):
            images = {}
            def image(i, samples):
                # Move the chart between the guide and first settled exposure.
                # A target shift subtracts the same amount from relative offsets.
                path = [(t, x-shift*min(1., max(0., (t-31)/1.875))) for t, x in samples]
                images[i] = render(i, None, exposure=path, noise=noise[i-FIRST])
                return images[i]
            trace, _ = replay(initial, ready, sign, "gaussian", "guided32", delays,
                              image, .125, approach)
            return trace, images

        original, images = run(0)
        step, = original.trims
        self.assertEqual((step.start, step.delta), (34.2, -32))
        gap = scene(step.start)-step.origin
        shift = -2*gap
        self.assertLess(abs(shift)/1.875, 64)
        crossed, other = run(shift)
        self.assertEqual([i for i in images if i >= 31], [31, 33, 34])
        self.assertEqual(images, other)
        self.assertEqual(original.steps, crossed.steps)
        self.assertLess(abs(gap-step.delta), 32)
        self.assertGreater(abs(gap+shift-step.delta), 32)
