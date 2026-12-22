"""Motion estimates use only confirmed, settled pairs in the Mac simulation."""
import os
import shutil
import unittest
from unittest.mock import patch

from tools.check_xh1_flow import Flow, Preview, UNIT, aim, continuing, departure
from tools.check_xh1_integration import FRAME, MOVE, moving_scores
from tools.xh1_loop import LAG, MAX_STEP, Step, UPPER

try:
    import numpy as np
except ImportError:
    np = None


class FlowTests(unittest.TestCase):
    def test_forecast_limits_and_symmetry(self):
        for rule in ("direct", "arrival", "later", "midpoint"):
            step = aim(rule, 3, 1024, 90, 48)
            self.assertEqual(step, -aim(rule, 3, 1024, -90, -48))
            self.assertEqual(aim(rule, 3, 32, -90, -48), 0)
            self.assertEqual(aim(rule, 3, UPPER-48, 90, 48), 48)
            self.assertLessEqual(aim(rule, 3, 1024, 144, 64), MAX_STEP)
        self.assertEqual(aim("direct", 3, 1024, 90, 48), 90)
        self.assertEqual(aim("later", 3, 1024, 90, 48), 222)
        self.assertAlmostEqual(aim("midpoint", 3, 1024, 90, 48),
                               (aim("arrival", 3, 1024, 90, 48)+222)/2)

    def test_hold_cannot_borrow_a_sharp_stop_sample(self):
        rows = [(MOVE+t*FRAME, 1024+t*48+(33 if t <= 5 else 32)) for t in range(1, 9)]
        self.assertEqual(moving_scores(rows, "move"), (5*33+3*32, 0))
        rows[4] = MOVE+5*FRAME, 1024+5*48
        self.assertEqual(moving_scores(rows, "move")[1], 1)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            moving_scores(rows[:-1], "move")

    @unittest.skipUnless(np, "requires NumPy")
    def test_known_subpixel_disparity_and_conflicting_halves(self):
        rng = np.random.default_rng(791)
        spectrum = np.fft.rfft(rng.standard_normal((48, 64)), axis=1)
        spectrum[:, 15:] = 0

        def shifted(disparity):
            phase = np.exp(1j*np.arange(33)*np.pi*disparity/64)
            image = np.fft.irfft([spectrum*phase, spectrum*phase.conj()])
            return np.rint(128+30*image).clip(0, 255).astype(np.uint8)

        for sign in (-1, 1):
            pairs = [shifted(sign*d) for d in (0, .5, 1)]
            np.testing.assert_allclose(departure(pairs), [sign*8*UNIT, sign*4*UNIT])
            fit = departure(pairs)
            travel = sign*4*UNIT
            moving = shifted(sign)
            stopped = shifted(sign*.625)
            self.assertTrue(continuing(pairs, fit, travel, moving))
            self.assertFalse(continuing(pairs, fit, travel, stopped))
            moving[:, 24:] = stopped[:, 24:]
            self.assertFalse(continuing(pairs, fit, travel, moving))
            self.assertIsNone(departure(pairs[::-1]))
            self.assertIsNone(departure([pairs[2]]*3))
            self.assertIsNone(departure([np.roll(pairs[0], i, axis=2) for i in range(3)]))
            self.assertIsNone(departure([pairs[0], None, pairs[2]]))
            pairs[2][:, 24:] = pairs[2][::-1, 24:].copy()
            self.assertIsNone(departure(pairs))

    @unittest.skipUnless(np, "requires NumPy")
    def test_only_three_consecutive_abstentions_at_the_same_pose(self):
        pair = np.zeros((2, 48, 64), dtype=np.uint8)
        with patch("tools.check_xh1_flow.IntegerPursuit") as worker, \
                patch("tools.check_xh1_flow._fit") as fit:
            worker.return_value.return_value = (0, 0)
            for change in ("pose", "position", "gap", "short", "lost", "native", "hold"):
                tracker = Flow("direct")
                tracker(0, 1, 1022, .5, pair)
                tracker(1, 1, 1022, .5, pair)
                frame = 3 if change == "gap" else 2
                pose = 2 if change == "pose" else 1
                x = 1024 if change == "position" else 1022
                native = {"native": (96, 1), "hold": (0, 1)}.get(change, (0, 0))
                tracker.native.return_value = native
                self.assertEqual(tracker(frame, pose, x, .125 if change == "short" else .5,
                                         None if change == "lost" else pair), native)
                tracker.native.return_value = (0, 0)
                expected = 1 if change in ("pose", "position", "gap") else 0
                self.assertEqual(len(tracker.pairs), expected)
            fit.assert_not_called()

    @unittest.skipUnless(np, "requires NumPy")
    def test_preview_is_one_use_and_cannot_update_settled_history(self):
        pair = np.zeros((2, 48, 64), dtype=np.uint8)
        blank = np.random.default_rng(441).integers(12, 21, pair.shape, dtype=np.uint8)
        for sign in (-1, 1):
            for preview in (None, pair, blank):
                with patch("tools.check_xh1_flow.IntegerPursuit") as worker, \
                     patch("tools.check_xh1_flow.departure", side_effect=[None, None, (sign*96, sign*48)]):
                    worker.return_value.return_value = (0, 0)
                    tracker = Preview("preview")
                    for frame in (1, 2, 3):
                        delta, used = tracker(frame, 1, 1024, .5, pair)
                    self.assertEqual((delta, used), (sign*128, 3))
                    first = Step(3+LAG, 1024, delta)
                    seen = []

                    def read(frame, points):
                        seen.append(frame)
                        self.assertEqual(len(points), 8)
                        for time, position in points:
                            self.assertTrue(3.5 < time < 4)
                            self.assertEqual(position, first.sample(time)[0])
                        return preview

                    self.assertIs(tracker.update_move(first, 4, read), first)
                    self.assertIs(tracker.update_move(first, 4, read), first)
                    self.assertEqual(seen, [4])
                    self.assertEqual(tracker.decisions, [4])
                    self.assertFalse(tracker.pairs)
                    self.assertIsNone(tracker.history)
                    self.assertEqual(tracker.native.call_count, 3)

    @unittest.skipUnless(np is not None and not os.environ.get("XNE_RUNNER") and
                         shutil.which(os.environ.get("CC", "cc")), "requires NumPy and native C")
    def test_matched_departure_and_unseen_return(self):
        try:
            import PIL
        except ImportError:
            self.skipTest("requires Pillow")
        from tools.check_xh1_flow import challenge
        from tools.check_xh1_integration import PROFILES, correlated, generated, trials

        seed = 422007
        texture = np.asarray(dict(generated(422000))[seed][1], float)
        noise = correlated(422200)
        noise *= 3/noise.std()
        rows = {(rule, profile): scores for rule, profile, scores in
                trials(texture, seed+100, noise, noise*.5, dict.fromkeys(PROFILES, 1022), flow=True)}
        self.assertEqual(rows["six", "move"][-2:], (0, 0))
        self.assertEqual(rows["midpoint", "move"][-3:], (493, 1, 2))
        self.assertEqual(rows["midpoint", "reverse"][-2:], (0, 2))
        self.assertEqual(rows["midpoint", "fixed"][0], 0)
        args = texture, seed+100, noise, "midpoint", 48
        early, moving = challenge(*args)
        stopped_early, stopped = challenge(*args, stop=True)
        self.assertTrue(early)
        self.assertEqual(early, stopped_early)
        self.assertEqual(moving[-2], 1)
        self.assertEqual(stopped[-2], 0)

        texture = np.asarray(dict(generated(426000))[426000][1], float)
        noise = correlated(426200)
        noise *= 3/noise.std()
        args = texture, 426100, noise, "preview", 60
        early, moving = challenge(*args, preview=True)
        other, stopped = challenge(*args, stop=True, preview=True)
        self.assertTrue(early)
        self.assertEqual(early, other)
        self.assertEqual(moving[-2:], (1, 1))
        self.assertEqual(stopped[-2:], (1, 0))
