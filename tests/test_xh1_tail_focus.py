"""Use the archived schedule with synthetic previews, without firmware or device I/O."""
import os
import socket
import unittest

from tools.check_xh1_tail_focus import (PROFILES, Reachable, decision, launch, rate_for, schedules,
                                        target, trial)
from tools.xh1_travel import FRAME, plan


class DecisionTests(unittest.TestCase):
    def test_both_signs_must_support_drive(self):
        for choices, floor, rate in ((set(), 32, 0), ({1300, 1500}, 32, 0),
                                     ({1466}, 32, 0), ({1467}, 32, 33),
                                     ({1470}, 64, 0), ({1530, 1600}, 64, 64),
                                     ({1350, 1394}, 32, -40)):
            self.assertEqual(rate_for(Reachable(2, choices, floor), 1434), rate)

    def test_decision_never_uses_a_future_frame_or_reuses_a_missing_one(self):
        m = plan(1434, 1434, PROFILES["ramp"], 0)
        times = [.61573+i for i in range(4)]
        readings = [None, None, (times[2], times[2]+.1, -64), (times[3], times[3]+.1, 64)]
        self.assertEqual(decision(m, times, readings, False), (*readings[2], 3.6))
        wait = decision(m, times, readings, True)
        self.assertEqual(wait[:3], readings[3])
        self.assertAlmostEqual((wait[3]-wait[1])*FRAME, 1)
        readings[3] = None
        self.assertIsNone(decision(m, times, readings, True))
        readings[2] = (times[2], m.restart, -64)
        self.assertIsNone(decision(m, times, readings, False))

    def test_subject_change_is_hidden_until_after_last_fast_preview(self):
        modes = ("moving", "stop", "reverse")
        for time in (.61573, 1.61573, 2.61573, 3.61573):
            self.assertEqual(len({target(time, -40, 1, mode) for mode in modes}), 1)
        self.assertEqual([target(4.75, -40, 1, mode) for mode in modes], [1258, 1298, 1338])


@unittest.skipUnless(os.name == "posix", "Local ARM return replay")
class HandoffTests(unittest.TestCase):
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
