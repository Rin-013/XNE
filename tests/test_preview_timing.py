import math
import unittest

from tools.check_xh1_preview import Preview, control, observations, previews, replay, summary
from tools.check_xh1_contrast_age import retreat
from tools.xh1_live_view import FRAME, disc_amplitude


class PreviewTimingTests(unittest.TestCase):
    def test_repeats_skips_and_buffer_reuse(self):
        lines = """XNE render 3 32 2048 908c80747074808c
XNE display 10 32 1 908c80747074808c
XNE display 12 32 1 908c80747074808c
XNE render 13 64 1024 8987807977798087
XNE render 14 32 2048 908c80747074808c
XNE display 20 32 1 908c80747074808c
XNE display 21 64 2 8987807977798087
XNE render 22 64 1025 8987807977798087
XNE render 26 64 1026 8987807977798087
XNE display 30 64 2 8987807977798087"""
        self.assertEqual(list(previews(lines.splitlines())), [
            Preview(3, 10, 2048, 32), Preview(14, 20, 2048, 32), Preview(26, 30, 1026, 18)])

    def test_corrupt_or_ambiguous_observations(self):
        draw = "XNE render 3 32 2048 908c80747074808c"
        shown = "XNE display 10 32 1 908c80747074808c"
        for bad in ("XNE display 40 32 3 -", "XNE render 12 32 2049 908c80747074808c",
                    shown.replace("10", "9"), shown.replace("32", "64"),
                    shown.replace("908c", "918c"), shown.replace(" 1 ", " 0 "),
                    "XNE display 40"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                list(previews([draw, shown, bad]))
        with self.assertRaises(ValueError):
            list(previews([draw, draw]))
        with self.assertRaises(ValueError):
            list(previews([shown]))

    def test_native_pixels_match_separate_optics_calculation(self):
        for model in ("gaussian", "disc"):
            for i, p in enumerate(control(model)):
                error = 640 + i * 48
                amp = (disc_amplitude(error) if model == "disc" else
                       96 * math.exp(-0.5 * (error * math.pi / 1024)**2))
                period = [math.floor(110.5 + amp * math.cos(x * math.pi / 4)) for x in range(8)]
                gray = [(298 * y + 128) >> 8 for y in period]
                self.assertEqual(p.contrast, max(gray) - min(gray))

    def test_reversal_and_strict_delivery_deadline(self):
        for name, model, counts in (("move_1", "gaussian", [1, 2, 3]),
                                    ("delayed-move", "disc", [2, 3, 3])):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            frames = control(model)
            for i, kept in enumerate(counts):
                results = [replay(scan, frames, d, extra_lag=i*FRAME) for d in range(9)]
                self.assertEqual(summary(results, 3)[0], kept)
                self.assertEqual(results[8], retreat(*scan, 8))
                if i == 2:
                    self.assertEqual(results, [retreat(*scan, d) for d in range(9)])
            # The first changed frame after six stationary periods must be early.
            limit = scan[2] - scan[1] - 7*FRAME - 100000
            self.assertIsNone(replay(scan, frames, 6, extra_lag=limit-1)[3])
            self.assertIsNotNone(replay(scan, frames, 6, extra_lag=limit)[3])
            with self.assertRaises(ValueError):
                replay(scan, frames, 6, extra_lag=-1)
