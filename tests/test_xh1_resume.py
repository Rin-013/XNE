import unittest

from tools.check_xh1_chart import chart
from tools.check_xh1_probe import RECOVER, RecoveryTrace, Step, observations
from tools.check_xh1_resume import PROFILES, episode, resume_time, score


class ResumeTests(unittest.TestCase):
    def test_common_windows_and_wrong_start_attribution(self):
        finish = [Step(i+.2, 1300, 48) for i in (21, 25, 30)]
        t = RecoveryTrace([1408]*8+[1344]*8+[1408]*3+[1375]*5, [], -1, 13,
                          finishes=finish, wrong_starts=[21.2, 25.2])
        self.assertEqual(score([1408]*24, t, 23),
                         (0, 64, 20.625, 0, 0, 0, 0, 3, 2, 1, 1))
        self.assertEqual(score([1408]*24, t)[-2:], (0, 0))

    def test_variance_and_static_column_component(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("chart generation needs numpy")
        def pixels(z, columns=None, signal=True):
            crop = chart(0, False, (0, 0), np.full((48, 64), z), "normal",
                         signal_noise=signal, columns=columns)
            return np.frombuffer(crop, dtype="uint8").reshape(48, 64).astype(int)
        baseline = pixels(0)
        self.assertTrue(np.all(pixels(1, signal=False)-baseline == 4))
        noise = pixels(1)-baseline
        self.assertGreater(noise[0, 0], noise[0, 4])
        offsets = np.tile([1, -1], 32)
        self.assertTrue(np.all(pixels(0, offsets)-baseline == offsets))

    def test_identical_pre_restart_paths_and_frozen_final_window(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        for profile in PROFILES:
            for seed, sign in ((135002, -1), (135003, 1)):
                def run(mode):
                    return episode(scan, "gaussian", "dim", mode, seed, sign, profile)
                first, before, _ = run("double_turn")
                second, after, _ = run("resume")
                when = resume_time(seed)
                self.assertEqual(when, np.random.default_rng([seed, 7]).uniform(20, 26))
                k = int(when)-11
                self.assertEqual(first[:k], second[:k])
                self.assertLess(sign*(second[k]-first[k]), 0)
                self.assertEqual(len(set(second[16:])), 1)
                for m in RECOVER:
                    self.assertEqual(before[m].positions[:k], after[m].positions[:k])
                    self.assertEqual([s for s in before[m].steps if s.start < when],
                                     [s for s in after[m].steps if s.start < when])
        with self.assertRaises(ValueError):
            episode(scan, "gaussian", "normal", "still", 135002, 0, "bad")
