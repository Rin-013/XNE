"""Compare fixed near and far details in an existing numbered focus bracket."""
import argparse
import json
from pathlib import Path
import re

from PIL import ImageStat

from .burst_check import snapshot
from .photos import is_raf, read_frame
from .review import ordered
from .sharpness import detail


def sequence(paths):
    frames = ordered(paths)
    if len(frames) < 3:
        raise ValueError("Choose at least three frames from one focus bracket.")
    previous = None
    for path in frames:
        m = re.fullmatch(r"(.*?)([0-9]+)", path.stem)
        if not m or (previous and (m[1], int(m[2])) != previous):
            raise ValueError("Use consecutive file numbers and a common prefix without rollover.")
        previous = m[1], int(m[2])+1
    return frames


def peak(scores, brightness):
    """Describe the near-maximum band independently for each detail."""
    top = max(scores)
    high = [i+1 for i, score in enumerate(scores) if score >= .9*top]
    if min(brightness) < .85*max(brightness):
        reason = "brightness_change"
    elif top < 2 or min(scores) > .8*top:
        reason = "weak_or_flat"
    elif high[-1]-high[0]+1 != len(high):
        reason = "split_peak"
    else:
        reason = None
    return dict(best_frame=scores.index(top)+1 if not reason else None,
                band=[high[0], high[-1]] if not reason else None,
                issue=reason, scores=[round(s, 5) for s in scores])


def analyze(paths, near, far, *, original=None):
    """Yield progress, then return a filename-free report in capture number order."""
    paths = sequence(paths)
    before = snapshot(paths)
    if original is not None and before != original:
        raise ValueError("The selection changed. Reopen the bracket.")
    if len({s[:2] for s in before}) != len(paths):
        raise ValueError("Each frame must be a separate file.")
    for x, y, r, b in (near, far):
        if min(r-x, b-y) < 16:
            raise ValueError("Use details at least 16 pixels across in both directions.")
    if (max(near[0], far[0]) < min(near[2], far[2])
            and max(near[1], far[1]) < min(near[3], far[3])):
        raise ValueError("Choose separate near and far details.")
    samples = [(near, [], []), (far, [], [])]
    size = None
    for i, path in enumerate(paths, 1):
        image = read_frame(path, formats=("JPEG", "PNG"))
        if size is not None and image.size != size:
            raise ValueError("Use the same oriented dimensions throughout the bracket.")
        size = image.size
        for box, values, brightness in samples:
            values.append(detail(image, box, low_light=True)[0])
            brightness.append(ImageStat.Stat(image.crop(box).convert("L")).mean[0])
        yield i
    if snapshot(paths) != before:
        raise ValueError("The bracket changed during measurement. Reopen the images.")
    first, second = (peak(values, brightness) for _, values, brightness in samples)
    order = "unclear"
    if first["band"] and second["band"]:
        if first["band"][1] < second["band"][0]:
            order = "near_first"
        elif second["band"][1] < first["band"][0]:
            order = "far_first"
    return dict(source="raf_preview" if is_raf(paths[0]) else "export",
                frames=len(paths), detail_order=order, near=first, far=second)


def measure(paths, near, far):
    job = analyze(paths, near, far)
    try:
        while True:
            next(job)
    except StopIteration as done:
        return done.value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", nargs="+", type=Path)
    for name in ("--near", "--far"):
        parser.add_argument(name, type=int, nargs=4, required=True,
                            metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = parser.parse_args()
    try:
        print(json.dumps(measure(args.frames, args.near, args.far), indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))
