"""Measure sustained detail in a numbered, fixed-composition burst offline."""
import argparse
import json
from pathlib import Path
import re

from PIL import ImageChops, ImageFilter, ImageStat

from .sharpness import edge_map, regions


def _band_edges(region):
    """Suppress pixel-scale noise before measuring local edge contrast."""
    gray = region.convert("L")
    return ImageChops.difference(gray.filter(ImageFilter.GaussianBlur(2)),
                                 gray.filter(ImageFilter.GaussianBlur(4)))


def measure(frames, sharp, soft, box=None):
    """Use separate labeled reference files. Never infer time from a filename."""
    if not frames or min(len(sharp), len(soft)) < 2:
        raise ValueError("need a burst and at least two references per class")
    paths = [*frames, *sharp, *soft]
    identities = set()
    for path in paths:
        info = path.stat()
        identities.add((info.st_dev, info.st_ino))
    if len(identities) != len(paths):
        raise ValueError("each frame and reference must be a separate file")

    numbered = {}
    prefix = None
    for path in frames:
        match = re.fullmatch(r"(.*?)([0-9]+)", path.stem)
        if not match or (prefix is not None and match[1] != prefix):
            raise ValueError("use a common filename prefix and sequential numbers")
        prefix = match[1]
        number = int(match[2])
        if number in numbered:
            raise ValueError("duplicate frame number")
        numbered[number] = path

    scores = {}
    fine = {}
    for path, region in regions(paths, box):
        scores[path] = ImageStat.Stat(_band_edges(region)).rms[0]
        fine[path] = ImageStat.Stat(edge_map(region)).rms[0]
    high = min(scores[path] for path in sharp)
    low = max(scores[path] for path in soft)
    if low >= high:
        raise ValueError("reference scores overlap or are reversed. Check the region and labels")
    # An unusually strong pixel-scale signal can mean noise or changed content.
    if max(fine[path] for path in frames) > 2 * max(fine[path] for path in [*sharp, *soft]):
        raise ValueError("pixel-scale contrast exceeds the reference range. Check noise and framing")
    threshold = (low + high) / 2
    first = min(numbered)
    previous = first - 1
    streak = longest = count = 0
    confirmed = None
    rows = []
    for number, path in sorted(numbered.items()):
        if number != previous + 1:
            streak = 0
        previous = number
        index = number - first + 1
        score = scores[path]
        passed = score >= threshold
        count += passed
        streak = streak + 1 if passed else 0
        longest = max(longest, streak)
        if streak == 3 and confirmed is None:
            confirmed = index
        rows.append(dict(frame=index, detail=score, passed=passed))
    return dict(metric="blur_difference_rms_2_4", threshold=threshold, sharp_min=high, soft_max=low,
                observed=len(rows), missing=max(numbered)-first+1-len(rows),
                fraction_passing=count/len(rows), longest_run=longest,
                first_confirmed_frame=confirmed, frames=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", nargs="+", type=Path)
    parser.add_argument("--sharp", type=Path, nargs="+", required=True)
    parser.add_argument("--soft", type=Path, nargs="+", required=True)
    parser.add_argument("--box", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = parser.parse_args()
    try:
        print(json.dumps(measure(args.frames, args.sharp, args.soft, args.box), indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
