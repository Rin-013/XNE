"""Causality and control cases for the offline four-pixel AF-C experiment."""
import math
import unittest

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipUnless(np, "requires NumPy")
class TemporalTests(unittest.TestCase):
    def setUp(self):
        from tools import check_xh1_temporal
        self.sim = check_xh1_temporal
        rng = np.random.default_rng(8)
        self.phases = rng.uniform(0, math.tau, 2)
        self.noise = rng.standard_normal((48, 64))

    def frame(self, error, light="normal", phases=None, noise=None):
        return self.sim.chart(error, False, self.phases if phases is None else phases,
                              self.noise if noise is None else noise, light,
                              signal_noise=True, fine_period=4)

    def test_quantized_sharp_limit(self):
        for light in ("normal", "dim"):
            frames = [self.frame(d, light) for d in (0, 32, 0)]
            arms = self.sim.prefixes(frames)
            self.assertEqual(len(arms["single"]), 3)
            self.assertEqual(arms["margin"], arms["single"])
            self.assertEqual(arms["drop"], arms["single"][:1])

    def test_phase_light_and_noise_changes_disable_the_extra_test(self):
        ref = self.frame(0)
        self.assertIsNotNone(self.sim.comparison(ref, ref))
        for other in (self.frame(0, phases=self.phases+.1), self.frame(0, "dim"),
                      self.frame(0, noise=-self.noise), bytes(3072)):
            self.assertIsNone(self.sim.comparison(ref, other))

    def test_stop_never_uses_later_images(self):
        def stream():
            yield self.frame(0)
            yield bytes(3072)
            self.fail("Read past missing contrast")
        self.assertTrue(all(len(scores) == 1 for scores in self.sim.prefixes(stream()).values()))
        self.assertTrue(all(not scores for scores in self.sim.prefixes([bytes(3072)]).values()))

    def test_prefixes_always_nested_on_new_phases(self):
        rng = np.random.default_rng(232000)
        for _ in range(8):
            noise = np.broadcast_to(rng.standard_normal((48, 64)), (7, 48, 64))
            phases = rng.uniform(0, math.tau, 2)
            for _, _, arms in self.sim.sequences(noise, phases, "dim", 1408):
                self.assertEqual(arms["drop"], arms["margin"][:len(arms["drop"])])
                self.assertEqual(arms["margin"], arms["single"][:len(arms["margin"])])

    def test_dim_rounding_can_hide_real_change_in_the_virtual_chart(self):
        from tools.check_xh1_rounding import compare
        rng = np.random.default_rng(230013)
        phases = rng.uniform(0, math.tau, 2)
        noise = rng.standard_normal((48, 64))
        early = list(compare(phases, noise, "dim", True))
        late = list(compare(phases, noise, "dim", False))
        self.assertEqual(late[1], (40, 1, 1, 1, 1))
        self.assertEqual(early[1][:2], (40, 0))

    def test_margin_also_loses_a_boundary_reading(self):
        from tools.check_xh1_rounding import compare
        rng = np.random.default_rng(230385)
        phases = rng.uniform(0, math.tau, 2)
        noise = rng.standard_normal((48, 64))
        edge = next(compare(phases, noise, "normal", False))
        self.assertEqual(edge, (32, 1, 1, 1, 0))

    def test_rounding_order_can_change_a_virtual_probe_at_rest(self):
        from tools.check_xh1_rounding_loop import trials
        rows = list(trials([233001]))
        self.assertEqual(len(rows), 48)
        probes = {noise: (near, held)
                  for _, model, light, sign, noise, method, near, _, held, _, _ in rows
                  if (model, light, sign, method) == ("gaussian", "dim", 0, "local_guard")}
        self.assertEqual(probes, {"after": (1, 0), "before": (0, 1)})

    def test_same_lens_position_isolates_rounding_from_initial_approach(self):
        from tools.check_xh1_loop import FIRST, FRAME, fixture, observations
        from tools.check_xh1_probe import exposure
        from tools.xh1_loop import LAG, Tracker
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        for profile, expected in (("signal", [96, 80]), ("signal_before_rounding", [64, 48])):
            _, _, _, delays, noise, render, target, _ = fixture(
                scan, "gaussian", "dim", "still", 233001, 0, noise_profile=profile)
            for position in (1384, 1408, 1424):
                tracker = Tracker("direct", "gaussian", finish="interim", exposure=.125, local=True)
                for i, distance in zip((24, 25), expected):
                    self.assertEqual(target(i), 1408)
                    self.assertLess(delays[i], LAG*FRAME)
                    crop = render(i, None, noise=noise[i-FIRST], exposure=exposure(i, .125, position))
                    self.assertEqual(tracker.distance(crop), distance)
                    step = tracker.observe(i, position, crop)
                    self.assertEqual(bool(step and step.probe), i == 25 and profile == "signal")
