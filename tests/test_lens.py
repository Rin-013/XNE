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

    def test_statistics_read_halves(self):
        from tools.xh1_live_view import stats_reads
        base = 0x3f480000
        words = {str(reg): base + 0x3690 + (reg - 0x1b8) * 4
                 for reg in range(0x1b8, 0x1e8, 4)}
        words["16"] = 0x3690
        state = {"bus": {"devices": [{"kind": "xpp-imaging-statistics",
                                      "state": {"words": words}}]}}
        log = ("XH1 stats tick=10 core=0 pc=0xcafe addr=0x3f480014 size=4\n"
               "XH1 stats tick=20 core=1 pc=0xface addr=0x3f4836a4 size=4\n")
        self.assertEqual(list(stats_reads(log, state)), [
            (10, 0, 0xcafe, 0x1bc, 0, 4, 4), (20, 1, 0xface, 0x1bc, 1, 4, 4)])
        with self.assertRaisesRegex(ValueError, "outside"):
            list(stats_reads(log.replace("0014", "001f"), state))
        words[str(0x1bc)] = words[str(0x1b8)]
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            list(stats_reads(log, state))

    def test_contrast_requires_matching_half_and_signal(self):
        from tools.xh1_live_view import check_contrast
        words = {str(reg): 0x3f480000 + (reg - 0x1b8) * 4
                 for reg in range(0x1b8, 0x1e8, 4)}
        words.update({"16": 0x3690, str(0x1bc): 0x3f480310})
        state = {"bus": {"devices": [{"kind": "xpp-imaging-statistics",
                                      "state": {"words": words}}]}}
        log = ("XH1 contrast tick=2970400000 reg=0x1bc addr=0x3f480310 pos=1024 value=98304\n"
               "XH1 stats tick=2970500000 core=0 pc=0xcafe addr=0x3f480314 size=4\n")
        self.assertEqual(check_contrast(log, state, "1bc"), [98304])
        dim = "XH1 dim zones=true scale=125\n" + log.replace("98304", "12288")
        with self.assertRaisesRegex(ValueError, "scene light"):
            check_contrast(dim, state, "1bc", disc=True, dim=True)
        engine = state["bus"]["devices"][0]["state"]
        engine["light"] = 125
        self.assertEqual(check_contrast(dim, state, "1bc", disc=True, dim=True), [12288])
        with self.assertRaisesRegex(ValueError, "scene light"):
            check_contrast(dim.replace("true", "false"), state, "1bc", disc=True, dim=True)
        with self.assertRaisesRegex(ValueError, "contrast output"):
            check_contrast(dim.replace("12288", "98304"), state, "1bc", disc=True, dim=True)
        del engine["light"]
        with self.assertRaisesRegex(ValueError, "contrast output"):
            check_contrast(log, state, "1bc", sweep=True)
        for scene, position in (("early", 640), ("late", 1408)):
            shifted = log.replace("pos=1024", f"pos={position}")
            self.assertEqual(check_contrast(shifted, state, "1bc", scene=scene), [98304])
            with self.assertRaises(ValueError):
                check_contrast(log, state, "1bc", scene=scene)
        flat = log.replace("98304", "0")
        self.assertEqual(check_contrast(flat, state, "1bc", scene="flat"), [0])
        off = log.replace("pos=1024 value=98304", "pos=2048 value=6124")
        self.assertEqual(check_contrast(off, state, "1bc", scene="unreachable"), [6124])
        with self.assertRaises(ValueError):
            check_contrast(log, state, "1bc", scene="flat")
        peak = log.replace("297040", "298080").replace("297050", "298090")
        self.assertEqual(check_contrast(peak, state, "1bc", sweep=True), [98304])
        for bad in (log.replace("98304", "1"), log.replace("0314", "39a4"),
                    log.replace("297050", "297030"), log.replace("0314", "0360")):
            with self.assertRaises(ValueError):
                check_contrast(bad, state, "1bc")

    def test_scan_samples_and_guest_destination(self):
        from tools.xh1_live_view import check_travel
        log = """XH1 S1 tick=1 level=Some(false)
XH1 lens tick=2 id=0x55 data=0x1203
XH1 lens tick=3 id=0x56 data=0x0
XH1 travel tick=3 from=256 to=256 end=2880003
XH1 lens tick=3100000 id=0x21 data=0x1
XH1 position tick=3100000 value=256
XH1 lens tick=3300000 id=0x55 data=0x1200
XH1 lens tick=3360000 id=0x56 data=0x100
XH1 travel tick=3360000 from=256 to=1792 end=6240000
XH1 contrast tick=4800000 reg=0x1c0 addr=0x3f482c70 pos=1024 value=98304
XH1 lens tick=4900000 id=0x21 data=0x10
XH1 sample tick=4900000 value=1024
XH1 lens tick=6500000 id=0x55 data=0x1103
XH1 lens tick=6600000 id=0x56 data=0x345
XH1 travel tick=6600000 from=1792 to=837 end=9480000
XH1 target tick=9500000 position=837"""
        self.assertEqual(check_travel(log, "near", scan=True, sample="frame"), (3, 1, 1))
        for bad in (log.replace("pos=1024", "pos=1023"), log.replace("837", "1024"),
                    log.replace("value=1024", "value=0")):
            with self.assertRaises(ValueError):
                check_travel(bad, "near", scan=True, sample="frame")
        with self.assertRaises(ValueError):
            check_travel(log, "near", scan=True, sample="live")

    def test_position_delivery(self):
        from tools.xh1_live_view import check_transfers
        staged = "XH1 sample tick=20 value=433\n"
        sent = "XH1 transfer tick=25 bytes=4 reply=433\n"
        self.assertEqual(check_transfers(staged + sent), [5])
        for log in ("", staged, sent, staged + staged + sent, staged + sent + sent,
                    staged + sent.replace("bytes=4", "bytes=3"),
                    staged + sent.replace("433", "999"), staged + sent.replace("25", "19")):
            with self.assertRaises(ValueError):
                check_transfers(log)

    def test_signed_guest_selection(self):
        from tools.xh1_live_view import check_selection
        def event(pc, a=0, b=0, c=0, d=0):
            return f"XH1 range tick=10 pc={pc:#x} a={a} b={b} c={c} d={d}\n"
        upper = event(0x19fb7d8, d=129) + event(0x19fb814, a=129)
        end = event(0x19fb848)
        self.assertEqual(check_selection(upper + end), (0, 129, 0, None, 0))
        lower = event(0x19fb7d8, d=-10) + event(0x19fb814, a=-10, b=20)
        self.assertEqual(check_selection(lower + event(0x19fb82c, a=-10, c=-5)
                                         + event(0x19fb848, c=-5)), (0, -10, 20, -5, -5))
        self.assertEqual(check_selection(event(0x19fb7d8, c=2) + end), (2, 0, None, None, 0))
        calibrated = (event(0x19fb7d8, d=-1) + event(0x19fb814, a=-1, b=2048)
                      + event(0x19fb82c, a=-1) + end)
        self.assertEqual(check_selection(calibrated, virtual_limit=True), (0, -1, 2048, 0, 0))
        for bad in (event(0x19fb7d8) + end, upper + end, calibrated.replace("2048", "1000")):
            with self.assertRaises(ValueError):
                check_selection(bad, virtual_limit=True)
        for bad in (upper, lower + end, upper + event(0x19fb848, c=129), upper + end + end):
            with self.assertRaises(ValueError):
                check_selection(bad)

    def test_virtual_limit_requires_guest_readback(self):
        from tools.xh1_live_view import check_virtual_limit
        setup = "XH1 virtual limit tick=42 key=0x1a0572 value=2048\n"
        read = "XH1 lookup tick=50 pc=0xd9d918 a=0x800 base=0x1a0572 extra=0 index=0\n"
        self.assertEqual(check_virtual_limit(setup + read * 2), 2)
        self.assertEqual(check_virtual_limit(setup + read.replace("50", "42")), 1)
        for bad in (setup, read, read + setup, setup * 2 + read, setup + read.replace("50", "41"),
                    setup + read + read.replace("0x800", "0x0"), setup + read.replace("index=0", "index=1")):
            with self.assertRaises(ValueError):
                check_virtual_limit(bad)

    def test_focus_window_matches_contrast_before_comparing_positions(self):
        from tools.xh1_live_view import focus_windows
        series = ("XH1 series tick=10 pc=0x19f56e0 caller=0x19f58b8 "
                  "y=707,5329,97831,7316,707 x=-1,-1,-1,-1,-1\n")
        positions = (0, 237, 992, 1767, 2048)
        samples = list(zip((707, 5329, 97831, 7316, 707), positions))
        self.assertEqual(focus_windows(series * 4, samples + [(707, 2048)]),
                         [((-1,) * 5, positions)] * 4)
        aligned = series.replace("-1,-1,-1,-1,-1", "0,237,992,1767,2048")
        self.assertEqual(focus_windows(aligned, samples), [(positions, positions)])
        for log, frames in (("", samples), (series, samples * 2), (series, samples[1:]),
                            (series.replace("97831", "1"), samples), (series.rstrip()[:-2], samples)):
            with self.assertRaises(ValueError):
                focus_windows(log, frames)

    def test_position_history_requires_ordered_guest_stores(self):
        from tools.xh1_live_view import check_position_history
        first = """XH1 sample tick=10 value=237
XH1 transfer tick=15 bytes=4 reply=237
XH1 callback tick=16 pc=0x1a3de7c a=0 b=237
XH1 callback tick=16 pc=0x1a3de9c a=237 b=2
XH1 source tick=16 pc=0x1a3da08 addr=0x1f8e106 size=2 value=0xed lr=0x0
"""
        second = first.replace("237", "992").replace("b=2\n", "b=3\n").replace(
            "0x1f8e106", "0x1f8e108").replace("0xed", "0x3e0")
        self.assertEqual(check_position_history(first + second), [237, 992])
        for bad in ("", second, first + first, first.replace("0xed", "0x0"),
                    first.replace("a=0", "a=1"), first.replace("0x1f8e106", "0x1f8e108"),
                    first.replace("reply=237", "reply=0"), first.split("XH1 source")[0]):
            with self.assertRaises(ValueError):
                check_position_history(bad)

    def test_scan_planner_uses_virtual_limit(self):
        from tools.xh1_live_view import check_scan_limit
        setup = "XH1 scan limit tick=11 key=0x1a09a2 value=2048\n"
        read = "XH1 scan read tick=11 index=0 value=2048\n"
        plan = "XH1 plan tick=12 pc=0x1a05ee0 addr=0x1da2c84 fields=[3841, 0, 0, 0, 0, 2048, 0]\n"
        self.assertEqual(check_scan_limit(setup + read + plan), (0, 2048))
        for bad in (read + plan, setup + read, setup + read * 2 + plan,
                    setup + read.replace("11", "10") + plan, setup + read + plan.replace("2048", "0")):
            with self.assertRaises(ValueError):
                check_scan_limit(bad)

    def test_absolute_scan_follows_payload(self):
        from tools.xh1_live_view import check_travel
        log = """XH1 S1 tick=1 level=Some(false)
XH1 lens tick=2 id=0x55 data=0x1200
XH1 lens tick=3 id=0x56 data=0x345
XH1 absolute tick=3 target=837
XH1 travel tick=3 from=256 to=837 end=2880003
XH1 lens tick=3100000 id=0x21 data=0x1
XH1 position tick=3100000 value=837
XH1 target tick=3200000 position=837"""
        self.assertEqual(check_travel(log, "near", scan=True, absolute=True), (1, 1, 1))
        for bad in (log.replace("0x345", "0x800"), log.replace("837", "1792"),
                    log.replace("XH1 absolute", "missing")):
            with self.assertRaises(ValueError):
                check_travel(bad, "near", scan=True, absolute=True)

    def test_scan_factor_changes_only_scan_travel(self):
        from tools.xh1_live_view import check_travel
        log = """XH1 S1 tick=1 level=Some(false)
XH1 lens tick=2 id=0x55 data=0x1200
XH1 lens tick=3 id=0x56 data=0x800
XH1 absolute tick=3 target=2048
XH1 travel tick=3 from=256 to=2048 end=5760003
XH1 target tick=2880003 position=1152
XH1 lens tick=6000000 id=0x21 data=0x1
XH1 position tick=6000000 value=2048
XH1 lens tick=6100000 id=0x55 data=0x1101
XH1 lens tick=6200000 id=0x56 data=0x400
XH1 absolute tick=6200000 target=1024
XH1 travel tick=6200000 from=2048 to=1024 end=9080000
XH1 target tick=9300000 position=1024"""
        self.assertEqual(check_travel(log, "near", scan=True, absolute=True, scan_factor=2), (2, 1, 2))
        rescan = log.replace("0x1200", "0x1210").replace("0x1101", "0x1211")
        self.assertEqual(check_travel(rescan, "near", scan=True, absolute=True, rescan_factor=2), (2, 1, 2))
        with self.assertRaises(ValueError):
            check_travel(rescan, "near", scan=True, absolute=True, scan_factor=2)
        for bad in (log.replace("1152", "2048"), log.replace("9080000", "11960000"),
                    log.replace("5760003", "2880003")):
            with self.assertRaises(ValueError):
                check_travel(bad, "near", scan=True, absolute=True, scan_factor=2)

    def test_peak_requires_sustained_green_and_ideal_pixels(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from tools.check_xh1_lock import check_peak, ideal_grating
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("requires Pillow")
        expected = bytes([240, 207, 128, 49, 16, 49, 128, 207]) * 384
        self.assertEqual(ideal_grating(), expected)
        with TemporaryDirectory() as root, patch("tools.check_xh1_lock.frame_contrast") as trace:
            folder = Path(root)
            frame = Image.new("L", (720, 480))
            frame.paste(Image.frombytes("L", (64, 48), expected), (328, 216))
            for name in ("bank0-000141.png", "bank0-000142.png", "latest-bank0.png"):
                frame.save(folder / name)
            for hits in ({}, {141: 79.1}, {141: 79.1, 143: 79.1}):
                trace.return_value = {}, hits
                with self.assertRaises(ValueError):
                    check_peak(folder)
            trace.return_value = {}, {141: 79.1, 142: 79.1}
            self.assertEqual(check_peak(folder), (2, 2))
            frame.putpixel((328, 216), 239)
            frame.save(folder / "latest-bank0.png")
            with self.assertRaisesRegex(ValueError, "unblurred"):
                check_peak(folder)
