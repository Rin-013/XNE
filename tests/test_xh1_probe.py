import unittest
from statistics import mean
from unittest.mock import patch

from tools.check_xh1_chart import chart
from tools.check_xh1_probe import (DURATIONS, END, FIRST, FRAME, LAG, METHODS, PURSUIT,
                                   Step, Tracker, continuation,
                                   correction, exposure, observations, replay, trial)


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.probe = Step(15.2, 1408, -160, True)
        self.tracker = Tracker("guarded", "gaussian")
        self.tracker.pending = 15, {1328, 1488}
        self.crop = bytes([80])*3072

    def test_causal_exposure_positions(self):
        for width in DURATIONS:
            readings = exposure(16, width, 0, self.probe)
            self.assertEqual(len(readings), 8)
            self.assertAlmostEqual(mean(t for t, _ in readings), 16-width/2)
            for t, x in readings:
                self.assertTrue(16-width < t < 16)
                self.assertEqual(x, self.probe.sample(t)[0])
            self.assertGreater(mean(x for _, x in readings), self.probe.sample(16)[0])
        with self.assertRaises(ValueError):
            exposure(16, 0, 0)

    def test_signed_response_averaged_before_noise_and_clipping(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("chart generation needs numpy")
        noise = np.random.default_rng(2).normal(size=(48, 64))
        args = True, (.1, .4), noise, "dim"
        with patch("tools.check_xh1_chart.disc_amplitude", side_effect=lambda d, p: d):
            self.assertEqual(chart((-80, 80), *args), chart(0, *args, flat=True))
            self.assertEqual(chart((-30, 90), *args), chart(30, *args))

    def test_matched_command_starts_from_settled_endpoint(self):
        # At the moving reading, 1488 is the only plausible target.
        with patch("tools.check_xh1_probe.defocus", return_value=176):
            early, delayed = [correction(self.tracker, self.probe, 16, 1312, self.crop, wait)
                              for wait in (False, True)]
        self.assertEqual(early, Step(self.probe.ready, 1248, 240))
        self.assertEqual(delayed, Step(17.2, 1248, 240))
        self.assertEqual(early.sample(early.start), self.probe.sample(early.start))
        self.assertAlmostEqual(delayed.start-early.start, 5/12)

    def test_preserve_pending_when_unusable(self):
        pending = self.tracker.pending
        for distance in (None, 32, 80):
            with patch("tools.check_xh1_probe.defocus", return_value=distance):
                # At position 1408 a distance of 80 is ambiguous.
                self.assertIsNone(correction(self.tracker, self.probe, 16, 1408, self.crop, False))
        self.assertIsNone(correction(self.tracker, self.probe, 16, 1312, None, False))
        self.assertIsNone(correction(self.tracker, self.probe, 17, 1312, self.crop, False))
        self.assertEqual(pending, self.tracker.pending)

    def test_missed_moving_frame_keeps_settled_read_and_full_loss_does_nothing(self):
        for method in set(METHODS + PURSUIT):
            for late in (None, -1, int(LAG*FRAME)):
                delays = [1]*(END+1)
                delays[16] = late
                calls = []
                def read(i, samples):
                    calls.append(i)
                    return self.crop
                with patch("tools.xh1_loop.defocus", return_value=80):
                    trace, queued = replay([1408]*24, 13, -1, "disc", method, delays, read, .125)
                self.assertEqual(calls[:3], [14, 15, 17])
                self.assertEqual(trace.steps[1], Step(17.2, 1248, 80))
                for x in queued:
                    self.assertGreater(x.start, 17.2)
            trace, queued = replay([1408]*24, 13, -1, "disc", method, [None]*(END+1),
                                   lambda i, s: self.fail("Read a lost frame"), .5)
            self.assertFalse(trace.steps or queued)

    def test_unique_sign_needed_to_skip_confirmation(self):
        with patch("tools.xh1_loop.defocus", return_value=256):
            ambiguous = Tracker("direct", "disc")
            self.assertIsNone(ambiguous.observe(14, 1408, self.crop))
            self.assertIsNone(ambiguous.direct_target)
            self.assertTrue(ambiguous.observe(15, 1408, self.crop).probe)
            self.assertIsNone(ambiguous.direct_target)
        with patch("tools.xh1_loop.defocus", return_value=160):
            self.assertIsNone(Tracker("direct", "disc").observe(14, 1100, self.crop))

    def test_direct_motion_can_only_continue_forward(self):
        for origin, sign in ((1100, 1), (1716, -1)):
            tracker = Tracker("direct", "disc")
            with patch("tools.xh1_loop.defocus", return_value=400):
                first = tracker.observe(14, origin, self.crop)
            self.assertEqual(first, Step(14+LAG, origin, 256*sign))
            def check(distance):
                with patch("tools.check_xh1_probe.defocus", return_value=distance):
                    return continuation(tracker, first, 15, origin+100*sign, self.crop)
            self.assertEqual(check(320), Step(first.ready, origin+256*sign, 164*sign))
            self.assertIsNone(check(180))  # Within the endpoint noise floor.
            self.assertIsNone(check(80))   # Behind the planned endpoint.
            self.assertIsNone(check(480))  # Outside the one-frame speed envelope.
            self.assertIsNone(check(None))
            self.assertIsNone(continuation(tracker, first, 16, origin, self.crop))

    def test_one_continuation_per_direct_reading(self):
        delays = [1]*(END+1)
        calls = []
        def read(i, samples):
            calls.append(i)
            return self.crop if i <= 15 else None
        with patch("tools.xh1_loop.defocus", return_value=600), patch(
                "tools.check_xh1_probe.defocus", return_value=500):
            trace, queued = replay([1100]*24, 13, -1, "disc", "follow", delays, read, .125)
        self.assertEqual(len(queued), 1)
        self.assertEqual(len(trace.steps), 2)
        self.assertEqual(trace.steps[1].start, trace.steps[0].ready)
        self.assertNotIn(16, calls)

    def test_matched_prefix_dwell_and_flat_controls(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("chart generation needs numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for mode, sign in (("blind_reverse", -1), ("flat", 0)):
                for width, (_, traces, starts) in trial(scan, model, "dim", mode, 110000, sign).items():
                    for method, trace in traces.items():
                        self.assertEqual(trace.positions[:3], traces["settled"].positions[:3])
                        self.assertEqual(len(trace.positions), END-FIRST+1)
                        if mode == "flat":
                            self.assertFalse(trace.steps)
                        ready = trace.ready
                        for step in trace.steps:
                            if step.start in [s[0] for s in starts[method]]:
                                self.assertGreaterEqual(step.start, ready)
                            else:
                                self.assertGreaterEqual(step.start-LAG-width, ready)
                            ready = step.ready
