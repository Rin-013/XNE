"""Check burst noise, fine detail and ghosting on synthetic JPEGs only."""
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .check_low_light import scene
from xne.stack import stack


def trial(folder, seed, fixed):
    rng = np.random.default_rng(seed)
    base = np.asarray(scene(seed), dtype=np.float32)
    base[320:440, 40:600] = 96
    base[48:144, 64:576] = 128 + 16 * (2 * (np.arange(512) % 2) - 1)
    columns = rng.normal(size=base.shape[1]) * fixed
    paths, frames = [], []
    for i in range(6):
        clean = base.copy()
        # Moving objects leave both the old and new locations at risk of ghosts.
        x = 80 if i == 0 else 240
        clean[340:420, x:x+96] += 64
        clean[340:420, x+260:x+356] += 12
        if i == 0:
            target = clean[:, :, None]
        luma = clean + columns + rng.normal(0, 10, base.shape)
        rgb = luma[:, :, None] + rng.normal(0, 4, (*base.shape, 3))
        path = folder / f"{i}.jpg"
        Image.fromarray(rgb.round().clip(0, 255).astype("uint8")).save(path, quality=92)
        paths.append(path)
        with Image.open(path) as image:
            frames.append(np.asarray(image, dtype=np.float32))
    outputs = (frames[0], np.mean(frames, axis=0), np.asarray(stack(paths, denoise=True)))
    for name, result in zip(("first", "mean", "denoise"), outputs):
        residual = result - target
        patches = [residual[160:300, 32:608], residual[56:136, 72:568]]
        for offset in (0, 260):
            patches.append(np.concatenate([residual[348:412, x+offset+8:x+offset+88]
                                           for x in (80, 240)]))
        yield [seed, fixed, name, *(round(float(np.sqrt(np.mean(p*p))), 4) for p in patches)]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["seed", "column_sigma", "method", "scene", "stripes", "strong_motion", "weak_motion"])
    with TemporaryDirectory() as folder:
        for seed in range(191000, 191016):
            for fixed in (0, 8):
                writer.writerows(trial(Path(folder), seed, fixed))
