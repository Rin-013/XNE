import random
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat
except ImportError:
    Image = None

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipUnless(Image, "optional Pillow dependency")
class StackTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.paths = [self.root / "near.png", self.root / "far.png"]
        self.sharp = Image.new("RGB", (320, 240), "#23344b")
        rng = random.Random(45)
        draw = ImageDraw.Draw(self.sharp)
        for _ in range(1200):
            x, y = rng.randrange(320), rng.randrange(240)
            draw.rectangle((x, y, x + 6, y + 4), fill=tuple(rng.randrange(256) for _ in range(3)))
        self.blurred = self.sharp.filter(ImageFilter.GaussianBlur(3))
        for path, box in zip(self.paths, [(0, 0, 160, 240), (160, 0, 320, 240)]):
            frame = self.blurred.copy()
            frame.paste(self.sharp.crop(box), box)
            frame.save(path)

    def test_both_depths_improve(self):
        from xne.stack import stack
        for paths in (self.paths, self.paths[::-1]):
            result = stack(paths)
            self.assertEqual(result.size, self.sharp.size)
            delta = ImageChops.difference(result, self.sharp)
            for box in ((10, 10, 140, 230), (180, 10, 310, 230)):
                self.assertLess(max(ImageStat.Stat(delta.crop(box)).mean), 1)

    def test_alignment_recovers_small_translation_and_crops_edges(self):
        from xne.stack import _proxy, _register, stack
        moved = ImageChops.offset(self.sharp, 4, -3)
        scale, dx, dy = _register(_proxy(self.sharp), _proxy(moved))
        self.assertAlmostEqual(scale, 1, places=3)
        self.assertAlmostEqual(dx * 320, 4, delta=0.25)
        self.assertAlmostEqual(dy * 240, -3, delta=0.25)
        self.sharp.save(self.paths[0])
        moved.save(self.paths[1])
        aligned = stack(self.paths, align=True)
        self.assertTrue(290 < aligned.width < 320)
        self.assertTrue(210 < aligned.height < 240)
        self.assertGreater(min(aligned.convert("L").getextrema()), 0)

    @unittest.skipUnless(np, "optional NumPy dependency")
    def test_alignment_also_crops_the_denoised_burst(self):
        from xne.stack import stack
        self.sharp.save(self.paths[0])
        ImageChops.offset(self.sharp, 4, -3).save(self.paths[1])
        aligned = stack(self.paths, align=True, denoise=True)
        expected = self.sharp.crop((4, 11, 308, 235))
        self.assertEqual(aligned.size, expected.size)
        self.assertIsNone(ImageChops.difference(aligned, expected).getbbox())

    def test_small_focus_breathing(self):
        from xne.stack import _proxy, _register
        enlarged = self.sharp.transform(self.sharp.size, Image.Transform.AFFINE,
                                         (0.99, 0, 1.6, 0, 0.99, 1.2), Image.Resampling.BICUBIC)
        scale, dx, dy = _register(_proxy(self.sharp), _proxy(enlarged))
        self.assertAlmostEqual(scale, 1 / 0.99, delta=0.002)
        self.assertAlmostEqual(dx * 320, 0, delta=0.25)
        self.assertAlmostEqual(dy * 240, 0, delta=0.25)

    def test_moving_high_contrast_object_does_not_repeat(self):
        from xne.stack import stack
        for path, x in zip(self.paths, [32, 210]):
            image = Image.new("RGB", (320, 240), "black")
            ImageDraw.Draw(image).rectangle((x, 60, x + 40, 120), fill="white")
            image.save(path)
        result = stack(self.paths)
        self.assertEqual(result.getpixel((50, 80)), (255, 255, 255))
        self.assertEqual(result.crop((170, 20, 290, 160)).getbbox(), None)

    def test_jpeg_orientation_privacy_and_no_overwrite(self):
        from xne.stack import main
        source = self.root / "left.jpg"
        exif = Image.Exif()
        exif[274] = 6
        exif[315] = "private"
        self.sharp.transpose(Image.Transpose.ROTATE_90).save(source, exif=exif)
        original = source.read_bytes()
        output = self.root / "stack.png"
        args = ["stack", str(source), str(self.paths[1]), "-o", str(output)]
        with patch("sys.argv", args), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            main()
            with Image.open(output) as result:
                self.assertEqual(result.size, self.sharp.size)
                self.assertFalse(result.getexif())
            saved = output.read_bytes()
            with self.assertRaises(SystemExit) as error:
                main()
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(output.read_bytes(), saved)
            self.assertEqual(source.read_bytes(), original)

    def test_rejects_invalid_brackets(self):
        from xne.stack import stack
        with self.assertRaises(ValueError):
            stack(self.paths[:1])
        for image in (Image.new("RGBA", self.sharp.size), Image.new("L", (32, 32))):
            image.save(self.paths[1])
            with self.assertRaises(ValueError):
                stack(self.paths)
        self.sharp.save(self.paths[1], icc_profile=b"other profile")
        with self.assertRaises(ValueError):
            stack(self.paths)


@unittest.skipUnless(Image and np, "optional Pillow and NumPy dependencies")
class DenoiseTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def save(self, index, pixels, **options):
        path = self.root / f"{index}.png"
        Image.fromarray(pixels).save(path, **options)
        return path

    def test_mean_rounds_once_and_handles_odd_sizes(self):
        from xne.stack import stack
        frames = [np.full((35, 53, 3), (base, 0, 255), np.uint8)
                  for base in (249, 250, 251, 252)]
        paths = [self.save(i, f) for i, f in enumerate(frames)]
        for order in (paths, paths[::-1]):
            result = np.asarray(stack(order, denoise=True))
            self.assertEqual(result.shape, frames[0].shape)
            self.assertTrue(np.all(result == [251, 0, 255]))

    def test_color_and_texture_motion_keep_first_frame(self):
        from xne.stack import stack
        first = np.full((121, 125, 3), 128, np.uint8)
        later = first.copy()
        first[:45], later[:45] = (63, 161, 128), (193, 95, 128)
        phase = (np.indices((45, 125)).sum(axis=0) % 2 * 18 - 9)[:, :, None]
        first[-45:], later[-45:] = 128 + phase, 128 - phase
        paths = [self.save(i, f) for i, f in enumerate((first, later, later))]
        np.testing.assert_array_equal(np.asarray(stack(paths, denoise=True)), first)

    def test_cli_reduces_noise_and_keeps_profile_without_exif(self):
        from xne.stack import main
        rng = np.random.default_rng(10)
        exif = Image.Exif()
        exif[315] = "private"
        paths = [self.save(i, rng.normal(120, 10, (90, 130, 3)).round().astype("uint8"),
                           exif=exif, icc_profile=b"same") for i in range(6)]
        output = self.root / "mean.png"
        args = ["stack", "--denoise", *map(str, paths), "-o", str(output)]
        with patch("sys.argv", args), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            main()
            with Image.open(output) as result:
                self.assertFalse(result.getexif())
                self.assertEqual(result.info["icc_profile"], b"same")
                self.assertLess(np.std(np.asarray(result)), 6)
            with self.assertRaises(SystemExit):
                main()

    def test_handheld_recovers_translation_roll_and_scale(self):
        from xne.handheld import register
        rng = np.random.default_rng(18231)
        gray = Image.fromarray(rng.integers(0, 256, (100, 150), dtype=np.uint8))
        first = gray.resize((600, 400), Image.Resampling.BILINEAR)
        for angle, scale, shift in ((0, 1, 12), (.6, 1.008, -11+9j), (-1, .994, 6-12j)):
            expected = scale*np.exp(-1j*np.deg2rad(angle))
            offset = (1-expected)*(300+200j)+shift
            m, c = 1/expected, -offset/expected
            other = first.transform(first.size, Image.Transform.AFFINE,
                                    (m.real, -m.imag, c.real, m.imag, m.real, c.imag),
                                    Image.Resampling.BICUBIC)
            affine, overlap = register(first, other)
            a, b, x, d, e, y = affine
            for z in (0, 600, 400j, 600+400j):
                self.assertLess(abs((complex(a, d)-expected)*z + complex(x, y)-offset), .5)
            result = other.transform(first.size, Image.Transform.AFFINE, affine).crop(overlap)
            self.assertGreater(result.getextrema()[0], 0)

    def test_exact_handheld_matches_stay_on_pixel_centers(self):
        from xne.handheld import register
        rng = np.random.default_rng(431012)
        first = Image.fromarray(rng.integers(0, 256, (101, 151), dtype=np.uint8))
        first = first.resize((604, 404), Image.Resampling.NEAREST)
        for x, y in ((0, 0), (7, -3), (-4, 9)):
            other = ImageChops.offset(first, x, y)
            affine, _ = register(first, other)
            np.testing.assert_allclose(affine, (1, 0, x, 0, 1, y), atol=1e-10)

    def test_handheld_rejects_periodic_blank_unrelated_and_conflicting_motion(self):
        from xne.handheld import register
        rng = np.random.default_rng(418110)
        stripes = Image.fromarray(np.tile(np.uint8([116, 140]), (400, 300)))
        blank = Image.new("L", (600, 400), 127)
        def texture():
            tile = Image.fromarray(rng.integers(0, 256, (100, 150), dtype=np.uint8))
            return tile.resize((600, 400), Image.Resampling.BILINEAR)
        first = texture()
        split = ImageChops.offset(first, 12, 0)
        split.paste(ImageChops.offset(first, -12, 0).crop((0, 0, 300, 400)), (0, 0))
        for a, b in ((stripes, ImageChops.offset(stripes, 1, 0)), (blank, blank),
                     (first, texture()), (first, split)):
            with self.assertRaises(ValueError):
                register(a, b)
        # A good global fit can still hide movement at the selected detail.
        moved = first.copy()
        box = (245, 145, 355, 255)
        moved.paste(ImageChops.offset(first, 7, 0).crop(box), box)
        with self.assertRaisesRegex(ValueError, "center"):
            register(first, moved)

    def test_handheld_cli_refuses_uncertain_merge_before_writing(self):
        from xne.stack import main, stack
        paths = [self.save(i, np.full((400, 600), 90+i, np.uint8)) for i in range(2)]
        dest = self.root / "result.png"
        with self.assertRaises(ValueError):
            stack(paths, handheld=True)
        with self.assertRaises(ValueError):
            stack(paths, handheld=True, denoise=True, align=True)
        args = ["stack", "--handheld", "--denoise", *map(str, paths), "-o", str(dest)]
        errors = StringIO()
        with patch("sys.argv", args), redirect_stderr(errors), self.assertRaises(SystemExit):
            main()
        self.assertIn("frame 2", errors.getvalue())
        self.assertFalse(dest.exists())

    def test_handheld_motion_and_detail_error_against_reference(self):
        from tools.check_handheld import trial
        original, merged = trial(self.root, 418111)
        self.assertEqual(merged[1], "handheld")
        self.assertLess(merged[2], 1)
        self.assertLess(merged[2], merged[3])
        for before, after in zip(original[4:], merged[4:], strict=True):
            self.assertLess(after, before)
