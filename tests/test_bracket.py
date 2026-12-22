"""Checks on generated focus sequences, including native Mac controls."""
import json
from io import BytesIO
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

try:
    from PIL import Image, ImageFilter
except ImportError:
    Image = None


NEAR, FAR = (8, 8, 88, 88), (104, 8, 184, 88)


@unittest.skipUnless(Image, "requires Pillow")
class BracketTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.paths = [Path(directory.name)/f"private{i}.jpg" for i in range(8, 15)]
        tile = Image.new("RGB", (96, 96))
        for x in range(0, 96, 20):
            tile.paste("white", (x, 0, x+10, 96))
        for i, path in enumerate(self.paths):
            photo = Image.new("RGB", (192, 96))
            for x, peak in ((0, 1), (96, 5)):
                photo.paste(tile.filter(ImageFilter.GaussianBlur(2*abs(i-peak))), (x, 0))
            photo.save(path, quality=95)

    def test_near_and_far_in_filename_order_with_embedded_previews(self):
        from tests.test_raf import container
        from xne.bracket import measure
        frames = []
        for source in self.paths:
            path = source.with_suffix(".RAF")
            path.write_bytes(container(source.read_bytes()))
            frames.append(path)
        result = measure(frames[::-1], NEAR, FAR)
        self.assertEqual(result["source"], "raf_preview")
        self.assertEqual(result["detail_order"], "near_first")
        self.assertEqual([result[k]["best_frame"] for k in ("near", "far")], [2, 6])
        self.assertEqual(measure(self.paths, FAR, NEAR)["detail_order"], "far_first")
        with self.assertRaisesRegex(ValueError, "only X-H1 RAF"):
            measure([frames[0], *self.paths[1:]], NEAR, FAR)

    def test_weak_split_and_simultaneous_peaks(self):
        from xne.bracket import measure, peak
        stable = [100]*3
        self.assertEqual(peak([.1, 1, .1], stable)["issue"], "weak_or_flat")
        self.assertEqual(peak([9, 10, 9], stable)["issue"], "weak_or_flat")
        self.assertEqual(peak([10, 4, 9], stable)["issue"], "split_peak")
        self.assertEqual(peak([10, 9, 6], stable)["band"], [1, 2])
        self.assertEqual(peak([10, 9, 6], [100, 95, 84])["issue"], "brightness_change")
        result = measure(self.paths, (8, 8, 40, 80), (44, 8, 88, 80))
        self.assertEqual(result["detail_order"], "unclear")

    def test_reject_gaps_overlap_and_changed_input(self):
        from xne.bracket import analyze, measure
        with self.assertRaisesRegex(ValueError, "consecutive"):
            measure(self.paths[::2], NEAR, FAR)
        with self.assertRaisesRegex(ValueError, "separate"):
            measure(self.paths, NEAR, NEAR)
        with self.assertRaisesRegex(ValueError, "at least 16"):
            measure(self.paths, (0, 0, 8, 80), FAR)
        job = analyze(self.paths, NEAR, FAR)
        next(job)
        self.paths[0].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            list(job)

    def test_cli_omits_names_and_preserves_originals(self):
        originals = [p.read_bytes() for p in self.paths]
        run = subprocess.run([sys.executable, "-m", "xne.bracket", *self.paths,
                              "--near", *map(str, NEAR), "--far", *map(str, FAR)],
                             check=True, capture_output=True, text=True)
        self.assertNotIn("private", run.stdout)
        self.assertEqual(json.loads(run.stdout)["detail_order"], "near_first")
        self.assertEqual([p.read_bytes() for p in self.paths], originals)

    def synthetic_raf(self, index, *, version="2.15", zoom=23):
        from tests.test_raf import container
        exif = Image.Exif()
        exif[272] = "X-H1"
        exif[305] = "Digital Camera X-H1 Ver"+version
        exif[0x8769] = {0xa434: "private lens", 0x920a: zoom, 0xa431: "private serial"}
        jpeg = BytesIO()
        with Image.open(self.paths[index]) as source:
            source.save(jpeg, "JPEG", exif=exif)
        data = container(jpeg.getvalue())
        block = bytearray(0x2552)
        struct.pack_into("<H", block, 0x2550, 4096-index*128)
        struct.pack_into("<H", block, 0x20e4, (0, 0, 3, 2, 1, 2, 2)[index])
        directory = struct.pack(">IHH", 1, 0xc000, len(block))+block
        struct.pack_into(">II", data, 92, len(data), len(directory))
        path = self.paths[index].with_suffix(".RAF")
        path.write_bytes(data+directory)
        return path

    def test_candidate_changes_are_summarized_without_values_or_identifiers(self):
        from tools.check_raf_bracket import compare
        files = [self.synthetic_raf(i) for i in range(7)]
        report = compare(files[::-1], NEAR, FAR)
        self.assertEqual(report["reported_firmware"], "2.15")
        self.assertEqual(report["detail_order"], "near_first")
        self.assertEqual(report["candidate_0x2550"], dict(up=0, down=6, same=0))
        self.assertEqual(report["candidate_0x20e4"], dict(up=2, down=2, same=2))
        self.assertNotIn("private", json.dumps(report))
        self.assertNotIn("4096", json.dumps(report))
        self.synthetic_raf(3, zoom=50)
        with self.assertRaisesRegex(ValueError, "focal length"):
            compare(files, NEAR, FAR)
        self.synthetic_raf(0, version="1.01")
        with self.assertRaisesRegex(ValueError, "predates"):
            compare(files, NEAR, FAR)

    def test_candidate_fields_reject_out_of_bounds_and_duplicate_data(self):
        from tools.check_raf_bracket import candidate_fields
        path = self.synthetic_raf(2)
        original = path.read_bytes()
        start, length = struct.unpack_from(">II", original, 92)
        for offset, value in ((92, 108), (96, length+1), (start, 2), (start, 0)):
            data = bytearray(original)
            struct.pack_into(">I", data, offset, value)
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                candidate_fields(path)
        data = bytearray(original+original[start+4:])
        struct.pack_into(">I", data, 96, 2*length-4)
        struct.pack_into(">I", data, start, 2)
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            candidate_fields(path)

    @unittest.skipUnless(os.environ.get("XNE_TEST_TK") == "1", "requires a desktop session")
    def test_window(self):
        import time
        import tkinter as tk
        from types import SimpleNamespace
        from xne.review import Review
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0.)
        errors = []
        root.report_callback_exception = lambda _, e, tb: errors.append(e)
        app = Review(root)
        app.load(self.paths)
        app.box = NEAR
        app.controls()
        root.update()
        self.assertTrue(app.bracket.winfo_ismapped())
        for cancel in (True, False):
            window = app.check_bracket()
            window.window.attributes("-alpha", 0.)
            root.update()
            left, top, width, height = window.display
            window.place(SimpleNamespace(x=left+width*.75, y=top+height*.5))
            self.assertEqual(window.far, FAR)
            window.run.invoke()
            if cancel:
                window.close()
                root.update()
                self.assertFalse(app.revealed)
        deadline = time.monotonic()+5
        while window.job and not errors and time.monotonic() < deadline:
            root.update()
            time.sleep(.005)
        self.assertFalse(errors)
        self.assertEqual(window.report["detail_order"], "near_first")
        self.assertTrue(app.revealed)
        self.assertTrue(app.check.instate(["disabled"]))
        self.assertGreaterEqual(len(window.plot.find_all()), 4)
        window.buttons["far"].invoke()
        self.assertEqual(window.index, 5)
        window.buttons["near"].invoke()
        self.assertEqual(window.index, 1)
        window.inspect(SimpleNamespace(x=window.plot.winfo_width()))
        self.assertEqual(window.index, 6)
        window.close()
        root.update()
        self.assertFalse(errors)
        self.assertEqual(app.box, NEAR)
        self.assertFalse(app.matches)
