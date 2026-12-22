"""Simulated paired-view feedback on the archived AF-C motion schedule, host only."""
import argparse
from collections import deque
import csv
from pathlib import Path
import sys

from .check_xh1_bracket import textures
from .check_xh1_probe import exposure, intercept
from .check_xh1_pupil import RAYS, complete_pair, digitize, disparity, render, valid_pair
from .check_xh1_sequence import drives, render as archived
from .xh1_live_view import FRAME, MOVE, RELEASE, RETURN, VISIBLE, score_tracking, track_target
from .xh1_loop import LAG, MAX_STEP, PROFILE, Step, UPPER

SEPARATION = 2*sum(x for x, _ in RAYS)/len(RAYS)
DISC = 720*.06/(2*2048)
SCALES = {"disc": DISC, "fine": 1/16, "fraction": DISC, "lead": DISC, "settled": DISC}
ORIGINAL = tuple(SCALES)
DENOISE = ("pooled", "centered", "temporal")
SCALES.update(dict.fromkeys(DENOISE, DISC))
PROFILES = ("fixed", "move", "reverse", "occluded")
RETRIES = ("six", "gradient", "endpoints", "confirm")
PAUSE_RULES = ("early", "isolate", "confirm", "defer", "bounded")
TIMES = range(MOVE-FRAME, RELEASE, FRAME)


def estimate(pair, scale, *, refine, pool=False, center=False, prior=None, sensitive=False, history=()):
    """Approximate one pixel of disparity by the separation of pupil centroids."""
    shifts = disparity(pair, refine=refine, pool=pool, center=center, prior=prior,
                       sensitive=sensitive, history=history)
    if shifts is None or abs(shifts[0]-shifts[1]) > (.5 if refine else 1):
        return None
    return round(sum(shifts)/2 / (scale * SEPARATION))


def residual(pair, *, center=False):
    """Fit small shifts to the horizontal brightness gradient in each half."""
    import numpy as np

    left, right = pair.astype(float).reshape(2, 2, 24, 64)
    if center:
        for view in (left, right):
            view -= view.mean(axis=1, keepdims=True)
    average = (left+right)/2
    gradient = (average[:, :, 2:]-average[:, :, :-2])/2
    power = (gradient*gradient).sum((1, 2))
    if min(power) <= 0:
        return None
    offsets = ((left-right)[:, :, 1:-1]*gradient).sum((1, 2))/power
    estimates = offsets/(DISC*SEPARATION)
    if abs(estimates[0]-estimates[1]) > 16 or max(abs(estimates)) > 64:
        return None
    return round(float(estimates.mean()))


def corroborates(pair, history):
    """Check the latest signed difference against the older views alone."""
    import numpy as np

    if not valid_pair(pair) or len(history) != 5 or not all(map(valid_pair, history)):
        return False

    def difference(views):
        d = (views[0]-views[1]).reshape(2, 24, 64)
        return d-d.mean(axis=1, keepdims=True)

    # Smooth only the older template. Never mix the two half-image checks.
    prior = difference(np.mean(history, axis=0))
    prior = (prior[:, :, :-2]+2*prior[:, :, 1:-1]+prior[:, :, 2:])*.25
    prior = (prior[:, :-2]+2*prior[:, 1:-1]+prior[:, 2:])*.25
    live = difference(pair.astype(float))[:, 1:-1, 1:-1]
    power = (live*live).sum((1, 2))*(prior*prior).sum((1, 2))
    scores = (live*prior).sum((1, 2))/np.sqrt(np.maximum(1, power))
    return min(scores) > 0 and scores.mean() > .10


def gradient_support(pair, history, error, *, endpoints=False):
    """Check a large shift against a separate brightness template."""
    import numpy as np

    if (error is None or abs(error) <= 64 or len(history) != 5 or
            not valid_pair(pair) or not all(map(valid_pair, history))):
        return False

    def center(view):
        halves = view.reshape(2, 24, 64)
        return halves-halves.mean(axis=1, keepdims=True)

    def correlate(a, b):
        power = (a*a).sum((1, 2))*(b*b).sum((1, 2))
        return (a*b).sum((1, 2))/np.sqrt(np.maximum(1, power))

    # Keep the newest observation out of the template. Trim each half
    # separately so smoothing never crosses the horizontal seam.
    a, b = np.mean(history[1:] if endpoints else history, axis=0)
    old = center(a+b)
    old = old[:, :, 2:]+2*old[:, :, 1:-1]+old[:, :, :-2]
    old = old[:, 2:]+2*old[:, 1:-1]+old[:, :-2]
    gradient = old[:, :, 4:]-old[:, :, :-4]
    for current in (pair, history[0]) if endpoints else (pair,):
        left, right = current.astype(float)
        if min(correlate(old, center(left+right)[:, 1:-1, 1:-1])) <= .10:
            return False
        live = center(left-right)[:, 1:-1, 3:-3]
        scores = np.sign(error)*correlate(gradient, live)
        if min(scores) <= 0 or scores.mean() <= .10:
            return False
    return True


def _six_frame_estimate(pair, scale, rejected, rule):
    history = [r[2] for r in rejected]
    supported = corroborates(pair, history)
    if not supported and rule in ("six", "confirm"):
        return None
    error = estimate(pair, scale, refine=True, center=True, pool=True,
                     history=history, sensitive=True)
    # A small estimate resets history but cannot launch a combined move.
    if supported and (rule != "confirm" or error is None or abs(error) <= 64):
        return error
    if gradient_support(pair, history, error, endpoints=rule == "endpoints"):
        return error


def observe(pair, frame, position, duration, method, weak, rejected):
    """Return signed error and the number of paired views used, before forecasting."""
    center = method in ("centered", "temporal")
    scale = SCALES[method]
    if method in DENOISE:
        error = estimate(pair, scale, refine=True, center=center)
        if error is None:
            error = estimate(pair, scale, refine=True, pool=True, center=center, sensitive=weak == "pooled")
    else:
        error = estimate(pair, scale, refine=method in ("fraction", "lead", "settled"))
    used = 1
    if error is None:
        if method != "temporal" or not complete_pair(pair):
            rejected.clear()
            return None, 0
        if rejected and (rejected[-1][0] != frame-1 or rejected[-1][1][0] != position):
            rejected.clear()
        if rejected:
            used = 2
            error = estimate(pair, scale, refine=True, center=True, pool=True, prior=rejected[-1][2],
                             sensitive=weak in ("pooled", "paired"))
        # Keep the existing two-pair check above. Only the longer retry
        # needs six matching exposure durations at one settled position.
        if weak in RETRIES and rejected and rejected[-1][1] != (position, duration):
            rejected.clear()
        if len(rejected) == 5 and error is None:
            used = 6
            error = _six_frame_estimate(pair, scale, rejected, weak)
        if error is None or abs(error) <= 64:
            if error is not None:
                rejected.clear()
            rejected.append((frame, (position, duration), pair.copy()))
            return None, 0
    rejected.clear()
    return error, used


def follow(initial, method, read, *, predict=True, accept=None, moving=None, capture="settled",
           weak="never", integrate=False, anchor=False, controller=None):
    """A separate virtual lens starts at the last pre-motion position."""
    if weak not in ("never", "paired", "pooled", *RETRIES) or (weak != "never" and method != "temporal"):
        raise ValueError("Weak peaks require the temporal estimator")
    if capture != "settled" and capture not in PAUSE_RULES:
        raise ValueError("Unknown capture rule")
    if controller is not None and (weak != "six" or not anchor or not predict or
                                   capture != "settled" or moving is not None or accept is not None):
        raise ValueError("External controller requires the settled six-frame experiment")
    steps, rows = [], []
    # A settled controller may also own a separate in-flight observation.
    update = moving.update if moving is not None else getattr(controller, "update_move", None)
    previous = check = None
    rejected = deque(maxlen=5 if weak in RETRIES else 1)
    pending_turn = None
    center = method in ("centered", "temporal")
    settle = method == "settled" or method in DENOISE
    for frame, tick in enumerate(TIMES):
        last = steps[-1] if steps else None
        position = last.sample(frame)[0] if last else initial
        rows.append((tick, round(position)))
        if update is not None and last and frame == int(last.start)+1:
            revised = update(last, frame, read)
            if revised.ready <= (RELEASE-TIMES.start)/FRAME:
                steps[-1] = last = revised
        # Optionally expose during the pause, but only after motion ends.
        # Even then the new launch must wait until the full pause has elapsed.
        in_pause = last is not None and frame-.125 < last.ready
        if in_pause and (capture == "settled" or frame-.125 < last.ready-PROFILE.pause
                         or frame+LAG < last.ready):
            continue
        if tick+FRAME >= RELEASE:
            continue
        # Spend more of an idle period exposing, never delay the next reading.
        duration = .5 if integrate and (not last or frame-.5 >= last.ready) else .125
        midpoint = frame-duration/2
        pair = read(frame, exposure(frame, duration, position))
        if controller is not None:
            delta, _ = controller(frame, len(steps)+1, position, duration, pair)
            if delta:
                step = Step(frame+LAG, position, delta)
                if step.ready <= (RELEASE-TIMES.start)/FRAME:
                    steps.append(step)
            continue
        error, used = observe(pair, frame, position, duration, method, weak, rejected)
        combined = used > 1
        if error is None or combined:
            previous = check = None
        if error is None:
            continue
        target = position+error
        if accept is not None and not accept(frame, target):
            previous = check = None
            continue
        # Do not accelerate a reversal on a depth jump during the pause.
        # The next settled view is always eligible, even after a long gap.
        if capture == "bounded" and in_pause and error*last.delta < 0:
            if (combined or previous is None or
                    abs(target-previous[1]) > 32+64*(midpoint-previous[0])):
                previous = check = None
                continue
        speed = 0 if previous is None else (target-previous[1])/(midpoint-previous[0])
        # After a quiet reading one period ago, split the difference between
        # its noisy target estimate and the stationary lens position.
        if anchor and previous and midpoint-previous[0] == 1 and abs(previous[1]-position) <= 32:
            speed = (speed+error)/2
        # A combined measurement never supplies velocity to a later forecast.
        if combined:
            previous = None
        # An extra reading inside tolerance can distort the next velocity.
        elif not (in_pause and capture != "early" and abs(error) <= 32):
            previous = midpoint, target
        if settle:
            prior, check = check, None
            if abs(error) <= 32:
                small = residual(pair, center=center)
                if small is not None and abs(small) > 32 and small*error > 0:
                    if prior is not None and abs(small-prior) <= 16:
                        error = small
                    else:
                        check = small
        delta = max(-MAX_STEP, -position, min(MAX_STEP, UPPER-position, error))
        if abs(delta) <= 32:
            continue
        if last and delta*last.delta < 0 and abs(delta) <= 64:
            if capture == "defer" and in_pause:
                continue
            # A gradient correction already has two consecutive observations.
            if capture == "confirm" and abs(target-position) > 32 and pending_turn != frame-1:
                pending_turn = frame
                continue
        pending_turn = None
        step = Step(frame+LAG, position, delta)
        direct = step
        if predict and (method == "lead" or (settle and not combined and abs(target-position) > 32)):
            step = intercept(step, speed, midpoint, limits=(0, UPPER))
        if step.ready <= (RELEASE-TIMES.start)/FRAME:
            steps.append(moving.launch(direct, step) if moving is not None else step)
    return rows, steps


def run(texture, seed, profile, initial, method, *, gain=1., missing=None, sample=digitize,
        weak="never", longer=None, anchor=False, controller=None):
    import numpy as np

    cache = {}
    def read(frame, samples):
        if missing is not None and frame % 4 == missing:
            return None
        # Occlusion is a blank exposure, not an oracle signal to the estimator.
        errors = []
        for t, position in samples:
            tick = TIMES.start+round(t*FRAME)
            hidden = profile == "occluded" and MOVE <= tick < VISIBLE
            errors.append(None if hidden else track_target(profile, tick)-position)
        errors = tuple(errors)
        if errors not in cache:
            if all(d is None for d in errors):
                cache[errors] = np.full((2, 48, 64), 128.)
            elif any(d is None for d in errors):
                raise ValueError("Occlusion boundary inside exposure")
            else:
                cache[errors] = render(texture, errors, scale=SCALES[method])
        # The shutter window is known from the sampling times. Only the
        # renderer knows the target, noise schedule and occlusion timing.
        sensor = longer if longer is not None and samples[0][0] < frame-.125 else sample
        return sensor(cache[errors], seed, frame, gain)
    return follow(initial, method, read, weak=weak, integrate=longer is not None, anchor=anchor,
                  controller=controller)


def summary(rows, profile):
    score = score_tracking(rows, profile)
    ramp = [abs(x-track_target(profile, t)) for t, x in rows
            if (MOVE < t <= MOVE+8*FRAME and profile in ("move", "reverse"))
            or (profile == "reverse" and RETURN < t <= RETURN+8*FRAME)]
    # Each leg lasts eight intervals. Never join the separated legs of a reversal.
    sustained = sum(any(max(ramp[i:i+3]) <= 32 for i in range(start, start+6))
                    for start in range(0, len(ramp), 8))
    return (len(ramp), sum(x <= 32 for x in ramp), score["missed_frames"],
            score["mean_absolute_error"], score["reversals"], score["release_error"],
            sustained, score["first_three_in_tolerance_ticks"])


def generated(start=260100):
    """Sixteen independent multiscale textures, each at two contrast levels."""
    import numpy as np
    from PIL import Image

    for seed in range(start, start+16):
        rng = np.random.default_rng(seed)
        tile = np.zeros((192, 192))
        for width in (12, 24, 48, 96, 192):
            noise = rng.standard_normal((width, width)).astype("float32")
            tile += np.asarray(Image.fromarray(noise).resize((192, 192), Image.Resampling.BILINEAR))
        tile /= tile.std()
        yield seed, [Image.fromarray(np.rint(128+contrast*tile).clip(0, 255).astype("uint8"))
                     for contrast in (32, 8)]


def report(folder, output):
    import numpy as np

    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("sample", "patch", "seed", "profile", "method", "moves", "ramp_frames",
                     "sharp_ramp", "misses", "mae", "turns", "release_error", "held_legs", "first_three_ticks"))
    patches = list(textures(folder) if folder else generated())
    for profile in PROFILES:
        original = [(t, x) for t, x in archived(drives(profile), {}) if t in TIMES]
        initial = original[0][1]
        writer.writerow(("", "", "", profile, "archived", "", *summary(original, profile)))
        hold = [(t, initial) for t in TIMES]
        writer.writerow(("", "", "", profile, "hold", 0, *summary(hold, profile)))
        for index, (sample, pair) in enumerate(patches):
            for part, image in enumerate(pair):
                patch = 2*index + part
                seed = (259000+patch) if folder else (260200+index)
                texture = np.asarray(image.convert("L"), dtype=float)
                for name in ORIGINAL:
                    for label, gain in (("", 1.), ("_dim", .125)):
                        rows, steps = run(texture, seed, profile, initial, name, gain=gain)
                        writer.writerow((sample, patch, seed, profile, name+label,
                                         len(steps), *summary(rows, profile)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", help="public sample folder, omit for generated textures")
    report(parser.parse_args().folder, sys.stdout)
