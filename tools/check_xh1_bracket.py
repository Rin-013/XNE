"""Test known blur sequences on texture from two hash-checked public X-H1 previews."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

CASES = ("forward", "reversed", "together", "repeat", "static", "shift_only",
         "breathing", "lighting")
NEAR = (16, 16, 176, 176)
FAR = (208, 16, 368, 176)


def textures(folder):
    from xne.photos import read_frame

    evidence = Path(__file__).resolve().parents[1]/"evidence"/"hardware.json"
    samples = json.loads(evidence.read_text())["public_raf_previews"]["samples"]
    for sample in samples:
        name = sample["source"].split("getfile.php/")[1].split("/")[0]
        path = folder/f"{name}.RAF"
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024*1024), b""):
                digest.update(block)
        if digest.hexdigest() != sample["sha256"]:
            raise ValueError(f"Expected public sample {name}")
        image = read_frame(path)
        for y in (32, 368, 704, 1040):
            for x in (32, 592, 1152):
                yield name, [image.crop((u, y, u+192, y+192)) for u in (x, x+352)]


def generate(paths, pair, case, seed):
    import numpy as np
    from PIL import Image, ImageFilter

    rng = np.random.default_rng(seed)
    for i, path in enumerate(paths):
        a, b = (6, 2) if case == "reversed" else (2, 6)
        if case == "together":
            a = b = 4
        radii = [1.4*abs(i-peak) for peak in (a, b)]
        if case == "repeat":
            radii[0] = min(radii[0], 1.4*abs(i-6))
        if case in ("static", "shift_only", "lighting"):
            radii = [0., 0.]
        composite = Image.new("RGB", (384, 192))
        for j, part in enumerate(pair):
            if case == "lighting":
                # Keep focus fixed. Vary illumination separately at the two depths.
                gain = max(.4, 1-.2*abs(i-(a, b)[j]))
                part = part.point(lambda value: round(value*gain))
            composite.paste(part.filter(ImageFilter.GaussianBlur(radii[j])), (192*j, 0))
        if case in ("shift_only", "breathing"):
            scale = 1+.002*i
            composite = composite.transform(composite.size, Image.Transform.AFFINE,
                (scale, 0, -i, 0, scale, i/2), Image.Resampling.BICUBIC)
        noise = rng.normal(0, 3, (192, 384, 1))
        noisy = np.clip(np.rint(np.asarray(composite)+noise), 0, 255).astype("uint8")
        Image.fromarray(noisy).save(path, quality=93)


def evaluate(folder, output):
    from xne.bracket import measure

    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("sample", "seed", "case", "order", "near_peak", "far_peak"))
    with TemporaryDirectory() as tmp:
        paths = [Path(tmp)/f"frame{i}.jpg" for i in range(9)]
        for seed, (sample, pair) in enumerate(textures(folder), 257000):
            for case in CASES:
                generate(paths, pair, case, seed)
                result = measure(paths, NEAR, FAR)
                writer.writerow((sample, seed, case, result["detail_order"],
                                 result["near"]["best_frame"], result["far"]["best_frame"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="local directory with 2537.RAF and 2538.RAF")
    evaluate(parser.parse_args().folder, sys.stdout)
