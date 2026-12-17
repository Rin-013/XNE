import unittest

from tools.observe_xh1_focus import contrast_peak, observe_rescans


class ContrastObserverTests(unittest.TestCase):
    def test_uneven_spacing_and_abstention(self):
        self.assertEqual(contrast_peak([(x, 100 - (x-6)**2) for x in (1, 5, 9)]), 6)
        for points in ([], [(1, 1), (2, 2)], [(1, 3), (2, 2), (3, 1)],
                       [(1, 2), (2, 2), (3, 2)], [(1, 1), (1, 2), (3, 1)]):
            self.assertIsNone(contrast_peak(points))

    def test_only_available_observations_before_command(self):
        lines = ["XH1 lens tick=1 id=0x55 data=0x1210", "XH1 lens tick=2 id=0x56 data=0x800"]
        for i in (10, 20, 30):
            lines.extend([f"XH1 sample tick={i+1} value={i}",
                          f"XH1 callback tick={i+2} pc=0x1a3de7c a=0 b={i}"])
        lines.extend(["XH1 lens tick=40 id=0x55 data=0x1211", "XH1 lens tick=45 id=0x56 data=0x12"])
        reads = {10: (13, 1), 20: (23, 2), 30: (33, 1)}
        log = "\n".join(lines)
        self.assertEqual(list(observe_rescans(log, reads, 10)), [(45, 18, 20)])
        reads[30] = (41, 1)
        self.assertEqual(list(observe_rescans(log, reads, 10)), [(45, 18, None)])
