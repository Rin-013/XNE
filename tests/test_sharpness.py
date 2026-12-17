import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image, ImageFilter
except ImportError:
    Image = None


@unittest.skipUnless(Image, "optional Pillow dependency")
class SharpnessTests(unittest.TestCase):
    def test_low_light_ranks_detail_over_noise_and_previews_the_winner(self):
        import random
        import subprocess
        import sys
        from xne.sharpness import rank
        with tempfile.TemporaryDirectory() as directory:
            sharp, soft, output = [Path(directory) / name for name in
                                   ("sharp.png", "soft.png", "preview.png")]
            scene = Image.new("L", (192, 128), 16)
            scene.paste(64, (96, 0, 192, 128))
            for path, radius, noise in ((sharp, 0, 8), (soft, 3, 13)):
                rng = random.Random(16)
                signal = scene.filter(ImageFilter.GaussianBlur(radius)).tobytes()
                pixels = bytes(max(0, min(255, round(v+rng.gauss(0, noise)))) for v in signal)
                Image.frombytes("L", scene.size, pixels).save(path)
            self.assertEqual(rank([sharp, soft])[0][1], soft)
            self.assertEqual(rank([soft, sharp], low_light=True)[0][1], sharp)
            original = [p.read_bytes() for p in (sharp, soft)]
            cmd = [sys.executable, "-m", "xne.sharpness", "--low-light",
                   str(soft), str(sharp), "--preview", str(output)]
            result = subprocess.run(cmd, check=True, capture_output=True, text=True)
            self.assertTrue(result.stdout.splitlines()[0].endswith(str(sharp)))
            with Image.open(output) as preview, Image.open(sharp) as winner:
                self.assertEqual(preview.crop((0, 0, 80, 128)).tobytes(),
                                 winner.convert("RGB").crop((0, 0, 80, 128)).tobytes())
                self.assertTrue(any(preview.getpixel((x, y)) == (0, 255, 128)
                                    for x in range(90, 102) for y in range(32, 96)))
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
            self.assertEqual([p.read_bytes() for p in (sharp, soft)], original)

    def test_ranks_detail_inside_selection(self):
        from xne.sharpness import rank
        with tempfile.TemporaryDirectory() as directory:
            sharp, soft = [Path(directory) / name for name in ("a.png", "b.png")]
            image = Image.new("L", (64, 64))
            image.paste(255, (32, 0, 64, 64))
            image.save(sharp)
            image.filter(ImageFilter.GaussianBlur(3)).save(soft)
            scores = rank([soft, sharp])
            self.assertEqual(scores[0][1], sharp)
            self.assertGreater(scores[0][0], scores[1][0])
            self.assertEqual(rank([sharp], (0, 0, 16, 16))[0][0], 0)
            with self.assertRaises(ValueError):
                rank([sharp], (0, 0, 80, 80))

    def test_preview_preserves_input_and_refuses_overwrite(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from xne.sharpness import main
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.jpg"
            output = Path(directory) / "preview.png"
            Image.new("RGB", (32, 32)).save(source)
            original = source.read_bytes()
            with patch("sys.argv", ["sharpness", str(source), "--preview", str(output)]):
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    main()
                    with Image.open(output) as preview:
                        self.assertEqual(preview.size, (32, 32))
                    with self.assertRaises(SystemExit) as error:
                        main()
                    self.assertEqual(error.exception.code, 2)
            self.assertEqual(source.read_bytes(), original)
