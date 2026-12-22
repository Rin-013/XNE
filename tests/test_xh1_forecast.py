import unittest
from unittest.mock import patch

from tools.check_xh1_forecast import (FAST_LAG, FRAME, LAG, TRAVEL, episode, observations,
                                      reversals, scores, track)
from tools.check_xh1_chart import trial
from xne.sim import WindowVelocity


class ForecastTests(unittest.TestCase):
    def test_long_line_forgets_ninth_oldest_and_resets_on_gap(self):
        with self.assertRaises(ValueError):
            WindowVelocity(1)
        # At index seven, a single 24-unit offset at index zero
        # shifts the fitted line by 3 - 2*(3.5 + 4) units.
        rows = list(track([824] + [800]*8 + [None, 1200], 4, extended=True))
        self.assertEqual(rows[7]["linear8"], 788)
        self.assertEqual(rows[7]["linear"], 800)
        self.assertEqual([p["linear8"] for p in rows[8:]], [800, None, 1200])

    def test_matched_slow_success_and_coverage(self):
        paired = {}
        def trial_at(x):
            return 800, (800, 800, 800), {"guest": 900, "linear8": x}, []
        slow = [trial_at(x) for x in (800, 810, 840, None)]
        stopped = [trial_at(x) for x in (800, 840, 810, None)]
        self.assertEqual(scores(slow, "linear8", paired=paired, mode="slow")[-2:], [16.67, ""])
        self.assertEqual(scores(stopped, "linear8", paired=paired, mode="slow_stop")[-1], 1)

    def test_matched_frames_and_preview_deadline(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            args = scan, model, "dim", 1, 77000
            def capture(mode, lag):
                calls, horizons = [], []
                def observe(model, reference, peak, crop, pos, tick, display, decision):
                    self.assertLess(display, decision)
                    calls.append((tick, crop))
                    return 1000 + len(calls)
                def record(f):
                    horizons.append(f[3]*10)
                    return f[0]
                with patch("tools.check_xh1_forecast.estimate_chart", observe):
                    truth, frames, p, after = episode(*args, mode, record, history_lag=lag)
                n = p["latest"] - 1000
                self.assertLess(calls[n-1][0] + lag, scan[2])
                self.assertGreaterEqual(calls[n-1][0] + FRAME + lag, scan[2])
                self.assertAlmostEqual(horizons[n-1], (scan[2]-calls[n-1][0]+TRAVEL)/FRAME)
                return calls, n, truth, frames, [q["latest"] for q in after]

            slow, n, truth, _, _ = capture("slow", LAG)
            stopped, k, endpoint, frames, later = capture("slow_stop", LAG)
            self.assertEqual(n, 9 if model == "gaussian" else 8)
            self.assertEqual(k, n)
            self.assertEqual(stopped[:6], slow[:6])
            self.assertLess(endpoint, truth)
            self.assertEqual(frames, (endpoint,)*3)
            self.assertEqual(later, list(range(1010, 1022)))
            self.assertEqual(capture("slow_stop", FAST_LAG), (stopped, 9, endpoint, frames, later))

    def test_slow_drift_continues_after_frame_five_and_arrival(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for sign in (-1, 1):
                arrival, frames, _, _ = episode(scan, model, "normal", sign, 74000, "slow")
                self.assertGreater(sign * (frames[0] - arrival), 0)
                delta = sign * (frames[1] - frames[0])
                self.assertTrue(2 <= delta <= 12)
                self.assertAlmostEqual(delta, sign * (frames[2] - frames[1]))

    def test_motion_ramp_and_missing_input(self):
        samples = [1024, 1024, 1040, 1056, 1040, None, 1500]
        rows = list(track(samples, 4, fixed=lambda f: .75, motion=True))
        self.assertEqual([p["ramp"] for p in rows], [1024, 1024, 1288, 1536, 1040, None, 1500])
        self.assertEqual([p["exact"] for p in rows], [1024, 1024, 1536, 1536, 1536, None, 1500])
        self.assertEqual([p["fixed"] for p in rows], [1536]*5+[None, 1536])
        with self.assertRaises(ValueError):
            list(track(samples, 4, motion=True))

    def test_neural_and_fixed_receive_only_the_same_causal_features(self):
        features = []
        def record(f):
            features.append(f)
            return f[0]

        predictions = list(track([512, 640, None, 896], 4.5, record, record))
        self.assertEqual(features[::2], features[1::2])
        self.assertEqual(features[::2], [(.25, 0, 0, .45), (.3125, .0625, 0, .45),
                                         (.4375, 0, 0, .45)])
        self.assertEqual([p["fixed"] for p in predictions], [512, 640, None, 896])

    def test_ramp_stop_and_gap(self):
        ramp = list(range(500, 701, 40))
        for horizon in (2.5, 4.0):
            result = list(track(ramp + [700] * 4, horizon))
            self.assertEqual(result[5]["trend"], 700 + 40*horizon)
            self.assertEqual(result[-1]["trend"], 700)
        history = ramp + [None, 1500, 1500]
        reset = list(track(history, 4))
        self.assertTrue(all(v is None for v in reset[-3].values()))
        self.assertEqual(reset[-2:], list(track(history[-2:], 4)))
        self.assertTrue(all(0 <= y <= 2048 for row in track([0, 2048]*5, 4)
                            for y in row.values()))

    def test_three_frames_must_share_one_integer_position(self):
        rows = [(800, frames, {"guest": 890, "trend": 800}, [])
                for frames in ((768, 800, 832), (768.5, 800, 832.5), (768, 800, 833))]
        self.assertEqual(scores(rows, "trend")[5:7], [1, 1])
        missing = [(800, (780, 800, 820), {"guest": 850, "trend": None}, [])]
        self.assertEqual(scores(missing, "trend")[:7], [1, 50, 50, 1, 0, 0, 1])
        self.assertEqual(reversals([10, 20, 20, 15, None, 5, 0, 0, 1]), 2)

    def test_earlier_motion_and_hidden_changes(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for light in ("normal", "dim"):
                args = scan, model, light, -1, 71000
                truth, frames, predictions, later = episode(*args, "moving")
                self.assertFalse(later)
                prior, estimates = trial(*args, settle=True)
                self.assertAlmostEqual(prior[0], truth)
                for old, new in zip(prior[1], frames, strict=True):
                    self.assertAlmostEqual(old, new)
                self.assertEqual(predictions["latest"], estimates[-1])
                for mode in ("late_reverse", "late_stop"):
                    changed, _, repeated, _ = episode(*args, mode)
                    self.assertEqual(predictions, repeated)
                    self.assertNotAlmostEqual(truth, changed)
                # The recorded request is a scoring timestamp, unavailable to predictors.
                shifted = (dict(scan[0], tick=scan[0]["tick"] + 800000), *scan[1:])
                self.assertEqual(episode(shifted, *args[1:], "moving")[2], predictions)
                stopped, frames, _, after = episode(*args, "stop")
                self.assertEqual(frames, (stopped,) * 3)
                self.assertEqual(len(after), 12)
