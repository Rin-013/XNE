import unittest
from xne.sim import AlphaBeta, TurnVelocity
from xne.stress import report, SCENARIOS, paired_intervals

class StressTests(unittest.TestCase):
    def test_reproducible(self):
        a=report(2000,3)
        self.assertEqual(a,report(2000,3))
        self.assertEqual(set(a["scenarios"]),set(SCENARIOS))
        for scores in a["scenarios"].values():
            self.assertEqual(set(scores),{"reactive","velocity","alpha_beta","window_velocity","turn_velocity"})
            for row in scores.values():
                self.assertTrue(0<=row["in_focus"]<=1)
                self.assertTrue(0<=row["acquisition_failure_rate"]<=1)
    def test_no_training_overlap(self):
        with self.assertRaises(ValueError): report(9999,2)
    def test_reset(self):
        a=AlphaBeta()
        a((.9,0,0,.3))
        self.assertAlmostEqual(AlphaBeta()((.2,0,0,.3)),.2)
    def test_window_velocity(self):
        from xne.sim import WindowVelocity
        policy = WindowVelocity()
        for x in (.6, .7, .8, .9, 1.0):
            result = policy((x, 0, 0, .3))
        self.assertAlmostEqual(result, .7)
        self.assertAlmostEqual(WindowVelocity()((.4, 0, 0, .3)), .4)

    def test_turn_velocity(self):
        for sign in (1, -1):
            policy = TurnVelocity()
            for x in (.15, .10, .05, 0., .05):
                result = policy((x if sign == 1 else 1-x, 0, 0, .3))
            self.assertAlmostEqual(result, .2 if sign == 1 else .8)
        policy = TurnVelocity()
        sequence = [.2, .25, .30, .30, .30, .30]
        commands = [policy((v, 0, 0, .3)) for v in sequence]
        self.assertGreater(commands[3], commands[2])
        self.assertEqual(commands[-1], .30)
        self.assertEqual(policy.history, [.30])
        for x in (0, 1, 0, 1, 0, .5, .9, 1):
            self.assertTrue(0 <= policy((x, 0, 0, .5)) <= 1)
        self.assertEqual(len(policy.history), 7)

    def test_resample_matched_episodes(self):
        base = [dict(mae=i, sustained_ticks=i, sustained_failed=0) for i in range(3)]
        better = [dict(mae=i-1, sustained_ticks=i-1, sustained_failed=0) for i in range(3)]
        intervals = paired_intervals(better, base, 50)
        self.assertEqual(intervals["mae_delta_ci95"], [-1, -1])
        self.assertEqual(intervals["median_ticks_delta_ci95"], [-1, -1])
        for row in better:
            row["sustained_failed"] = 1
        missing = paired_intervals(better, base, 50)
        self.assertIsNone(missing["median_ticks_delta_ci95"])
        self.assertEqual(missing["valid_latency_draws"], 0)
        with self.assertRaises(ValueError):
            paired_intervals(base, [], 50)
