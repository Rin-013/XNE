"""Offline moving-subject burst selection on generated images."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
except ImportError:
    np = None


@unittest.skipUnless(np, "tracking needs NumPy and Pillow")
class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.subject = Image.new("L", (64, 64), 26)
        draw = ImageDraw.Draw(self.subject)
        draw.ellipse((7, 12, 27, 48), fill=60)
        draw.rectangle((40, 16, 49, 50), fill=5)
        draw.line((13, 45, 46, 14), fill=62, width=4)
        self.box = (24, 12, 88, 76)

    def test_correlation_matches_direct_windows(self):
        from xne.tracking import _correlation
        rng = np.random.default_rng(300)
        image = rng.integers(0, 256, (12, 15)).astype(float)
        patch = image[3:9, 8:13]
        actual = _correlation(image, patch-patch.mean())
        expected = np.array([[np.corrcoef(patch.ravel(), image[y:y+6, x:x+5].ravel())[0, 1]
                              for x in range(11)] for y in range(7)])
        np.testing.assert_allclose(actual, expected, atol=1e-12)
        self.assertFalse(_correlation(image*0, patch-patch.mean()).any())

    def test_ambiguity_and_recovery(self):
        from xne.tracking import Tracker
        image = Image.new("L", (192, 88), 26)
        with self.assertRaises(ValueError):
            Tracker(image, self.box)
        image.paste(self.subject, (64, 12))
        tracker = Tracker(image, (64, 12, 128, 76))
        pair = Image.new("L", image.size, 26)
        for x in (0, 128):
            pair.paste(self.subject, (x, 12))
        self.assertIsNone(tracker.locate(pair))
        self.assertEqual(tracker.box, (64, 12, 128, 76))
        pair.paste(26, (0, 0, 64, 88))
        self.assertEqual(tracker.locate(pair), (128, 12, 192, 76))

    def test_reversal_waits_then_recovers_without_updating_the_template(self):
        from xne.tracking import Tracker
        def frame(x):
            image = Image.new("L", (224, 88), 26)
            image.paste(self.subject, (x, 12))
            return image
        tracker = Tracker(frame(24), self.box)
        self.assertEqual(tracker.locate(frame(60)), (60, 12, 124, 76))
        self.assertIsNone(tracker.locate(frame(24)))
        self.assertIsNone(tracker.locate(frame(10)))
        self.assertEqual(tracker.locate(frame(0)), (0, 12, 64, 76))

    def test_rank_and_preview_after_occlusion(self):
        from xne.sharpness import rank, rank_tracked
        grid = np.indices((64, 64))//8
        decoy = Image.fromarray((8+52*(grid.sum(0)%2)).astype("uint8"))
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, x in enumerate((24, 60, None, 146)):
                frame = Image.new("L", (232, 96), 26)
                if x is None:
                    frame.paste(decoy, (24, 12))
                else:
                    frame.paste(self.subject.filter(ImageFilter.GaussianBlur([3, 2, 0, 0][i])),
                                (x, 12))
                path = Path(tmp) / f"frame{4-i}.png"
                frame.save(path)
                paths.append(path)
            rows, skipped = rank_tracked(paths, self.box, low_light=True)
            self.assertEqual(skipped, [paths[2]])
            self.assertEqual(rows[0][1:], (paths[3], (146, 12, 210, 76)))
            self.assertEqual(rank(paths, self.box, low_light=True)[0][1], paths[2])
            original = [p.read_bytes() for p in paths]
            preview = Path(tmp) / "out.png"
            command = [sys.executable, "-m", "xne.sharpness", "--low-light", "--track",
                       "--box", *map(str, self.box), "--preview", str(preview), *map(str, paths)]
            result = subprocess.run(command, check=True, text=True, capture_output=True)
            self.assertIn(str(paths[2]), result.stderr)
            self.assertNotIn(str(paths[2]), result.stdout)
            self.assertTrue(result.stdout.splitlines()[0].endswith(str(paths[3])))
            with Image.open(preview) as image:
                self.assertEqual(image.getpixel((146, 12)), (0, 210, 255))
                self.assertEqual(image.getpixel((24, 12)), (26, 26, 26))
                crop = np.asarray(image.crop((148, 14, 208, 74)))
                self.assertTrue((crop == (0, 255, 128)).all(axis=2).any())
            self.assertEqual([p.read_bytes() for p in paths], original)

    def test_orientation_and_different_sizes(self):
        from xne.sharpness import rank_tracked
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp)/f"{i}.png" for i in range(3)]
            image = Image.new("L", (144, 90), 26)
            image.paste(self.subject, (24, 12))
            image.save(paths[0])
            exif = Image.Exif()
            exif[274] = 6
            image.transpose(Image.Transpose.ROTATE_90).save(paths[1], exif=exif)
            self.subject.save(paths[2])
            rows, skipped = rank_tracked(paths[:2], self.box)
            self.assertFalse(skipped)
            self.assertEqual([row[2] for row in rows], [self.box]*2)
            with self.assertRaises(ValueError):
                rank_tracked(paths, self.box)
