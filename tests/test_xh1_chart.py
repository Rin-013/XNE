import csv
import io
import math
import unittest
from unittest.mock import patch

from tools.check_xh1_chart import column_report
from tools.xh1_chart import (BAND_SIZE, _recover, calibration, column_weight, consistent,
                             defocus, estimate, estimate_chart, measure, recover_local)
from tools.xh1_live_view import FRAME, disc_amplitude


def grating(period, amplitude, shift=0):
    y = [math.floor(110.5 + amplitude * math.cos((x + shift) * math.tau / period))
         for x in range(period)]
    return bytes((298 * level + 128) >> 8 for level in y) * (BAND_SIZE // period)


class ChartTests(unittest.TestCase):
    def test_column_report_counts_abstentions_and_flat_controls(self):
        rows = [(0, "signal", "disc", distance, True, [value]*3)
                for distance, value in ((0, 80), (32, None), (96, 96),
                                        (160, 64), (320, None), (None, 1600))]
        out = io.StringIO()
        with patch("tools.check_xh1_chart.column_trials", return_value=rows):
            column_report([0], out)
        results = list(csv.DictReader(io.StringIO(out.getvalue())))
        self.assertEqual([r["method"] for r in results], ["local_guard", "full", "shared"])
        for row in results:
            self.assertEqual((row["nonflat"], row["gate_open"], row["valid"]), ("5", "5", "3"))
            self.assertAlmostEqual(float(row["mae"]), 176/3, places=3)
            self.assertEqual((row["false_warning"], row["missed"], row["flat_estimates"]),
                             ("1", "2", "1"))

    def test_shared_offsets_need_correlated_half_differences(self):
        def stripe(*changes):
            return bytes([100+x for x in changes] + [100]*(64-len(changes))) * 24

        top = stripe(1)
        self.assertEqual(column_weight(top + top), 1)
        self.assertAlmostEqual(column_weight(top + stripe(2)), .8)
        self.assertEqual(column_weight(top + stripe(1, 1, 1)), 0)  # exactly half
        self.assertEqual(column_weight(top + stripe(-1)), 0)
        self.assertEqual(column_weight(top + stripe(0, 1)), 0)
        self.assertEqual(column_weight(bytes([96, 104])*BAND_SIZE), 0)
        with self.assertRaises(ValueError):
            column_weight(top)

    def test_cancel_common_frequencies_before_taking_magnitudes(self):
        clean = grating(8, 42, 1) + grating(32, 50, 3)
        # Shared sinusoidal noise plus a half-to-half change. Zero DC.
        offset = [round(5*math.cos(math.tau*x/8) + 7*math.sin(math.tau*x/32))
                  + (1 if x < 32 else -1) for x in range(64)]
        noisy = bytes(y+offset[i%64] for i, y in enumerate(clean))
        self.assertEqual(column_weight(noisy), 1)
        self.assertNotEqual(measure(noisy), measure(clean))
        corrected = measure(noisy, correct=True, local=True, columns="shared")
        for actual, expected in zip(corrected, measure(clean), strict=True):
            self.assertAlmostEqual(actual, expected, places=6)
        self.assertEqual(defocus("disc", noisy, local=True, columns="shared"),
                         defocus("disc", noisy, local=True))  # unclipped bypass
        with self.assertRaises(ValueError):
            measure(noisy, correct=True, columns="shared")
        with self.assertRaises(ValueError):
            defocus("disc", noisy, local=True, columns="unknown")

    def test_native_scanout_matches_analytic_response(self):
        for model in ("gaussian", "disc"):
            for d, fine, coarse in calibration(model):
                def amplitude(k):
                    if model == "disc":
                        return disc_amplitude(d, k)
                    return 96 * math.exp(-.5 * (d * math.tau / (k * 256))**2)

                crop = grating(8, amplitude(8)) + grating(32, amplitude(32))
                a, b = measure(crop)
                self.assertAlmostEqual(a, fine, places=7)
                self.assertAlmostEqual(b, coarse, places=7)

    def test_chart_requires_both_regions(self):
        self.assertIsNone(measure(bytes(2 * BAND_SIZE)))
        self.assertIsNone(measure(grating(8, 20) + bytes(BAND_SIZE)))
        with self.assertRaises(ValueError):
            measure(bytes(BAND_SIZE))
        a = measure(grating(8, 20) + grating(32, 80))
        b = measure(grating(8, 20, 2) + grating(32, 80, -5))
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y)

    def test_sidelobes_and_missing_matches(self):
        _, a, b = calibration("disc")[40]
        self.assertIsNone(estimate("disc", (a, b), 2048, 0, 1, 2, bands="fine"))
        self.assertEqual(estimate("disc", (a, b), 2048, 0, 1, 2), 1408)
        for scores in (None, (.9, .01), (math.nan, b), (a, math.inf)):
            self.assertIsNone(estimate("disc", scores, 2048, 0, 1, 2))

    def test_sign_and_deadline_requirements(self):
        scores = calibration("gaussian")[40][1:]
        latest = 3 * FRAME // 2
        self.assertEqual(estimate("gaussian", scores, 2048, 0, latest-1, latest), 1408)
        for args in ((2047, 0, 1, 2), (2048, -1, 1, 2), (2048, 2, 1, 3),
                     (2048, 0, 1, 1), (2048, 0, 2, 1), (2048, 0, latest, latest+1)):
            self.assertIsNone(estimate("gaussian", scores, *args))

    def test_baseline_can_only_reject(self):
        scores = calibration("gaussian")[40][1:]
        self.assertTrue(consistent("gaussian", scores, 2048, 1408 + 64))
        self.assertFalse(consistent("gaussian", scores, 2048, 1408 - 65))
        self.assertFalse(consistent("gaussian", scores, 2048, None))
        self.assertFalse(consistent("gaussian", scores, 2047, 1408))
        self.assertFalse(consistent("gaussian", None, 2048, 1408))

    def test_correct_mean_after_black_clipping(self):
        # With noise sigma 12 a signal one sigma above black averages 13.00 after clipping.
        self.assertAlmostEqual(_recover([12.99978565], 12)[0], 12, delta=.01)
        self.assertEqual(_recover([23, 45], 0), [23, 45])

    def test_two_clipped_moments_recover_each_phase_independently(self):
        for sigma in (4, 12, 16):
            for z in (0, .25, .5, 1, 2, 8):
                p = (1+math.erf(z/math.sqrt(2)))/2
                first = z*p + math.exp(-z*z/2)/math.sqrt(math.tau)
                second = z*first+p
                observed = first*sigma
                sd = sigma*math.sqrt(second-first*first)
                result = recover_local(observed, sd)
                self.assertAlmostEqual(result, z*sigma, delta=.08*sigma)
                self.assertTrue(0 <= result <= observed)
        self.assertEqual(recover_local(42, 0), 42)
        self.assertEqual(recover_local(0, 0), 0)
        with self.assertRaises(ValueError):
            measure(bytes(3072), local=True)

    def test_local_noise_only_changes_clipped_crops_and_rejects_flat(self):
        crop = grating(8, 96)+grating(32, 96)
        for model in ("gaussian", "disc"):
            self.assertEqual(defocus(model, crop), defocus(model, crop, local=True))
            self.assertIsNone(defocus(model, bytes(3072), local=True))
            self.assertIsNone(defocus(model, bytes([40])*3072, local=True))
        try:
            import numpy as np
        except ImportError:
            self.skipTest("chart generation needs numpy")
        from tools.check_xh1_chart import chart
        rng = np.random.default_rng(141000)
        original, local = [], []
        for _ in range(40):
            crop = chart(0, False, rng.uniform(0, math.tau, 2), rng.normal(size=(48, 64)),
                         "dim", signal_noise=True)
            original.append(defocus("gaussian", crop))
            local.append(defocus("gaussian", crop, local=True))
        self.assertLess(local.count(None), original.count(None))
        self.assertLessEqual(local.count(None), 2)

    def test_flat_missing_and_stale_charts(self):
        reference = grating(8, disc_amplitude(640)) + grating(32, disc_amplitude(640, 32))
        def predict(crop, peak=1455, position=2048, display=10, decision=11):
            return estimate_chart("disc", reference, peak, crop, position, 0, display, decision)
        self.assertEqual(predict(reference), 1408)
        for level in (0, 1, 127, 255):
            flat = bytes([level]) * (2 * BAND_SIZE)
            self.assertIsNone(predict(flat))
            self.assertIsNone(estimate("disc", measure(flat), 2048, 0, 1, 2))
        self.assertIsNone(predict(reference, position=2047))
        self.assertIsNone(predict(reference, peak=None))
        self.assertIsNone(predict(reference, peak=1200))
        self.assertIsNone(predict(reference, display=11))
        self.assertIsNone(predict(reference, decision=2*FRAME))
        with self.assertRaises(ValueError):
            predict(reference[:-1])

    def test_noise_control_pairs_and_rejections(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        from tools.check_xh1_chart import chart, observations, trial
        _, scan = [s for s in observations() if s[0]["run"] == "move_1"]
        for condition in ("normal", "dim", "mismatch"):
            target, old = trial(scan, "gaussian", condition, -1, 68000)
            truth, new = trial(scan, "gaussian", condition, -1, 68000, noise_test=True)
            self.assertEqual((target, old[0], *old[-2:]), (truth, *new[:3]))
            if condition != "dim":
                self.assertEqual(new[2:], (old[-1],) * 3)
        rng = numpy.random.default_rng(68000)
        phases = rng.uniform(0, math.tau, size=2)
        reference = chart(640, False, phases, rng.normal(size=(48, 64)), "dim")
        noisy_flat = numpy.clip(32 + 12*rng.normal(size=(48, 64)), 0, 255).astype("uint8")
        self.assertIsNone(estimate_chart("gaussian", reference, 1434, noisy_flat.tobytes(),
                                         2048, 0, 1, 2))
        reference = grating(8, disc_amplitude(640)) + grating(32, disc_amplitude(640, 32))
        for seed, level in ((257, 25), (31, 21), (799, 21)):
            values = numpy.random.default_rng(seed).normal(level, 12, 3072)
            flat = numpy.clip(numpy.rint(values), 0, 255).astype("uint8").tobytes()
            self.assertIsNone(estimate_chart("disc", reference, 1455, flat, 2048, 0, 1, 2))

    def test_trial_is_paired_and_causal(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        from tools.check_xh1_chart import observations, trial
        for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
            _, scan = [s for s in observations() if s[0]["run"] == name]
            here, predictions = trial(scan, model, "normal", 0, 65000)
            self.assertEqual(here, 1408)
            self.assertEqual(predictions[-2:], (here, here))
            _, mismatch = trial(scan, model, "mismatch", -1, 65000)
            self.assertIsNone(mismatch[-1])
            back, _ = trial(scan, model, "normal", -1, 65000)
            ahead, _ = trial(scan, model, "normal", 1, 65000)
            self.assertAlmostEqual(back + ahead, 2 * here)
            read = scan[1] + (61992 if model == "gaussian" else 64150)
            self.assertEqual(scan[0]["read"], read)
            rng = numpy.random.default_rng(65000)
            start = read + rng.uniform(0, 8) * FRAME
            displacement = rng.uniform(16, 64) * (scan[0]["tick"] - start) / FRAME
            self.assertAlmostEqual(back, here - displacement)
            # Change only the scoring time. No decision may see the new target.
            request = dict(scan[0], tick=scan[0]["tick"] + FRAME)
            later, updated = trial((request, *scan[1:]), model, "normal", -1, 65000)
            self.assertLess(later, back)
            self.assertEqual(updated, trial(scan, model, "normal", -1, 65000)[1])

    def test_arrival_and_next_three_renders(self):
        from tools.check_xh1_chart import settled_targets
        for request, end, first in ((3025107416, 3027987416, 3028000000),
                                    (3028121085, 3031001085, 3031200000),
                                    (320000, 3200000, 3200000)):
            self.assertEqual(settled_targets(lambda tick: tick, request),
                             (end, (first, first + FRAME, first + 2*FRAME)))

    def test_arrival_reuses_request_predictions(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("noise generation requires numpy")
        from tools.check_xh1_chart import observations, trial
        _, scan = [s for s in observations() if s[0]["run"] == "delayed-move"]
        args = scan, "disc", "dim", -1, 68001
        current, estimates = trial(*args, noise_test=True)
        (arrival, frames), later = trial(*args, settle=True)
        self.assertEqual(later, (estimates[0], estimates[2], estimates[-1]))
        self.assertLess(arrival, current)
        self.assertLessEqual(frames[0], arrival)
        self.assertEqual(frames, (1024, 1024, 1024))
        self.assertLess(abs(later[2] - current), abs(later[0] - current))
        self.assertGreater(abs(later[2] - arrival), abs(later[0] - arrival))
