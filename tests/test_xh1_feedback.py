from dataclasses import replace
import unittest
from unittest.mock import patch

from tools.check_xh1_feedback import PROFILE, fixed_paths, paths, prior_slots, trial
from tools.check_xh1_path import FRAME, observations, trial as initial_trial
from tools.check_xh1_travel import scores
from tools.xh1_feedback import Preview, consensus, correction, protect_drift, read_pair, revise
from tools.xh1_travel import NOMINAL, plan


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.a = Preview(2000, 0, 1, bytes(3072))
        self.b = Preview(1600, FRAME, FRAME+1, bytes(3072))
        self.deadline = FRAME + FRAME//5
        self.original = plan(1408, 1456, PROFILE, 64)

    def test_sign_resolved_by_range_and_previous_observation(self):
        def read(d1, d2):
            with patch("tools.xh1_feedback.defocus", side_effect=(d1, d2)):
                return read_pair("disc", [self.a, self.b], self.deadline)
        self.assertEqual(read(520, 80), (1480, 1520))
        self.assertEqual(read(300, 80), (1700, 1680))
        self.assertEqual(read(400, 0), (1600, 1600))
        self.assertIsNone(read(400, 80))  # Both signs plausible.
        self.assertIsNone(read(720, 80))  # Neither sign reachable.
        self.assertIsNone(read(None, 80))

    def test_invalid_pairs_abstain(self):
        with patch("tools.xh1_feedback.defocus", return_value=400):
            for bad in (replace(self.b, displayed=None), replace(self.b, displayed=FRAME-1),
                        replace(self.b, displayed=self.deadline), replace(self.b, position=-1),
                        replace(self.b, crop=b""), replace(self.b, captured=FRAME-1)):
                self.assertIsNone(read_pair("disc", [self.a, bad], self.deadline))
            self.assertIsNone(read_pair("disc", [self.a, self.b], 3*FRAME//2))

    def test_selective_update_and_remaining_horizon(self):
        def update(pair, clipped=False):
            return correction(self.original, 2, 1.8, pair, clipped, PROFILE, selective=True)
        self.assertIsNone(update(None))
        self.assertIsNone(update((1400, 1300), True))
        self.assertIsNone(update((1270, 1318)))
        changed = update((1400, 1350))
        self.assertEqual(changed.tail.velocity, -50)
        self.assertAlmostEqual(changed.tail.endpoint, 1350-50*(NOMINAL-1.8))
        self.assertEqual(update((1300, 1290)).tail.velocity, 0)

    def test_consensus_needs_an_anchor_and_two_fresh_readings(self):
        def update(anchor, pair, noisy=False, confirm=True):
            return consensus(self.original, 2, 1.8, anchor, pair, noisy, PROFILE, confirm=confirm)
        self.assertIsNone(update(None, (1500, 1496)))
        self.assertIsNone(update(1500, None))
        self.assertEqual(update(1500, (1480, 1496)).tail.endpoint, 1496)
        # The old anchor disagrees. A turn lacks two agreeing changes.
        self.assertIsNone(update(1300, (1450, 1400)))
        self.assertEqual(update(1300, (1450, 1400), confirm=False).tail.velocity, -50)
        self.assertEqual(update(1300, (1450, 1440)).tail.endpoint, 1445)
        self.assertEqual(update(1300, (1340, 1364), noisy=True).tail.endpoint, 1340)
        self.assertEqual(update(1300, (1340, 1364)).tail.velocity, 24)

    def test_pre_drive_slots_respect_delivery_and_reset(self):
        delays = [1]*9
        samples = list(range(9))
        flags = [False]*9
        def collect():
            return prior_slots(samples, delays, flags, 0, 8*FRAME+1)
        self.assertEqual(collect(), [6, 7, None])
        delays[6] = None
        self.assertEqual(collect(), [None, 7, None])
        delays[6] = 1
        samples[7] = None
        self.assertEqual(collect(), [None]*3)
        samples[7] = 7
        flags[7] = True
        self.assertEqual(collect(), [None]*3)

    def test_slow_refit_keeps_capture_spacing(self):
        old = plan(1448, 1456, PROFILE, 64)
        stopped = revise(old, 2, 1424, 0, PROFILE)
        def apply(history, clipped=False):
            return protect_drift(stopped, 1.6, (1424, 1432), clipped, history, PROFILE)
        keep, refit = apply([1400, None, 1416])
        self.assertIsNone(keep)
        self.assertEqual(refit.tail.endpoint, 1448)
        self.assertEqual(refit.tail.velocity, 8)
        hold, early = fixed_paths(stopped, refit)
        self.assertEqual(hold.tail.endpoint, 1448)
        self.assertEqual(early.tail.endpoint, 1440)
        self.assertEqual(hold.tail.velocity, 0)
        self.assertEqual(early.tail.velocity, 0)
        self.assertEqual(fixed_paths(None, None), (None, None))
        self.assertEqual(fixed_paths(refit, refit), (refit, refit))
        self.assertEqual(apply([1400, 1408, 1416], True), (stopped, stopped))
        self.assertEqual(apply([None, None, 1416]), (None, stopped))
        self.assertEqual(apply([1400, 1510, 1416]), (None, stopped))
        self.assertEqual(apply([1424, 1424, 1424]), (None, stopped))

    def test_unreachable_reversal_brakes_first(self):
        x, v = self.original.sample(2)
        update = revise(self.original, 2, 1900, 48, PROFILE)
        self.assertAlmostEqual(update.tail.endpoint, x-v*v/(2*PROFILE.acceleration))
        self.assertAlmostEqual(update.brake, 2)
        self.assertEqual(update.sample(NOMINAL), (update.tail.endpoint, 0))
        self.assertEqual(update.sample(update.tail.restart), (update.tail.endpoint, 0))
        self.assertGreater(update.sample(update.tail.restart+.1)[1], 0)

    def test_continuity_speed_acceleration_and_stops(self):
        for first, destination, rate in ((2048, 2048, 0), (2048, 0, -64), (1408, 1024, -60),
                                         (1300, 1800, 64), (1700, 1640, 0), (0, 1900, -64)):
            original = plan(first, first, PROFILE, 64)
            time = 1.81732
            revision = revise(original, time, destination, rate, PROFILE)
            self.assertEqual(revision.sample(time), original.sample(time))
            self.assertEqual(revision.sample(1), original.sample(1))
            x, v = revision.sample(0)
            for i in range(1, 1501):
                y, w = revision.sample(i/100)
                self.assertTrue(-1e-7 <= y <= 2048+1e-7)
                self.assertLessEqual(abs(w), PROFILE.speed + 1e-7)
                self.assertLessEqual(abs(w-v), PROFILE.acceleration/100 + 1e-7)
                self.assertLessEqual(abs((y-x)*100-v), PROFILE.acceleration/200 + 1e-7)
                if i/100 < revision.tail.restart:
                    self.assertLessEqual(w, 0)
                x, v = y, w
            self.assertEqual(v, 0)
        for args in ((4, 1000, 0), (1, 800, -65), (1, -1, 0)):
            with self.assertRaises(ValueError):
                revise(self.original, *args, PROFILE)

    def test_blind_paths_and_original_scores(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            for seed in range(93000, 93004):
                def run(mode):
                    return paths(scan, model, "normal", mode, seed, 1, study="hold")
                original, updates, target = run("moving")
                for mode in ("late_stop", "late_reverse"):
                    self.assertEqual(original, run(mode)[0])
                blind = run("blind_reverse")
                self.assertEqual((original, updates), blind[:2])
                self.assertNotEqual(target(scan[1]+14*FRAME), blind[2](scan[1]+14*FRAME))
                args = scan, model, "normal", "moving", seed, 1
                case = initial_trial(*args, None)
                held, metrics = scores([case], "clear_turn", PROFILE, "rate64")
                delta, travel, reverse, late, revised = trial(*args)["original"]
                self.assertEqual(held, [max(delta) <= 32])
                self.assertEqual(metrics[2:5], (round(travel, 2), reverse, late))
                self.assertFalse(revised)
