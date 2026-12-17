import unittest

from tools.check_xh1_path import FRAME, errors, path


class PathTests(unittest.TestCase):
    def test_bounded_rate_and_simulation_limits(self):
        for direction in (-1, 1):
            end = 800 + direction*90
            self.assertEqual(path(800, end, 0, 32), 800)
            self.assertEqual(path(800, end, FRAME//2, 32), 800 + direction*16)
            self.assertEqual(path(800, end, 2*FRAME, 64), 800 + direction*128)
        self.assertEqual(path(10, 0, 2*FRAME, 32), 0)
        self.assertEqual(path(2040, 2048, 2*FRAME, 32), 2048)
        for args in ((0, 1, -1, 32), (0, 0, 3*FRAME, 32), (0, 1, 0, 65),
                     (-1, 0, 0, 32), (0, 2049, 0, 32)):
            with self.assertRaises(ValueError):
                path(*args)

    def test_motion_and_hidden_stop_receive_the_same_path(self):
        pair = ({"fit": 900}, {"fit": 948})
        def score(targets):
            return list(errors((pair, 1200, FRAME//2, targets), "fit"))
        moving = score((924, 972, 1020))
        stopped = score((900, 900, 900))
        self.assertEqual([r[0] for r in moving], [False, False, False, True])
        self.assertEqual([r[0] for r in stopped], [True, False, False, False])
        self.assertEqual(moving[3], (True, 0, 96, False))
        self.assertEqual([r[2] for r in moving], [r[2] for r in stopped])

    def test_either_missing_estimate_keeps_recorded_destination(self):
        for first, second in ((800, None), (None, 800), (None, None)):
            case = (({"fit": first}, {"fit": second}), 400, 0, (400,)*3)
            self.assertEqual(list(errors(case, "fit")), [(True, 0, 0, True)]*4)
