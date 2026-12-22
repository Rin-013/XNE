import unittest
from unittest.mock import patch

from tools.check_xh1_loop import Approach
from tools.check_xh1_probe import END, FRAME, GUARDS, LAG, PROFILE, replay
from tools.check_xh1_resume import episode, observations
from tools.xh1_loop import Reachable, Step
from tools.xh1_travel import tracking


class ReturnDirectionTests(unittest.TestCase):
    def test_ambiguity_noise_and_contradictions(self):
        start = Reachable(17, {1600, 1100}, 32)
        self.assertEqual(start.advance(18, {1728, 1729, 1100}, 32).choices, {1728, 1100})
        self.assertEqual(start.advance(18, {1729}, 64).choices, {1729})
        empty = start.advance(18, {1408}, 32)
        self.assertFalse(empty.advance(20, {1600}, 32).choices)
        with self.assertRaises(ValueError):
            start.advance(17, set(), 32)

    def replay_return(self, method, remaining, *, missed=None, contradict=False):
        approach = Approach(tracking(1408, 4, 0, PROFILE), 8)
        delays = [None]*(END+1)
        for i in (14, 15, 17, 18, 19, 20):
            delays[i] = int(LAG*FRAME) if i == missed else 1
        calls = []
        def image(i, samples):
            calls.append(i)
            y = 1504+remaining
            if i == 18 and contradict:
                y = 1350
            distance = round(abs(y-sum(x for _, x in samples)/len(samples)))
            return distance.to_bytes(2, "big")+bytes([80])*3070
        with patch("tools.xh1_loop.defocus", side_effect=lambda _, c: int.from_bytes(c[:2], "big")):
            t, _ = replay([1408]*24, 12.25, -1, "disc", method, delays, image,
                          .125, approach)
        return t, calls

    def test_mid_drive_observations_disambiguate_only_after_dwell(self):
        control, _ = self.replay_return("handoff", 88)
        endpoints, calls = self.replay_return("endpoints", 88)
        self.assertEqual(calls, [14, 15, 17, 20])
        self.assertEqual(control.steps, endpoints.steps)
        interim, calls = self.replay_return("interim", 88)
        self.assertEqual(calls, [14, 15, 17, 18, 19, 20])
        self.assertEqual(interim.positions[:9], control.positions[:9])
        self.assertEqual(interim.steps[:2], control.steps)
        self.assertEqual(interim.finishes, [Step(20.2, 1504, 88)])
        self.assertEqual(interim.steps, control.steps+interim.finishes)
        self.assertFalse(self.replay_return("interim", 88, missed=19)[0].finishes)
        self.assertFalse(self.replay_return("interim", 88, missed=20)[0].finishes)
        self.assertFalse(self.replay_return("interim", 88, contradict=True)[0].finishes)

    def test_endpoints_suffice_for_large_gap(self):
        for method in ("interim", "endpoints"):
            t, _ = self.replay_return(method, 144, missed=18)
            self.assertEqual(t.finishes, [Step(20.2, 1504, 144)])
            t, _ = self.replay_return(method, 64)
            self.assertFalse(t.finishes)

    def test_crossing_after_a_pause(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        for light, seed, sign in (("normal", 136091, 1), ("dim", 136024, -1)):
            _, traces, _ = episode(scan, "gaussian", light, "resume", seed, sign,
                                   "constant", methods=(*GUARDS, "pair"))
            self.assertTrue(traces["pair"].wrong_starts)
            for guard in GUARDS[1:]:
                self.assertFalse(traces[guard].wrong_starts)
