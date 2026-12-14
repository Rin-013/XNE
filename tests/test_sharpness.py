import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image, ImageFilter
except ImportError:
    Image = None


@unittest.skipUnless(Image, "optional Pillow dependency")
class SharpnessTests(unittest.TestCase):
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
