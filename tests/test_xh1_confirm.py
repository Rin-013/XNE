import unittest
from unittest.mock import patch

from tools.check_xh1_loop import Approach
from tools.check_xh1_probe import (CONFIRM, END, FIRST, FRAME, LAG, PROFILE, confirmed,
                                   observations, replay, trial)
from tools.xh1_travel import tracking


class ConfirmationTests(unittest.TestCase):
    def test_consistent_forward_motion_needs_a_unique_middle_measurement(self):
        for d in (-1, 1):
            first, last = 1408, 1408+100*d
            self.assertTrue(confirmed(first, {1408+50*d}, last, d))
            for choices in (set(), {1408+50*d, 1408-80*d}, {1408-48*d}, {1408+20*d},
                            {1408+16*d}, {1408+100*d}, {1408+140*d}):
                self.assertFalse(confirmed(first, choices, last, d))

    # Isolate timing from chart synthesis, using the unclipped disc row in
    # evidence/xh1-af-restart-calibration.csv alongside the fake defocus.
    @patch("tools.check_xh1_probe.calibration", return_value={False: (640, 640, 32, 32)})
    def test_refresh_launch_and_loss_of_intermediate_frame(self, calibration):
        approach = Approach(tracking(1100, 4, 0, PROFILE), 8)
        for delay in (1, None, -1, int(FRAME*LAG)):
            delays = [None]*(END+1)
            delays[12:15] = [1, delay, 1]
            def read(i, samples):
                target = 1480+48*(i-12)
                x = sum(x for _, x in samples)/8
                return round(target-x).to_bytes(2, 'big')+bytes([80])*3070
            with patch("tools.check_xh1_probe.defocus",
                       side_effect=lambda _, c: int.from_bytes(c[:2], 'big')):
                t, queued = replay([1100]*(END-FIRST+1), 12.25, -1, "disc", "three",
                                   delays, read, .125, approach)
            self.assertEqual(t.refreshed, delay == 1)
            self.assertEqual(t.steps, queued)
            self.assertEqual(len(queued), 2 if delay == 1 else 1)
            if delay == 1:
                self.assertGreaterEqual(queued[1].start, queued[0].ready)
                self.assertGreaterEqual(queued[1].start, 14+LAG)
        calibration.assert_called_with("disc")

    def test_rejected_confirmation_keeps_first_ordinary_poll(self):
        approach = Approach(tracking(1100, 4, 0, PROFILE), 8)
        delays = [None]*(END+1)
        delays[12] = delays[14] = 1
        def read(i, samples):
            return bytes([80])*3072
        with patch("tools.check_xh1_probe.defocus", return_value=168), patch(
                "tools.xh1_loop.defocus", return_value=480):
            traces = [replay([1100]*24, 12.25, -1, "disc", method, delays,
                             read, .125, approach)[0] for method in ("handoff", "three")]
        self.assertEqual(traces[0], traces[1])
        self.assertEqual(traces[1].steps[1].start, 14.2)

    def test_three_known_wrong_way_followups_and_paired_surprises(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        for seed, sign in ((120007, 1), (120054, 1), (120092, -1)):
            _, traces, starts = trial(scan, "gaussian", "dim", "moving", seed, sign,
                                      methods=(*CONFIRM, "refresh"))[.125]
            for method in ("two", "refresh"):
                self.assertTrue(any((y-x)*d <= 0 for _, x, d, y in starts[method]))
            self.assertFalse(traces["three"].refreshed)
            self.assertEqual(traces["three"], traces["handoff"])
        for seed in (122002, 122005):
            surprise = np.random.default_rng([seed, 6]).uniform(13, 17)
            runs = [trial(scan, "gaussian", "normal", mode, seed, 1, methods=CONFIRM)
                    for mode in ("blind_reverse", "variable_stop", "variable_turn")]
            for width in runs[0]:
                k = int(surprise)-FIRST+1
                turn, stop, back = [r[width] for r in runs]
                self.assertLess(turn[0][k], stop[0][k])
                self.assertLess(stop[0][k], back[0][k])
                for row in (stop, back):
                    self.assertEqual(row[0][:k], turn[0][:k])
                    for method in CONFIRM:
                        self.assertEqual(row[1][method].positions[:k],
                                         turn[1][method].positions[:k])
