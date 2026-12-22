import unittest

from tools.xh1_live_view import check_disc, disc_amplitude


class DiscTests(unittest.TestCase):
    def test_virtual_profile_boundary_and_readback(self):
        from tools.xh1_live_view import profile_intervals

        def trial(cap):
            tick = 2971000000
            limit = cap * 10
            result = int(limit >= 168)
            setup = f"XH1 cap setup tick={tick} key=0x1a48d1 value={cap}\n" if cap else ""
            return setup + "".join(f"XH1 {kind} tick={tick} core=0 pc={pc:#x} {fields}\n"
                                    for kind, pc, fields in (
                ("cap", 0x1ac02ac, f"value={0x1a48d1} prior=0"),
                ("cap", 0x1ac02b0, f"value={cap} prior={cap}"),
                ("interval", 0x1ac03c4, "r0=168 r7=50"),
                ("interval", 0x1ac03dc, f"r5={limit} r6=1170 r0=168"),
                ("interval", 0x1ac03e4, f"r5={limit} r0=168"),
                ("interval", 0x1ac03f4, f"r0={result}"),
                ("bound", 0x1961e00, f"r0={result}")))

        self.assertEqual(profile_intervals(trial(0)), {(0, 168): 1})
        for cap in (16, 17):
            log = trial(cap)
            self.assertEqual(profile_intervals(log, cap), {(10 * cap, 168): 1})
            for bad in (log.replace("1170", "120"), log.replace("core=0", "core=1", 1),
                        log.replace("prior=0", "prior=1"), log.split("\n", 1)[1],
                        log.replace("0x1ac03f4 r0=", "0x1ac03f4 r0=9"),
                        log.replace("0x1961e00", "0x1961e04"), log + log):
                with self.assertRaises(ValueError):
                    profile_intervals(bad, cap)

    def test_route_checks_predicate_and_forwarded_message(self):
        from tools.xh1_live_view import phase_routes

        def event(pc, value, lr=0, flags="0, 0, 0, 0"):
            return f"XH1 gate tick=5 core=0 pc={pc:#x} lr={lr:#x} value={value} flags=[{flags}]\n"

        start = event(0x1945c38, 298, flags="0, 0, 0, 2")
        first = event(0x1961334, 0, 0x1945c58) + event(0x1961340, 1)
        second = event(0x196134c, 0) + event(0x1961358, 1)
        last = event(0x1961364, 0) + event(0x1945c58, 0)
        wrapper = event(0x193395c, 298, 0x1945c90)
        log = start + first + second + last + wrapper
        direct = event(0x19336f0, 290, 0x1945d34)
        self.assertEqual(phase_routes(log + direct), {28: 1})
        self.assertEqual(phase_routes(direct), {})
        for bad in (log.replace(first, ""), log.replace(second, ""), log.replace(wrapper, ""),
                    log.replace("0x1945c90", "0x1945d88"), log.replace("0x193395c", "0x19336f0"),
                    log.replace("value=298", "value=299", 1), log.replace("0, 0, 0, 0", "0, 0, 0, 1"),
                    log.replace("core=0", "core=1", 1), log.replace("tick=5", "tick=9", 1)):
            with self.assertRaises(ValueError):
                phase_routes(bad)

        # Synthetic counterfactual. B == 1 skips both remaining comparisons.
        other = (first + event(0x196134c, 1) + event(0x1945c58, 1)
                 + event(0x19336f0, 298, 0x1945c6c)).replace("0, 0, 0, 0", "0, 1, 0, 0")
        self.assertEqual(phase_routes(start + other), {27: 1})

    def test_focus_and_polarity(self):
        self.assertEqual(disc_amplitude(0), 96)
        self.assertAlmostEqual(disc_amplitude(-512), -6.573108038, places=7)
        self.assertEqual(disc_amplitude(512), disc_amplitude(-512))

    def test_dim_disc_preserves_black_and_scales_amplitude(self):
        from io import BytesIO
        from tools.xh1_live_view import check_disc_frame
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("requires Pillow")

        log = ("XH1 disc tick=2996000000 pos=1024 diameter=0 phase=0 amp=12\n"
               "XH1 target tick=2996000000 position=1024\n")
        self.assertEqual(check_disc(log, dim=True), (1, 0))
        with self.assertRaises(ValueError):
            check_disc(log)
        frame = Image.new("L", (720, 480))
        period = bytes([30, 26, 16, 6, 2, 6, 16, 26])
        frame.paste(Image.frombytes("L", (64, 48), period * 384), (328, 216))
        with BytesIO() as image:
            frame.save(image, "PNG")
            check_disc_frame(image, log, dim=True)
            with self.assertRaises(ValueError):
                check_disc_frame(image, log)

    def test_match_render_and_statistics_independently(self):
        row = "XH1 disc tick=2996000000 pos=512 diameter=10.8 phase=-3.6 amp=-6.573108038\n"
        log = (row + "XH1 target tick=2996000000 position=512\n" +
               row + "XH1 contrast tick=2996000000 pos=512 value=6731\n")
        self.assertEqual(check_disc(log), (2, 2))
        for bad in (log.replace("phase=-", "phase="), log.replace("amp=-", "amp="),
                    log.replace(row, "", 1), log.replace("position=512", "position=513")):
            with self.assertRaises(ValueError):
                check_disc(bad)

    def test_phase_task_messages_require_observed_entry(self):
        from tools.xh1_live_view import phase_activity, PHASE_TASKS

        start = "".join(f"XH1 phase tick=100 core=1 pc={pc:#x} value=0\n"
                        for pcs in PHASE_TASKS.values() for pc in pcs[:2])
        event = "XH1 phase tick=2970000000 core=1 pc=0x1ab2e5c value=5925\n"
        self.assertEqual(phase_activity(start + event)["main"], {"entry": 1, "return_0x0": 1, "late_0x1725": 1})
        for invalid in (event, "", start * 2, start.replace("value=0", "value=1"),
                        start + event.replace("5925", "65536"),
                        start + event.replace("0x1ab2e5c", "0xdead")):
            with self.assertRaises(ValueError):
                phase_activity(invalid)

    def test_dispatch_pairs_and_hold_boundary(self):
        from tools.xh1_live_view import phase_dispatch

        event = ("XH1 table tick=2970000000 pc=0x192dc10 addr=0x1bdc858\n"
                 "XH1 table tick=2970000000 pc=0x192dc1c addr=0x1bdc6b0\n")
        log = event + event.replace("2970000000", "3034800000") + "XH1 path tick=1\n"
        self.assertEqual(phase_dispatch(log), {"paired_reads": 2, "during_hold": {28: 1},
                                               "path_hits": 1})
        for bad in ("", event.replace("6b0", "6b4"), event.replace("858", "859")):
            with self.assertRaises(ValueError):
                phase_dispatch(bad)
