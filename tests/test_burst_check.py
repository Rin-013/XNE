"""Independent human labels stay out of XNE's automatic burst ranking."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    from PIL import Image
    import numpy
except ImportError:
    Image = None


def finish(steps):
    progress = []
    while True:
        try:
            progress.append(next(steps))
        except StopIteration as done:
            return progress, done.value


@unittest.skipUnless(Image, "optional Pillow and NumPy")
class BurstCheckTests(unittest.TestCase):
    def test_template_and_unknown_winner(self):
        from xne.burst_check import Label, score
        box = (0, 0, 7, 10)
        labels = [Label("soft", box), Label("sharp", box), Label("unsure")]
        tied = score(labels, [(2., box), (2., box), (None, None)])
        self.assertEqual((tied["pick"], tied["outcome"], tied["matched"]), (1, "soft", 1))
        unknown = score(labels, [(1., box), (2., box), (3., box)])
        self.assertEqual((unknown["pick"], unknown["outcome"]), (3, "unknown"))
        self.assertEqual(unknown["false_matches"], 0)

    def test_exact_overlap_boundary_missed_and_absent(self):
        from xne.burst_check import Label, score
        box = (0, 0, 7, 10)
        labels = [Label("sharp", box)]*4+[Label("absent")]*2
        rows = [(1., box), (2., (1, 0, 8, 10)), (3., (2, 0, 9, 10)),
                (None, None), (4., box), (None, None)]
        result = score(labels, rows)
        self.assertEqual(result["results"], ["matched", "matched", "off_target", "missed",
                                             "false_match", "clear"])
        self.assertEqual([result[k] for k in ("matched", "missed", "off_target", "false_matches")],
                         [1, 1, 1, 1])
        self.assertEqual(result["outcome"], "false_match")

    def test_relabeling_a_return_cannot_change_the_pick(self):
        from tools.check_tracking import generate
        from xne.burst_check import Label, compare, save_report
        with TemporaryDirectory() as folder:
            paths = generate(Path(folder), 213000, "gap")
            labels = [Label("sharp" if blur <= .7 else "soft", box) if box else Label("absent")
                      for box, _, blur in paths.values()]
            raw = [path.read_bytes() for path in paths]
            steps, original = finish(compare(paths, labels, low_light=True))
            self.assertEqual(steps, [(i, 24) for i in range(1, 25)])
            labels[-2:] = [Label("absent")]*2
            _, changed = finish(compare(paths, labels, low_light=True))
            for name in ("fixed", "track", "wider"):
                a, b = original["methods"][name], changed["methods"][name]
                self.assertEqual(a["pick"], b["pick"])
                self.assertEqual(a["results"][:-2], b["results"][:-2])
            self.assertEqual(original["methods"]["wider"]["results"][-2:], ["matched"]*2)
            self.assertEqual(changed["methods"]["wider"]["results"][-2:], ["false_match"]*2)
            self.assertEqual(original["visible_after_first"], 3)
            self.assertEqual(changed["visible_after_first"], 1)
            report = Path(folder)/"check.json"
            save_report(report, original)
            self.assertEqual(json.loads(report.read_text()), original)
            self.assertNotIn(".jpg", report.read_text())
            self.assertNotIn(folder, report.read_text())
            with self.assertRaises(FileExistsError):
                save_report(report, changed)
            self.assertEqual(raw, [path.read_bytes() for path in paths])

    def test_incomplete_labels_or_reused_files_fail_before_results(self):
        from xne.burst_check import Label, compare
        with TemporaryDirectory() as folder:
            path = Path(folder)/"empty"
            path.touch()
            label = Label("sharp", (0, 0, 20, 20))
            for labels in ([label], [label, None], [Label("unsure"), label], [label, label]):
                with self.assertRaises(ValueError):
                    next(compare([path, path], labels))
            with self.assertRaises(ValueError):
                Label("absent", label.box)
