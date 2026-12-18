"""Rank photos or X-H1 RAF previews by local contrast and preview fine edges."""
import argparse
from math import sqrt
from pathlib import Path
import sys

from PIL import ImageChops, ImageDraw, ImageFilter, ImageStat

from .photos import check_sources, is_raf, read_frame


def edge_map(image, *, low_light=False):
    gray = image.convert("L")
    if low_light:
        # Compare two smoothed images to suppress pixel-scale noise.
        return ImageChops.difference(gray.filter(ImageFilter.GaussianBlur(2)),
                                     gray.filter(ImageFilter.GaussianBlur(4)))
    return ImageChops.difference(gray, gray.filter(ImageFilter.GaussianBlur(1)))


def _region(image, box):
    width, height = image.size
    left, top, right, bottom = box or (width // 4, height // 4, width - width // 4,
                                       height - height // 4)
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError("region outside image or empty")
    return left, top, right, bottom


def _measure(region, low_light):
    edges = edge_map(region, low_light=low_light)
    score = ImageStat.Stat(edges).rms[0]
    if low_light:
        # Approximate white-noise variance gain of the 2/4 band relative
        # to the 1-pixel high pass. Fine scene texture also contributes.
        fine = ImageStat.Stat(edge_map(region)).rms[0]
        score = sqrt(max(0., score**2 - .012*fine**2))
    return score, edges


def detail(image, box=None, *, low_light=False):
    region = _region(image, box)
    score, edges = _measure(image.crop(region), low_light)
    return score, region, edges


def highlight_mask(edges, *, low_light=False):
    threshold = 4 if low_light else 16
    return edges.point(lambda x: 255 if x >= threshold else 0)


def _frames(paths):
    paths = tuple(paths)
    check_sources(paths)
    size = None
    for path in paths:
        image = read_frame(path)
        if size is not None and image.size != size:
            raise ValueError("use frames of equal dimensions")
        size = image.size
        yield path, image


def regions(paths, box=None):
    """Yield the same oriented crop for each equal-sized frame."""
    for path, image in _frames(paths):
        yield path, image.crop(_region(image, box))


def rank(paths, box=None, *, low_light=False):
    rows = [(_measure(region, low_light)[0], path) for path, region in regions(paths, box)]
    return sorted(rows, key=lambda row: row[0], reverse=True)


def _track_frame(image, box, tracker, *, low_light, reacquire, rotate=False):
    """Update one tracker using the current oriented image."""
    from .tracking import Tracker

    if tracker is None:
        region = _region(image, box)
        tracker = Tracker(image, region, reacquire=reacquire, rotate=rotate)
    else:
        region = tracker.locate(image)
    score = None if region is None else _measure(image.crop(region), low_light)[0]
    return tracker, score, region


def track_frames(paths, box, *, low_light=False, reacquire=False, rotate=False):
    """Yield each match or miss in capture order, before ranking."""
    tracker = None
    for path, image in _frames(paths):
        tracker, score, region = _track_frame(image, box, tracker, low_light=low_light,
                                             reacquire=reacquire, rotate=rotate)
        yield score, path, region


def rank_tracked(paths, box, *, low_light=False, steady=False, reacquire=False, rotate=False):
    """Follow the first crop in input order, excluding lost or ambiguous matches."""
    from .tracking import excursions

    frames = list(track_frames(paths, box, low_light=low_light, reacquire=reacquire, rotate=rotate))
    suspect = excursions([region for _, _, region in frames]) if steady else set()
    rows, skipped = [], []
    for i, (score, path, region) in enumerate(frames):
        if region is None or i in suspect:
            skipped.append(path)
        else:
            rows.append((score, path, region))
    return sorted(rows, key=lambda row: row[0], reverse=True), skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", nargs="+", type=Path)
    parser.add_argument("--box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    parser.add_argument("--preview", type=Path, help="new PNG with strong edges highlighted")
    parser.add_argument("--track", action="store_true",
                        help="follow the first frame's --box in input order (needs NumPy)")
    parser.add_argument("--steady", action="store_true",
                        help="with --track, skip brief detours from a smooth path")
    parser.add_argument("--reacquire", action="store_true",
                        help="with --track, widen the search after two missed frames")
    parser.add_argument("--rotate", action="store_true",
                        help="with --track, also match a turning detail in the image plane")
    parser.add_argument("--low-light", action="store_true",
                        help="suppress pixel noise when ranking and highlighting edges")
    args = parser.parse_args()
    if args.steady and not args.track:
        parser.error("--steady requires --track")
    if args.reacquire and not args.track:
        parser.error("--reacquire requires --track")
    if args.rotate and not args.track:
        parser.error("--rotate requires --track")
    try:
        if is_raf(args.frames[0]):
            print("Using embedded X-H1 JPEG previews. Boxes refer to preview pixels.", file=sys.stderr)
        if args.track:
            if args.box is None:
                parser.error("--track needs --box LEFT TOP RIGHT BOTTOM on the first frame")
            rows, skipped = rank_tracked(args.frames, args.box, low_light=args.low_light,
                                         steady=args.steady, reacquire=args.reacquire, rotate=args.rotate)
            if args.rotate:
                print("Check subject identity. A turning look-alike can win.", file=sys.stderr)
            if args.reacquire and skipped:
                print("Check the subject after gaps. A wider search can pick a look-alike.",
                      file=sys.stderr)
            for path in skipped:
                print(f"Skipped uncertain match  {path}", file=sys.stderr)
            for score, path, region in rows:
                print(f"{score:7.3f}  {region}  {path}")
            winner_box = rows[0][2]
        else:
            rows = rank(args.frames, args.box, low_light=args.low_light)
            for score, path in rows:
                print(f"{score:7.3f}  {path}")
            winner_box = args.box
        if args.preview:
            image = read_frame(rows[0][1]).convert("RGB")
            _, box, edges = detail(image, winner_box, low_light=args.low_light)
            image.paste((0, 255, 128), box, highlight_mask(edges, low_light=args.low_light))
            if args.track:
                x, y, right, bottom = box
                ImageDraw.Draw(image).rectangle((x, y, right-1, bottom-1), outline=(0, 210, 255), width=2)
            image.info.clear()
            with args.preview.open("xb") as output:
                image.save(output, format="PNG")
    except ImportError as error:
        parser.error(f"tracking requires NumPy ({error})")
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
