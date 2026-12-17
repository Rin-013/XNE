"""Direction checks for a virtual subject moving across a 160-unit probe."""
import unittest
from unittest.mock import patch

from tools.check_xh1_probe import END, FRAME, LAG, Step, Tracker, replay
from tools.check_xh1_probe_trend import MATCHED, METHODS, observations, score, trial

CROP = bytes([100])*3072


class ProbeTrendTests(unittest.TestCase):
    def run_probe(self, *, rule="corroborated", origin=1408, first=40, mid=80, final=80,
                  gap=1, missed=False, shifted=False, prior=1408):
        t = Tracker("direct", "gaussian", exposure=.125, return_rule=rule)
        with patch.object(t, "distance", return_value=first):
            self.assertIsNone(t.observe(15-gap, prior, CROP))
        with patch.object(t, "distance", return_value=120):
            probe = t.observe(15, origin, CROP)
        if not probe:
            return t, None
        sign = 1 if probe.delta > 0 else -1
        if mid is not None:
            with patch.object(t, "distance", return_value=mid):
                t.survey_probe(16, origin+sign*96, CROP)
        end = origin+probe.delta
        if missed:
            self.assertIsNone(t.observe(17, end, None))
        with patch.object(t, "distance", return_value=final):
            step = t.observe(18 if missed else 17, end+int(shifted), CROP)
        return t, step

    def test_both_directions_and_unmodified_fallback(self):
        for origin, sign in ((1408, -1), (1400, 1)):
            t, step = self.run_probe(origin=origin, prior=origin)
            self.assertTrue(t.redirected)
            self.assertEqual(step, Step(17.2, origin+sign*160, sign*80))
            self.assertFalse(t.pending or t.trend or t.middle_target)
            self.assertIsNone(t.observe(19, step.origin+step.delta, None))
            self.assertFalse(t.redirected)
        self.assertTrue(self.run_probe(rule="trend", mid=None)[0].redirected)
        for params in (dict(mid=None), dict(mid=32), dict(first=96), dict(prior=1407),
                       dict(missed=True), dict(shifted=True), dict(final=48), dict(gap=2)):
            with self.subTest(**params):
                t, step = self.run_probe(**params)
                self.assertFalse(t.redirected)
                self.assertEqual(step, self.run_probe(rule=None, **params)[1])

    def test_omitted_poll_expires_short_but_not_long_exposure(self):
        for width in (.125, .5):
            t = Tracker("direct", "disc", exposure=width, return_rule="corroborated")
            with patch.object(t, "distance", side_effect=[40, 120, 88, 144]):
                t.observe(14, 1408, CROP)
                step = t.observe(15, 1408, CROP)
                t.survey_probe(16, 1312, CROP)
                self.assertIsNotNone(t.middle_target)
                # No poll at 17. The long exposure would overlap settling.
                self.assertEqual(step.ready <= 17-width, width == .125)
                drive = t.observe(18, 1248, CROP)
                self.assertEqual(t.redirected, width == .5)
                self.assertEqual(drive.delta, -144 if width == .5 else 144)

    def test_both_matches_required_even_if_projection_fits(self):
        for mid, redirect in ((88, True), (104, False), (64, False), (None, False)):
            if mid is not None:
                self.assertTrue(self.run_probe(mid=mid)[0].redirected)
            t, step = self.run_probe(rule="matched", mid=mid)
            self.assertEqual(t.redirected, redirect)
            self.assertEqual(step, Step(17.2, 1248, -80 if redirect else 80))

    @patch("tools.check_xh1_probe.early_move", return_value=None)
    def test_deadline_ties_and_survey_do_not_move_the_lens(self, _):
        for delay in (None, -1, LAG*FRAME, 0):
            delays = [None]*(END+1)
            delays[14:18] = [0, 0, delay, 0]
            def image(i, samples):
                return bytes([{14:40, 15:120, 16:80, 17:80}[i]])*3072
            with patch("tools.xh1_loop.defocus", side_effect=lambda m, c, **kw: c[0]):
                trace, queued = replay([1408]*24, 13, -1, "disc", "corroborated",
                                       delays, image, .125)
            self.assertFalse(queued)
            self.assertEqual(trace.steps, [Step(15.2, 1408, -160, True),
                                           Step(17.2, 1248, -80 if delay == 0 else 80)])
            self.assertEqual(len(trace.redirects), int(delay == 0))

    def test_turn_after_correct_launch_can_still_lose_recovery(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        for mode in ("depart", "turnback"):
            truth, traces, _ = trial(scan, "gaussian", "normal", mode, 240000, -1,
                                     methods=METHODS, noise_profile="signal_before_rounding",
                                     durations=(.125,))[.125]
            base, lead = traces["local_guard"], traces["probe_lead"]
            self.assertEqual((base.wrong_returns, lead.wrong_returns), (1, 0))
            self.assertEqual(traces["corroborated"].redirects, [Step(24.2, 1248, -80)])
            self.assertLess(lead.redirects[0].delta, -80)
            self.assertEqual((lead.arrived, lead.farther), (1, int(mode == "turnback")))
            self.assertEqual((score(truth, base)[3], score(truth, lead)[3]),
                             (1, 0) if mode == "depart" else (0, 1))

    def test_correct_direction_and_improved_arrival_can_lose_a_later_turn(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        _, scan = (s for s in observations() if s[0]["run"] == "move_1")
        truth, traces, _ = trial(scan, "gaussian", "normal", "variable_return", 242052, 1,
                                 methods=MATCHED, noise_profile="signal_before_rounding",
                                 durations=(.125,))[.125]
        base, checked = traces["local_guard"], traces["matched"]
        self.assertEqual((base.returns[0].delta, checked.redirects[0].delta), (-72, 72))
        self.assertEqual((base.wrong_returns, checked.wrong_returns), (1, 0))
        self.assertEqual((checked.arrived, checked.farther), (1, 0))
        self.assertEqual((score(truth, base)[3], score(truth, checked)[3]), (0, 1))
