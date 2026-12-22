"""Use the archived schedule with synthetic previews, without firmware or device I/O."""
import os
import socket
import unittest

from tools.check_xh1_tail_focus import (APPROACH, LATER, PROFILES, Preview, Reachable, brake_time,
                                        decision, deferred, drift_rate, launch, rate_for,
                                        schedules, target, trial)
from tools.xh1_travel import FRAME, interrupt, plan


class DecisionTests(unittest.TestCase):
    def test_capped_stop_uses_first_feasible_tick_and_skips_expired_input(self):
        high = Preview(2.61573, 2.71, 0, 0, 100, Reachable(2, {1540}, 32), None)
        for p in PROFILES.values():
            m = plan(1434, 1434, p, 0)
            t = brake_time(m, p, None, high, capped=True)
            self.assertTrue(high.arrival < t < 3.6)
            self.assertLessEqual(interrupt(m, t, p).position, 1466)
            self.assertGreater(interrupt(m, t-1/FRAME, p).position, 1466)
            expired = high._replace(capture=1.75)
            self.assertIsNone(brake_time(m, p, None, expired, capped=True))

    def test_brake_needs_clear_agreement_and_preserves_room_to_stop(self):
        p = PROFILES["ramp"]
        m = plan(1434, 1434, p, 0)
        old = Preview(1.61, 1.7, 0, 0, 350, Reachable(1, {1420}, 32), None)
        new = Preview(2.61, 2.7, 0, 0, 100, Reachable(2, {1450}, 32), None)
        self.assertIsNone(brake_time(m, p, old, new))
        self.assertEqual(brake_time(m, p, old, new, project_to=3.6), 2.7+1/FRAME)
        self.assertIsNone(brake_time(m, p, None, new, project_to=3.6))
        trend = new._replace(history=Reachable(2, {1438}, 32))
        self.assertIsNone(brake_time(m, p, old, trend, project_to=3.6))
        self.assertEqual(brake_time(m, p, old, trend, project_to=4.6), 2.7+1/FRAME)
        for h in (Reachable(2, {1466, 1520}, 32), Reachable(2, {1510}, 64), Reachable(2, set(), 32)):
            self.assertIsNone(brake_time(m, p, old, new._replace(history=h), project_to=3.6))
        high = new._replace(history=Reachable(2, {1470, 1510}, 32))
        self.assertIsNotNone(brake_time(m, p, old, high))
        self.assertIsNone(brake_time(m, p, old, high._replace(arrival=3.6), project_to=3.6))
        slow = PROFILES["slow"]
        self.assertIsNone(brake_time(plan(1434, 1434, slow, 0), slow, old, high, project_to=3.6))

    def test_both_signs_must_support_drive(self):
        for choices, floor, rate in ((set(), 32, 0), ({1300, 1500}, 32, 0),
                                     ({1466}, 32, 0), ({1467}, 32, 33),
                                     ({1470}, 64, 0), ({1530, 1600}, 64, 64),
                                     ({1350, 1394}, 32, -40)):
            self.assertEqual(rate_for(Reachable(2, choices, floor), 1434), rate)

    def test_drift_requires_consecutive_clear_motion(self):
        window = [Reachable(i, {y}, 32) for i, y in enumerate((1400, 1410, 1424, 1434))]
        self.assertEqual(drift_rate(window, 1434), 12)
        self.assertEqual(drift_rate(window[:3], 1434), 0)
        for i, replacement in ((0, Reachable(-1, {1400}, 32)),
                               (0, Reachable(0, {1402}, 32)),
                               (1, Reachable(1, {1440}, 32)),
                               (1, Reachable(1, {1410, 1411}, 32)),
                               (3, Reachable(3, set(), 32)),
                               (3, Reachable(3, {1434, 1499}, 32))):
            changed = window.copy()
            changed[i] = replacement
            self.assertEqual(drift_rate(changed, 1434), 0)
        for i, h in enumerate(window):
            changed = window.copy()
            changed[i] = Reachable(i, h.choices, 64)
            self.assertEqual(drift_rate(changed, 1434), 0)
        falling = [Reachable(i, {y}, 32) for i, y in enumerate((1560, 1510, 1460))]
        self.assertEqual(drift_rate(falling+[Reachable(3, {1434, 1498}, 32)], 1434), -32)

    def test_decision_never_uses_a_future_frame_or_reuses_a_missing_one(self):
        m = plan(1434, 1434, PROFILES["ramp"], 0)
        times = [.61573+i for i in range(4)]
        readings = [None, None, (times[2], times[2]+.1, -64, 0), (times[3], times[3]+.1, 45, -32)]
        self.assertEqual(decision(m, times, readings, False), (*readings[2][:3], 3.6))
        wait = decision(m, times, readings, True, 2)
        self.assertEqual(wait[:3], readings[3][:3])
        self.assertAlmostEqual((wait[3]-wait[1])*FRAME, 1)
        readings[3] = (times[3], times[3]+.1, 0, -32)
        self.assertIsNone(decision(m, times, readings, True))
        self.assertEqual(decision(m, times, readings, True, 2)[2], -64)
        readings[3] = None
        self.assertIsNone(decision(m, times, readings, True, 2))
        readings[2] = (times[2], m.restart, -64, 0)
        self.assertIsNone(decision(m, times, readings, False))

    def test_subject_change_is_hidden_until_after_last_fast_preview(self):
        modes = ("moving", "stop", "reverse")
        for time in (.61573, 1.61573, 2.61573, 3.61573):
            self.assertEqual(len({target(time, -40, 1, mode) for mode in modes}), 1)
        self.assertEqual([target(4.75, -40, 1, mode) for mode in modes], [1258, 1298, 1338])

    def test_postponed_prediction_requires_a_fresh_compatible_reading(self):
        m = plan(1434, 1434, PROFILES["pause"], 0)
        first = Preview(3.61, 3.7, 0, -14, 32, Reachable(3, {1402, 1466}, 32), .87)
        last = Preview(4.61, 4.7, 0, 0, 32, Reachable(4, {1402, 1466}, 32), .86)
        self.assertIsNone(deferred(m, first, last, "growth"))
        self.assertIsNone(deferred(m, first, last._replace(fine=.87), "fine"))
        self.assertEqual(deferred(m, first, last, "fine"), (4.61, 4.7, -28, 4.7+1/FRAME))
        for bad in (None, last._replace(fine=None), last._replace(arrival=5.61),
                    last._replace(history=Reachable(4, {1466}, 32)),
                    last._replace(history=Reachable(5, {1402}, 32))):
            self.assertIsNone(deferred(m, first, bad, "delay"))
        self.assertIsNone(deferred(m, first._replace(rate=-40), last, "delay"))


@unittest.skipUnless(os.name == "posix", "Local ARM return replay")
class HandoffTests(unittest.TestCase):
    def test_early_brake_cancels_the_follow_up_and_returns_to_the_guest(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("synthetic crops require NumPy")
        record, row = next(schedules())
        r = trial(record, row, PROFILES["ramp"], "gaussian", "normal", "stop",
                  204002, 1, methods=APPROACH)
        self.assertFalse(r["wait"][0])
        self.assertTrue(r["project"][0] and r["project"][-1])
        self.assertFalse(any(r["project"][i] for i in (4, 6, 8)))

    def test_later_preview_resolves_reversal_after_a_continuing_target_has_escaped(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("synthetic crops require NumPy")
        record, row = next(schedules())
        def run(mode):
            return trial(record, row, PROFILES["ramp"], "gaussian", "normal",
                         mode, 199049, 1, methods=LATER)
        moving, reversal = run("moving"), run("reverse")
        self.assertTrue(moving["lead"][0])
        self.assertFalse(reversal["lead"][0])
        self.assertFalse(reversal["delay"][0])
        for method in ("growth", "fine"):
            self.assertEqual(moving[method][:3], (False, False, True))
            self.assertEqual(reversal[method], reversal["hold"])
            self.assertFalse(moving[method][6] or moving[method][-1])

    def test_delayed_start_respects_pause_and_original_expiry(self):
        record, _ = next(schedules())
        channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with channel, peer:
            d = launch(channel, peer, record, PROFILES["pause"])
            with self.assertRaises(ValueError):
                d.start_tracking(64, capture=3.61, arrival=3.7, start=3.8)
            self.assertTrue(d.start_tracking(64, capture=3.61, arrival=3.7, start=4.0))
            self.assertEqual(d.motion.sample(3.99), (1434, 0))
            self.assertEqual(d.motion.restart, 4.)
            self.assertAlmostEqual(d.motion.restart+d.motion.brake+d.motion.ramp+.25, 4.61)
            self.assertEqual(d.poll(4.61)[1], 0)
            self.assertTrue(d.owner.aborted)

    def test_one_sharp_final_frame_does_not_mean_sustained_focus(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("synthetic crops require NumPy")
        record, row = next(schedules())
        def run(profile, mode):
            return trial(record, row, PROFILES[profile], "gaussian", "normal",
                         mode, 195007, -1)
        r = run("ramp", "stop")
        self.assertEqual(r["wait"][:3], (False, False, True))
        self.assertFalse(r["wait"][6])
        self.assertTrue(r["long"][6])
        self.assertLess(r["short"][7], .03)
        self.assertEqual(r["short"][3], r["hold"][3])
        self.assertTrue(run("slow", "still")["hold"][-1])
        for case in run("pause", "flat").values():
            self.assertFalse(case[4])
