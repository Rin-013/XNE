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
