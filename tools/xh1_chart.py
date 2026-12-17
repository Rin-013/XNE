"""Offline focus estimate for a known, aligned two-band simulator chart only."""
import cmath
import csv
import math
from functools import lru_cache
from pathlib import Path

from .xh1_live_view import FRAME

CALIBRATION = Path(__file__).resolve().parents[1] / "evidence/xh1-chart.csv"
BAND_SIZE = 64 * 24
PERIODS = (8, 32)


@lru_cache
def calibration(model):
    if model not in ("gaussian", "disc"):
        raise ValueError("Unknown virtual blur model")
    rows = []
    with CALIBRATION.open() as source:
        for distance, row in zip(range(0, 2049, 16), csv.DictReader(source), strict=True):
            response = tuple(float(row[f"{model}{k}"]) for k in PERIODS)
            if int(row["defocus"]) != distance or not all(0 <= v <= 1 for v in response):
                raise ValueError("Invalid chart calibration")
            rows.append((distance, *response))
    return tuple(rows)


def measure(crop):
    """Return fine and coarse modulation from 64 x 48 grayscale bytes."""
    if len(crop) != 2 * BAND_SIZE:
        raise ValueError("Expected two complete 64 x 24 bands")
    result = []
    for index, period in enumerate(PERIODS):
        band = crop[index * BAND_SIZE:(index + 1) * BAND_SIZE]
        bins = [sum(band[i::period]) for i in range(period)]
        dc = sum(bins)
        if not dc:
            return None
        harmonic = sum(v * cmath.exp(-1j * math.tau * i / period) for i, v in enumerate(bins))
        result.append(2 * abs(harmonic) / dc)
    return tuple(result)


def _lookup(model, modulation, bands):
    if bands not in ("both", "fine", "coarse"):
        raise ValueError("Unknown chart bands")
    if modulation is None:
        return None
    fine, coarse = modulation
    matches = [d for d, a, b in calibration(model)
               if (bands == "coarse" or abs(a - fine) <= .02)
               and (bands == "fine" or abs(b - coarse) <= .02)]
    if not matches or matches[-1] - matches[0] > 128:
        return None
    return 2048 - (matches[0] + matches[-1]) // 2


def consistent(model, baseline, position, peak):
    """Use the prior endpoint crop only as evidence against bad calibration."""
    if position != 2048 or peak is None:
        return False
    anchor = _lookup(model, baseline, "both")
    return anchor is not None and abs(peak - anchor) <= 64


def estimate(model, modulation, position, captured, displayed, decision, *, bands="both"):
    """Only the upper stop resolves the direction of defocus in this fixture."""
    if (position != 2048 or not 0 <= captured <= displayed < decision
            or 2 * (decision - captured) > 3 * FRAME):
        return None
    return _lookup(model, modulation, bands)
