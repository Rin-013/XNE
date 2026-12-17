import unittest
from xne.sim import AdaptiveTurn, AlphaBeta, TurnVelocity, features
from xne.stress import report, SCENARIOS, paired_intervals

class StressTests(unittest.TestCase):
    def test_reproducible(self):
        a=report(2000,3)
        self.assertEqual(a,report(2000,3))
        self.assertEqual(set(a["scenarios"]),set(SCENARIOS))
        for scores in a["scenarios"].values():
            self.assertEqual(set(scores),{"reactive","velocity","alpha_beta","window_velocity","turn_velocity","adaptive_turn","local_turn"})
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

    def test_adaptation_uses_only_due_forecasts(self):
        tracker = AdaptiveTurn()
        obs = [.2, .3, .4, .25, .32]
        for t in range(3):
            self.assertEqual(tracker(features(obs, t, 3)), tracker.base.command)
        self.assertEqual(tracker.energy, 0.)
        tracker(features(obs, 3, 3))
        self.assertAlmostEqual(tracker.energy, .3**2)
        self.assertAlmostEqual(tracker.cross, (.2 - .5)*(.2 - .25))
        self.assertEqual(len(tracker.pending), 3)
        tracker(features(obs, 4, 5))
        self.assertEqual(tracker.energy, 0.)
        self.assertEqual(len(tracker.pending), 1)

    def test_adaptation_resets_after_held_input(self):
        tracker = AdaptiveTurn()
        obs = [.2, .3, .4, .25, .25, .25, .25]
        for t in range(4):
            tracker(features(obs, t, 3))
        evidence = tracker.energy, tracker.cross
        self.assertGreater(tracker.energy, 0)
        for t in (4, 5):
            tracker(features(obs, t, 3))
            self.assertEqual((tracker.energy, tracker.cross), evidence)
        self.assertEqual(tracker(features(obs, 6, 3)), .25)
        self.assertEqual(tracker.pending, [])
        self.assertEqual((tracker.energy, tracker.cross), (0., 0.))

    def test_adaptation_bounds_and_symmetry(self):
        obs = [.2, .25, .35, .38, .4, .45, .55, .60, .58, .5, .2, 0., 1.] * 3
        mirror = [1-x for x in obs]
        forward, reverse = AdaptiveTurn(), AdaptiveTurn()
        for t in range(len(obs)):
            a = forward(features(obs, t, 3))
            b = reverse(features(mirror, t, 3))
            self.assertAlmostEqual(a + b, 1)
            self.assertTrue(0 <= a <= 1)
            self.assertLessEqual(len(forward.pending), 3)

    def test_local_correction_uses_only_due_observations(self):
        tracker = AdaptiveTurn(learn_center=True)
        obs = [.2, .3, .4, .25, .25, .25, .25]
        for t in range(3):
            tracker(features(obs, t, 3))
        self.assertEqual(tracker.weight, 0.)
        tracker(features(obs, 3, 3))
        self.assertEqual(tracker.weight, 1.)
        self.assertAlmostEqual(tracker.positions, -.3)
        self.assertAlmostEqual(tracker.residuals, -.05)
        for t in (4, 5):
            tracker(features(obs, t, 3))
            self.assertEqual(tracker.weight, 1.)
        tracker(features(obs, 6, 3))
        self.assertEqual((tracker.positions, tracker.residuals, tracker.weight), (0., 0., 0.))
        self.assertFalse(tracker.pending)

    def test_local_slope_and_offset_invariance(self):
        left, right = (AdaptiveTurn(learn_center=True) for _ in range(2))
        for x in (-.3, -.25, -.1, -.35):
            left._update(x, .4*x + .1)
            right._update(x+.4, .4*x + .1)
        gain, correction = left._correction(-.1)
        self.assertTrue(0 < gain < .4)
        self.assertGreater(correction, 0)
        self.assertAlmostEqual(right._correction(.3)[1], correction)
        # A new delay invalidates all previous evidence.
        left.delay = 3
        left((.4, 0., 0., .5))
        self.assertEqual(left.weight, 0.)
