import hashlib
import unittest
from pathlib import Path

from tools.xh1_board_probe import registered_lens


class LensTests(unittest.TestCase):
    def test_unrecognized_asset(self):
        with self.assertRaisesRegex(ValueError, "wrong lens fixture"):
            registered_lens(b"", bytes(28125))

    def test_local_overlay(self):
        asset = (Path(__file__).resolve().parents[1] / "artifacts/fujimod-identity-test"
                 / "configurations/emulator/assets/xt2-441-lens-registration.bin")
        if not asset.exists():
            self.skipTest("requires separate pinned FujiMod fixture")
        overlay = registered_lens(b"test", asset.read_bytes())
        self.assertEqual(overlay[:5], b"test" + bytes([255]))
        self.assertEqual(overlay[0x3820050:0x3820052], bytes.fromhex("0190"))
        regions = (overlay[0x3820000:0x3820088] + overlay[0x3320000:0x3322741]
                   + overlay[0x3330000:0x3334614])
        self.assertEqual(hashlib.sha256(regions).hexdigest(),
                         "bdb6a3446762891758c8bf063a3d5f0ec89291e0d38cf7817be35bbed48b9d67")


class FocusTraceTests(unittest.TestCase):
    def test_startup_and_half_press_are_separate(self):
        from tools.xh1_live_view import focus_summary
        log = ("XH1 lens tick=19 id=0x56 data=0x0 released=true\n"
               "XH1 lens tick=20 id=0x40 data=0x0 released=true\n")
        self.assertIn("No S1", focus_summary(log))
        log += "XH1 S1 tick=21 level=Some(false) stable=0 raw=0\n"
        self.assertIn("1 before S1, 0 after S1", focus_summary(log))
        log += "XH1 lens tick=22 id=0x56 data=0x1 released=true\n"
        self.assertIn("1 before S1, 1 after S1", focus_summary(log))
        self.assertIn("unavailable", focus_summary(""))
