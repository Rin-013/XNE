import unittest
from unittest.mock import patch

from tools.check_xh1_loop import Approach
from tools.check_xh1_probe import (END, FIRST, FRAME, HANDOFF, LAG, PROFILE, early_move,
                                    observations, replay, trial)
from tools.xh1_travel import tracking


class HandoffTests(unittest.TestCase):
    crop = bytes([80])*3072

    def move(self, approach, frame, position, distance=400):
        with patch("tools.check_xh1_probe.defocus", return_value=distance):
            return early_move(approach, frame, position, self.crop, .125, "disc")

    def test_no_correction_until_approach_complete_and_sign_clear(self):
        approach = Approach(tracking(1100, 4.3, 64, PROFILE), 8)
        self.assertIsNone(self.move(approach, 12, 1100))
        for pos, d in [(1100, None), (1100, 160), (1408, 300), (1100, 800)]:
            self.assertIsNone(self.move(approach, 13, pos, d))

    def test_cancel_before_tracking_and_after_its_end(self):
        approach = Approach(tracking(1100, 4, 64, PROFILE), 8)
        change = self.move(approach, 12, 1100)
        self.assertEqual(change.previous_sign, -1)
        self.assertEqual(change.step.start, 12.25)
        self.assertEqual(change.step.origin, 1100)
        self.assertEqual(change.step.delta, 256)
        change = self.move(approach, 16, 1292)
        self.assertEqual(change.previous_sign, 1)
        self.assertEqual(change.step.start, 16.2)
        self.assertEqual(change.step.origin, 1292)

    def test_braking_in_both_directions_and_full_dwell(self):
        for x, v in ((1100, 64), (1700, -64)):
            approach = Approach(tracking(x, 3.8, v, PROFILE), 8)
            for frame in (12, 13, 15):  # rising, cruising, braking
                change = self.move(approach, frame, approach.sample(frame)[0])
                t = change.decision
                pos, vel = approach.sample(t)
                self.assertEqual(change.sample(t), (pos, vel))
                end = t+abs(vel)/360
                self.assertAlmostEqual(change.step.start, end+.25)
                self.assertAlmostEqual(change.step.origin, pos+vel*abs(vel)/720)
                self.assertAlmostEqual(change.sample((end+t)/2)[1], vel/2)
                for time in (end, end+.1, change.step.start):
                    y, speed = change.sample(time)
                    self.assertAlmostEqual(speed, 0)
                    self.assertAlmostEqual(y, change.step.origin)

    def test_only_one_early_read_can_launch_and_no_chaining(self):
        approach = Approach(tracking(1100, 4, 64, PROFILE), 8)
        initial = [approach.sample(t)[0] for t in range(FIRST, END+1)]
        for delay in (None, -1, int(LAG*FRAME), 1):
            delays = [None]*(END+1)
            delays[12] = delay
            delays[13] = 1 if delay == 1 else None
            calls = []
            def image(i, samples):
                calls.append(i)
                for t, x in samples:
                    self.assertEqual(x, approach.sample(t)[0])
                return self.crop
            with patch("tools.check_xh1_probe.defocus", return_value=500):
                trace, queued = replay(initial, 15.7, 1, "disc", "handoff", delays,
                                       image, .5, approach)
            if delay == 1:
                self.assertEqual(calls, [12])
                self.assertEqual(queued, [trace.handoff.step])
                self.assertEqual(trace.steps, queued)
                self.assertEqual(trace.positions[0], initial[0])
            else:
                self.assertFalse(calls or queued or trace.steps)
                self.assertEqual(trace.positions, initial)

    def test_crossing_regression_and_flat_control(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        for mode, sign in (("blind_reverse", 1), ("flat", 0)):
            cases = trial(scan, "gaussian", "normal", mode, 114070, sign, methods=HANDOFF)
            for _, traces, starts in cases.values():
                if mode == "flat":
                    self.assertFalse(any(t.steps for t in traces.values()))
                    continue
                _, x, d, y = starts["follow"][0]
                self.assertLess((y-x)*d, 0)
                self.assertFalse(starts["margin"])
                self.assertTrue(traces["handoff"].handoff)
                self.assertTrue(all((y-x)*d > 0 for _, x, d, y in starts["handoff"]))
