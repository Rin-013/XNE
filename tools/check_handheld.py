"""Measure Mac handheld registration and denoising with known motion and noise."""
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .check_low_light import scene
from xne.handheld import register
from xne.stack import _load, _matrix, _proxy, _register, stack


def trial(folder, seed):
    """Move the scene and an independent object, then add fresh noise to each JPEG."""
    rng = np.random.default_rng(seed)
    base = np.array(scene(seed))
    base[80:160, 240:400] = 128 + (np.arange(160)%4 < 2)*24
    base[300:400, 120:510] = 108
    paths = []
    for i in range(5):
        field = base.copy()
        x = 160 if not i else 360
        field[320:380, x:x+64] = 188
        frame = Image.fromarray(field)
        if i == 0:
            target = field.astype(float)
            actual, legacy = [], []
        else:
            angle = rng.uniform(-1, 1)
            dx, dy = rng.uniform(-14, 14, 2)
            frame = frame.rotate(angle, Image.Resampling.BICUBIC, translate=(dx, dy))
        noisy = np.asarray(frame) + rng.normal(0, 9, field.shape)
        path = folder / f"{i}.jpg"
        Image.fromarray(noisy.round().clip(0, 255).astype("uint8")).save(path, quality=94)
        paths.append(path)
        gray = _load(path)[0].convert("L")
        if not i:
            first = gray
            continue
        old = _matrix(first.size, *_register(_proxy(first), _proxy(gray)))
        affine, _ = register(first, gray)
        expected = np.exp(-1j*np.deg2rad(angle))
        origin = (320+240j)*(1-expected) + complex(dx, dy)
        for transform, errors in ((affine, actual), (old, legacy)):
            a, _, c, d, _, f = transform
            errors.append(max(abs((complex(a, d)-expected)*z+complex(c, f)-origin)
                              for z in (0, 640, 480j, 640+480j)))

    for method, result, error in (("first", first, None),
                                  ("handheld", stack(paths, denoise=True, handheld=True), max(actual))):
        # Symmetric crop means a deterministic reference origin.
        x, y = (640-result.width)//2, (480-result.height)//2
        diff = np.asarray(result.convert("L"), float)-target[y:y+result.height, x:x+result.width]
        def rms(left, top, right, bottom):
            region = diff[top-y:bottom-y, left-x:right-x]
            return round(float(np.sqrt(np.mean(region**2))), 4)
        yield [seed, method, round(error, 4) if error is not None else "",
               round(max(legacy), 4), rms(64, 168, 576, 292),
               rms(248, 88, 392, 152), rms(144, 308, 448, 392)]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("seed method corner_px legacy_px scene stripes motion".split())
    with TemporaryDirectory() as tmp:
        for seed in range(418000, 418016):
            writer.writerows(trial(Path(tmp), seed))
