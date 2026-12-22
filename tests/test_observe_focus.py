import json
from pathlib import Path
import unittest

from tools.observe_xh1_focus import checked_peak, contrast_peak, observe_rescans, rescan_observations


class ContrastObserverTests(unittest.TestCase):
    def test_uneven_spacing_and_abstention(self):
        self.assertEqual(contrast_peak([(x, 100 - (x-6)**2) for x in (1, 5, 9)]), 6)
        for points in ([], [(1, 1), (2, 2)], [(1, 3), (2, 2), (3, 1)],
                       [(1, 2), (2, 2), (3, 2)], [(1, 1), (1, 2), (3, 1)]):
            self.assertIsNone(contrast_peak(points))

    def test_integer_peaks_round_half_ties_to_even(self):
        self.assertEqual(checked_peak([(0, 14), (1, 15), (13, 1)], [1, 1]), 4)
        self.assertEqual(checked_peak([(0, 1), (2, 2), (21, 1)], [1, 1]), 10)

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

    def test_stable_endpoint_and_drift(self):
        points = [(10, 100), (20, 200), (30, 100)]
        self.assertEqual(checked_peak(points, [90, 100]), 20)
        for scores in ([], [100], [100, 89], [100, 0], [80, 80], [100, 100, 120]):
            self.assertIsNone(checked_peak(points, scores))
        self.assertIsNone(checked_peak([(10, 0), (20, 200), (30, 0)], [0, 0]))

    def test_checked_decision_requires_fresh_paired_data(self):
        lines = ["XH1 lens tick=1 id=0x55 data=0x1210", "XH1 lens tick=2 id=0x56 data=0x1e"]
        for i in (10, 20, 30):
            lines.extend([f"XH1 sample tick={i+1} value={i}",
                          f"XH1 callback tick={i+2} pc=0x1a3de7c a=0 b={i}"])
        lines.extend(["XH1 lens tick=70 id=0x55 data=0x1211", "XH1 lens tick=75 id=0x56 data=0x12"])
        reads = {10: (13, 1), 20: (23, 2), 30: (33, 1), 40: (43, 1), 50: (53, 1)}
        log = "\n".join(lines)

        def proposal(trace=log, frames=reads):
            [(at, guest, points, later)] = rescan_observations(trace, frames, 10)
            return checked_peak(points, later)

        self.assertEqual(proposal(), 20)
        self.assertEqual(proposal(frames={**reads, 60: (71, 99)}), 20)
        self.assertIsNone(proposal(frames={**reads, 60: (69, 99)}))
        self.assertIsNone(proposal(frames={**reads, 50: (70, 1)}))
        self.assertIsNone(proposal(frames={**reads, 40: (39, 1)}))
        self.assertIsNone(proposal(frames={**reads, 40: (72, 1), 60: (63, 1)}))
        self.assertIsNone(proposal(log.replace("0x1e", "0x20")))
        self.assertIsNone(proposal(log.replace("b=30", "b=31")))
        self.assertIsNone(proposal(log.replace("tick=32", "tick=71")))
        self.assertIsNone(proposal(log.replace("tick=31", "tick=21")))
        self.assertIsNone(proposal(log.replace(lines[-2], "XH1 sample tick=61 value=30\n" + lines[-2])))
        self.assertIsNone(proposal(log.replace("tick=70", "tick=151").replace("tick=75", "tick=155")))

    def test_reduced_virtual_scans(self):
        evidence = Path(__file__).resolve().parents[1] / "evidence"
        scans = json.loads((evidence / "xh1-af-observer.json").read_text())
        prior = json.loads((evidence / "xh1-af-rescan.json").read_text())["runs"]
        self.assertEqual(len(scans), 20)
        for name, run in prior.items():
            decisions = [dict(tick=row["tick"], guest=row["guest"], target=row["target"],
                              observer=contrast_peak(row["points"]))
                         for row in scans if row["run"] == name]
            self.assertEqual(decisions, run["decisions"])
        final = {row["run"]: row for row in scans}
        for move, reverse in (("move_1", "reverse_1"), ("delayed-move", "delayed-reverse")):
            steady, turning = final[move], final[reverse]
            self.assertEqual(contrast_peak(steady["points"]), contrast_peak(turning["points"]))
            self.assertIsNotNone(checked_peak(steady["points"], steady["later"]))
            self.assertIsNone(checked_peak(turning["points"], turning["later"]))

    def test_extra_output_can_only_veto_an_existing_fit(self):
        from tools.observe_xh1_focus import check_new_output
        points = [(10, 100), (20, 200), (30, 100)]
        def verify(extra, later=(100, 100)):
            return check_new_output(points, later, 50, 90, extra)
        self.assertEqual(verify((80, 30, 90)), 20)
        for extra in (None, (80, 30, 89), (80, 30, 0), (50, 30, 100),
                      (90, 30, 100), (93, 30, 100), (80, 29, 100)):
            self.assertIsNone(verify(extra))
        self.assertIsNone(verify((80, 30, 100), later=(100,)))
        self.assertIsNone(verify((80, 30, 100), later=(100, 50)))

    def test_unread_virtual_output_and_blind_interval(self):
        from tools.check_xh1_contrast_age import compare, observations, retreat, summary
        from tools.xh1_live_view import FRAME
        rows = list(observations())
        self.assertEqual(len(rows), 20)
        archived = [compare(*scan, scan[0]["target"]) for scan in rows]
        self.assertEqual(summary(archived, 3), (3, 0, 162.05))
        self.assertTrue(all(r[2] == r[3] for r in archived))
        self.assertTrue(all(2*FRAME < r["tick"]-extra[0] < 3*FRAME
                            for r, _, _, extra in rows))
        for name, worse in (("move_1", 2), ("delayed-move", 0)):
            scan = [s for s in rows if s[0]["run"] == name][-1]
            changes = [retreat(*scan, i) for i in range(9)]
            self.assertEqual(summary(changes, 3)[:2], (3, worse))
            self.assertIsNotNone(changes[6][3])
            self.assertEqual(changes[6][3], changes[6][2])
            self.assertIsNone(changes[5][3])
            for lag, kept in ((0, 1), (FRAME, 2), (10*FRAME, 3)):
                rows_at_lag = [retreat(*scan, i, lag=lag) for i in range(9)]
                self.assertEqual(summary(rows_at_lag, 3)[0], kept)
            with self.assertRaises(ValueError):
                retreat(*scan, 0, lag=-1)
