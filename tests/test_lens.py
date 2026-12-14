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


class ReplayTests(unittest.TestCase):
    def test_replay_detects_changed_inputs(self):
        import json
        import tempfile
        from tools.check_xh1_af import check_run
        lens = {"kind": "xpp-lens-port", "state": {"line": {"drives": 1, "drive_until": None}}}
        report = {"cpu_backend": "unicorn", "instructions": [20, 30], "now": 70,
                  "state": {"failure": None, "bus": {"mode": "strict", "devices": [lens]}}}
        log = ("XH1 S1 tick=10 level=Some(false) stable=0 raw=0\n"
               "XH1 lens tick=20 id=0x56 data=0x0 released=true\n")
        receipt = {"budget": 50, "exit_code": 0, "stdout": json.dumps(report), "stderr": log}
        expected = {"instructions_by_core": [20, 30], "stop_tick": 70, "frames": 1,
                    "simulated_drives": 1, "drive_pending": False,
                    "s1_tick_stable_raw": [[10, 0, 0]], "focus_command_ticks": [20],
                    "final_png_sha256": hashlib.sha256(b"frame").hexdigest()}
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "run.json").write_text(json.dumps([receipt]))
            (folder / "bank0-publication.json").write_text(json.dumps({"frames": 1}))
            (folder / "latest-bank0.png").write_bytes(b"frame")
            check_run(folder, expected)
            for key in expected:
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                    check_run(folder, {**expected, key: None})
            receipt["stderr"] += "XH1 feedback tick=40"
            (folder / "run.json").write_text(json.dumps([receipt]))
            with self.assertRaisesRegex(ValueError, "feedback variant"):
                check_run(folder, expected)


class FeedbackTests(unittest.TestCase):
    def test_verify_selector_and_timing(self):
        from tools.xh1_live_view import check_feedback
        log = ("XH1 lens tick=1 id=0x56 data=0x0 released=true\n"
               "XH1 lens tick=2 id=0x21 data=0x1 released=true\n"
               "XH1 lens tick=3 id=0x56 data=0x0 released=true\n"
               "XH1 lens tick=4 id=0x21 data=0x10 released=true\n"
               "XH1 lens tick=5 id=0x21 data=0x1 released=true\n")
        change = "XH1 feedback tick=5 id=0x21 old=0x0 new=0x400\n"
        self.assertEqual(check_feedback(log + change, "query01"), 1)
        for variant in ("query10", "query01low", "query21", "status20"):
            with self.assertRaises(ValueError):
                check_feedback(log + change, variant)
        for wrong in ("", change * 2, change.replace("tick=5", "tick=2")):
            with self.assertRaises(ValueError):
                check_feedback(log + wrong, "query01")

    def test_travel_and_controls(self):
        from tools.xh1_live_view import check_travel
        idle = ("XH1 lens tick=1 id=0x56 data=0x0 released=true\n"
                "XH1 target tick=2 position=256\n")
        self.assertEqual(check_travel(idle, "near", True), (0, 0, 1))
        log = idle + ("XH1 S1 tick=3 level=Some(false)\n"
                      "XH1 lens tick=4 id=0x54 data=0x7fff released=true\n"
                      "XH1 lens tick=5 id=0x55 data=0x1203 released=true\n"
                      "XH1 lens tick=6 id=0x56 data=0x0 released=true\n"
                      "XH1 travel tick=6 from=256 to=1024 end=2880006\n"
                      "XH1 target tick=1440006 position=640\n"
                      "XH1 lens tick=2880007 id=0x21 data=0x1 released=true\n"
                      "XH1 position tick=2880007 value=1024\n")
        self.assertEqual(check_travel(log, "near"), (1, 1, 2))
        frozen = log.replace("1024", "256").replace("640", "256")
        self.assertEqual(check_travel(frozen, "frozen"), (1, 1, 2))
        for bad in (idle, frozen, log.replace("640", "639"), log.replace("2880006", "6"),
                    log.replace("value=1024", "value=0")):
            with self.assertRaises(ValueError):
                check_travel(bad, "near")
