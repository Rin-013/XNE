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

    def test_large_selection_refines_scored_crop_without_steering_search(self):
        from xne.tracking import Tracker, _peak_offset
        self.assertEqual(_peak_offset([1., .5, .2], 0), 0.)
        self.assertEqual(_peak_offset([.1, .4, .4], 1), 0.)
        self.assertEqual(_peak_offset([.1, .4, .5], 2), 0.)
        rng = np.random.default_rng(57000)
        texture = Image.fromarray(rng.integers(0, 256, (100, 100), dtype=np.uint8))
        frame = texture.resize((992, 992), Image.Resampling.BILINEAR)
        anchor = frame.crop((16, 16, 976, 976))
        for dx, dy in ((2, 6), (-3, -7), (7, -1), (-8, 3)):
            tracker = Tracker(anchor, (320, 320, 640, 640))
            moved = frame.crop((16-dx, 16-dy, 976-dx, 976-dy))
            x, y, r, b = tracker.locate(moved)
            self.assertEqual((r-x, b-y), (320, 320))
            self.assertLessEqual(abs(x-320-dx), 1)
            self.assertLessEqual(abs(y-320-dy), 1)
            self.assertEqual((tracker.box[0] % 5, tracker.box[1] % 5), (0, 0))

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

    def test_rotated_copy_competes_with_upright_match(self):
        from xne.tracking import Tracker
        image = Image.new("L", (192, 88), 26)
        image.paste(self.subject, (64, 12))
        pair = Image.new("L", image.size, 26)
        pair.paste(self.subject, (0, 12))
        pair.paste(self.subject.rotate(-24, Image.Resampling.BILINEAR, fillcolor=26), (128, 12))
        anchor = (64, 12, 128, 76)
        self.assertEqual(Tracker(image, anchor).locate(pair), (0, 12, 64, 76))
        tracker = Tracker(image, anchor, rotate=True)
        self.assertIsNone(tracker.locate(pair))
        self.assertEqual(tracker.box, anchor)
        pair.paste(26, (0, 0, 64, 88))
        self.assertEqual(tracker.locate(pair), (128, 12, 192, 76))

    def test_optional_rotation_on_a_turning_burst(self):
        from tools.check_tracking import generate
        from xne.burst_check import overlap
        from xne.review import follow
        with tempfile.TemporaryDirectory() as tmp:
            data = generate(Path(tmp), 316000, "turn")
            first = next(iter(data.values()))[0]
            self.assertIsNone(list(follow(data, first))[-1].box)
            for match, (truth, _, _) in zip(follow(data, first, rotate=True), data.values(), strict=True):
                self.assertGreaterEqual(overlap(match.box, truth), .75)
            command = [sys.executable, "-m", "xne.sharpness", "--rotate",
                       "--box", *map(str, first), *map(str, data)]
            bad = subprocess.run(command, capture_output=True, text=True)
            self.assertIn("--rotate requires --track", bad.stderr)
            run = subprocess.run([*command, "--track"], check=True, capture_output=True, text=True)
            self.assertIn("look-alike", run.stderr)
            self.assertIn(str(list(data)[-1]), run.stdout)

    def test_wider_search_reacquires_and_resets_after_a_gap(self):
        from xne.tracking import Tracker
        def frame(*positions):
            image = Image.new("L", (400, 100), 26)
            for x in positions:
                image.paste(self.subject, (x, 12))
            return image

        def lost(wide):
            tracker = Tracker(frame(24), self.box, reacquire=wide)
            self.assertEqual(tracker.locate(frame(72)), (72, 12, 136, 76))
            self.assertIsNone(tracker.locate(frame()))
            self.assertIsNone(tracker.locate(frame()))
            return tracker

        self.assertIsNone(lost(False).locate(frame(216)))
        wide = lost(True)
        self.assertEqual(wide.locate(frame(216)), (216, 12, 280, 76))
        self.assertIsNone(wide.locate(frame(72)))
        wide = lost(True)
        self.assertIsNone(wide.locate(frame(0, 216)))
        self.assertEqual(wide.locate(frame(264)), (264, 12, 328, 76))

    def test_reacquire_cli_and_indistinguishable_replacement(self):
        from tools.check_tracking import generate
        with tempfile.TemporaryDirectory() as tmp:
            labels = generate(Path(tmp), 213000, "gap")
            paths = list(labels)
            original = [path.read_bytes() for path in paths]
            command = [sys.executable, "-m", "xne.sharpness", "--reacquire",
                       "--box", *map(str, labels[paths[0]][0]), *map(str, paths)]
            bad = subprocess.run(command, capture_output=True, text=True)
            self.assertIn("--reacquire requires --track", bad.stderr)
            run = subprocess.run([*command, "--track", "--low-light"],
                                 check=True, capture_output=True, text=True)
            self.assertIn("look-alike", run.stderr)
            for path in paths[2:6]:
                self.assertNotIn(str(path), run.stdout)
            self.assertIn(str(paths[6]), run.stdout)
            self.assertEqual(original, [path.read_bytes() for path in paths])
            replacement = generate(Path(tmp), 213000, "replacement")
            self.assertEqual(original, [path.read_bytes() for path in paths])
            for path in paths[6:]:
                self.assertEqual(replacement[path][:2], (None, labels[path][0]))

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

    def test_short_detours_require_unbroken_motion_on_both_sides(self):
        from xne.tracking import excursions
        def boxes(offsets):
            return [(i*30, 50+y, i*30+100, 150+y) if y is not None else None
                    for i, y in enumerate(offsets)]
        for length in (1, 2, 3):
            path = boxes([0, 0]+[30]*length+[0, 0])
            self.assertEqual(excursions(path), set(range(2, 2+length)))
            self.assertEqual(excursions(path[:-1]), set())
        for offsets in ([0, 0, 12, 12, 0, 0], [0, 0, 30, None, 0, 0],
                        [0, 0, 30, -30, 0, 0], [0, 8, 24, 24, 16, -14, -10, -18]):
            self.assertEqual(excursions(boxes(offsets)), set())
        reverse = [(x, 0, x+100, 100) for x in (0, 25, 50, 75, 50, 25, 0)]
        self.assertEqual(excursions(reverse), set())

    def test_steady_selection_skips_a_sharp_copy_only_when_requested(self):
        from xne.sharpness import rank_tracked
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, y in enumerate((12, 12, 32, 32, 12, 12)):
                frame = Image.new("L", (268, 112), 26)
                radius = (2, 2, 0, 1, 2, 1.5)[i]
                frame.paste(self.subject.filter(ImageFilter.GaussianBlur(radius)), (24+30*i, y))
                path = Path(tmp) / f"frame{i}.png"
                frame.save(path)
                paths.append(path)
            rows, skipped = rank_tracked(paths, self.box)
            self.assertEqual(rows[0][1], paths[2])
            self.assertFalse(skipped)
            safe, rejected = rank_tracked(paths, self.box, steady=True)
            self.assertEqual(rejected, paths[2:4])
            self.assertEqual(safe, [row for row in rows if row[1] not in rejected])
            result = subprocess.run([sys.executable, "-m", "xne.sharpness", "--track", "--steady",
                                     "--box", *map(str, self.box), *map(str, paths)],
                                    check=True, capture_output=True, text=True)
            self.assertTrue(result.stdout.splitlines()[0].endswith(str(safe[0][1])))
            for path in rejected:
                self.assertIn(str(path), result.stderr)
                self.assertNotIn(str(path), result.stdout)

    def test_switch_and_genuine_sidestep_use_identical_pixels(self):
        from tools.check_tracking import generate
        with tempfile.TemporaryDirectory() as tmp:
            switch = generate(Path(tmp), 154000, "cross")
            images = [path.read_bytes() for path in switch]
            hop = generate(Path(tmp), 154000, "hop")
            self.assertEqual(images, [path.read_bytes() for path in hop])
            self.assertTrue(any(decoy for _, decoy, _ in switch.values()))
            for path, (truth, decoy, blur) in switch.items():
                self.assertEqual(hop[path], (truth or decoy, None, blur))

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
