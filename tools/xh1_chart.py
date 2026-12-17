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


def column_weight(crop):
    """Estimate shared power from equal-phase columns in the two chart halves."""
    if len(crop) != 2 * BAND_SIZE:
        raise ValueError("Expected two complete 64 x 24 bands")
    pairs = []
    for start in (0, BAND_SIZE):
        band = crop[start:start+BAND_SIZE]
        pairs.append([sum(band[i::64]) - sum(band[i+32::64]) for i in range(32)])
    # The halves are one coarse cycle (four fine cycles) apart. Their
    # differences cannot detect a bias that itself repeats every 32 pixels.
    power = sum(x*x for row in pairs for x in row)
    cross = sum(x*y for x, y in zip(*pairs))
    return 2*cross/power if 4*cross > power else 0.


def _harmonic(values, period):
    return sum(v * cmath.exp(-1j * math.tau * i / period) for i, v in enumerate(values))


def _detectable(waves, thresholds):
    return any(abs(wave) > limit for (wave, _), limit in zip(waves, thresholds, strict=True))


def _check_columns(local, columns):
    if columns is not None and (not local or columns not in ("shared", "full")):
        raise ValueError("Column correction needs local clipping estimates and a known rule")


def _leakage(crop, coarse_bins, fine):
    """Return each off-band wave in the corresponding signal's bin units."""
    coarse = PERIODS[1]
    # Correct clipping harmonics before checking the other stripe.
    top = crop[:BAND_SIZE]
    top_means = [sum(top[i::coarse])/(BAND_SIZE//coarse) for i in range(coarse)]
    return _harmonic(coarse_bins, fine)*fine/coarse, _harmonic(top_means, coarse)


def measure(crop, *, noisy=False, correct=False, local=False, columns=None, fine_period=8):
    """Measure two stripes in a 64 x 48 grayscale crop. Optionally correct black clipping."""
    if len(crop) != 2 * BAND_SIZE:
        raise ValueError("Expected two complete 64 x 24 bands")
    if fine_period not in (4, 8):
        raise ValueError("Expected a four- or eight-pixel fine stripe")
    if local and not correct:
        raise ValueError("Local estimation requires clipping correction")
    _check_columns(local, columns)
    result = []
    thresholds = []
    coarse_bins = None
    for index, period in enumerate((fine_period, PERIODS[1])):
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
        harmonic = _harmonic(bins, period)
        # For independent noise each Fourier component has standard deviation
        # sigma * sqrt(N/2). Corrected bins are means, not sums.
        scale = BAND_SIZE // period if correct else 1
        thresholds.append(5 * sigma * math.sqrt(BAND_SIZE / 2) / scale)
        result.append((harmonic, dc))
        if period == PERIODS[1]:
            coarse_bins = bins
    if (noisy or correct) and not _detectable(result, thresholds):
        return None
    if columns:
        weight = 1. if columns == "full" else column_weight(crop)
        if weight:
            leakage = _leakage(crop, coarse_bins, fine_period)
            result = [(wave-weight*other, dc)
                      for (wave, dc), other in zip(result, leakage, strict=True)]
            if not _detectable(result, thresholds):
                return None
    return tuple(2*abs(wave)/dc for wave, dc in result)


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


def _fit_crop(model, crop, correct, *, local=False, columns=None):
    if crop.count(0) < 16:
        return _lookup(model, measure(crop), "both")
    modulation = measure(crop, noisy=True, correct=correct, local=local, columns=columns)
    if modulation is None or max(modulation) < .06:
        return None
    fine, coarse = modulation
    scores = [(math.hypot(a - fine, b - coarse), d) for d, a, b in calibration(model)]
    best, distance = min(scores)
    if best > .06 or any(abs(d - distance) > 128 and score < best + .01 for score, d in scores):
        return None
    return 2048 - distance


def defocus(model, crop, *, local=False, columns=None):
    """Unsigned virtual distance. The chart alone cannot resolve its sign."""
    _check_columns(local, columns)
    estimate = _fit_crop(model, crop, True, local=local, columns=columns)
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
