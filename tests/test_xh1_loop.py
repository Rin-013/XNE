import unittest
from unittest.mock import patch

from tools.check_xh1_feedback import trial as one_shot
from tools.check_xh1_loop import (END, FIRST, FRAME, METHODS, RESTART, Trace,
                                  observations, replay, scores, trial)
from tools.xh1_loop import LAG, PROFILE, Step, Tracker, candidates, match


class LoopTests(unittest.TestCase):
    def test_motion_limits_and_rest(self):
        for delta in (1, 160, 256, -256, -97):
            s = Step(15.2, 1400, delta)
            self.assertEqual(s.sample(15.2), (1400, 0))
            self.assertAlmostEqual(s.sample(s.start+s.ramp)[0], 1400+delta/2)
            self.assertEqual(s.sample(s.ready), (1400+delta, 0))
            self.assertAlmostEqual(s.ready-s.start-2*s.ramp, PROFILE.pause)
            x, v = s.sample(15.2)
            for i in range(1, 211):
                y, w = s.sample(15.2+i/100)
                self.assertLessEqual(abs(w), PROFILE.speed)
                self.assertLessEqual(abs(w-v), PROFILE.acceleration/100+1e-8)
                self.assertLessEqual(abs((y-x)*100-v), PROFILE.acceleration/200+1e-8)
                self.assertGreaterEqual((y-x)*delta, 0)
                x, v = y, w
        for x, delta in ((0, -1), (2048, 1), (1024, 257), (1024, 0)):
            with self.assertRaises(ValueError):
                Step(1, x, delta)

    def test_ambiguous_sign_and_incompatible_pairs(self):
        before = candidates(1408, 80)
        self.assertEqual(before, {1328, 1488})
        self.assertEqual(candidates(1792, 80), {1712})
        self.assertIsNone(match(before, before, 2))
        self.assertIsNone(match(before, {1800}, 2))
        self.assertEqual(match(before, {1168, 1328}, 2), 1328)
        self.assertEqual(match(before, {1008, 1488}, 2), 1488)

    def test_guard_needs_consecutive_previews_and_expires_probe(self):
        tracker = Tracker("guarded", "gaussian")
        crop = bytes([80])*3072
        with patch("tools.xh1_loop.defocus", return_value=80):
            self.assertIsNone(tracker.observe(14, 1408, crop))
            self.assertIsNone(tracker.observe(15, 1408, None))
            self.assertIsNone(tracker.observe(16, 1408, crop))
            step = tracker.observe(17, 1408, crop)
            self.assertEqual(step, Step(17+LAG, 1408, -160, True))
            self.assertIsNone(tracker.observe(21, 1248, crop))
            self.assertIsNone(tracker.pending)

    @patch("tools.xh1_loop.calibration", return_value={True: (640, 639, 112, 112)})
    def test_calibration_only_gates_restart(self, floors):
        tracker = Tracker("calibrated", "gaussian")
        crop = bytes(3072)
        with patch("tools.xh1_loop.defocus", side_effect=(112, 128, 128, 80)):
            self.assertIsNone(tracker.observe(14, 1408, crop))
            self.assertIsNone(tracker.observe(15, 1408, crop))
            self.assertTrue(tracker.observe(16, 1408, crop).probe)
            # Complete a probe at the old floor, even on clipped inputs.
            self.assertEqual(tracker.observe(18, 1248, crop).delta, 80)
        self.assertEqual(floors.call_count, 3)
        with patch("tools.xh1_loop.defocus", return_value=240):
            self.assertTrue(Tracker("fast", "gaussian").observe(14, 1408, crop).probe)
            self.assertIsNone(Tracker("calibrated", "gaussian").observe(14, 1408, crop))

    def test_reversal_after_early_confirmation(self):
        truth = [1408]*24
        positions = [1408]*24
        trace = Trace(positions, [Step(28.2, 1408, -160)], 1, 14)
        self.assertEqual(scores([(truth, {"test": trace})], "test")[-2:], [1, 1])
        positions[8:16] = [1600]*8
        self.assertEqual(scores([(truth, {"test": trace})], "test")[-2:], [0, 0])

    def test_contrast_change_keeps_same_target_and_initial_drive(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("synthetic pixels require numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        def run(mode):
            return trial(scan, "gaussian", "dim", mode, 102000, 0, methods=RESTART)
        truth, steady = run("still")
        other, shifted = run("mismatch")
        self.assertEqual(truth, other)
        self.assertEqual(steady["single"], shifted["single"])
        for key in RESTART:
            self.assertEqual(steady[key].positions[:3], shifted[key].positions[:3])

    @patch("tools.xh1_loop.calibration", return_value={True: (640, 639, 112, 112)})
    def test_persistence_only_after_recent_near_reading(self, floors):
        crop = bytes(3072)
        def run(frames, values, method="persist"):
            tracker = Tracker(method, "gaussian")
            with patch("tools.xh1_loop.defocus", side_effect=values):
                return [tracker.observe(i, 1408, crop) for i in frames]
        self.assertEqual(run([14, 15, 16, 17], [32, 80, 96, 112]),
                         [None, None, None, Step(17+LAG, 1408, -160, True)])
        self.assertTrue(run([14, 15], [80, 96])[-1].probe)
        self.assertTrue(run([14, 18, 19], [32, 80, 96])[-1].probe)
        self.assertTrue(run([14, 15, 16], [32, 80, 128])[-1].probe)
        self.assertTrue(run([14, 15], [32, 240], "rapid")[-1].probe)
        self.assertEqual(run([14, 15, 17, 18], [32, 80, 96, 80]), [None]*4)

    def test_probe_return_counts_across_a_pause_and_partial_move(self):
        steps = [Step(15.2, 1408, -160, True), Step(20.2, 1248, 80),
                 Step(34.2, 1328, -256)]
        t = Trace([], steps, -1, 14)
        distance, total, post, late = t.movement()
        self.assertEqual((total, post, late), (2, 2, 1))
        self.assertAlmostEqual(distance, 240 + .5*PROFILE.acceleration*.8**2)

    def test_no_drive_on_missing_late_or_flat_inputs(self):
        initial = [1200]*(END-FIRST+1)
        for method in METHODS:
            for delay in (None, int(LAG*FRAME), -1, 1):
                def image(i, x):
                    self.assertEqual(delay, 1)
                    return bytes([40])*3072
                trace = replay(initial, 13.9, -1, "disc", method, [delay]*(END+1), image)
                self.assertEqual(trace.positions, initial)
                self.assertEqual(trace.steps, [])

    def test_no_reads_during_a_move_or_dwell(self):
        calls = []
        def image(i, x):
            calls.append((i, x))
            return bytes([90])*3072
        with patch("tools.xh1_loop.defocus", return_value=80):
            trace = replay([1408]*(END-FIRST+1), 15.1, -1, "disc", "immediate",
                           [1]*(END+1), image)
        self.assertEqual(calls[:2], [(16, 1408), (18, 1248)])
        self.assertEqual(trace.steps[1].delta, 80)
        for step in trace.steps:
            self.assertFalse(any(step.start < i < step.ready for i, _ in calls))

    def test_prefix_matches_one_shot_and_stop_is_blind(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("synthetic pixels require numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for mode in ("moving", "blind_reverse", "still"):
                args = scan, model, "normal", mode, 102000, 1
                truth, traces = trial(*args)
                prior = one_shot(*args, study="hold")["hold"][0]
                self.assertEqual(len(set(truth[20-FIRST:])), 1)
                for t in traces.values():
                    delta = [abs(round(x)-y) for x, y in zip(t.positions[:3], truth[:3])]
                    self.assertEqual(delta, prior)
                    ready = t.ready
                    for s in t.steps:
                        self.assertGreaterEqual(s.start-LAG, ready)
                        self.assertEqual(s.origin, t.positions[round(s.start-LAG)-FIRST])
                        ready = s.ready
                if mode == "moving":
                    prefix = traces["single"].positions
                if mode == "blind_reverse":
                    self.assertEqual(prefix, traces["single"].positions)
