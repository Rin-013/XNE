"""Rank a fixed-composition burst by local contrast and preview fine edges."""
import argparse
from math import sqrt
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat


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


def regions(paths, box=None):
    """Yield the same oriented crop for each equal-sized frame."""
    size = None
    for path in paths:
        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source)
            if size is not None and image.size != size:
                raise ValueError("use frames of equal dimensions")
            size = image.size
            yield path, image.crop(_region(image, box))


def rank(paths, box=None, *, low_light=False):
    rows = [(_measure(region, low_light)[0], path) for path, region in regions(paths, box)]
    return sorted(rows, key=lambda row: row[0], reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", nargs="+", type=Path)
    parser.add_argument("--box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    parser.add_argument("--preview", type=Path, help="new PNG with strong edges highlighted")
    parser.add_argument("--low-light", action="store_true",
                        help="suppress pixel noise when ranking and highlighting edges")
    args = parser.parse_args()
    try:
        rows = rank(args.frames, args.box, low_light=args.low_light)
        for score, path in rows:
            print(f"{score:7.3f}  {path}")
        if args.preview:
            with Image.open(rows[0][1]) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
            _, box, edges = detail(image, args.box, low_light=args.low_light)
            image.paste((0, 255, 128), box, highlight_mask(edges, low_light=args.low_light))
            image.info.clear()
            with args.preview.open("xb") as output:
                image.save(output, format="PNG")
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
