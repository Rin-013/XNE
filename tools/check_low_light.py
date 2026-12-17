"""Rank generated JPEG bursts and check the edge overlay. No camera or user files."""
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


def trial(folder, seed, light, low, high):
    rng = np.random.default_rng([seed, 9])
    image = scene(seed)
    labels = {}
    for i, blur in enumerate(rng.permutation([.4, .7, 1.2, 1.5, 1.8, 2., 2.2, 2.6])):
        path = folder / f"{i}.jpg"
        pixels = np.asarray(image.filter(ImageFilter.GaussianBlur(float(blur)))) * light
        pixels = pixels + rng.normal(0, rng.uniform(low, high), pixels.shape)
        Image.fromarray(np.rint(pixels).clip(0, 255).astype("uint8")).save(path, quality=92)
        labels[path] = blur
    for low_light in ((True, False) if seed % 2 else (False, True)):
        start = perf_counter()
        best = rank(labels, low_light=low_light)[0][1]
        elapsed = 1000 * (perf_counter()-start) / len(labels)
        with Image.open(best) as winner:
            _, _, edges = detail(winner, low_light=low_light)
            mask = np.asarray(highlight_mask(edges, low_light=low_light)) > 0
        flat = mask[12:-12, 12:40]
        boundary = mask[12:-12, 52:60]
        yield [seed, light, low, high, int(low_light), labels[best], int(flat.sum()),
               flat.size, int(boundary.any(axis=1).sum()), len(boundary), round(elapsed, 4)]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["seed", "light", "low", "high", "low_light", "blur", "flat_marks",
                     "flat_pixels", "marked_rows", "edge_rows", "ms_per_image"])
    with TemporaryDirectory() as temp:
        for condition in ((1, 4, 4), (.25, 12, 12), (.25, 10, 14), (.25, 8, 18), (.125, 12, 12)):
            for seed in range(126000, 126040):
                writer.writerows(trial(Path(temp), seed, *condition))
