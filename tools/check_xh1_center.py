"""Compare verified ARM approach positions and separate synthetic controls."""
from random import Random
from statistics import mean

from .check_xh1_interrupt import records
from .check_xh1_response import events
from .check_xh1_sequence import drives, render, selection
from .check_xh1_stationary import PROFILES, noisy, observe
from .observe_xh1_focus import checked_peak, gaussian_peak
from .xh1_live_view import FRAME, grating_score, score_tracking


def fits(seed, scan, width, sigma):
    """Perturb the sampled contrast and two endpoint readings independently."""
    rng = Random(seed)
    center = rng.randint(1200, 1800)

    def sample(x):
        base = (grating_score(x-center, disc=True) if width == "disc"
                else grating_score((x-center)*width))
        return max(0, round(base*(1+sigma*rng.gauss(0, 1))))

    points = [(x, sample(x)) for x, _ in scan["points"]]
    later = [sample(points[-1][0]) for _ in scan["later"]]
    for fit in (checked_peak, gaussian_peak):
        estimate = fit(points, later)
        accepted = estimate is not None and abs(estimate-scan["guest"]) <= 256
        yield accepted, abs(center-(estimate if accepted else scan["guest"]))


def variation(row, seeds):
    (scan,) = (s for s, _, _ in records() if s["run"] == "move_1" and s["tick"] == row["request"])
    print("width noise fit accepted missed mean_error")
    for width, sigma in ((1, 0), (1, .01), (1, .05), (.9, .01), (1.1, .01), ("disc", .01)):
        paired = [tuple(fits(seed, scan, width, sigma)) for seed in seeds]
        for name, results in zip(("original", "log"), zip(*paired)):
            accepted, errors = zip(*results)
            print(width, sigma, name, sum(accepted), sum(e > 32 for e in errors),
                  round(mean(errors), 3))


def approach():
    print("profile fit misses mean_error last_error")
    positions = {}
    for profile in PROFILES:
        rows = drives(profile)
        for name in ("original", "log"):
            changes = selection(profile, rows, gaussian=name == "log")
            score = score_tracking(render(rows, changes), profile)
            print(profile, name, score["missed_frames"], score["mean_absolute_error"],
                  score["release_error"])
            if profile == "move":
                (tick, position), = changes.items()
                positions[name] = tick, position
    (request,) = {tick for tick, _ in positions.values()}
    (row,) = (r for profile, r in events() if profile == "move" and r["request"] == request)
    return row, {name: pos for name, (_, pos) in positions.items()}


def arrival(row, positions):
    print("rate fit sharp_at_arrival mean_error")
    for rate in (0, -8, 8, -48, 48):
        for name, position in positions.items():
            errors = []
            for i in (-2, -1, 0):
                elapsed = (row["frame"]+i*FRAME-row["request"])/FRAME
                errors.append(abs(position-(1408+rate*elapsed)))
            print(rate, name, sum(e <= 32 for e in errors), round(mean(errors), 3))


def departures(row, positions, seeds):
    """Re-render around each new position. No data from later scans is used."""
    print("light rate fit retained sharp wrong outside")
    for light in ("normal", "dim"):
        for rate in (0, -8, 8, -48, 48):
            for name, position in positions.items():
                kept = sharp = wrong = total = 0
                for seed in seeds:
                    readings = noisy(row, position, rate, seed, light, period=4)
                    stop, _ = observe(row, readings, period=4)
                    for i in range(len(readings)):
                        accepted = row["mode"]+i*FRAME < stop
                        hit = abs(position-(1408+rate*i)) <= 32
                        total += 1
                        sharp += hit
                        kept += accepted and hit
                        wrong += accepted and not hit
                print(light, rate, name, kept, sharp, wrong, total-sharp)


if __name__ == "__main__":
    window, picks = approach()
    arrival(window, picks)
    variation(window, range(225000, 226000))
    departures(window, picks, range(226000, 226100))
