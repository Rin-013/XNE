"""Bounded virtual corrections for a subject moving toward the lens setting."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from tools.check_xh1_probe import (END, FRAME, INCOMING, LAG, Step, incoming_return,
                                   observations, replay, trial)
from tools.check_xh1_probe_trend import check_shortening
from tools.check_xh1_resume import score


class IncomingTests(unittest.TestCase):
    def setUp(self):
        self.probe = Step(18.2, 1638, -160, True)
        self.drive = Step(20.2, 1478, 216)
        self.pending = 18, {1486, 1790}

    def test_project_to_original_next_poll_in_both_directions(self):
        for sign in (1, -1):
            def pos(x):
                return x if sign == 1 else 2816-x
            probe = Step(18.2, pos(1638), -160*sign, True)
            drive = Step(20.2, pos(1478), 216*sign)
            pending = 18, {pos(1486), pos(1790)}
            middle = {pos(1342), pos(1742)}
            result = incoming_return(probe, drive, pending, middle, .125)
            self.assertEqual(result, Step(20.2, pos(1478), 72*sign))
            limited = incoming_return(probe, drive, pending, middle, .125, half_period=True)
            self.assertEqual(limited, Step(20.2, pos(1478), 192*sign))
            self.assertLess(result.ready, drive.ready)
            self.assertEqual(result.ready, incoming_return(probe, result, pending, middle, .125).ready)

    def test_invalid_or_ambiguous_motion_keeps_the_return(self):
        for middle in (None, set(), {1342, 1742, 1730}, {1694}, {1788}, {1730, 1486}):
            self.assertEqual(incoming_return(self.probe, self.drive, self.pending, middle, .125),
                             self.drive)
        for step in (replace(self.drive, delta=256), replace(self.drive, delta=160),
                     replace(self.drive, origin=1477), replace(self.drive, start=21.2),
                     replace(self.drive, delta=-216)):
            self.assertEqual(incoming_return(self.probe, step, self.pending, {1742}, .125), step)
        # Exposure overlaps the pause. Frame 20 cannot be the settled observation.
        self.assertEqual(incoming_return(self.probe, self.drive, self.pending, {1742}, .5),
                         self.drive)

    def test_long_exposure_and_full_projection_veto(self):
        drive = replace(self.drive, start=21.2, delta=200)
        pending = 18, {1798, 1478}
        # The middle reading follows two periods of travel, then one to settle.
        result = incoming_return(self.probe, drive, pending, {1718}, .5, half_period=True)
        self.assertEqual(result, replace(drive, delta=180))
        # The original forecast leaves too little travel even for the limited rule.
        short = replace(drive, delta=168)
        self.assertEqual(incoming_return(self.probe, short, pending, {1694}, .5,
                                        half_period=True), short)

    @patch("tools.check_xh1_probe.early_move", return_value=None)
    def test_lost_or_late_middle_image_preserves_baseline(self, _):
        for delay in (0, None, -1, LAG*FRAME):
            delays = [None]*(END+1)
            delays[17:21] = [0, 0, delay, 0]
            def image(i, samples):
                return bytes([{17:120, 18:152, 19:200, 20:216}[i]])*3072
            with patch("tools.xh1_loop.defocus", side_effect=lambda m, c, **kw: c[0]):
                trace, queued = replay([1638]*24, 13, -1, "disc", "incoming", delays, image, .125)
            self.assertFalse(queued)
            self.assertEqual(trace.steps, [self.probe, replace(self.drive, delta=72 if delay == 0 else 216)])
            self.assertEqual(len(trace.shortened), int(delay == 0))

    @patch("tools.check_xh1_probe.early_move", return_value=None)
    def test_any_clipped_reading_blocks_adjustment(self, _):
        delays = [None]*(END+1)
        delays[17:21] = [0]*4
        for clipped in (18, 19, 20):
            for zeros in (15, 16):
                def image(i, samples):
                    count = zeros if i == clipped else 0
                    return bytes(count)+bytes([{17:120, 18:152, 19:200, 20:216}[i]])*(3072-count)
                with patch("tools.xh1_loop.defocus", side_effect=lambda m, c, **kw: c[-1]):
                    trace, _ = replay([1638]*24, 13, -1, "disc", "unclipped", delays, image, .125)
                self.assertEqual(trace.steps[1].delta, 192 if zeros == 15 else 216)

    def test_clipping_fallback_keeps_stationary_recovery_and_long_path(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        for width, (truth, traces, _) in trial(scan, "gaussian", "dim", "still", 245056, 0,
                methods=("local_guard", "half_period", "unclipped"), noise_profile="columns").items():
            self.assertEqual(traces["local_guard"].steps, traces["unclipped"].steps)
            if width == .125:
                self.assertEqual(score(truth, traces["half_period"])[3], 1)
                self.assertEqual(score(truth, traces["unclipped"])[3], 0)

    def test_shortened_move_can_trigger_a_false_restart_while_in_tolerance(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        for seed, light, profile in ((247067, "dim", "raf_4x"), (247017, "normal", "columns")):
            args = scan, "gaussian", light, "late_return", seed, -1
            opts = dict(methods=("local_guard", "unclipped"), noise_profile=profile,
                        durations=(.125,))
            truth, traces, _ = trial(*args, **opts)[.125]
            base, changed = traces.values()
            self.assertEqual((score(truth, base)[3], score(truth, changed)[3]), (0, 1))
            self.assertEqual(len(changed.shortened), 1)
            probe = changed.steps[-1]
            self.assertTrue(probe.probe)
            self.assertEqual(probe.start, 34.2)
            self.assertLess(abs(probe.origin-truth[-1]), 32)
            longer, paths, _ = trial(*args, **opts, end=43)[.125]
            self.assertEqual(longer[:len(truth)], truth)
            self.assertEqual(paths["unclipped"].positions[:len(truth)], changed.positions)
            for key, path in paths.items():
                self.assertEqual([s for s in path.steps if s.start < END], traces[key].steps)
                self.assertEqual(path.movement(END), traces[key].movement())
            errors = [abs(round(x)-y) for x, y in zip(paths["unclipped"].positions, longer)]
            self.assertTrue(all(e > 32 for e in errors[-9:-6]))  # frames 35–37
            self.assertTrue(all(e <= 32 for e in errors[-6:]))

    def test_stopped_subject_and_reversals(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        for name, model, sign, delta in (("move_1", "gaussian", 1, 72),
                                          ("delayed-move", "disc", -1, -44)):
            _, scan = (s for s in observations() if s[0]["run"] == name)
            for mode in ("variable_return", "late_return", "depart"):
                truth, traces, _ = trial(scan, model, "normal", mode, 242052, sign, methods=INCOMING,
                                         noise_profile="signal_before_rounding", durations=(.125,))[.125]
                base, test = traces["matched"], traces["matched_adaptive"]
                check_shortening(base, test)
                if mode == "depart":
                    self.assertEqual(base.steps, test.steps)
                else:
                    self.assertEqual([s.delta for s in test.shortened], [delta])
                    self.assertEqual(test.wrong_shortened, 0)
                    if mode == "variable_return":
                        self.assertEqual((score(truth, base)[3], score(truth, test)[3]), (1, 0))

        _, disc_scan = (s for s in observations() if s[0]["run"] == "delayed-move")
        truth, traces, _ = trial(disc_scan, "disc", "dim", "turnback", 242064, -1, methods=INCOMING,
                                 noise_profile="raf_4x", durations=(.125,))[.125]
        base, test = traces["matched_incoming"], traces["matched_adaptive"]
        self.assertEqual([s.delta for s in test.resized], [120])
        self.assertEqual((score(truth, base)[3], score(truth, test)[3]), (1, 0))
