"""Drive a host-only virtual lens from a selected detail in simulated paired views."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_bracket import textures
from .check_xh1_pupil import digitize, render
from .check_xh1_pursuit import DISC, LAG, PAUSE_RULES, TIMES, follow, generated

CASES = ("alone", "still", "stop", "turn", "cover", "twin", "early_cover", "late_twin")
COVERS = {
    "cover": range(8, 16), "twin": range(8, 16), "band": range(8, 16),
    "early_cover": range(4, 16), "late_twin": range(4, 16), "late_band": range(4, 16),
    "masked": range(9, 16), "arrival": range(4, 10),
    "short_band": range(4, 12), "long_band": range(4, 20),
}
OTHER = 864
INITIAL = 1022


def target(case, t, speed=48, duration=6):
    if case == "still":
        return 1024
    ramp = min(duration, max(0, t-4))
    back = min(duration, max(0, t-4-duration)) if case == "turn" else 0
    return 1024 + speed*(ramp-back)


def offset(frame, sign):
    """Translation between short exposures. Stay off center after stopping."""
    return sign*4*min(6, max(0, frame-3))


def hidden(case, frame):
    return frame in COVERS.get(case, ())


class DepthCheck:
    """Only veto large jumps. An old reading can never initiate movement."""
    def __init__(self, *, expire=False):
        self.last = None
        self.expire = expire

    def __call__(self, frame, target):
        if self.last is not None:
            previous, depth = self.last
            age = frame-previous
            if age <= 0:
                raise ValueError("Depth observations must advance")
            if (not self.expire or age <= 3) and abs(target-depth) > 32+64*min(age, 3):
                return False
        self.last = frame, target
        return True


class Selection:
    """Keep the first 64 by 48 template. Never learn from a replacement."""
    accept = None
    rotate = False
    def __init__(self):
        self.tracker = None

    def locate(self, frame, pair, *, preview_only=False):
        from copy import copy
        import numpy as np
        from PIL import Image
        from xne.tracking import Tracker

        if pair is None:
            return None
        # Lift only the tracker preview. Defocus still uses original pixels.
        gray = pair.mean(axis=0)
        if gray.mean() < 48:
            gray *= 4
        preview = Image.fromarray(np.rint(gray).clip(0, 255).astype("uint8"))
        if frame == 0:
            try:
                self.tracker = Tracker(preview, (0, 24, 64, 72), rotate=self.rotate)
            except ValueError:
                return None
            return 24
        if self.tracker is None:
            return None
        # A mid-drive observation may not change the settled tracker's history.
        tracker = copy(self.tracker) if preview_only else self.tracker
        box = tracker.locate(preview)
        return box[1] if box else None


class RotationSelection(Selection):
    rotate = True


def scene(case, subject, other, sign, speed, duration=6, *, spin=0):
    """Compose two independently blurred depths with a hard horizontal boundary."""
    import numpy as np

    cache = {}
    angles = {0: subject}
    def image(texture, errors, dy=0):
        key = id(texture), errors, dy
        if key not in cache:
            source = np.roll(texture, dy, axis=0) if dy else texture
            cache[key] = render(source, errors, scale=DISC, height=96)
        return cache[key]

    def views(frame, samples):
        dy = offset(frame, sign)
        angle = spin * min(7, max(0, frame-3))
        if angle not in angles:
            from PIL import Image
            texture = Image.fromarray(subject.astype("float32"))
            angles[angle] = np.asarray(texture.rotate(angle, Image.Resampling.BILINEAR), float)
        detail = angles[angle]
        covered = hidden(case, frame)
        band = case in ("band", "masked") or (case in ("late_band", "short_band", "long_band") and frame >= 10)
        if covered and not band:
            twin = case == "twin" or (case == "late_twin" and frame >= 10)
            texture = detail if twin else other
            return image(texture, tuple(OTHER-x for _, x in samples), dy)
        errors = tuple((OTHER if covered else target(case, t, speed, duration))-x for t, x in samples)
        if case == "alone":
            return image(detail, errors, dy)
        foreground = image(detail, errors)
        drift = sign*2*min(12, max(0, frame-3)) if case == "pan" else 0
        result = image(other, tuple(OTHER-x for _, x in samples), drift).copy()
        result[:, 24+dy:72+dy] = foreground[:, 24:72]
        return result
    return views


def trial(case, subject, other, seed, gain, *, sign=1, loss=False, speed=48, moving=None,
          duration=6, loss_phase=None, selectors=None, spin=0):
    """Same scene, optics and pixel noise across methods."""
    if loss_phase is not None and loss_phase not in range(4):
        raise ValueError("Invalid dropped frame phase")
    if loss and loss_phase is None:
        loss_phase = seed % 4
    views = scene(case, subject, other, sign, speed, duration, spin=spin)
    methods = ("hold", "fixed", "tracked", "direct", "guard", "rejoin", "expire")
    if selectors is not None:
        methods = ("tracked", *selectors)
    for method in methods if moving is None else ("tracked", *moving):
        locations = {}
        selector = selectors[method]() if selectors and method in selectors else Selection()
        depth = selector.accept
        if method in ("guard", "rejoin", "expire"):
            depth = DepthCheck(expire=method == "expire")
        def read(frame, samples, *, preview_only=False):
            if frame and frame % 4 == loss_phase:
                return None
            pair = digitize(views(frame, samples), seed, frame, gain)
            y = 24 if method == "fixed" else selector.locate(frame, pair, preview_only=preview_only)
            if method == "rejoin" and y is None and locations.get(frame-1, 0) is None:
                # Two actual appearance misses, never merely dropped frames.
                depth.last = None
            if not preview_only:
                locations[frame] = y
            return None if y is None else pair[:, y:y+48]

        if method == "hold":
            rows, steps = [(t, INITIAL) for t in TIMES], []
        else:
            rows, steps = follow(INITIAL, "temporal", read, predict=method != "direct",
                                 accept=depth, moving=moving.get(method) if moving else None,
                                 capture=method if method in PAUSE_RULES else "settled")
        yield method, rows, steps, locations


def metrics(case, rows, steps, locations, sign, speed=48, duration=6):
    if [t for t, _ in rows] != list(TIMES):
        raise ValueError("Incomplete focus trial")
    errors = [abs(x-target(case, i, speed, duration)) for i, (_, x) in enumerate(rows)]
    # One shared outbound ramp. Only score the return for the immediate turn.
    end = 4+duration
    ramp = range(end+1, end+duration+1) if case == "turn" else range(5, end+1)
    sharp = sum(errors[i] <= 32 for i in ramp) if case not in COVERS and case != "still" else ""
    start = end+duration if case == "turn" else end
    if case in COVERS:
        start = COVERS[case].stop
    reacquired = next((i-start for i in range(start, len(rows)-2) if max(errors[i:i+3]) <= 32), None)
    near_other = 0 if case == "alone" else sum(abs(x-OTHER) <= 32 and abs(target(case, i, speed, duration)-OTHER) > 64
                     for i, (_, x) in enumerate(rows))
    wrong = sum(step.delta*(target(case, step.start, speed, duration)-step.origin) <= 0 for step in steps)
    triggered = sum(hidden(case, round(step.start-LAG)) for step in steps)
    turns = sum(a.delta*b.delta < 0 for a, b in zip(steps, steps[1:]))
    misses = sum(e > 32 for i, e in enumerate(errors) if not hidden(case, i))
    visible = [abs(y-24-offset(i, sign)) for i, y in locations.items()
               if y is not None and not hidden(case, i)]
    return (int(locations.get(0) is not None), len(visible), sum(d > 4 for d in visible),
            len(steps), turns, wrong, triggered, near_other, sharp, misses, reacquired,
            int(max(errors[-3:]) <= 32), errors[-1])


def scenes(folder, validation, challenge):
    """Pair all controller variants on identical texture and observation seeds."""
    import numpy as np

    if folder:
        patches = [pair for _, pair in textures(folder)]
    else:
        # The two contrast variants within a generated pair share one identity.
        start = 262500 if challenge else 262100 if validation else 262000
        pictures = [pair[0] for _, pair in generated(start)]
        patches = list(zip(pictures, pictures[1:]+pictures[:1]))
    for i, pair in enumerate(patches):
        seed = (262400 if folder else 262300 if validation else 262200)+i
        sign = -1 if i%2 else 1
        speed = (32, 56, 64, 40)[(i//2)%4] if validation else 48
        if challenge:
            seed = 262600+i
            speed = (-40, -56, -32, -64)[(i//2)%4]
        subject, other = [np.asarray(im.convert("L"), float) for im in pair]
        for case in CASES:
            for light, gain in (("normal", 1.), ("dim", .125)):
                yield seed, light, case, speed, subject, other, gain, sign


def report(folder, validation, output, *, challenge=False, rotate=False):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("seed", "light", "case", "method", "speed", "anchor", "located", "off_center",
                     "moves", "turns", "wrong", "hidden_moves", "other_frames", "sharp_ramp",
                     "misses", "recovery", "final_three", "last_error"))
    for seed, light, case, speed, subject, other, gain, sign in scenes(folder, validation, challenge):
        options = dict(spin=4*sign, selectors={"rotate": RotationSelection}) if rotate else {}
        for method, rows, steps, locations in trial(case, subject, other, seed, gain, **options,
                                                    sign=sign, loss=validation, speed=speed):
            writer.writerow((seed, light, case, method, speed,
                             *metrics(case, rows, steps, locations, sign, speed)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--public", type=Path)
    inputs.add_argument("--validation", action="store_true")
    inputs.add_argument("--challenge", action="store_true", help="move through the competing depth")
    parser.add_argument("--rotate", action="store_true", help="compare tracking on a turning texture")
    args = parser.parse_args()
    report(args.public, args.validation, sys.stdout, challenge=args.challenge, rotate=args.rotate)
