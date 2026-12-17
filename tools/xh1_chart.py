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


def _recover(means, sigma):
    """Invert the mean of max(0, signal + Gaussian noise) in each phase bin."""
    if not sigma:
        return means
    corrected = []
    for observed in means:
        z = observed / sigma
        # E[max(0, X)] - E[X] = sigma * (phi(z) - z * Phi(-z)).
        for _ in range(3):
            bias = math.exp(-.5 * z*z) / math.sqrt(math.tau) - z * .5 * math.erfc(z / math.sqrt(2))
            z = max(0, observed / sigma - bias)
        corrected.append(z * sigma)
    return corrected


def recover_local(mean, deviation):
    """Fit the unclipped mean from both moments of a zero-clipped Gaussian."""
    if not mean or not deviation:
        return mean
    z = mean/deviation
    for _ in range(5):
        # For Y = max(0, Z+z), Z standard normal, E[Y] = z + bias
        # and E[Y²] = (1+z²)*(1-tail) + z*density.
        tail = .5*math.erfc(z/math.sqrt(2))
        density = math.exp(-.5*z*z)/math.sqrt(math.tau)
        bias = density-z*tail
        variance = 1-(1+z*z)*tail+z*density-bias*(2*z+bias)
        sigma = deviation/math.sqrt(variance)
        z = max(0., mean/sigma-bias)
    return z*sigma


def measure(crop, *, noisy=False, correct=False, local=False):
    """Measure two stripes in a 64 x 48 grayscale crop. Optionally correct black clipping."""
    if len(crop) != 2 * BAND_SIZE:
        raise ValueError("Expected two complete 64 x 24 bands")
    if local and not correct:
        raise ValueError("Local estimation requires clipping correction")
    result = []
    detectable = False
    for index, period in enumerate(PERIODS):
        band = crop[index * BAND_SIZE:(index + 1) * BAND_SIZE]
        groups = [band[i::period] for i in range(period)]
        bins = [sum(group) for group in groups]
        dc = sum(bins)
        if not dc:
            return None
        sigma = 0
        if noisy or correct:
            # Use the bright half of the pattern to limit bias from black clipping.
            n = BAND_SIZE // period
            residuals = [sum(y*y for y in group) - total**2/n
                         for group, total in zip(groups, bins, strict=True)]
            bright = [v for v, total in zip(residuals, bins, strict=True) if total*period >= dc]
            sigma = math.sqrt(sum(bright) / ((n-1) * len(bright)))
            if sigma > .6 * dc / BAND_SIZE:
                return None
            if correct:
                if local:
                    bins = [recover_local(total/n, math.sqrt(max(0., v)/(n-1)))
                            for v, total in zip(residuals, bins, strict=True)]
                else:
                    bins = _recover([v/n for v in bins], sigma)
                dc = sum(bins)
                if not dc:
                    return None
        harmonic = sum(v * cmath.exp(-1j * math.tau * i / period) for i, v in enumerate(bins))
        # For independent noise each Fourier component has standard deviation
        # sigma * sqrt(N/2). Corrected bins are means, not sums.
        scale = BAND_SIZE // period if correct else 1
        detectable |= abs(harmonic) * scale > 5 * sigma * math.sqrt(BAND_SIZE / 2)
        result.append(2 * abs(harmonic) / dc)
    return tuple(result) if detectable or not (noisy or correct) else None


def _lookup(model, modulation, bands):
    if bands not in ("both", "fine", "coarse"):
        raise ValueError("Unknown chart bands")
    if modulation is None:
        return None
    fine, coarse = modulation
    # A flat patch can otherwise match a joint minimum of the disc response.
    if bands == "both" and max(fine, coarse) < .06:
        return None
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


def _fit_crop(model, crop, correct, *, local=False):
    if crop.count(0) < 16:
        return _lookup(model, measure(crop), "both")
    modulation = measure(crop, noisy=True, correct=correct, local=local)
    if modulation is None or max(modulation) < .06:
        return None
    fine, coarse = modulation
    scores = [(math.hypot(a - fine, b - coarse), d) for d, a, b in calibration(model)]
    best, distance = min(scores)
    if best > .06 or any(abs(d - distance) > 128 and score < best + .01 for score, d in scores):
        return None
    return 2048 - distance


def defocus(model, crop, *, local=False):
    """Unsigned virtual distance. The chart alone cannot resolve its sign."""
    estimate = _fit_crop(model, crop, True, local=local)
    return None if estimate is None else 2048 - estimate


def _eligible(position, captured, displayed, decision):
    return (position == 2048 and 0 <= captured <= displayed < decision
            and 2 * (decision - captured) <= 3 * FRAME)


def estimate_chart(model, reference, peak, crop, position, captured, displayed, decision,
                   *, correct=True):
    """Experimental estimate for a chart held at the virtual upper stop throughout."""
    if peak is None or not _eligible(position, captured, displayed, decision):
        return None
    anchor = _fit_crop(model, reference, correct)
    if anchor is None or not abs(peak - anchor) <= 64:
        return None
    return _fit_crop(model, crop, correct)


def estimate(model, modulation, position, captured, displayed, decision, *, bands="both"):
    """Only the upper stop resolves the direction of defocus in this fixture."""
    if not _eligible(position, captured, displayed, decision):
        return None
    return _lookup(model, modulation, bands)
