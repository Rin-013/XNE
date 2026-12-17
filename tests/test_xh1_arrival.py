import unittest
from unittest.mock import patch

from tools.check_xh1_loop import Approach
from tools.check_xh1_probe import (ARRIVAL, END, FIRST, FRAME, LAG, PROFILE, Step, intercept,
                                   observations, refresh, replay, trial)
from tools.xh1_travel import tracking


class ArrivalTests(unittest.TestCase):
    crop = bytes([80])*3072

    def test_intercept_counts_exposure_braking_and_drive_but_not_pause(self):
        for sign in (-1, 1):
            step = Step(14.59, 1408, sign*162)
            for midpoint in (13.9375, 13.75):
                aimed = intercept(step, sign*24, midpoint)
                end = aimed.ready-PROFILE.pause
                self.assertEqual(aimed.start, step.start)
                self.assertEqual(aimed.origin, step.origin)
                self.assertAlmostEqual(aimed.delta, sign*(162+24*(end-midpoint)))
                self.assertAlmostEqual(aimed.sample(end)[1], 0)
            for speed in (-48, 0, 16):
                self.assertEqual(intercept(step, sign*speed, 13.9), step)
            self.assertEqual(intercept(step, sign*100, 13.9).delta, sign*256)
            capped = Step(14.2, 1408, sign*256)
            self.assertEqual(intercept(capped, sign*40, 13.9), capped)

    def test_bound_chart_and_speed(self):
        for x, sign in ((1600, 1), (1216, -1)):
            step = Step(13.2, x, 170*sign)
            self.assertEqual(intercept(step, 64*sign, 12.9).delta, 192*sign)
            outside = Step(13.2, x, 200*sign)
            self.assertEqual(intercept(outside, 64*sign, 12.9), outside)
        step = Step(13.2, 1408, 80)
        self.assertEqual(intercept(step, 96, 12.9), intercept(step, 64, 12.9))

    def test_previous_frame_can_be_below_trigger_but_must_be_delivered(self):
        approach = Approach(tracking(1100, 4, 0, PROFILE), 8)
        for delay in (None, -1, int(FRAME*LAG), 1):
            delays = [None]*(END+1)
            delays[12:15] = [1, delay, 1]
            def read(i, samples):
                return bytes([{12: 120, 13: 128, 14: 176}[i]])*3072
            with patch("tools.check_xh1_probe.defocus", side_effect=lambda _, crop: crop[0]):
                trace, queued = replay([1100]*(END-FIRST+1), 15, -1, "disc", "lead",
                                       delays, read, .125, approach)
            self.assertEqual(trace.extended, delay == 1)
            self.assertEqual(queued, [Step(14.2, 1100, 256 if delay == 1 else 176)])

    def test_refresh_obeys_margin_delivery_and_dwell(self):
        for start in (14.2, 14.6):
            step = Step(start, 1100, 256)
            with patch("tools.check_xh1_probe.defocus", return_value=200):
                result = refresh(step, 1448, 16, 1356, self.crop, .5, "disc")
                self.assertEqual(result, Step(max(16.2, step.ready), 1356, 256))
                self.assertIsNone(refresh(step, 1448, 17, 1356, self.crop, .5, "disc"))
            for distance in (None, 40, 300):
                with patch("tools.check_xh1_probe.defocus", return_value=distance):
                    self.assertIsNone(refresh(step, 1448, 16, 1356, self.crop, .5, "disc"))
            self.assertIsNone(refresh(step, 1448, 16, 1356, None, .5, "disc"))

    def test_paired_turn_decisions_and_complete_loss(self):
        for method in ARRIVAL:
            trace, queued = replay([1100]*24, 15, -1, "disc", method, [None]*(END+1),
                                   lambda *args: self.fail("lost frame"), .125,
                                   Approach(tracking(1100, 4, 0, PROFILE), 8))
            self.assertFalse(trace.steps or queued)
        try:
            import numpy
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        for sign in (-1, 1):
            cases = [trial(scan, "gaussian", "normal", mode, 119004, sign, methods=ARRIVAL)
                     for mode in ("blind_reverse", "turn_stop", "double_turn")]
            for width in cases[0]:
                turn, stop, back = [case[width] for case in cases]
                self.assertEqual(turn[0][:3], stop[0][:3])
                self.assertEqual(turn[0][:3], back[0][:3])
                self.assertEqual(len(set(stop[0][3:])), 1)
                self.assertLess((turn[0][3]-stop[0][3])*sign, 0)
                self.assertGreater((back[0][3]-stop[0][3])*sign, 0)
                for method in ARRIVAL:
                    def prefix(case):
                        trace = case[1][method]
                        return trace.positions[:3], [s for s in trace.steps if s.start <= 14.2]
                    self.assertEqual(prefix(turn), prefix(stop))
                    self.assertEqual(prefix(turn), prefix(back))
