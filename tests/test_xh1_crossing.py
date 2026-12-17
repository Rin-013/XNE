"""What the delivered images can and cannot reveal about a focus crossing."""
import unittest

from tools.check_xh1_crossing import Crossing, WIDTH, shift
from tools.check_xh1_probe import FRAME, LAG, PROFILE, fine_band, worsened
from tools.xh1_chart import defocus


class CrossingTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        self.scene = Crossing()

    def test_delivered_pause_exposure_only_distinguishes_the_earlier_crossing(self):
        scene = self.scene
        self.assertTrue(0 <= scene.delays[32] < LAG*FRAME)
        self.assertLess(scene.drive.ready-PROFILE.pause, 32-WIDTH)
        self.assertTrue(32-WIDTH < scene.drive.ready < 32)
        _, stopped, gap = scene.run("stopped")
        _, early, first = scene.run("early")
        _, late, last = scene.run("late")
        self.assertEqual([defocus("gaussian", c) for c in (gap, first, last)], [40, 32, 40])
        self.assertEqual(gap, last)
        self.assertNotEqual(gap, first)
        self.assertLess(abs(shift("late", scene.offset, 32.875))/.875, 64)
        for method in stopped:
            def through_trim(inputs):
                return {i: c for i, c in inputs[method].items() if i <= 34}
            self.assertNotIn(32, stopped[method])
            self.assertEqual(through_trim(stopped), through_trim(early))
            self.assertEqual(through_trim(stopped), through_trim(late))

    def test_opposite_targets_can_match_even_after_the_trim(self):
        crossed, inputs, _ = self.scene.run("late")
        mirror, other, _ = self.scene.run("mirror")
        for method in ("guided32", "checked32", "pause32"):
            for i in (31, 33, 34, 36):
                self.assertEqual(inputs[method][i], other[method][i])
        self.assertNotEqual(inputs["pause32"][35], other["pause32"][35])
        self.assertNotIn(35, inputs["checked32"])
        trim, = crossed["pause32"].trims
        reverse, = crossed["pause32"].rechecks
        self.assertTrue(35-WIDTH < trim.ready < 36-WIDTH)
        self.assertEqual((reverse.start, reverse.delta), (36.2, 48))
        self.assertEqual(self.scene.score("late", crossed["pause32"])[-1], 1)
        self.assertEqual(self.scene.score("late", crossed["guided32"])[-1], 0)
        self.assertFalse(mirror["pause32"].rechecks)
        self.assertEqual(mirror["pause32"].steps, mirror["guided32"].steps)
        self.assertEqual(self.scene.score("mirror", mirror["checked32"])[2], 1)

    def test_fast_departure_can_still_fool_the_veto(self):
        paths, inputs, _ = self.scene.run("fast_mirror", 254000)
        reflected, other, _ = self.scene.run("reflected", 254000)
        self.assertLess(abs(shift("reflected", self.scene.offset, 34.875))/.875, 64)
        for i in (31, 33, 34, 35, 36):
            self.assertEqual(inputs["pause32"][i], other["pause32"][i])
        self.assertEqual(paths["pause32"].rechecks, reflected["pause32"].rechecks)
        self.assertEqual(self.scene.score("reflected", reflected["pause32"])[2], 0)
        self.assertEqual(self.scene.score("fast_mirror", paths["pause32"])[2], 1)
        self.assertEqual(self.scene.score("fast_mirror", paths["pause32"])[-1], 0)
        self.assertEqual(self.scene.score("fast_mirror", paths["guided32"])[-1], 1)

    def test_loss_or_expiry_preserves_the_normal_search(self):
        self.assertIsNone(fine_band(bytes(3072)))
        self.assertFalse(worsened(.9, None, .8))
        self.assertFalse(worsened(.8, .9, .9))
        for i in (35, 36):
            for delay in (None, -1, LAG*FRAME):
                with self.subTest(i=i, delay=delay):
                    old = self.scene.delays[i]
                    self.scene.delays[i] = delay
                    paths, _, _ = self.scene.run("late")
                    self.scene.delays[i] = old
                    self.assertFalse(paths["pause32"].rechecks)
                    self.assertEqual(paths["pause32"].steps, paths["guided32"].steps)

    def test_probe_feedback_separates_the_reflected_paths(self):
        mirror, a, _ = self.scene.run("fast_mirror")
        reflected, b, _ = self.scene.run("reflected")
        m, r = mirror["verify_return"], reflected["verify_return"]
        self.assertEqual(m.rechecks, r.rechecks)
        probe, = m.rechecks
        self.assertTrue(probe.probe)
        self.assertEqual((probe.start, probe.delta), (36.2, 48))
        self.assertEqual(m.steps[:-1], r.steps)
        self.assertNotEqual(a["verify_return"][38], b["verify_return"][38])
        back = m.returns[-1]
        self.assertEqual((back.start, back.delta), (38.2, -112))
        self.assertLess(probe.ready, 38-WIDTH)
        for case, trace in (("fast_mirror", m), ("reflected", r)):
            self.assertEqual(self.scene.score(case, trace)[-1], 1)

    def test_probe_needs_live_feedback_and_expires_after_three_frames(self):
        self.scene.delays[38] = LAG*FRAME
        for delay, expected in ((None, []), (0, [39.2])):
            self.scene.delays[39] = delay
            traces, _, _ = self.scene.run("fast_mirror", methods=("verify_return",))
            path = traces["verify_return"]
            self.assertTrue(path.rechecks[0].probe)
            self.assertEqual([s.start for s in path.steps if s.start > 37], expected)
