import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from PIL import Image, ImageFilter
except ImportError:
    Image = None


@unittest.skipUnless(Image, "optional Pillow dependency")
class BurstTests(unittest.TestCase):
    def setUp(self):
        from xne.burst import measure
        self.measure = measure
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.edge = Image.new("L", (64, 64))
        self.edge.paste(255, (32, 0, 64, 64))
        self.sharp = [self.file("sharp1", 0), self.file("sharp2", .2)]
        self.soft = [self.file("soft1", 3), self.file("soft2", 4)]

    def file(self, stem, radius):
        path = self.folder / (stem + ".png")
        self.edge.filter(ImageFilter.GaussianBlur(radius)).save(path)
        return path

    def test_order_gaps_and_resets(self):
        frames = [self.file(f"DSCF{i}", 4 if i == 12 else 0)
                  for i in (9, 8, 11, 12, 15, 14, 13)]
        r = self.measure(frames, self.sharp, self.soft)
        self.assertEqual([row["frame"] for row in r["frames"]], [1, 2, 4, 5, 6, 7, 8])
        self.assertEqual(r["missing"], 1)
        self.assertEqual(r["first_confirmed_frame"], 8)
        self.assertEqual(r["longest_run"], 3)
        self.assertEqual(r["fraction_passing"], 6/7)
        self.assertIsNone(self.measure(frames[:3], self.sharp, self.soft)["first_confirmed_frame"])

    def test_invalid_series_and_calibration(self):
        frames = [self.file("A1", 0)]
        for other in ("B2", "A01", "plain"):
            with self.assertRaises(ValueError):
                self.measure(frames + [self.file(other, 0)], self.sharp, self.soft)
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.measure(frames, self.soft, self.sharp)
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.measure(frames, self.sharp, self.soft, (0, 0, 10, 10))
        with self.assertRaisesRegex(ValueError, "separate"):
            self.measure(self.sharp, self.sharp, self.soft)
        with self.assertRaisesRegex(ValueError, "references"):
            self.measure(frames, self.sharp[:1], self.soft)

    def test_command_is_read_only_and_omits_names(self):
        frames = [self.file(f"private{i}", 0) for i in (101, 102, 103)]
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        run = subprocess.run([sys.executable, "-m", "xne.burst", *frames,
                              "--sharp", *self.sharp, "--soft", *self.soft],
                             check=True, capture_output=True, text=True)
        self.assertNotIn("private", run.stdout)
        self.assertEqual(json.loads(run.stdout)["first_confirmed_frame"], 3)
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})

    def test_reject_gross_pixel_noise_mismatch(self):
        path = self.folder / "frame1.png"
        pattern = bytes(255*((x+y) % 2) for y in range(64) for x in range(64))
        Image.frombytes("L", (64, 64), pattern).save(path)
        with self.assertRaisesRegex(ValueError, "noise"):
            self.measure([path], self.sharp, self.soft)
