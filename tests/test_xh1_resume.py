import unittest
from unittest.mock import patch

from tools.check_xh1_chart import chart
from tools.check_xh1_probe import (ANCHOR, COLUMNS, EARLY, LENGTHS, RECOVER, VETO,
                                   RecoveryTrace, Step, observations)
from tools.check_xh1_resume import PROFILES, episode, near_probes, resume_time, score
from tools.xh1_loop import Tracker


class ResumeTests(unittest.TestCase):
    def test_pooled_check_blocks_a_wrong_finish_after_motion_resumes(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        _, traces, _ = episode(scan, "gaussian", "dim", "resume", 161019, -1, "columns",
                               methods=VETO)
        original, veto = (traces[k] for k in VETO)
        self.assertEqual(original.wrong_starts, [24.2])
        self.assertEqual(original.finishes, veto.withheld)
        self.assertEqual(veto.wrong_withheld, 1)
        self.assertEqual(veto.wrong_starts, [])
        self.assertEqual(original.positions[:13], veto.positions[:13])
        self.assertEqual(original.steps[:3], veto.steps[:3])
        self.assertEqual(veto.positions[13], veto.positions[12])
        self.assertLess(original.positions[13], original.positions[12])

    def test_single_reading_needs_strong_shared_defocus(self):
        def run(distance, *, model="gaussian", clipped=True, weight=.8, local=80, rule="confirmed"):
            tracker = Tracker("direct", model, local=True, columns="shared", restart=rule)
            crop = bytes([0 if clipped else 50])*3072
            with patch.object(tracker, "distance", return_value=distance), \
                    patch("tools.xh1_loop.column_weight", return_value=weight), \
                    patch("tools.xh1_loop.defocus", return_value=local):
                return tracker.observe(14, 1408, crop)

        probe = Step(14.2, 1408, -160, True)
        self.assertEqual(run(144), probe)
        self.assertEqual(run(96, model="disc"), probe)
        self.assertEqual(run(144, rule="early", local=None), probe)
        self.assertIsNone(run(128))
        self.assertIsNone(run(80, model="disc"))
        self.assertIsNone(run(144, local=64))
        self.assertIsNone(run(144, local=None))
        self.assertIsNone(run(144, clipped=False))
        self.assertIsNone(run(144, weight=0))
        self.assertIsNone(run(144, rule=None))
        self.assertIsNone(run(432))

    def test_confirmation_keeps_normal_two_frame_restart_and_direct_moves(self):
        tracker = Tracker("direct", "gaussian", local=True, columns="shared", restart="confirmed")
        with patch.object(tracker, "distance", side_effect=[144, 144, 16, 192]), \
                patch("tools.xh1_loop.column_weight", return_value=.8), \
                patch("tools.xh1_loop.defocus", return_value=48) as local:
            self.assertIsNone(tracker.observe(14, 1408, bytes(3072)))
            self.assertEqual(tracker.observe(15, 1408, bytes(3072)), Step(15.2, 1408, -160, True))
            self.assertIsNone(tracker.observe(17, 1248, bytes(3072)))
            self.assertEqual(tracker.observe(18, 1024, bytes(3072)), Step(18.2, 1024, 192))
            local.assert_called_once()

    def test_early_probe_can_leave_a_departing_subject_outside_tolerance(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        truth, traces, _ = episode(scan, "gaussian", "dim", "depart", 169004, -1, "columns",
                                   methods=EARLY)
        shared = traces["shared"]
        self.assertEqual(shared.steps[0], Step(26.2, 1440, -160, True))
        self.assertEqual(shared.positions[-1], 1056)
        self.assertEqual(score(truth, shared)[3], 0)
        for method in EARLY[2:]:
            fast = traces[method]
            self.assertEqual(shared.positions[:14], fast.positions[:14])
            self.assertEqual(fast.steps[0], Step(25.2, 1440, -160, True))
            self.assertEqual(fast.positions[-1], 1088)
            self.assertEqual(score(truth, fast)[3], 1)

    def test_probe_length_only_changes_ambiguous_clipped_readings(self):
        def run(rule, position, distance, clipped=True):
            tracker = Tracker("direct", "gaussian", probe_rule=rule)
            crop = bytes([0 if clipped else 50])*3072
            with patch.object(tracker, "distance", return_value=distance):
                self.assertIsNone(tracker.observe(14, position, crop))
                return tracker.observe(15, position, crop)
        for rule, length in zip((None, *LENGTHS[1:]), (160, 128, 80, 112), strict=True):
            self.assertEqual(run(rule, 1300, 80), Step(15.2, 1300, length, True))
            self.assertEqual(run(rule, 1500, 80), Step(15.2, 1500, -length, True))
            self.assertEqual(run(rule, 1300, 80, False), Step(15.2, 1300, 160, True))
            self.assertEqual(run(rule, 1300, 128), Step(15.2, 1300, 160, True))
            self.assertEqual(run(rule, 1024, 80), Step(15.2, 1024, 80))
            self.assertIsNone(run(rule, 1300, 64))

    def test_margin_resolves_a_false_warning_on_a_sharp_chart(self):
        for distance in (80, 96, 112):
            for rule in ("distance", "margin32"):
                tracker = Tracker("direct", "gaussian", probe_rule=rule)
                length = distance + (32 if rule == "margin32" else 0)
                with patch.object(tracker, "distance", side_effect=[distance, distance, length]):
                    self.assertIsNone(tracker.observe(14, 1300, bytes(3072)))
                    probe = tracker.observe(15, 1300, bytes(3072))
                    self.assertEqual(probe.delta, length)
                    self.assertLess(probe.ready, 17-.125)
                    result = tracker.observe(17, 1300+length, bytes(3072))
                    expected = Step(17.2, 1300+length, -length) if rule == "margin32" else None
                    self.assertEqual(result, expected)

    def test_weak_restarts_wait_at_most_one_extra_reading(self):
        def run(rule, fine, distances=(32, 80, 96), frames=(14, 15, 16)):
            tracker = Tracker("direct", "gaussian", restart=rule)
            with patch.object(tracker, "distance", side_effect=distances), \
                    patch("tools.xh1_loop.measure", side_effect=[(v, .8) for v in fine]):
                return [tracker.observe(i, 1408, bytes(3072)) for i in frames]
        self.assertIsNone(run("wait", [.86, .82, .81])[-1])
        self.assertTrue(run("contrast", [.86, .82, .81])[-1].probe)
        self.assertIsNone(run("contrast", [.86, .85, .81])[-1])
        self.assertIsNone(run("contrast", [.86, .82, .81], frames=(13, 15, 16))[-1])
        self.assertTrue(run("contrast", [.86, .85, .81], (32, 80, 128))[-1].probe)
        self.assertTrue(run("stable", [.86, .84, .81])[-1].probe)
        self.assertTrue(run("stable", [.86, .78, .79])[-1].probe)
        for rule in ANCHOR[1:]:
            self.assertEqual(run(rule, [.82]*3, (80, 96, 80)),
                             [None, None, Step(16.2, 1408, -160, True)])

    def test_probe_count_uses_decision_frame_and_tolerance(self):
        steps = [Step(i+.2, 1408, -160, i != 24) for i in (19, 20, 22, 24)]
        trace = RecoveryTrace([], steps, -1, 13)
        self.assertEqual(near_probes([1440]*10 + [1441]*2 + [1408]*12, trace), 1)

    def test_departure_matches_stationary_until_motion(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        def run(mode, sign):
            return episode(scan, "gaussian", "dim", mode, 146001, sign, "columns",
                           methods=ANCHOR + LENGTHS[1:] + COLUMNS[1:] + EARLY[2:])
        first, before, _ = run("still", 0)
        when = resume_time(146001)
        k = int(when)-11
        for sign in (-1, 1):
            second, after, _ = run("depart", sign)
            self.assertEqual(first[:k], second[:k])
            self.assertGreater(sign*(second[k]-first[k]), 0)
            self.assertEqual(len(set(second[16:])), 1)
            for m in ANCHOR + LENGTHS[1:] + COLUMNS[1:] + EARLY[2:]:
                self.assertEqual(before[m].positions[:k], after[m].positions[:k])
                self.assertEqual([s for s in before[m].steps if s.start < when],
                                 [s for s in after[m].steps if s.start < when])

    def test_common_windows_and_wrong_start_attribution(self):
        finish = [Step(i+.2, 1300, 48) for i in (21, 25, 30)]
        t = RecoveryTrace([1408]*8+[1344]*8+[1408]*3+[1375]*5, [], -1, 13,
                          finishes=finish, wrong_starts=[21.2, 25.2])
        self.assertEqual(score([1408]*24, t, 23),
                         (0, 64, 20.625, 0, 0, 0, 0, 3, 2, 1, 1))
        self.assertEqual(score([1408]*24, t)[-2:], (0, 0))

    def test_variance_and_static_column_component(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("chart generation needs numpy")
        def pixels(z, columns=None, signal=True):
            crop = chart(0, False, (0, 0), np.full((48, 64), z), "normal",
                         signal_noise=signal, columns=columns)
            return np.frombuffer(crop, dtype="uint8").reshape(48, 64).astype(int)
        baseline = pixels(0)
        self.assertTrue(np.all(pixels(1, signal=False)-baseline == 4))
        noise = pixels(1)-baseline
        self.assertGreater(noise[0, 0], noise[0, 4])
        offsets = np.tile([1, -1], 32)
        self.assertTrue(np.all(pixels(0, offsets)-baseline == offsets))

    def test_identical_pre_restart_paths_and_frozen_final_window(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("chart generation needs numpy")
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        for profile in PROFILES:
            for seed, sign in ((135002, -1), (135003, 1)):
                def run(mode):
                    return episode(scan, "gaussian", "dim", mode, seed, sign, profile)
                first, before, _ = run("double_turn")
                second, after, _ = run("resume")
                when = resume_time(seed)
                self.assertEqual(when, np.random.default_rng([seed, 7]).uniform(20, 26))
                k = int(when)-11
                self.assertEqual(first[:k], second[:k])
                self.assertLess(sign*(second[k]-first[k]), 0)
                self.assertEqual(len(set(second[16:])), 1)
                for m in RECOVER:
                    self.assertEqual(before[m].positions[:k], after[m].positions[:k])
                    self.assertEqual([s for s in before[m].steps if s.start < when],
                                     [s for s in after[m].steps if s.start < when])
        with self.assertRaises(ValueError):
            episode(scan, "gaussian", "normal", "still", 135002, 0, "bad")
