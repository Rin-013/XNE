"""No physical or guest changes. Check timing and conditional virtual scores."""
import unittest
from unittest.mock import patch


class StationaryTests(unittest.TestCase):
    def setUp(self):
        from tools import check_xh1_stationary as sim
        self.sim = sim
        self.row, self.position = list(sim.windows("move", sim.drives("move")))[-1]
        self.frames = list(sim.simulated(self.row, self.position, lambda t: 1408))

    def test_unchanged_and_alternate_requests(self):
        sim = self.sim
        self.assertEqual(self.frames[0][2], 97992)
        self.assertEqual(self.row["score"], 90788)
        for name in ("move", "occluded"):
            for adjust, watch, misses, skipped in ((False, False, 31, 0), (False, True, 31, 0),
                                                    (True, False, 29, 0), (True, True, 23, 1)):
                scores, omitted = sim.replay(name, correction=adjust, monitor=watch)
                self.assertEqual((scores["missed_frames"], omitted), (misses, skipped))
        self.assertEqual(sim.replay("reverse"), sim.replay("reverse", monitor=False))

    def test_no_later_decisions_after_divergence(self):
        sim = self.sim
        def only_first(profile, rows):
            yield 3008902939, 1022, 1022
            self.fail("Read later archived decision")
        with patch.object(sim, "decisions", only_first):
            score, skipped = sim.replay("fixed")
        self.assertEqual((score["missed_frames"], skipped), (3, 3))

    def test_expiry_and_deadline(self):
        sim = self.sim
        self.assertEqual(sim.observe(self.row, self.frames), (sim.RELEASE, "release"))
        for i, (frame, tick, fine, ref, clipped) in enumerate(self.frames):
            deadline = self.row["mode"] + i*sim.FRAME
            for invalid in (None, (frame-sim.FRAME, tick, fine, ref, clipped),
                            (frame, deadline, fine, ref, clipped),
                            (frame, frame-1, fine, ref, clipped)):
                stream = self.frames.copy()
                stream[i] = invalid
                self.assertEqual(sim.observe(self.row, stream), (deadline, "unavailable"))

    def test_motion_begins_after_identical_evidence(self):
        sim = self.sim
        for rate, count in ((-48, 1), (48, 2)):
            def target(t):
                return 1408 + rate*((t-self.row["frame"])//sim.FRAME)
            moving = list(sim.simulated(self.row, self.position, target))
            self.assertEqual(moving[0], self.frames[0])
            self.assertEqual(sim.observe(self.row, moving),
                             (self.row["mode"]+count*sim.FRAME, "contrast"))

    def test_reject_clipping_missing_band_or_excess_texture(self):
        sim = self.sim
        for period in (4, 8):
            for d in range(2049):
                score = sim.grating_score(d*8//period)
                self.assertEqual(sim.qualifies(score, sim.coarse(d), False, "guard", period),
                                 d <= 32)
        for reference in (0, None, 1, True):
            self.assertFalse(sim.qualifies(98000, reference, False, "guard"))
        self.assertFalse(sim.qualifies(98000, 98200, True, "guard"))
        self.assertTrue(sim.qualifies(104000, 98200, False, "ratio"))
        self.assertFalse(sim.qualifies(104000, 98200, False, "guard"))

    def test_four_pixel_response_keeps_coarse_band_unchanged(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_xh1_chart import chart
        from tools.xh1_chart import BAND_SIZE, measure
        args = (96, False, (.2, .3), np.zeros((48, 64)), "normal")
        original = chart(*args)
        finer = chart(*args, fine_period=4)
        self.assertEqual(finer[BAND_SIZE:], original[BAND_SIZE:])
        self.assertEqual(finer[:4], finer[4:8])
        self.assertNotEqual(original[:4], original[4:8])
        fine, coarse = measure(finer, fine_period=4)
        self.assertEqual(coarse, measure(original)[1])
        self.assertAlmostEqual(fine, self.sim.grating_score(192)/(110*1024), delta=.01)
        with self.assertRaises(ValueError):
            measure(finer, fine_period=3)
