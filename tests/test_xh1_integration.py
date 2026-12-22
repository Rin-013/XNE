"""Causality and timing controls for the optional longer AF-C exposure."""
import unittest
from unittest.mock import patch

from tools.check_xh1_pursuit import FRAME, LAG, RELEASE, TIMES, follow, run


class IntegrationTests(unittest.TestCase):
    def test_two_stop_score_does_not_credit_a_stationary_lens_for_tracking(self):
        from tools.check_xh1_integration import held_stops
        from tools.check_xh1_pursuit import MOVE, RETURN, track_target

        idle = [(tick, 1024) for tick in TIMES]
        self.assertEqual(held_stops(idle, "reverse"), (0, 1))
        self.assertEqual(held_stops(idle, "fixed"), ("", ""))
        for length in (2, 3):
            # Only the final exposures before the turn and release are sharp.
            rows = [(t, track_target("reverse", t)+32 if
                     RETURN-length*FRAME <= t < RETURN or t >= TIMES[-length] else 0)
                    for t in TIMES]
            self.assertEqual(held_stops(rows, "reverse"), (length-2, length-2))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            held_stops([row for row in idle if row[0] != MOVE+8*FRAME], "reverse")

    def test_long_exposure_never_borrows_from_travel_or_settling(self):
        observed = {}
        def read(frame, points):
            observed[frame] = points
            return {0: 160, 2: 64}.get(frame)

        with (patch("tools.check_xh1_pursuit.estimate", side_effect=lambda x, *a, **kw: x),
              patch("tools.check_xh1_pursuit.intercept", side_effect=lambda step, *a, **kw: step) as aim):
            rows, steps = follow(1022, "lead", read, integrate=True, anchor=True)
        self.assertEqual([t for t, x in rows], list(TIMES))
        self.assertEqual([step.start for step in steps], [LAG, 2+LAG])
        self.assertNotIn(1, observed)
        self.assertNotIn(3, observed)
        for frame, width in ((0, .5), (2, .125), (4, .5)):
            points = observed[frame]
            self.assertEqual(len(points), 8)
            self.assertEqual(sum(t for t, x in points)/8, frame-width/2)
            self.assertEqual(len({x for t, x in points}), 1)
        self.assertGreater(steps[0].ready, 2-.5)
        self.assertLessEqual(steps[0].ready, 2-.125)
        self.assertLessEqual(steps[1].ready, 4-.5)
        self.assertEqual(aim.call_args.args[2], 2-.125/2)
        self.assertAlmostEqual(aim.call_args.args[1], 64/(2-.125/2+.25))

    def test_anchor_only_weights_a_recent_in_tolerance_reading(self):
        def velocity(values, anchor):
            with (patch("tools.check_xh1_pursuit.estimate", side_effect=lambda x, *a, **kw: x),
                  patch("tools.check_xh1_pursuit.intercept", side_effect=lambda step, *a, **kw: step) as aim):
                follow(1022, "lead", lambda i, _: values.get(i), integrate=True, anchor=anchor)
                return aim.call_args.args[1]
        self.assertEqual(velocity({0: 24, 1: 60}, False), 36)
        self.assertEqual(velocity({0: 24, 1: 60}, True), 48)
        self.assertEqual(velocity({0: -24, 1: -60}, True), -48)
        self.assertEqual(velocity({0: 24, 2: 60}, True), 0)

    def test_sensor_switch_respects_drops_and_end_of_schedule(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        reads = {}
        def sensor(width):
            def capture(pair, seed, frame, gain):
                self.assertNotIn(frame, reads)
                reads[frame] = width
                return 160 if frame == 0 else None
            return capture
        with patch("tools.check_xh1_pursuit.estimate", side_effect=lambda x, *a, **kw: x):
            rows, steps = run(np.zeros((192, 192)), 43, "fixed", 1022, "lead",
                              sample=sensor(.125), longer=sensor(.5), missing=3)
        self.assertEqual(reads[0], .5)
        self.assertEqual(reads[2], .125)
        self.assertEqual(reads[4], .5)
        self.assertTrue(all(i % 4 != 3 and TIMES[i]+FRAME < RELEASE for i in reads))
        self.assertEqual(len(steps), 1)
        self.assertEqual(rows[-1][1], 1182)

    def test_generated_replay_and_unannounced_reversal(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_xh1_integration import PROFILES, correlated, scenes, trials

        bank = correlated(348200)
        bank *= 3/bank.std()
        seed, _, image = next(scenes(348000, None))
        settings = (np.asarray(image, float), seed+100, bank, bank*.5, dict.fromkeys(PROFILES, 1022))
        table = {(tag, case): values for tag, case, values in trials(*settings)}
        self.assertEqual(len(table), 28)
        self.assertEqual(table["strict", "fixed"][0], 0)
        self.assertEqual(table["strict", "move"][4:6], (4, 0))
        self.assertEqual(table["strict", "reverse"][1], 1)
        self.assertEqual(table["strict", "occluded"][3], 0)
        self.assertIsNotNone(table["strict", "occluded"][-1])

        def future(*args, **kwargs):
            return [(TIMES.start, 1023 if args[2] == "reverse" else 1022)], []
        with (patch("tools.check_xh1_integration.run", future),
              patch("tools.check_xh1_integration.metrics", return_value=())):
            with self.assertRaisesRegex(ValueError, "anticipated"):
                list(trials(*settings))
