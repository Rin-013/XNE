"""Exercise preview-only review with synthetic RAF containers, no camera files."""
from io import BytesIO
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

try:
    from PIL import Image
except ImportError:
    Image = None


def container(jpeg):
    header = bytearray(148)
    header[:16] = b"FUJIFILMCCD-RAW "
    header[28:32] = b"X-H1"
    struct.pack_into(">II", header, 84, len(header), len(jpeg))
    return header + jpeg + b"unused raw bytes"


def focused(point=(170, 95), *, orientation=1, size=(320, 240), model="X-H1", note=None):
    if note is None:
        note = b"FUJIFILM"+struct.pack("<IHHHIHH", 12, 1, 0x1023, 3, 2, *point)
    exif = Image.Exif()
    exif[272], exif[274], exif[315] = model, orientation, "private"
    exif[0x8769] = {0xa002: size[0], 0xa003: size[1], 0x927c: note}
    data = BytesIO()
    image = Image.new("RGB", (320, 240), "black")
    image.paste("white", (130, 75, 200, 140))
    image.save(data, "JPEG", exif=exif)
    return data.getvalue()


@unittest.skipUnless(Image, "requires Pillow")
class RafTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        image = Image.new("RGB", (120, 80), "gray")
        image.paste("white", (20, 10, 60, 50))
        exif = Image.Exif()
        exif[274] = 6
        exif[315] = "private"
        data = BytesIO()
        image.save(data, "JPEG", exif=exif)
        self.jpeg = self.folder/"a.jpg"
        self.jpeg.write_bytes(data.getvalue())
        self.original = container(data.getvalue())
        self.raf = self.folder/"a.RaF"
        self.raf.write_bytes(self.original)

    def test_focus_pixel_follows_orientation_without_exporting_metadata(self):
        from xne.photos import read_frame, review_frame
        for orientation, expected in enumerate(((170, 95), (149, 95), (149, 144), (170, 144),
                                                 (95, 170), (144, 170), (144, 149), (95, 149)), 1):
            jpeg = focused(orientation=orientation)
            self.raf.write_bytes(container(jpeg))
            image, point = review_frame(self.raf)
            self.assertEqual(point, expected)
            self.assertEqual(image.tobytes(), read_frame(self.raf).tobytes())
            self.assertFalse(image.info)
            self.assertFalse(image.getexif())
            self.jpeg.write_bytes(jpeg)
            standalone, marker = review_frame(self.jpeg)
            self.assertEqual(marker, expected)
            self.assertEqual(standalone.tobytes(), image.tobytes())
            self.assertFalse(standalone.info)
            self.assertFalse(standalone.getexif())

    def test_unusable_focus_pixel_does_not_block_manual_review(self):
        from xne.photos import review_frame
        header = b"FUJIFILM"+struct.pack("<I", 12)
        entry = struct.pack("<HHIHH", 0x1023, 3, 2, 170, 95)
        for options in (dict(size=(6000, 4000)), dict(model="X-T2"), dict(point=(0, 0)),
                        dict(point=(320, 95)), dict(point=(100, 240)), dict(note=b"unknown"),
                        dict(note=header+b"\x02\0"+entry), dict(note=header+b"\x02\0"+entry*2),
                        dict(note=header+b"\x01\0"+struct.pack("<HHII", 0x1023, 4, 1, 42))):
            with self.subTest(options=options):
                self.raf.write_bytes(container(focused(**options)))
                image, point = review_frame(self.raf)
                self.assertIsNone(point)
                self.assertEqual(image.size, (320, 240))

    def test_standalone_jpeg_point_requires_matching_xh1_dimensions(self):
        from xne.photos import review_frame
        for options, expected in ((dict(orientation=8), (95, 149)),
                                  (dict(size=(6000, 4000)), None),
                                  (dict(model="X-T2"), None),
                                  (dict(note=b"unknown"), None)):
            with self.subTest(options=options):
                original = focused(**options)
                self.jpeg.write_bytes(original)
                image, point = review_frame(self.jpeg)
                self.assertEqual(point, expected)
                self.assertFalse(image.info)
                self.assertFalse(image.getexif())
                self.assertEqual(self.jpeg.read_bytes(), original)

    @unittest.skipUnless(os.environ.get("XNE_TEST_TK") == "1", "requires a desktop session")
    def test_native_exposure_preview(self):
        import tkinter as tk
        import time
        from threading import Event
        from unittest.mock import patch
        from xne.review import Review

        src = self.folder/"single.RAF"
        src.write_bytes(container(focused()))
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0.)
        errors = []
        root.report_callback_exception = lambda typ, error, tb: errors.append(error)
        app = Review(root)
        app.load([src])
        root.update()
        self.assertTrue(app.proof.winfo_ismapped())
        before = app.image, app.point, app.box
        image = Image.new("RGB", (60, 40))
        mask = Image.new("L", image.size, 255)
        proof = image, mask, 2400, 38400

        def finish():
            deadline = time.monotonic()+5
            while app.exporting and time.monotonic() < deadline:
                root.update()
                time.sleep(.005)
            root.update()
            self.assertFalse(app.exporting)
            self.assertEqual(errors, [])

        with patch("xne.exposure_window.preview", side_effect=[proof, ValueError("bad TIFF"), proof]) as render:
            dialog = app.preview_raw()
            dialog.window.geometry("740x420")
            finish()
            self.assertIn("6.25%", dialog.note.cget("text"))
            self.assertLessEqual(dialog.apply.master.winfo_reqwidth(), dialog.apply.master.winfo_width())
            dialog.overlay.invoke()
            self.assertEqual(root.tk.call(str(dialog.view.photo), "get", 0, 0), (255, 0, 128))
            self.assertEqual(image.getpixel((0, 0)), (0, 0, 0))
            dialog.ev.set("-0.5")
            dialog.ev.event_generate("<<ComboboxSelected>>")
            finish()
            self.assertIn("bad TIFF", dialog.note.cget("text"))
            self.assertTrue(dialog.apply.instate(["disabled"]))
            self.assertIsNone(dialog.image)
            dialog.rolloff.invoke()
            finish()
            render.assert_called_with(src, -.5, highlights=True, original=app.sources)
            self.assertFalse(app.highlights.get())
            dialog.apply.invoke()
            self.assertEqual((app.ev.get(), app.highlights.get()), ("-0.5", True))
            self.assertEqual(before, (app.image, app.point, app.box))

        ready = Event()
        with patch("xne.exposure_window.preview", side_effect=lambda *a, **k: (ready.wait(3), proof)[1]):
            dialog = app.preview_raw()
            dialog.window.destroy()
            self.assertTrue(app.proof.instate(["disabled"]))
            ready.set()
            finish()
            self.assertFalse(app.proof.instate(["disabled"]))

        with patch("xne.exposure_window.preview", return_value=proof):
            dialog = app.preview_raw()
            finish()
            src.write_bytes(b"replaced")
            dialog.apply.invoke()
            self.assertIn("changed", dialog.note.cget("text"))
            self.assertTrue(dialog.apply.instate(["disabled"]))
            dialog.window.destroy()

    @unittest.skipUnless(os.environ.get("XNE_TEST_TK") == "1", "requires a desktop session")
    def test_native_focus_marker_and_tracking_box_are_independent(self):
        import tkinter as tk
        import time
        from unittest.mock import patch
        from xne.review import Review, follow
        paths = [self.folder/f"frame{i}.RAF" for i in range(3)]
        for path, point in zip(paths, ((170, 95), (300, 20), (0, 0))):
            path.write_bytes(container(focused(point)))
        originals = [path.read_bytes() for path in paths]
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0.)
        app = Review(root)
        root.geometry("920x620")
        app.load([paths[0]])
        root.update()
        self.assertTrue(app.develop.winfo_ismapped())
        self.assertFalse(app.denoise.winfo_ismapped())
        self.assertTrue(all(w.instate(["disabled"]) for w in
                            (app.run, app.check, app.bracket, app.use_point)))
        app.ev.set("-1")
        app.rolloff.invoke()
        app.load(paths)
        root.update()
        self.assertEqual(app.ev.get(), "0")
        self.assertFalse(app.highlights.get())
        self.assertGreaterEqual(app.raw.winfo_width(), app.raw.winfo_reqwidth())
        self.assertGreater(app.list.winfo_height(), 50)
        app.list.selection_set("1")
        root.update()
        self.assertEqual(app.index, 1)
        self.assertTrue(app.use_point.instate(["disabled"]))
        self.assertIn("frame 2", app.develop.cget("text"))
        app.ev.set("-0.5")
        app.rolloff.invoke()
        dest = self.folder/"single.tif"
        with (patch("tkinter.filedialog.asksaveasfilename", side_effect=["", str(dest)]),
              patch("xne.raw_burst.develop", return_value=None) as export):
            app.develop.invoke()
            export.assert_not_called()
            app.develop.invoke()
            deadline = time.monotonic()+5
            while app.exporting and time.monotonic() < deadline:
                root.update()
                time.sleep(.005)
            self.assertFalse(app.exporting)
            self.assertIn("single.tif", app.note.cget("text"))
            export.assert_called_once_with(paths[1], dest, original=(app.sources[1],),
                                           ev=-.5, highlights=True)
        app.list.selection_set("0")
        root.update()
        self.assertFalse(app.view.find_withtag("raf_point"))
        app.marker.invoke()
        self.assertIsNone(app.box)
        self.assertTrue(app.view.find_withtag("raf_point"))
        app.use_point.invoke()
        self.assertEqual(app.box, (106, 31, 234, 159))
        app.list.selection_set("1")
        root.update()
        self.assertEqual(app.index, 0)
        app.run.invoke()
        deadline = time.monotonic()+10
        while app.job and time.monotonic() < deadline:
            root.update()
            time.sleep(.005)
        self.assertEqual(len(app.matches), 3)
        app.show(1)
        self.assertTrue(app.use_point.instate(["disabled"]))
        self.assertEqual(app.point, (300, 20))
        self.assertEqual(app.matches, list(follow(paths, (106, 31, 234, 159))))
        self.assertEqual(app.box, app.matches[1].box)
        left, top, w, h = app.display
        x, y, _, _ = app.view.coords("raf_point")
        self.assertAlmostEqual(x+7, left+300.5*w/320)
        self.assertAlmostEqual(y+7, top+20.5*h/240)
        self.assertTrue(app.denoise.winfo_ismapped())
        from xne.review import Match
        app.matches[2] = Match(None, None, True, False)
        app.show(2)
        app.exclude.invoke()
        self.assertIn(2, app.excluded)
        self.assertTrue(app.denoise.instate(["disabled"]))
        app.show(1)
        self.assertIn("2 RAFs using frame 2", app.denoise.cget("text"))
        dest = self.folder/"test.tif"
        with (patch("tkinter.filedialog.asksaveasfilename", side_effect=["", str(dest), str(dest)]),
              patch("xne.raw_burst.denoise", side_effect=[.75, ValueError("alignment failed")]) as save):
            app.denoise.invoke()
            save.assert_not_called()
            for expected in ("75.0%", "alignment failed"):
                app.denoise.invoke()
                deadline = time.monotonic()+5
                while app.exporting and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.005)
                self.assertFalse(app.exporting)
                self.assertTrue(app.choose.instate(["!disabled"]))
                self.assertIn(expected, app.note.cget("text"))
                save.assert_called_with([paths[1], paths[0]], dest, original=(app.sources[1], app.sources[0]),
                                        ev=-.5, highlights=True)
        app.detail.invoke()
        self.assertFalse(app.view.find_withtag("raf_point"))
        app.detail.invoke()
        app.show(2)
        self.assertIsNone(app.point)
        self.assertFalse(app.view.find_withtag("raf_point"))
        app.new.invoke()
        self.assertFalse(app.show_point.get())
        self.assertEqual([path.read_bytes() for path in paths], originals)
        photos = [self.folder/f"frame{i}.JPG" for i in range(2)]
        for path in photos:
            path.write_bytes(focused(orientation=8))
        app.load(photos)
        root.update()
        self.assertTrue(app.marker.winfo_ismapped())
        self.assertFalse(app.denoise.winfo_ismapped())
        self.assertFalse(app.raw.winfo_ismapped())
        self.assertEqual(app.use_point.cget("text"), "Start at JPEG point")
        app.use_point.invoke()
        self.assertEqual(app.box, (31, 85, 159, 213))
        self.assertTrue(app.view.find_withtag("raf_point"))

    def test_orientation_and_private_overlay(self):
        from xne.review import oriented
        from xne.sharpness import rank
        image = oriented(self.raf)
        self.assertEqual(image.size, (80, 120))
        self.assertEqual(image.tobytes(), oriented(self.jpeg).tobytes())
        self.assertFalse(image.info)
        self.assertEqual(rank([self.raf])[0][0], rank([self.jpeg])[0][0])
        output = self.folder/"overlay.png"
        result = subprocess.run([sys.executable, "-m", "xne.sharpness", self.raf,
                                 "--preview", output], check=True, capture_output=True)
        self.assertIn(b"embedded", result.stderr)
        with Image.open(output) as preview:
            self.assertEqual(preview.size, (80, 120))
            self.assertFalse(preview.getexif())
        self.assertNotIn(b"private", output.read_bytes())
        self.assertEqual(self.raf.read_bytes(), self.original)

    def test_malformed_and_mixed_sources(self):
        from xne.review import ordered, oriented
        from xne.sharpness import rank
        for fn in (ordered, rank):
            with self.assertRaisesRegex(ValueError, "only X-H1 RAF"):
                fn([self.jpeg, self.raf])
        other = self.folder/"b.raf"
        for offset, data in ((0, b"bad"), (28, b"X-T2"), (84, struct.pack(">I", 8)),
                             (88, struct.pack(">I", 2**32-1)), (148, b"bad")):
            content = self.original.copy()
            content[offset:offset+len(data)] = data
            other.write_bytes(content)
            with self.assertRaises(ValueError):
                oriented(other)
        for data in (self.original[:16], self.original[:-40], container(b"abc")):
            other.write_bytes(data)
            with self.assertRaises(ValueError):
                oriented(other)

    def test_sustained_detail_requires_preview_references(self):
        from xne.burst import measure

        sharp = [self.folder/f"sharp{i}.RAF" for i in range(2)]
        soft = [self.folder/f"soft{i}.RAF" for i in range(2)]
        frame = self.folder/"DSCF001.RAF"
        for path in [*sharp, frame]:
            path.write_bytes(self.original)
        buf = BytesIO()
        Image.new("RGB", (80, 120), "gray").save(buf, "JPEG")
        for path in soft:
            path.write_bytes(container(buf.getvalue()))
        report = measure([frame], sharp, soft)
        self.assertEqual(report["source"], "raf_preview")
        self.assertEqual(report["fraction_passing"], 1)
        with self.assertRaisesRegex(ValueError, "only X-H1 RAF"):
            measure([frame], [sharp[0], self.jpeg], soft)

    def test_identical_tracking_and_labels(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("requires NumPy")
        from tools.check_tracking import generate
        from xne.burst_check import Label, compare
        from xne.review import follow

        labels = generate(self.folder, 213000, "gap")
        paths = list(labels)
        previews = [p.with_suffix(".RAF") for p in paths]
        for p, preview in zip(paths, previews):
            with Image.open(p) as source:
                rgb = source.convert("RGB")
            rgb.save(p, quality=92)
            preview.write_bytes(container(p.read_bytes()))
        grades = [Label("sharp" if blur <= .7 else "soft", box) if box else Label("absent")
                  for box, _, blur in labels.values()]

        def results(inputs):
            job = compare(inputs, grades, low_light=True)
            with self.assertRaises(StopIteration) as done:
                while True:
                    next(job)
            report = done.exception.value
            for method in report["methods"].values():
                del method["ms_per_file"]
            return report

        first = grades[0].box
        self.assertEqual(list(follow(paths, first)), list(follow(previews, first)))
        report = results(previews)
        self.assertEqual(report.pop("source"), "raf_preview")
        self.assertEqual(report, results(paths))
