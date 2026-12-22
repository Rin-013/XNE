"""Reject stale weak measurements in the offline paired-view controller."""
from collections import Counter, deque
import unittest
from unittest.mock import patch

from tools.check_xh1_pursuit import (DISC, LAG, RETRIES, corroborates, estimate, follow,
                                     generated, gradient_support, observe, render)
from tools.check_xh1_residuals import correlated, samples


class FaintTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("requires NumPy and Pillow")
        self.np = np

    def test_signed_fresh_evidence_in_both_halves(self):
        np = self.np
        pair = np.random.default_rng(69).integers(0, 256, (2, 48, 64), dtype=np.uint8)
        history = [pair]*5
        self.assertTrue(corroborates(pair, history))
        opposite = pair.copy()
        opposite[:, 24:] = pair[::-1, 24:]
        for bad in (None, pair[:, :23], pair[::-1], opposite, np.zeros_like(pair)):
            self.assertFalse(corroborates(bad, history))
        self.assertFalse(corroborates(pair, history[:-1]))
        self.assertFalse(corroborates(pair, [None]+history[:-1]))
        self.assertIsNone(estimate(pair, DISC, refine=True, history=[pair[:, :-1]]))

    def test_only_six_consecutive_rejections_can_trigger_the_retry(self):
        pair = self.np.ones((2, 48, 64), dtype=self.np.uint8)
        pair[:, (5, 29), 24] = 16
        def fake(current, *args, history=(), **kwargs):
            if current is None or current.shape != pair.shape:
                return None
            if current[0, 0, 0] == 2:
                return 0
            return 128 if len(history) == 5 else None

        with (patch("tools.check_xh1_pursuit.estimate", fake),
              patch("tools.check_xh1_pursuit.corroborates", return_value=True),
              patch("tools.check_xh1_pursuit.intercept") as forecast):
            for rule in ("six", "gradient", "endpoints"):
                for middle, start in ((None, 8), (pair[:, :10], 8), (2*pair, 8), (pair, 5)):
                    def read(i, points):
                        return middle if i == 2 else pair if i <= 8 else None
                    _, steps = follow(1022, "temporal", read, weak=rule)
                    step, = steps
                    self.assertEqual((step.start, step.delta), (start+LAG, 128))
            for rule in ("never", "paired", "pooled"):
                _, steps = follow(1022, "temporal", lambda i, _: pair, weak=rule)
                self.assertFalse(steps)
            forecast.assert_not_called()

    def test_confirmation_rejects_a_last_frame_already_inside_tolerance(self):
        # The final noise draw is shared across all three histories.
        seed = 410008
        texture = self.np.asarray(dict(generated(410000))[seed][1], float)
        noise = correlated(410200)
        sample = samples(noise*(1.5/noise.std()), seed+100, False)
        latest = sample(render(texture, [16], scale=DISC), seed, 47, .125)
        for size, expected in ((96, 101), (128, 128), (256, 224)):
            past = render(texture, [size], scale=DISC)
            inputs = [sample(past, seed, i, .125) for i in range(42, 47)] + [latest]
            for rule in RETRIES:
                history = deque(maxlen=5)
                readings = [observe(pair, i, 1022, .5, "temporal", rule, history)
                            for i, pair in enumerate(inputs)]
                self.assertEqual(readings[:5], [(None, 0)]*5)
                self.assertEqual(readings[5], (None, 0) if rule == "confirm" else (expected, 6))

    def test_retry_on_uninterrupted_faint_views(self):
        textures = dict(generated(415000))
        noise = correlated(415200)
        noise *= 1.5/noise.std()
        for seed, size, end, expected in (
                (415000, 96, 11, (98, 98, 98, None)),
                (415000, 96, 17, (None, 82, None, None)),
                (415000, 96, 41, (None, 92, 92, None)),
                (415001, 128, 29, (110, 110, 110, 110))):
            view = render(self.np.asarray(textures[seed][1], float), [size], scale=DISC)
            sample = samples(noise, seed+100, False)
            for rule, value in zip(RETRIES, expected):
                history = deque(maxlen=5)
                for i in range(end-5, end+1):
                    reading = observe(sample(view, seed, i, .125), i, 1022, .5, "temporal", rule, history)
                    self.assertEqual(reading, (value, 6) if i == end and value else (None, 0))

    def test_gradient_uses_both_halves_and_independent_endpoints(self):
        np = self.np
        texture = np.asarray(next(generated(314159))[1][0], float)
        for error in (-192, 192):
            pair = np.rint(render(texture, [error], scale=DISC)).astype(np.uint8)
            history = [pair]*5
            mixed = pair.copy()
            mixed[:, 24:] = pair[::-1, 24:]
            self.assertTrue(gradient_support(pair, history, error, endpoints=True))
            for invalid in (None, pair[:, :-1], mixed, pair[::-1], np.zeros_like(pair)):
                self.assertFalse(gradient_support(invalid, history, error))
            for value in (None, -error, -64, 64):
                self.assertFalse(gradient_support(pair, history, value))
            self.assertFalse(gradient_support(pair, history[1:], error))
            changed = [pair[::-1], *history[1:]]
            self.assertTrue(gradient_support(pair, changed, error))
            self.assertFalse(gradient_support(pair, changed, error, endpoints=True))

    def test_latest_frame_challenge(self):
        # Test the fallback by itself, including windows where a normal
        # controller could already have accepted an earlier reading.
        np = self.np
        bank = correlated(359200)
        bank *= 1.5/bank.std()
        candidates, passed = Counter(), Counter()
        for seed, (_, faint) in generated(359000):
            texture = np.asarray(faint, float)
            sample = samples(bank, seed+100, False)
            focus = render(texture, [0], scale=DISC)
            for error in (96, 128, 256, 384):
                views = render(texture, [error], scale=DISC)
                alternatives = dict(same=views, blank=np.full_like(views, 128), reversed=views[::-1],
                                    focused=focus, shifted=np.roll(views, 20, axis=2))
                for start in range(0, 48, 6):
                    old = [sample(views, seed, i, .125) for i in range(start, start+5)]
                    for label, latest in alternatives.items():
                        live = sample(latest, seed, start+5, .125)
                        value = estimate(live, DISC, refine=True, pool=True, center=True,
                                         history=old, sensitive=True)
                        if value is None or abs(value) <= 64:
                            continue
                        candidates[label] += 1
                        if corroborates(live, old):
                            passed[label] += 1
                            self.assertGreater(value, 0)
        self.assertEqual(set(candidates), set(alternatives))
        self.assertEqual(set(passed), {"same"})
        self.assertGreater(passed["same"], 40)
