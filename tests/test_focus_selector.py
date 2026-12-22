import unittest

from tools.xh1_live_view import check_continuous_callbacks, check_selector


class FocusSelectorTests(unittest.TestCase):
    def test_match_pins_and_guest_state_at_press(self):
        line = "XH1 selector tick=123 pins=[1, 1] stable=0,1,0"
        check_selector(line, "c", 123)
        for log in ("", line.replace("[1, 1]", "[1, 0]"), line.replace("0,1,0", "1,0,0"),
                    line.replace("123", "124"), line + "\n" + line):
            with self.assertRaises(ValueError):
                check_selector(log, "c", 123)

    def test_callback_index_restarts_with_drive_only(self):
        drive = "XH1 travel tick=1 from=0 to=2048 end=9\n"
        sample = ("XH1 sample tick=2 value=64\n"
                  "XH1 callback tick=3 pc=0x1a3de7c a=0 b=64\n"
                  "XH1 callback tick=4 pc=0x1a3de9c a=64 b=2\n")
        self.assertEqual(check_continuous_callbacks((drive + sample) * 2), [[64], [64]])
        for log in (drive, sample, drive + sample * 2, drive + sample.replace("b=64", "b=0"),
                    drive + sample.split("XH1 callback")[0] + drive):
            with self.assertRaises(ValueError):
                check_continuous_callbacks(log)

    def test_release_and_final_error_are_distinct(self):
        from tools.xh1_live_view import tracking_error

        rows = [f"XH1 target tick={t} position=2048"
                for t in range(2984000000, 3007800000, 800000)]
        rows.append("XH1 target tick=3008000000 position=1022")
        errors = tracking_error("\n".join(rows), 1024)
        self.assertEqual(errors["release_error"], 1024)
        self.assertEqual(errors["final_error"], 2)
        with self.assertRaises(ValueError):
            tracking_error("\n".join(rows[1:]), 1024)


class TrackingTests(unittest.TestCase):
    def trial(self, profile):
        from tools.xh1_live_view import FRAME, MOVE, RELEASE, track_target

        rows = [f"XH1 S1 tick={RELEASE} level=Some(true) stable=1 raw=1",
                f"XH1 selector tick={RELEASE} pins=[1, 1] stable=0,1,0"]
        for tick in range(MOVE - FRAME, RELEASE, FRAME):
            rows.append(f"XH1 target tick={tick} position={track_target(profile, tick)}")
        return "\n".join(rows)

    def test_ramp_and_reverse(self):
        from tools.xh1_live_view import measure_tracking, track_target

        self.assertEqual(track_target("move", 3003200000), 1408)
        self.assertEqual(track_target("reverse", 3019200000), 1216)
        self.assertEqual(track_target("reverse", 3022400000), 1024)
        metrics = measure_tracking(self.trial("reverse"), "reverse")
        self.assertEqual(metrics["reversals"], 1)
        self.assertEqual(metrics["missed_frames"], 0)
        self.assertEqual(metrics["first_three_in_tolerance_ticks"], 0)

    def test_delayed_profiles_keep_release_and_shift_both_ramps(self):
        from tools.xh1_live_view import FRAME, MOVE, measure_tracking, track_target

        for profile in ("move", "reverse", "fixed"):
            delayed = "delayed-" + profile
            for t in range(MOVE - FRAME, MOVE + 40 * FRAME, FRAME):
                self.assertEqual(track_target(delayed, t + 5 * FRAME), track_target(profile, t))
            log = self.trial(delayed)
            result = measure_tracking(log, delayed)
            self.assertEqual(result["visible_frames"], 27)
            self.assertEqual(result["missed_frames"], 0)
            self.assertEqual(result["first_three_in_tolerance_ticks"], 0)
            missed = log.replace("tick=3000000000 position=1024", "tick=3000000000 position=768")
            with self.assertRaisesRegex(ValueError, "Initial target missed"):
                measure_tracking(missed, delayed)

    def test_missed_target_and_incomplete_hold(self):
        from tools.xh1_live_view import measure_tracking

        log = self.trial("fixed")
        metrics = measure_tracking(log, "occluded")
        self.assertEqual(metrics["release_error"], 384)
        self.assertEqual(metrics["missed_frames"], 32)
        self.assertIsNone(metrics["first_three_in_tolerance_ticks"])
        for bad in (log.replace("stable=1 raw=1", "stable=0 raw=0"),
                    log.replace("position=1024", "position=256", 1),
                    log.rsplit("\n", 1)[0]):
            with self.assertRaises(ValueError):
                measure_tracking(bad, "move")

    def test_reverse_plan_checks_both_local_bounds(self):
        from tools.xh1_live_view import check_scan_limit

        first = ("XH1 scan limit tick=11 key=0x1a09a2 value=2048\n"
                 "XH1 scan read tick=11 index=0 value=2048\n"
                 "XH1 plan tick=12 pc=0x1a05ee0 addr=0x1da2c84 "
                 "fields=[3841, 0, 0, 0, 0, 2048, 0] local=[0, 2048, 0, 1]\n")
        back = ("XH1 plan tick=13 pc=0x1a05ee0 addr=0x1da2c84 "
                "fields=[3073, 1, 0, 0, 1022, 0, 0] local=[0, 1022, 0, 0]\n")
        self.assertEqual(check_scan_limit(first + back, True), (0, 2048))
        for bad in (back.replace("1022", "2049"), back.replace("1022", "512", 1),
                    back.split(" local")[0]):
            with self.assertRaises(ValueError):
                check_scan_limit(first + bad, True)
