"""Exercise burst review on generated images only, with optional native UI tests."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    import numpy
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipUnless(Image, "optional Pillow and NumPy dependencies")
class ReviewTests(unittest.TestCase):
    def test_reverse_drag_across_letterbox_and_clamped_recenter(self):
        from xne.review import image_point, selection, recenter
        size = (401, 250)
        display = (10, 70, 200, 125)
        a = image_point((259, 198), display, size)
        b = image_point((30, 0), display, size)
        self.assertEqual(selection(a, b), (40, 0, 401, 250))
        self.assertEqual(recenter((5, 7, 85, 72), (389, 4), size), (321, 0, 401, 65))
        with self.assertRaises(ValueError):
            selection(a, a)

    def test_filename_order_and_duplicate_rejection(self):
        from xne.review import ordered
        paths = [Path("DSCF10.JPG"), Path("DSCF2.JPG")]
        self.assertEqual(ordered(paths), paths[::-1])
        for bad in (paths[:1], paths*2, [paths[0], Path("other/DSCF10.JPG")]):
            with self.assertRaises(ValueError):
                ordered(bad)

    def test_preview_uses_same_orientation_as_tracking(self):
        from xne.review import oriented
        with TemporaryDirectory() as folder:
            path = Path(folder) / "one.png"
            image = Image.new("RGB", (100, 60))
            image.putpixel((20, 10), (255, 255, 255))
            exif = Image.Exif()
            exif[274] = 6
            image.save(path, exif=exif)
            result = oriented(path)
            self.assertEqual(result.size, (60, 100))
            self.assertEqual(result.getpixel((49, 20)), (255, 255, 255))

    def test_suggested_pick_preserves_ties_and_ignores_misses(self):
        from xne.review import Match, suggested
        m = Match(1., (0, 0, 80, 60), False, False)
        matches = [m, Match(None, None, True, False), m]
        self.assertEqual(suggested(matches, set()), 0)
        self.assertEqual(suggested(matches, {0}), 2)
        self.assertIsNone(suggested(matches, {0, 2}))

    def test_recent_pick_stays_within_four_files(self):
        from xne.review import Match, suggested
        matches = [Match(score, None if score is None else (0, 0, 80, 60), False, False)
                   for score in (20, 9, None, 9, 5, 22)]
        self.assertEqual(suggested(matches, set(), ending_at=4), 3)
        self.assertEqual(suggested(matches, {3}, ending_at=4), 1)
        self.assertIsNone(suggested(matches, {1, 3, 4}, ending_at=4))
        self.assertEqual(suggested(matches, set(), ending_at=1), 0)
        with self.assertRaises(ValueError):
            suggested(matches, set(), ending_at=-1)

    def test_detours_stop_at_manual_marks(self):
        from dataclasses import replace
        from xne.review import Match, detours
        rows = [Match(1., (i*10, y, i*10+100, y+100), False, i == 0)
                for i, y in enumerate((0, 0, 0, 30, 30, 0, 0, 0))]
        self.assertEqual(detours(rows), {3, 4})
        rows[3] = replace(rows[3], anchor=True)
        self.assertEqual(detours(rows), set())

    def test_all_matches_after_a_gap_flagged_until_manual_mark(self):
        from xne.review import follow
        from tools.check_tracking import generate
        with TemporaryDirectory() as tmp:
            labels = generate(Path(tmp), 213000, "replacement")
            paths = list(labels)
            rows = list(follow(paths, labels[paths[0]][0], low_light=True, reacquire=True))
            self.assertEqual(len(rows), 8)
            self.assertTrue(all(m.box is None for m in rows[2:6]))
            self.assertTrue(all(m.after_gap and m.box for m in rows[6:]))
            rows[6:] = follow(paths[6:], labels[paths[6]][1], low_light=True)
            self.assertTrue(rows[6].anchor)
            self.assertFalse(any(m.after_gap for m in rows[6:]))

    @unittest.skipUnless(os.environ.get("XNE_TEST_TK") == "1", "requires a desktop session")
    def test_native_burst_review(self):
        import tkinter as tk
        import time
        from xne.review import Review
        from tools.check_tracking import generate

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0.0)
        errors = []
        root.report_callback_exception = lambda typ, error, tb: errors.append(error)
        app = Review(root)

        def finish():
            deadline = time.monotonic()+10
            while app.job and not errors and time.monotonic() < deadline:
                root.update()
                time.sleep(.005)
            self.assertEqual(errors, [])
            self.assertIsNone(app.job)

        def click(event, x, y):
            left, top, w, h = app.display
            app.view.event_generate(event, x=left+round(x*w/app.image.width),
                                    y=top+round(y*h/app.image.height))
            root.update()

        with TemporaryDirectory() as tmp:
            labels = generate(Path(tmp), 213000, "gap")
            paths = list(labels)
            originals = [p.read_bytes() for p in paths]
            root.update()
            app.load([paths[0], paths[2]])
            self.assertEqual(app.list.set("1", "check"), "Gap before")
            self.assertIn("numbering", app.note.cget("text"))
            app.load(paths[::-1])
            root.update()
            self.assertEqual(app.list.set("1", "check"), "")
            self.assertEqual(app.paths, paths)
            self.assertTrue(app.run.instate(["disabled"]))
            x, y, r, b = labels[paths[0]][0]
            click("<ButtonPress-1>", r, b)
            click("<B1-Motion>", x, y)
            click("<ButtonRelease-1>", x, y)
            self.assertEqual(app.box, (x, y, r, b))
            app.search.invoke()
            app.dark.invoke()
            app.run.invoke()
            self.assertTrue(app.choose.instate(["disabled"]))
            app.run.invoke()
            self.assertIsNone(app.job)
            self.assertEqual(app.matches, [])
            app.run.invoke()
            finish()
            self.assertEqual(len(app.matches), 8, app.note.cget("text"))
            self.assertFalse(app.check.winfo_ismapped())
            self.assertTrue(app.recent.winfo_ismapped())
            app.show(4)
            self.assertEqual(app.recent.cget("text"), "Frames 2–5  •  Best is 2")
            app.recent.invoke()
            self.assertEqual(app.index, 1)
            app.exclude.invoke()
            app.show(4)
            self.assertTrue(app.recent.instate(["disabled"]))
            self.assertIn("No pick", app.recent.cget("text"))
            app.show(1)
            app.exclude.invoke()
            self.assertEqual(app.list.set("6", "check"), "Check ID")
            app.list.selection_set("6")
            root.update()
            self.assertEqual(app.index, 6)
            self.assertIn("look-alike", app.note.cget("text"))
            app.exclude.invoke()
            self.assertIn(6, app.excluded)
            app.best.invoke()
            self.assertNotEqual(app.index, 6)
            app.show(6)
            app.exclude.invoke()
            saved = app.matches[:6]
            app.detail.invoke()
            self.assertTrue(app.zoom)
            self.assertEqual(app.view.photo.width(), min(640, app.view.winfo_width()))
            app.fix.invoke()
            self.assertFalse(app.zoom)
            x, y, r, b = labels[paths[6]][0]
            click("<ButtonPress-1>", (x+r)//2, (y+b)//2)
            finish()
            self.assertEqual(app.matches[:6], saved)
            self.assertEqual(app.matches[6].box, (x, y, r, b))
            self.assertEqual(app.list.set("6", "check"), "Marked")
            self.assertFalse(app.matches[7].after_gap)
            app.new.invoke()
            root.update()
            self.assertFalse(app.recent.winfo_ismapped())
            self.assertTrue(app.check.winfo_ismapped())
            self.assertEqual(app.index, 0)
            self.assertIsNone(app.box)
            self.assertFalse(app.matches)
            self.assertEqual([p.read_bytes() for p in paths], originals)
            parallel = generate(Path(tmp), 220000, "parallel")
            app.load(list(parallel))
            app.box = next(iter(parallel.values()))[0]
            app.rank()
            finish()
            app.show(4)
            self.assertEqual(app.list.set("4", "check"), "Check ID")
            self.assertIn("Check ID", app.recent.cget("text"))
            self.assertIn("path change", app.note.cget("text"))
            turning = generate(Path(tmp), 316000, "turn")
            app.load(list(turning))
            app.box = next(iter(turning.values()))[0]
            app.turns.invoke()
            self.assertTrue(app.rotate.get())
            app.rank()
            self.assertTrue(app.turns.instate(["disabled"]))
            finish()
            self.assertTrue(all(m.box for m in app.matches))
            self.assertEqual(len(app.matches), 8)
            self.assertEqual(errors, [])
