from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


@unittest.skipUnless(np, "requires NumPy and Pillow")
class RawBurstTests(unittest.TestCase):
    def test_precision_and_color_motion(self):
        from xne.raw_burst import _LINEAR, _encode, _Merge
        np.testing.assert_array_equal(_encode(_LINEAR), np.arange(65536))
        self.assertEqual(_encode(np.array([.5]))[0], 48192)
        first = np.full((91, 103, 4), 0x1230, dtype=">u2")
        first[:, :, 3] = 65535
        second = first.copy()
        second[:, :, :3] += 8
        # Nearly equal luminance, but very different colors.
        first[30:60, 30:60, :3] = [65535, 0, 0]
        second[30:60, 30:60, :3] = [0, 33410, 0]
        merge = _Merge(first)
        with patch("xne.raw_burst.register", return_value=((1, 0, 0, 0, 1, 0), (8, 8, 95, 83))):
            merge.add(second)
        self.assertGreater(merge.finish(first), .25)
        self.assertTrue(np.all(first[10:15, 10:15, :3] == 0x1234))
        self.assertTrue(np.all(first[30:60, 30:60, :3] == [65535, 0, 0]))
        self.assertTrue(np.all(first[:, :, 3] == 65535))
        for edge in (first[:8], first[-8:], first[:, :8], first[:, -8:]):
            self.assertTrue(np.all(edge[:, :, :3] == 0x1230))

    def test_handheld_noise_and_moving_detail(self):
        from xne.raw_burst import _Merge
        rng = np.random.default_rng(618)
        scene = rng.integers(15000, 45000, (101, 151, 3)).repeat(4, 0).repeat(4, 1)[:401, :603]
        def frame(y, x):
            image = scene + rng.normal(0, 1000, scene.shape)
            image[60:110, x:x+50] = 60000
            return np.roll(image.astype(np.uint16), (y, -y), axis=(0, 1))
        first = frame(0, 70)
        result = first.copy()
        merge = _Merge(result)
        for shift in (-3, 2, 5):
            merge.add(frame(shift, 165))
        self.assertGreater(merge.finish(result), .8)
        for x in (70, 165):
            np.testing.assert_array_equal(result[60:110, x:x+50], first[60:110, x:x+50])
        np.testing.assert_array_equal(result[merge.count == 1], first[merge.count == 1])
        def error(image):
            return np.mean((image[140:-20, 20:-20]-scene[140:-20, 20:-20])**2)**.5
        self.assertLess(error(result), .65*error(first))

    def test_guard_inputs_and_no_overwrite(self):
        from xne.raw_burst import denoise, _pixels
        with TemporaryDirectory() as tmp:
            first, second, dest = (Path(tmp)/name for name in ("a.RAF", "b.RAF", "out.tif"))
            first.touch()
            second.touch()
            with self.assertRaisesRegex(ValueError, "separate"):
                denoise([first, first], dest)
            with patch("xne.raw_burst._capture", side_effect=[(1, 2, 800, 90), (1, 2, 1600, 90)]):
                with self.assertRaisesRegex(ValueError, "ISO"):
                    denoise([first, second], dest)
            self.assertFalse(dest.exists())
            Image.new("RGBA", (8, 8)).save(dest)
            before = dest.read_bytes()
            with self.assertRaisesRegex(ValueError, "new"):
                denoise([first, second], dest)
            with self.assertRaisesRegex(ValueError, "RGBA16"):
                _pixels(dest)
            self.assertEqual(before, dest.read_bytes())

    def test_failed_merge_leaves_no_output(self):
        from xne.raw_burst import denoise, snapshot
        with TemporaryDirectory() as tmp:
            first, second, dest = (Path(tmp)/name for name in ("a.RAF", "b.RAF", "out.tif"))
            first.touch()
            second.touch()
            paths = [first, second]
            before = snapshot(paths)
            second.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "reopen"):
                denoise(paths, dest, original=before)
            flat = np.zeros((400, 600, 4), dtype=np.uint16)
            with (patch("xne.raw_burst._capture", return_value=(1, 2, 800, 90)),
                  patch("xne.raw_burst.subprocess.run") as run,
                  patch("xne.raw_burst._pixels", return_value=(flat, b"profile"))):
                run.return_value.returncode = 0
                with self.assertRaisesRegex(ValueError, "frame 2.*too few"):
                    denoise(paths, dest)
            self.assertEqual(set(Path(tmp).iterdir()), set(paths))
