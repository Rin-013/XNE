import unittest
from unittest.mock import patch

from tools.check_xh1_loop import Approach
from tools.check_xh1_probe import END, FIRST, FRAME, LAG, PROFILE, RECOVER, replay
from tools.xh1_loop import Tracker, Step
from tools.xh1_travel import tracking


class RecoveryTests(unittest.TestCase):
    crop = bytes(3072)

    def capped_return(self, policy, *, sign=1, prior=160, distance=320):
        t = Tracker("direct", "disc", finish=policy)
        x = 1408 if sign > 0 else 1344
        with patch("tools.xh1_loop.defocus", side_effect=(prior, prior, distance)):
            self.assertIsNone(t.observe(14, x, self.crop))
            probe = t.observe(15, x, self.crop)
            self.assertEqual(probe, Step(15.2, x, -sign*160, True))
            p = probe.origin+probe.delta
            step = t.observe(17, p, self.crop)
            self.assertEqual(step, Step(17.2, p, sign*256))
        return t, step.origin+step.delta

    def test_one_forward_finish_limited_by_both_estimates(self):
        for policy in ("pair", "triple"):
            for sign in (-1, 1):
                for distance in (48, 64, 96):
                    t, x = self.capped_return(policy, sign=sign)
                    with patch("tools.xh1_loop.defocus", return_value=distance):
                        step = t.observe(20, x, self.crop)
                        self.assertEqual(step, Step(20.2, x, sign*min(64, distance)))
                        self.assertTrue(t.finished)
                        self.assertIsNone(t.remainder)
                        self.assertIsNone(t.observe(22, x+step.delta, self.crop))
                        self.assertFalse(t.finished)

    def test_prior_disagreement_only_blocks_strict_variant(self):
        for policy in (None, "pair", "triple"):
            t, x = self.capped_return(policy, prior=112)
            with patch("tools.xh1_loop.defocus", return_value=64):
                t.observe(20, x, self.crop)
                self.assertEqual(t.finished, policy == "pair")

    def test_reject_missing_stale_unsettled_small_or_inconsistent(self):
        for frame, distance, offset, crop in ((20, 64, 0, None), (20, 64, 0, b"x"),
                                              (21, 64, 0, self.crop), (19, 64, 0, self.crop),
                                              (20, 32, 0, self.crop), (20, 112, 0, self.crop),
                                              (20, None, 0, self.crop), (20, 64, -1, self.crop)):
            t, x = self.capped_return("pair")
            with patch("tools.xh1_loop.defocus", return_value=distance):
                self.assertIsNone(t.observe(frame, x+offset, crop))
                self.assertIsNone(t.remainder)
                self.assertFalse(t.finished)
        t, _ = self.capped_return("pair", distance=288)
        self.assertIsNone(t.remainder)

    def test_replay_expiry_and_complete_loss(self):
        approach = Approach(tracking(1408, 4, 0, PROFILE), 8)
        for method in RECOVER:
            for delay in (None, -1, int(LAG*FRAME), 1):
                delays = [None]*(END+1)
                for i in (14, 15, 17, 21):
                    delays[i] = 1
                delays[20] = delay
                def image(i, samples):
                    return bytes([i])+bytes(3071)
                with patch("tools.xh1_loop.defocus", side_effect=lambda _, crop:
                           {14: 160, 15: 160, 17: 320, 20: 64, 21: 64}[crop[0]]):
                    t, _ = replay([1408]*24, 12.25, -1, "disc", method, delays, image,
                                  .125, approach)
                self.assertEqual(len(t.steps), 3 if delay == 1 and method != "handoff" else 2)
            t, queued = replay([1408]*(END-FIRST+1), 12.25, -1, "disc", method,
                               [None]*(END+1), lambda *a: self.fail(), .5, approach)
            self.assertFalse(t.steps or queued)
