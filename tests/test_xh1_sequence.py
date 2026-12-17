"""Check the full archived AF-C hold and the limit of a single substitution."""
import hashlib
import unittest

from tools.check_xh1_sequence import compare, drives, render, selection
from tools.xh1_live_view import score_tracking


class SequenceTest(unittest.TestCase):
    def test_rendered_positions(self):
        # SHA-256 of decimal "tick,position\n" per archived XH1 target line.
        moving = "c38a3ddd50caf2e9b034cadf00467d01b954dae6bf141dda790863527c802043"
        expected = dict(
            fixed="382d3354d5400641edf6cfcd4aa77620d692b7ac95a9b139c73827a0b5fc6d04",
            move=moving, occluded=moving,
            reverse="0ca516ab1558bcdd023cf27a4e812b197624021119664bd91b4db2db68ebfa4a")
        for profile, digest in expected.items():
            frames = list(render(drives(profile), {}))
            self.assertEqual(len(frames), 344)
            data = "".join(f"{tick},{x}\n" for tick, x in frames)
            self.assertEqual(hashlib.sha256(data.encode()).hexdigest(), digest)

    def test_following_rescan(self):
        results = {r["profile"]: r for r in compare()}
        for profile in ("fixed", "reverse"):
            self.assertFalse(results[profile]["change"])
        for profile in ("move", "occluded"):
            row = results[profile]
            self.assertEqual(row["change"], {3025107416: 1434})
            replay = row["replay"]
            self.assertEqual(replay["missed_frames"], 29)
            self.assertEqual(replay["first_three_in_tolerance_ticks"], 18400000)
            self.assertGreater(replay["mean_absolute_error"], row["baseline"]["mean_absolute_error"])
            self.assertEqual(replay["release_error"], 640)
            frames = dict(render(drives(profile), row["change"]))
            self.assertEqual(frames[3030400000], 1497)  # Depart from 1434, not 1278.

    def test_loss_on_either_decision_prevents_change(self):
        for index in (0, 1):
            self.assertFalse(selection("move", drives("move"), drop=index))
            self.assertFalse(selection("move", drives("move"), drop=index, gaussian=True))

    def test_gaussian_branch_keeps_following_rescan(self):
        for name in ("move", "occluded", "fixed", "reverse"):
            rows = drives(name)
            change = selection(name, rows, gaussian=True)
            if name in ("fixed", "reverse"):
                self.assertFalse(change)
                continue
            self.assertEqual(change, {3025107416: 1408})
            score = score_tracking(render(rows, change), name)
            self.assertEqual(score["mean_absolute_error"], 432.44)
            self.assertEqual(score["missed_frames"], 29)
            self.assertEqual(score["release_error"], 640)

    def test_gaussian_shape_and_age_controls(self):
        from tools.observe_xh1_focus import gaussian_peak
        from tools.xh1_live_view import grating_score
        for center in (1340, 1408, 1515, 1620, 1690):
            points = [(x, grating_score(x-center)) for x in (1138, 1515, 1905, 2048)]
            later = [points[-1][1]]*2
            self.assertEqual(gaussian_peak(points, later), center)
            self.assertIsNone(gaussian_peak(points, [later[0], 0]))
            self.assertIsNone(gaussian_peak(points[:3], [points[2][1]]*2))
            for value in (0, 2*later[0]):
                self.assertIsNone(gaussian_peak(points[:3]+[(2048, value)], [value]*2))

    def test_single_destination_limit(self):
        # An oracle sweep for this trace only. No target supplied to the selector.
        rows = drives("move")
        tick, _, guest, _ = rows[-3]
        self.assertEqual((tick, guest), (3025107416, 1278))
        scores = [score_tracking(render(rows, {tick: x}), "move")
                  for x in range(guest-256, guest+257)]
        self.assertEqual(min(s["missed_frames"] for s in scores), 29)
        self.assertEqual({s["release_error"] for s in scores}, {640})
