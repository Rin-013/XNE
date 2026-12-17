import unittest
from xne.sim import Config,episode,evaluate,reactive,velocity,features
from xne.budget import estimate

class TestSim(unittest.TestCase):
    def test_deterministic(self):
        self.assertEqual(episode(12),episode(12))
        self.assertNotEqual(episode(12),episode(13))
    def test_bounds(self):
        truth,obs=episode(42)
        self.assertTrue(all(0<=v<=1 for v in truth+obs))
    def test_features_causal(self):
        self.assertEqual(features([.2,.3,.4,.9],2,3),features([.2,.3,.4,0],2,3))
    def test_metrics(self):
        for policy in (reactive,velocity):
            r=evaluate(policy,42)
            self.assertTrue(0<=r["in_focus"]<=1)
            self.assertTrue(0<=r["mae"]<=1)
            self.assertLessEqual(r["movement"],Config().steps*Config().lens_step+1e-9)
    def test_budget(self):
        self.assertAlmostEqual(estimate(1,30,100)["compute_fraction"],.3)
        with self.assertRaises(ValueError):
            estimate(0,30,100)

    def test_sustained_confirmation_excludes_initial_delay_and_resets_on_miss(self):
        from unittest.mock import patch
        from xne.sim import episode_means
        truth = [.5, .5, .5, .5, .8, .5, .5, .5]
        with patch("xne.sim.episode", return_value=(truth, [.5]*8)):
            full = evaluate(reactive, 0, Config(steps=8, horizon=2))
            short = evaluate(reactive, 0, Config(steps=7, horizon=2))
        self.assertEqual(full["acquisition_ticks"], 0)
        self.assertEqual(full["sustained_ticks"], 7)
        self.assertEqual(full["sustained_failed"], 0)
        self.assertEqual(short["sustained_failed"], 1)
        self.assertIsNone(episode_means([short])["sustained_ticks"])
        self.assertEqual(episode_means([full, short])["sustained_ticks"], 7)

    def test_actual_direction_reversals_ignore_pauses(self):
        from unittest.mock import patch
        trace = [.75, .75, .5, .25, .25, .5]
        with patch("xne.sim.episode", return_value=(trace, trace)):
            row = evaluate(reactive, 0, Config(steps=6, horizon=0, lens_step=.25))
        self.assertEqual(row["reversals"], 2)
        self.assertEqual(row["sustained_ticks"], 2)
        self.assertEqual(row["movement"], 1)

    def test_midrange_turns_do_not_hit_edges(self):
        truth, _ = episode(123, Config(midrange=True))
        self.assertGreaterEqual(min(truth), .2)
        self.assertLessEqual(max(truth), .8)
        self.assertTrue(any(a < b > c for a, b, c in zip(truth, truth[1:], truth[2:])))

    def test_only_complete_reversal_windows_count(self):
        from xne.sim import reversal_error
        truth = [1, 2, 3, 2, 1, 0, -1, -2, -1]
        self.assertEqual(reversal_error(truth, list(range(9))), 4.5)
        self.assertIsNone(reversal_error(truth, list(range(7))))
        self.assertIsNone(reversal_error(list(range(9)), list(range(9))))

    def test_irregular_interior_motion(self):
        from xne.sim import episode_means
        cfg = Config(irregular=True, noise=0)
        truth, obs = episode(123, cfg)
        self.assertEqual(len(truth), cfg.steps + cfg.horizon)
        self.assertEqual(truth, obs)
        self.assertTrue(all(.1199 <= x <= .8801 for x in truth))
        self.assertNotEqual(truth, episode(124, cfg)[0])
        row = evaluate(reactive, 123, cfg)
        self.assertGreater(row["reversal_mae"], 0)
        short = evaluate(reactive, 123, Config(steps=4, irregular=True))
        self.assertIsNone(episode_means([short])["reversal_mae"])

    def test_mirrored_motion_inverts_observations_too(self):
        from dataclasses import replace
        cfg = Config(midrange=True, center=.3, amplitude=.17)
        reference = episode(234, cfg)
        mirror = episode(234, replace(cfg, mirror=True))
        for values, reflected in zip(reference, mirror):
            self.assertEqual([1-x for x in values], reflected)

    def test_stationary_window_ignores_settling_and_prior_direction(self):
        from unittest.mock import patch
        cfg = Config(steps=100, horizon=0, lens_step=1, stop_tick=10)
        truth, obs = episode(42, cfg)
        self.assertEqual(len(set(truth[9:])), 1)
        self.assertGreater(len(set(obs[10:])), 1)
        with self.assertRaises(ValueError):
            episode(42, Config(steps=99, stop_tick=10))
        trace = [.5]*38 + [.25, .75] + [.5]*58 + [.25, .75]
        with patch("xne.sim.episode", return_value=([.5]*100, trace)):
            result = evaluate(reactive, 42, cfg)
        self.assertEqual(result["stationary_reversals"], 1)
        self.assertAlmostEqual(result["stationary_mae"], .5/60)
