"""Paired virtual chart trials. Requires NumPy only for generating synthetic noise."""
import argparse
import csv
import math
import sys
from statistics import mean

from .check_xh1_contrast_age import observations
from .observe_xh1_focus import checked_peak, check_new_output
from .xh1_chart import (BAND_SIZE, PERIODS, column_weight, consistent, defocus, estimate,
                        estimate_chart, measure)
from .xh1_live_view import FRAME, disc_amplitude, grating_score


CONDITIONS = {"normal": (1, 4, 1), "dim": (.25, 12, 1), "mismatch": (1, 4, .8)}
METHODS = ("guest", "fit", "veto", "fine", "coarse", "both", "guarded")
NOISE_METHODS = ("both", "guarded", "nearest", "corrected")
# Median diagonal variance/signal on the fit regions of public RAF 2538.
# The raw-to-gray conversion and temporal independence are assumptions.
RAF_VARIANCE_RATIO = 2.066766


def chart(error, disc, phases, noise, condition, *, flat=False, signal_noise=False, columns=None,
          fine_period=8, noise_before_rounding=False, raf_gain=None):
    """Independent pixel generation at arbitrary offsets and spatial phases."""
    import numpy as np

    light, sigma, contrast = (.25, 12, .8) if condition == "dim_mismatch" else CONDITIONS[condition]
    # A sequence represents exposure samples, all with equal weight.
    offsets = error if isinstance(error, tuple) else (error,)
    if not offsets:
        raise ValueError("Empty exposure")
    rows = []
    if fine_period not in (4, 8):
        raise ValueError("Expected a four- or eight-pixel fine stripe")
    for period, phase in zip((fine_period, PERIODS[1]), phases, strict=True):
        w = math.tau / period
        # Disc response can cross zero. Integrate before taking magnitudes.
        amp = 0 if flat else sum(
            disc_amplitude(d, period) if disc else 96 * math.exp(-.5 * (d*w/256)**2)
            for d in offsets) / len(offsets)
        row = 110 + contrast * amp * np.cos(w * np.arange(64) + phase)
        if noise_before_rounding or raf_gain is not None:
            rows.append(light * row * (298/256))
        else:
            y = np.floor(.5 + light * row).astype(int)
            rows.append((298 * y + 128) >> 8)
    image = np.repeat(rows, 24, axis=0)
    if raf_gain is not None:
        if raf_gain not in (1, 4) or signal_noise or columns is not None:
            raise ValueError("Use only the 1x or 4x RAF projection without added noise profiles")
        # For gray = k * raw, var(gray) = k² * ratio * raw = k * ratio * gray.
        k = raf_gain * 255 / (16383-1023)
        sigma = np.sqrt(k * RAF_VARIANCE_RATIO * image)
    elif signal_noise:
        # Variance in rendered grayscale units, normalized at the chart mean.
        variance = .25 + .75 * image/(110*light*298/256)
        if columns is None:
            noise = noise*np.sqrt(variance)
        else:
            noise = noise*np.sqrt(.9*variance) + math.sqrt(.1)*columns
    image = image + sigma * noise
    return np.clip(np.rint(image), 0, 255).astype(np.uint8).tobytes()


def stripe_range(crop):
    # Average over repeated pixels before taking the existing peak-to-peak measure.
    band = crop[:BAND_SIZE]
    bins = [sum(band[i::8]) for i in range(8)]
    return max(bins) - min(bins)


def settled_targets(target, request):
    """Score a single uninterrupted hypothetical drive and three subsequent renders."""
    arrival = request + 2880000
    first = (arrival + FRAME - 1) // FRAME * FRAME
    return target(arrival), tuple(target(first + i * FRAME) for i in range(3))


def trial(scan, model, condition, direction, seed, *, noise_test=False, settle=False):
    import numpy as np

    row, frame, decision, (produced, position, _) = scan
    disc = model == "disc"
    points, later = row["points"], row["later"]
    original = checked_peak(points, later)
    if (row["run"] != ("delayed-move" if disc else "move_1")
            or position != 2048 or produced != frame + 6 * FRAME or original is None):
        raise ValueError("Expected the verified stationary endpoint after the second scan")
    rng = np.random.default_rng(seed)
    onset, speed = rng.uniform(0, 8), rng.uniform(16, 64)
    phases = rng.uniform(0, math.tau, size=2)

    def target(tick):
        elapsed = max(0, (tick - row["read"]) / FRAME - onset)
        return 1408 + direction * min(384, elapsed * speed)

    # The prior veto receives an idealized noiseless extra statistic.
    score = grating_score(position - target(produced), disc=disc)
    veto = check_new_output(points, later, frame, decision, (produced, position, score))
    lag = 100000

    def render(tick):
        lighting = condition
        if condition == "dim_shift":
            lighting = "dim" if tick == frame else "dim_mismatch"
        return chart(position - target(tick), disc, phases, rng.normal(size=(48, 64)), lighting)

    reference = render(frame)
    baseline = stripe_range(reference)
    calibrated = consistent(model, measure(reference), points[-1][0], original)
    estimates = [None] * 3
    noisy = [None, None]
    samples = range(produced + FRAME, decision - lag, FRAME)
    for tick in samples:
        crop = render(tick)
        span = stripe_range(crop)
        if not baseline or 10 * abs(span - baseline) > max(span, baseline):
            veto = None
        if tick == samples[-1]:
            evidence = measure(crop)
            estimates = [estimate(model, evidence, position, tick, tick + lag, decision, bands=b)
                         for b in ("fine", "coarse", "both")]
            if noise_test or settle:
                noisy = [estimate_chart(model, reference, original, crop, position, tick,
                                        tick + lag, decision, correct=correct)
                         for correct in (False, True)]
    guarded = estimates[-1] if calibrated else None
    if settle:
        return settled_targets(target, row["tick"]), (row["guest"], guarded, noisy[-1])
    if noise_test:
        return target(row["tick"]), (row["guest"], estimates[-1], guarded, *noisy)
    return target(row["tick"]), (row["guest"], original, veto, *estimates, guarded)


def report(seeds, output, *, guard=False, noise_test=False, settle=False):
    writer = csv.writer(output, lineterminator="\n")
    methods = ("both", "guarded") if guard else METHODS[:-1]
    columns = METHODS
    conditions = list(CONDITIONS)
    if noise_test or settle:
        methods = NOISE_METHODS
        columns = ("guest", *methods)
        conditions.extend(("dim_mismatch", "dim_shift"))
    if settle:
        columns = methods = ("guest", "guarded", "corrected")
    header = ["model", "condition", "direction", "method", "n", "mae", "p95",
              "abstained", "worse_than_guest"]
    writer.writerow(header + (["three_frames"] if settle else []))
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for condition in conditions:
            for direction, label in ((-1, "retreat"), (1, "advance"), (0, "still")):
                trials = [trial(scan, model, condition, direction, seed, noise_test=noise_test,
                                settle=settle)
                          for seed in seeds]
                for method in methods:
                    i = columns.index(method)
                    errors, abstained, worse, held = [], 0, 0, 0
                    for target, choices in trials:
                        value = choices[i]
                        abstained += value is None
                        destination = choices[0] if value is None else value
                        if settle:
                            target, frames = target
                            held += all(abs(t - destination) <= 32 for t in frames)
                        error = abs(target - destination)
                        worse += error > abs(target - choices[0])
                        errors.append(error)
                    p95 = sorted(errors)[math.ceil(.95 * len(errors)) - 1]
                    row = [model, condition, label, method, len(errors),
                           f"{mean(errors):.2f}", f"{p95:.2f}", abstained, worse]
                    writer.writerow(row + ([held] if settle else []))


def column_trials(seeds):
    """Reuse phases and pixel noise across stripe offsets, blur models and distances."""
    import numpy as np

    for seed in seeds:
        rng = np.random.default_rng(seed)
        phases = rng.uniform(0, math.tau, 2)
        noise = rng.normal(size=(48, 64))
        offset = rng.normal(size=64)
        separate = np.repeat(np.stack((offset, rng.normal(size=64))), 24, axis=0)
        for profile, pattern in (("constant", None), ("signal", None), ("columns", offset),
                                 ("independent", separate), ("repeating", np.tile(offset[:32], 2))):
            for model in ("gaussian", "disc"):
                for distance in (0, 32, 96, 160, 320, 640, None):
                    crop = chart(distance or 0, model == "disc", phases, noise, "dim",
                                 flat=distance is None, signal_noise=profile != "constant",
                                 columns=pattern)
                    gated = crop.count(0) >= 16 and column_weight(crop) > 0
                    values = [defocus(model, crop, local=True, columns=rule)
                              for rule in (None, "full", "shared")]
                    yield seed, profile, model, distance, gated, values


def column_report(seeds, output):
    groups = {}
    for _, profile, model, distance, gated, values in column_trials(seeds):
        for rule, value in zip(("local_guard", "full", "shared"), values, strict=True):
            groups.setdefault((profile, model, rule), []).append((distance, gated, value))
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["noise", "model", "method", "nonflat", "gate_open", "valid", "mae",
                     "near", "false_warning", "far", "missed", "flat", "flat_estimates"])
    for key, samples in groups.items():
        target = [(d, g, y) for d, g, y in samples if d is not None]
        errors = [abs(d-y) for d, _, y in target if y is not None]
        near = [y for d, _, y in target if d <= 32]
        far = [y for d, _, y in target if d >= 160]
        flat = [y for d, _, y in samples if d is None]
        writer.writerow([*key, len(target), sum(g for _, g, _ in target), len(errors),
                         round(mean(errors), 3) if errors else "", len(near),
                         sum(y is not None and y > 64 for y in near), len(far),
                         sum(y is None or y <= 64 for y in far), len(flat),
                         sum(y is not None for y in flat)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validation", action="store_true")
    mode.add_argument("--guard", action="store_true", help="run the calibration check on fresh trials")
    mode.add_argument("--noise", action="store_true", help="test the black-clipping correction")
    mode.add_argument("--settle", action="store_true", help="score after one virtual approach")
    mode.add_argument("--columns", action="store_true", help="score dim shared column correction")
    args = parser.parse_args()
    if args.columns:
        column_report(range(168000, 168100), sys.stdout)
    elif args.settle:
        report(range(69000, 69250), sys.stdout, settle=True)
    elif args.noise:
        report(range(69000, 69250), sys.stdout, noise_test=True)
    elif args.guard:
        report(range(67000, 67250), sys.stdout, guard=True)
    else:
        report(range(66000, 66250) if args.validation else range(65000, 65050), sys.stdout)
