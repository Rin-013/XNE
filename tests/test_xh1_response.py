"""Check only reduced simulator telemetry and generated chart pixels."""
import tempfile
from pathlib import Path
import unittest

try:
    from PIL import Image
except ImportError:
    Image = None


class ResponseTest(unittest.TestCase):
    def test_post_approach_order_and_matched_reversal(self):
        from tools.check_xh1_response import events
        rows = list(events())
        self.assertEqual(len(rows), 20)
        paired = {p: r for p, r in rows if r["request"] == 3025107416}
        self.assertEqual(set(paired), {"move", "reverse", "occluded"})
        for k in ("reply", "position", "frame", "read", "mode", "destination"):
            self.assertEqual(len({r[k] for r in paired.values()}), 1)
        self.assertEqual(paired["move"]["score"], 90788)
        self.assertEqual(paired["reverse"]["score"], 72562)
        self.assertEqual(paired["move"]["drive"]-paired["reverse"]["drive"], 343)

    def test_reject_mixed_or_late_feedback(self):
        from tools.check_xh1_response import EVENTS, events
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"events.csv"
            for field, value in (("read", "mode"), ("position", "following"),
                                 ("score", "current"), ("minus3", "current")):
                lines = EVENTS.read_text().splitlines()
                names, data = lines[0].split(","), lines[1].split(",")
                data[names.index(field)] = data[names.index(value)]
                lines[1] = ",".join(data)
                path.write_text("\n".join(lines))
                with self.assertRaises(ValueError):
                    list(events(path))

    @unittest.skipUnless(Image, "requires Pillow")
    def test_exposure_and_short_history(self):
        from tools.check_xh1_response import events, replay, FRAME
        rows = list(events())
        for duration, expected in zip((0, FRAME//16, FRAME//8, FRAME//4, FRAME//2, FRAME),
                                      (10, 10, 11, 9, 8, 8), strict=True):
            results = [replay(p, r, duration) for p, r in rows]
            self.assertEqual(sum(x["latest"] for x in results), 8)
            self.assertEqual(sum(x["best"] for x in results), expected)
            for (p, r), result in zip(rows, results):
                self.assertEqual(result["best"], result["available"])
                if result["best"] and not result["latest"]:
                    self.assertEqual(result["age"], 3)
                self.assertEqual(result, replay(p, r, duration, samples=256))
