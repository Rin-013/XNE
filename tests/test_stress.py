import unittest
from xne.sim import AlphaBeta
from xne.stress import report,SCENARIOS

class StressTests(unittest.TestCase):
    def test_reproducible(self):
        a=report(2000,3)
        self.assertEqual(a,report(2000,3))
        self.assertEqual(set(a["scenarios"]),set(SCENARIOS))
        for scores in a["scenarios"].values():
            self.assertEqual(set(scores),{"reactive","velocity","alpha_beta","window_velocity"})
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
