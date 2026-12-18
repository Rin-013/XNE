"""Pre-rescan observations never issue a lens request."""
import os
import shutil
import unittest

from tests.test_pursuit_watchdog import pulse
from tools.check_xh1_rescan import FRAME, level, near_focus, observe, timely, windows


class RescanTests(unittest.TestCase):
    def test_position_confirmation_and_strict_mode_deadline(self):
        tick = 3*FRAME
        start = tick-3*FRAME//2
        mode = tick+FRAME//8
        self.assertTrue(timely(tick, start-1, mode, FRAME//8-1))
        self.assertFalse(timely(tick, start, mode, 0))
        self.assertFalse(timely(tick, start-1, mode, FRAME//8))
        self.assertFalse(timely(tick, start-1, mode, -1))

    def test_archived_windows_and_indistinguishable_returns(self):
        cases = list(windows(True))
        archived = [r for r in cases if r[0][0].isdigit()]
        self.assertEqual(len(archived), 20)
        self.assertEqual(sum(abs(r[4]) <= 32 for r in archived), 8)
        self.assertTrue(all(dict(r[5])[FRAME//8] for r in archived))
        self.assertEqual([r[0] for r in archived if dict(r[5])[FRAME//5]],
                         ["01_fixed", "03_move", "05_reverse", "07_occluded"])
        self.assertEqual(archived[2][1:4], archived[4][1:4])
        self.assertEqual(archived[3][2], archived[5][2])
        self.assertEqual((archived[3][4], archived[5][4]), (130, -254))
        for sign in ("+", "-"):
            same = {name: (frame, origin, views, timing, error)
                    for name, frame, origin, views, error, timing in cases}
            still, late = same["still"+sign+"22"], same["late"+sign+"22"]
            self.assertEqual(still[:-1], late[:-1])
            self.assertEqual((abs(still[-1]), abs(late[-1])), (22, 33))

    def test_abstention_is_never_evidence_of_focus(self):
        for used in (0, 2, 6):
            self.assertEqual(level(0, used, 0), 0)
        self.assertEqual(level(1, 1, 0), 0)
        self.assertEqual(level(0, 1, None), 1)
        for sign in (-1, 1):
            for residual, expected in ((33, 1), (32, 2), (17, 2), (16, 3)):
                self.assertEqual(level(0, 1, sign*residual), expected)

    @unittest.skipUnless(not os.environ.get("XNE_RUNNER") and
                         shutil.which(os.environ.get("CC", "cc")), "native C compiler")
    def test_stateless_hint_and_two_reading_confirmation(self):
        for data in (None, b"", pulse()[:-1], bytes(len(pulse())), pulse(lag=-1)):
            self.assertIsNone(near_focus(data))
        self.assertEqual(near_focus(pulse()), 0)
        self.assertEqual(near_focus(pulse(22)), 16)
        self.assertIsNone(near_focus(pulse(23)))
        self.assertEqual(observe(1022, pulse(), pulse(12)), 5)  # Change of exactly eight.
        self.assertEqual(observe(1022, pulse(), pulse(14)), 4)
        self.assertEqual(observe(1022, None, pulse()), 3)
        self.assertEqual(observe(1022, pulse(), pulse(48)), 1)
        self.assertEqual(observe(1022, pulse(48), pulse(48)), 0)
