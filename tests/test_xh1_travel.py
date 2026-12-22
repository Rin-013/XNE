import unittest

from tools.check_xh1_path import FRAME, observations, trial
from tools.check_xh1_travel import OPTIONS, scores, simulate
from tools.xh1_travel import NOMINAL, PROFILES, UPPER, Profile, plan


class TravelTests(unittest.TestCase):
    def test_approach_pause_and_reversal(self):
        m = plan(1408, 1500, PROFILES["pause"], 64)
        self.assertEqual(m.duration, NOMINAL)
        self.assertEqual(m.sample(0), (UPPER, 0))
        self.assertEqual(m.sample(NOMINAL/2)[0], 1728)
        for t in (NOMINAL, NOMINAL+.1, NOMINAL+.25):
            self.assertEqual(m.sample(t), (1408, 0))
        x, v = m.sample(m.restart + m.ramp/2)
        self.assertAlmostEqual(v, 32)
        self.assertAlmostEqual(x, 1408 + 8*m.ramp)
        self.assertEqual(m.sample(m.restart + 4), (1600, 0))
        self.assertEqual(m.travel(m.restart + 4), 640+192)

    def test_compensation_tracks_line_after_ramp_in_both_directions(self):
        for v in (60, -60):
            m = plan(1408, 1408+v, PROFILES["pause"], 64, compensate=True)
            for i in (1, 2):
                x, speed = m.sample(NOMINAL + i)
                self.assertAlmostEqual(x, 1408 + v*i)
                self.assertEqual(speed, v)

    def test_braking_near_either_limit(self):
        for first, end in ((8, 0), (2040, 2048)):
            # There is only enough room for triangular motion.
            m = plan(first, end, Profile(320, 4, 0), 64)
            self.assertAlmostEqual(m.ramp, m.brake)
            self.assertAlmostEqual(m.sample(m.restart + m.ramp)[0], (first+end)/2)
            x, v = m.sample(m.restart + 6)
            self.assertAlmostEqual(x, end)
            self.assertEqual(v, 0)

    def test_speed_acceleration_and_position_through_all_transitions(self):
        for p in PROFILES.values():
            for first, second in ((0, 500), (1500, 0), (1000, 1100), (2048, 2048),
                                  (2047, 2048), (2048, 1900)):
                m = plan(first, second, p, 64)
                x, v = m.sample(0)
                for i in range(1, int(100*(m.restart + m.brake + m.ramp)) + 2):
                    y, w = m.sample(i/100)
                    self.assertTrue(-1e-8 <= y <= UPPER+1e-8)
                    self.assertLessEqual(abs(w), p.speed+1e-8)
                    self.assertLessEqual(abs(w-v), p.acceleration/100+1e-8)
                    self.assertLessEqual(abs((y-x)*100-v), p.acceleration/200+1e-8)
                    x, v = y, w
                self.assertEqual(v, 0)

    def test_late_fallback_is_scored_at_original_times(self):
        profile = PROFILES["slow"]
        for pair in ((100, None), (None, 100), (None, None)):
            case = (({"fit": pair[0]}, {"fit": pair[1]}), 1024, 0, (1024,)*3)
            for option in OPTIONS:
                held, metrics = scores([case], "fit", profile, option)
                self.assertEqual(held, [False])
                self.assertEqual(metrics[-3:], (0, 1, 1))
                self.assertLess(metrics[2], 1024)
                self.assertEqual(scores([case], "fit", None, option)[0], [True])

    def test_reversal_only_counted_when_tracking_started(self):
        self.assertEqual(simulate(1024, 1088, 0, PROFILES["slow"], "rate64")[2:], (False, True))
        self.assertEqual(simulate(1408, 1472, 0, PROFILES["pause"], "rate64")[2:], (True, False))

    def test_unobserved_turn_does_not_change_either_forecast(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("noise generation requires numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        def run(mode):
            return trial(scan, "gaussian", "normal", mode, 90000, 1, None)
        moving, hidden = run("moving"), run("late_reverse")
        self.assertEqual(moving[:3], hidden[:3])
        self.assertNotEqual(moving[3], hidden[3])
        turn = np.random.default_rng([90000, 4]).uniform(4, 6)
        rng = np.random.default_rng(90000)
        onset = scan[0]["read"] + rng.uniform(0, 2)*FRAME
        speed = rng.uniform(16, 64)
        endpoint = 1408 + speed*((scan[1]-onset)/FRAME + turn)
        self.assertAlmostEqual(run("random_stop")[3][0], endpoint)
        self.assertLess(run("random_reverse")[3][0], endpoint)

    def test_invalid_inputs(self):
        for args in ((-1, 2048, PROFILES["slow"], 32), (1, 1, Profile(1, 0, 0), 1),
                     (0, 0, Profile(1, 1, -1), 1), (0, 0, PROFILES["slow"], 65)):
            with self.assertRaises(ValueError):
                plan(*args)
        for t in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                plan(0, 0, PROFILES["slow"], 0).sample(t)
