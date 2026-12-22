"""Independent human labels stay out of XNE's automatic burst ranking."""
import json
import os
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
    def test_clean_return_requires_no_false_match_and_first_visible_hit(self):
        from xne.burst_check import Label, score
        box = (0, 0, 40, 40)
        other = (40, 0, 80, 40)
        seen, absent = Label("soft", box), Label("absent")
        labels = [seen, absent, absent, seen, absent, seen, absent, seen, absent, seen]
        boxes = [box, None, None, box, other, box, None, None, None, other]
        results = score(labels, [(1 if b else None, b) for b in boxes])
        self.assertEqual(results["returns"], [
            dict(first_absent=2, frame=4, result="matched", false_matches=0, clean=True),
            dict(first_absent=5, frame=6, result="matched", false_matches=1, clean=False),
            dict(first_absent=7, frame=8, result="missed", false_matches=0, clean=False),
            dict(first_absent=9, frame=10, result="off_target", false_matches=0, clean=False)])

    def test_unknown_or_unfinished_absence_is_not_a_return(self):
        from xne.burst_check import Label, score
        box = (0, 0, 20, 20)
        seen, absent, unsure = Label("sharp", box), Label("absent"), Label("unsure")
        labels = [seen, absent, unsure, seen, unsure, absent, absent, seen, absent]
        result = score(labels, [(1, box)]*len(labels))
        self.assertEqual(result["returns"], [])
        self.assertEqual(result["false_matches"], 4)

    def test_numbering_breaks_exclude_only_returns_spanning_them(self):
        from xne.burst_check import Label, numbering_breaks, score
        names = ("DSCF0008.JPG", "DSCF0010.JPG", "DSCF10.png", "other11.jpg", "other12.jpg")
        self.assertEqual(numbering_breaks(map(Path, names)),
                         {1: "Gap before", 2: "Same number", 3: "New prefix"})
        box = (0, 0, 20, 20)
        seen, absent = Label("sharp", box), Label("absent")
        labels = [seen, absent, absent, seen, absent, seen]
        rows = [(1, box) if label.box else (None, None) for label in labels]
        for i in (1, 2, 3):
            events = score(labels, rows, breaks={i})["returns"]
            self.assertEqual([e["frame"] for e in events], [6])
        self.assertEqual([e["frame"] for e in score(labels, rows, breaks={4})["returns"]], [4])

    def test_shared_images_match_three_independent_runs(self):
        from unittest.mock import patch
        from tools.check_tracking import generate
        from xne.burst_check import Label, compare, predictions, score
        from xne.photos import read_frame
        with TemporaryDirectory() as folder:
            data = generate(Path(folder), 264001, "gap")
            labels = [Label("soft", box) if box else Label("absent")
                      for box, _, _ in data.values()]
            for low_light in (False, True):
                with patch("xne.sharpness.read_frame", wraps=read_frame) as read:
                    _, report = finish(compare(data, labels, low_light=low_light))
                    self.assertEqual([call.args[0] for call in read.call_args_list], list(data))
                for name, actual in report["methods"].items():
                    separate = predictions(data, labels[0].box, name, low_light)
                    expected = score(labels, [(value, box) for value, _, box in separate])
                    self.assertGreater(actual.pop("ms_per_file"), 0)
                    self.assertEqual(actual, expected)

    def test_cancellation_closes_current_image_without_decoding_the_rest(self):
        from unittest.mock import patch
        from tools.check_tracking import generate
        from xne.burst_check import Label, compare
        from xne.photos import read_frame
        with TemporaryDirectory() as folder:
            data = generate(Path(folder), 264002, "move")
            labels = [Label("soft", box) for box, _, _ in data.values()]
            image = read_frame(next(iter(data)))
            with patch("xne.sharpness.read_frame", return_value=image) as read:
                job = compare(data, labels)
                self.assertEqual(next(job), (1, 3*len(data)))
                job.close()
                self.assertEqual(read.call_count, 1)
                with self.assertRaises(ValueError):
                    image.getpixel((0, 0))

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
            self.assertEqual(original["methods"]["wider"]["returns"], [
                dict(first_absent=3, frame=7, result="matched", false_matches=0, clean=True)])
            self.assertFalse(changed["methods"]["wider"]["returns"])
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

    def test_changed_export_invalidates_comparison(self):
        from xne.burst_check import Label, compare, snapshot
        from tools.check_tracking import generate
        with TemporaryDirectory() as folder:
            data = generate(Path(folder), 213000, "move")
            paths = list(data)
            labels = [Label("soft", box) for box, _, _ in data.values()]
            before = snapshot(paths)
            check = compare(paths, labels, original=before)
            for _ in range(3*len(paths)):
                next(check)
            paths[3].write_bytes(b"replaced")
            with self.assertRaisesRegex(ValueError, "during comparison"):
                next(check)
            with self.assertRaisesRegex(ValueError, "during labeling"):
                next(compare(paths, labels, original=before))

    @unittest.skipUnless(os.environ.get("XNE_TEST_TK") == "1", "requires a desktop session")
    def test_label_window_locks_grades_and_never_edits_review(self):
        import tkinter as tk
        import time
        from types import SimpleNamespace
        from unittest.mock import patch
        from xne.review import Review
        from tools.check_tracking import generate

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0.0)
        errors = []
        root.report_callback_exception = lambda typ, error, tb: errors.append(error)
        app = Review(root)
        with TemporaryDirectory() as tmp:
            labels = generate(Path(tmp), 213000, "gap")
            paths = list(labels)
            app.load(paths)
            root.update()
            app.box = labels[paths[0]][0]
            app.controls()
            self.assertTrue(app.check.instate(["!disabled"]))
            test = app.check_picks()
            test.window.attributes("-alpha", 0.)
            root.update()
            self.assertTrue(test.run.instate(["disabled"]))
            self.assertTrue(test.grades["unsure"].instate(["disabled"]))
            self.assertGreaterEqual(test.window.winfo_width(), test.window.winfo_reqwidth())
            for i, (truth, _, blur) in enumerate(labels.values()):
                self.assertEqual(test.index, i)
                self.assertFalse(test.report)
                if i and truth:
                    self.assertTrue(test.grades["sharp"].instate(["disabled"]))
                    l, t, w, h = test.display
                    point = SimpleNamespace(x=l+round(w*(truth[0]+truth[2])/1280),
                                            y=t+round(h*(truth[1]+truth[3])/960))
                    test.center(point)
                    test.zoom_button.invoke()
                    self.assertTrue(test.zoom)
                test.grades[("sharp" if blur <= .7 else "soft") if truth else "absent"].invoke()
                root.update()
            self.assertTrue(test.run.instate(["!disabled"]))
            test.center(point)
            self.assertTrue(test.run.instate(["disabled"]))
            test.grades["unsure"].invoke()
            frozen = list(test.labels)
            test.run.invoke()
            test.close()
            root.update()
            self.assertFalse(app.revealed)
            self.assertIsNone(test.report)
            app.turns.invoke()
            test = app.check_picks()
            test.window.attributes("-alpha", 0.)
            test.labels = frozen
            test.draw()
            test.run.invoke()
            self.assertTrue(test.grades["absent"].instate(["disabled"]))
            deadline = time.monotonic()+10
            while not test.report and not errors and time.monotonic() < deadline:
                root.update()
                time.sleep(.004)
            root.update()
            self.assertFalse(errors)
            self.assertEqual(test.report["labels"][-1], "unsure")
            self.assertGreaterEqual(test.window.winfo_width(), test.window.winfo_reqwidth())
            self.assertGreaterEqual(test.window.winfo_height(), test.window.winfo_reqheight())
            panel, = test.window.winfo_children()
            labels_shown = [cell.cget("text") for group in panel.winfo_children()
                            for cell in group.winfo_children()]
            self.assertIn("Clean returns", labels_shown)
            self.assertIn("Turns", labels_shown)
            self.assertIn("Wide turns", labels_shown)
            self.assertIn("1 / 1", labels_shown)
            self.assertTrue(app.check.instate(["disabled"]))
            self.assertFalse(app.matches or app.excluded)
            dest = Path(tmp)/"out.json"
            with patch("xne.label_window.filedialog.asksaveasfilename", return_value=str(dest)):
                test.save()
                test.save()
            self.assertIn("No file was replaced", test.note.cget("text"))
            self.assertEqual(json.loads(dest.read_text()), test.report)
            test.window.destroy()
            app.reset()
            self.assertTrue(app.revealed)
