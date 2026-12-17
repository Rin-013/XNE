"""Rank generated JPEG bursts and check the edge overlay. No camera or user files."""
import argparse
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from xne.sharpness import detail, highlight_mask, rank


def scene(seed):
    rng = np.random.default_rng(seed)
    image = Image.new("L", (640, 480), 128)
    draw = ImageDraw.Draw(image)
    for x, y, r, color in rng.integers([0, 0, 2, 15], [640, 480, 20, 240], (400, 4)).tolist():
        draw.ellipse((x-r, y-r, x+r, y+r), fill=color)
    for i in range(5):
        draw.line((270+36*i, 80, 330+36*i, 385), fill=228, width=i+1)
    # Two featureless bars in the default crop, with one vertical edge at x=216.
    draw.rectangle((140, 80, 215, 400), fill=24)
    draw.rectangle((216, 80, 259, 400), fill=232)
    return image


def trial(folder, seed, light, low, high, *, large=False):
    rng = np.random.default_rng([seed, 9])
    image = scene(seed)
    if large:
        image = image.resize((6000, 4000))
    labels = {}
    for i, blur in enumerate(rng.permutation([.4, .7, 1.2, 1.5, 1.8, 2., 2.2, 2.6])):
        path = folder / f"{i}.jpg"
        blurred = image.filter(ImageFilter.GaussianBlur(float(blur)))
        pixels = np.asarray(blurred, dtype=np.float32)*light
        sigma = rng.uniform(low, high)
        pixels += rng.standard_normal(pixels.shape, dtype=np.float32)*sigma
        frame = Image.fromarray(np.rint(pixels).clip(0, 255).astype("uint8"))
        (frame.convert("RGB") if large else frame).save(path, quality=92)
        labels[path] = blur
    for low_light in ((True, False) if seed % 2 else (False, True)):
        start = perf_counter()
        best = rank(labels, low_light=low_light)[0][1]
        elapsed = 1000 * (perf_counter()-start) / len(labels)
        with Image.open(best) as winner:
            _, _, edges = detail(winner, low_light=low_light)
            mask = np.asarray(highlight_mask(edges, low_light=low_light)) > 0
        # Both windows are relative to the centered crop. At full size
        # include both lobes of the resampled edge around crop column 525.
        flat = mask[100:-100, 112:375] if large else mask[12:-12, 12:40]
        boundary = mask[100:-100, 517:533] if large else mask[12:-12, 52:60]
        yield [seed, light, low, high, int(low_light), labels[best], int(flat.sum()),
               flat.size, int(boundary.any(axis=1).sum()), len(boundary), round(elapsed, 4)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--large", action="store_true", help="test four 6000 × 4000 RGB bursts")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["seed", "light", "low", "high", "low_light", "blur", "flat_marks",
                     "flat_pixels", "marked_rows", "edge_rows", "ms_per_image"])
    with TemporaryDirectory() as temp:
        conditions = ((1, 4, 4), (.25, 12, 12), (.25, 10, 14), (.25, 8, 18), (.125, 12, 12))
        seeds = range(129000, 129040)
        if args.large:
            conditions = ((.25, 10, 14),)
            seeds = range(130000, 130004)
        for condition in conditions:
            for seed in seeds:
                writer.writerows(trial(Path(temp), seed, *condition, large=args.large))
