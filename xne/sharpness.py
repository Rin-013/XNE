"""Rank a fixed-composition burst by local contrast and preview fine edges."""
import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat


def edge_map(image):
    gray = image.convert("L")
    return ImageChops.difference(gray, gray.filter(ImageFilter.GaussianBlur(1)))


def _region(image, box):
    width, height = image.size
    left, top, right, bottom = box or (width // 4, height // 4, width - width // 4,
                                       height - height // 4)
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError("region outside image or empty")
    return left, top, right, bottom


def detail(image, box=None):
    region = _region(image, box)
    edges = edge_map(image.crop(region))
    return ImageStat.Stat(edges).rms[0], region, edges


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


def rank(paths, box=None):
    rows = [(ImageStat.Stat(edge_map(region)).rms[0], path)
            for path, region in regions(paths, box)]
    return sorted(rows, key=lambda row: row[0], reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", nargs="+", type=Path)
    parser.add_argument("--box", nargs=4, type=int, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    parser.add_argument("--preview", type=Path, help="new PNG with strong edges highlighted")
    args = parser.parse_args()
    try:
        rows = rank(args.frames, args.box)
        for score, path in rows:
            print(f"{score:7.3f}  {path}")
        if args.preview:
            with Image.open(rows[0][1]) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
            _, box, edges = detail(image, args.box)
            image.paste((0, 255, 128), box, edges.point(lambda x: 255 if x >= 16 else 0))
            image.info.clear()
            with args.preview.open("xb") as output:
                image.save(output, format="PNG")
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
