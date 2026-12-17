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
