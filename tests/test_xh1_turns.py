"""Only a live observation can launch a reversal after the virtual lens stops."""
import unittest
from unittest.mock import patch

from tools.check_xh1_turns import PAUSE_RULES, schedules, trial
from tools.check_xh1_pursuit import LAG, follow


class TurnTests(unittest.TestCase):
    def moves(self, capture, observations, *, predict=False):
        with patch("tools.check_xh1_pursuit.estimate", side_effect=lambda pair, *a, **kw: pair):
            _, steps = follow(1024, "lead", lambda frame, _: observations.get(frame),
                              predict=predict, capture=capture)
        return [(round(step.start-LAG), step.delta) for step in steps]

    def test_pause_read_in_tolerance_does_not_change_velocity(self):
        for sign in (-1, 1):
            obs = {0: 41*sign, 1: 18*sign, 2: 93*sign}
            baseline = self.moves("settled", obs, predict=True)
            self.assertGreater(abs(self.moves("early", obs, predict=True)[1][1]), abs(baseline[1][1]))
            for method in ("isolate", "confirm", "defer", "bounded"):
                self.assertEqual(self.moves(method, obs, predict=True), baseline)
                # A dropped image still invalidates the previous velocity.
                self.assertEqual(self.moves(method, {0: 41*sign, 2: 93*sign}, predict=True)[1],
                                 (2, 93*sign))

    def test_no_pending_turn_can_trigger_a_move(self):
        for sign in (-1, 1):
            first = 210*sign
            obs = {0: first, 2: -64*sign}
            for method in ("confirm", "defer"):
                self.assertEqual(self.moves(method, obs), [(0, first)])
                self.assertEqual(self.moves(method, {**obs, 3: -41*sign}), [(0, first), (3, -41*sign)])
                self.assertEqual(self.moves(method, {**obs, 3: 47*sign}), [(0, first), (3, 47*sign)])
                self.assertEqual(self.moves(method, {**obs, 2: -65*sign}), [(0, first), (2, -65*sign)])
            self.assertEqual(self.moves("early", obs), [(0, first), (2, -64*sign)])

    def test_confirmation_expires_but_defer_only_applies_in_pause(self):
        for gap in (None, 0, -32):
            obs = {0: 210, 2: -58, 3: gap, 4: -39, 5: -56}
            self.assertEqual(self.moves("confirm", obs), [(0, 210), (5, -56)])
            # Once reversed, the last reading asks to keep going in that direction.
            self.assertEqual(self.moves("defer", obs), [(0, 210), (4, -39), (5, -56)])

    def test_pause_depth_limit_never_vetoes_the_next_settled_view(self):
        for sign in (-1, 1):
            first = sign*210
            # Two elapsed frames allow a change of 2*64 plus 32.
            self.assertEqual(self.moves("bounded", {0: first, 2: -160*sign}),
                             [(0, first), (2, -160*sign)])
            jump = {0: first, 2: -161*sign}
            self.assertEqual(self.moves("bounded", jump), [(0, first)])
            self.assertEqual(self.moves("bounded", {**jump, 3: -240*sign}, predict=True),
                             [(0, first), (3, -240*sign)])
            self.assertEqual(self.moves("bounded", {0: first, 2: 180*sign}),
                             [(0, first), (2, 180*sign)])

    def test_dim_stop_regression(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        scene, duration, phase = next((scene, d, p) for scene, d, p in schedules(None, False)
                                      if scene[:3] == (263309, "dim", "stop") and d == 9 and p == 1)
        seed, light, case, speed, subject, other, gain, sign = scene
        results = {}
        for method, rows, steps, locations in trial(case, subject, other, seed, gain, sign=sign,
                speed=speed, duration=duration, loss_phase=phase, moving=dict.fromkeys(PAUSE_RULES)):
            results[method] = rows[-1][1], [round(s.start-LAG) for s in steps]
            self.assertTrue(all(frame % 4 != phase for frame in locations))
        self.assertEqual(results["early"], (774, [6, 8]))
        self.assertEqual(results["tracked"], (737, [6, 8, 16]))
        for method in ("isolate", "confirm", "defer", "bounded"):
            self.assertEqual(results[method], results["tracked"])
