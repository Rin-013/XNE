"""Stress simulated paired views with differences from two local RAW renders."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_dim import PROFILES, TIMES, archived, digitize, drives, generated, metrics, run


def correlated(seed):
    """Generated control with adjacent-pixel correlation near 0.31 on each axis."""
    import numpy as np

    white = np.random.default_rng(seed).standard_normal((512, 49, 65))
    rows = white[:, 1:] + .35*white[:, :-1]
    tiles = rows[:, :, 1:] + .35*rows[:, :, :-1]
    return tiles-tiles.mean((1, 2), keepdims=True)


def residuals(first, second):
    """Use native, disjoint 48 × 64 blocks. Never interpolate the residuals."""
    import numpy as np

    if first.shape != second.shape or first.ndim != 2:
        raise ValueError("Match the dimensions of both brightness arrays")
    h, w = first.shape
    parts = []
    for y in range(0, h-47, 48):
        a, b = [v[y:y+48, :w//64*64].reshape(48, -1, 64).transpose(1, 0, 2)
                for v in (first, second)]
        keep = np.ones(len(a), dtype=bool)
        for tile in (a, b):
            means = tile.reshape(-1, 6, 8, 8, 8).mean((2, 4))
            keep &= ((means.std((1, 2)) < 1) & (tile.min((1, 2)) > 0)
                     & (tile.max((1, 2)) < 255))
        diff = a.astype(float)-b
        dc = diff.mean((1, 2), keepdims=True)
        keep &= np.abs(dc[:, 0, 0]) < 2
        parts.extend((diff-dc)[keep])
    if len(parts) < 2*len(TIMES):
        raise ValueError("Too few smooth, unclipped blocks for a full replay")
    noise = np.stack(parts)/np.sqrt(2)
    if not np.isfinite(noise).all() or noise.std() < .1:
        raise ValueError("Insufficient variation between renders")
    return noise


def read_pair(paths):
    import numpy as np
    from xne.raw_burst import _pixels
    from xne.burst_check import snapshot

    if len({s[:2] for s in snapshot(paths)}) != 2:
        raise ValueError("Choose two distinct native TIFFs")
    frames = []
    profile = None
    for path in paths:
        pixels, current = _pixels(path)
        if profile is not None and profile != current:
            raise ValueError("Mismatched TIFF profiles")
        profile = current
        # The same rendered brightness proxy as the 16-bit burst check.
        frames.append(sum(pixels[:, :, i]*np.float32(c/257)
                          for i, c in enumerate((.299, .587, .114))))
    return residuals(*frames)


def samples(noise, seed, shuffle):
    import numpy as np

    rng = np.random.default_rng(seed)
    indices = rng.choice(len(noise), (len(TIMES), 2), replace=False)
    tiles = np.ascontiguousarray(noise[indices])
    if shuffle:
        for tile in tiles.reshape(-1, 48, 64):
            rng.shuffle(tile.reshape(-1))

    def sample(pair, _, frame, gain):
        return np.clip(np.rint(gain*pair+tiles[frame]), 0, 255).astype(np.uint8)
    return sample


def report(noise, start, output):
    import numpy as np

    # Preserve variations in strength across blocks. Only match the overall RMS.
    noise = noise*(3/noise.std())
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("texture", "contrast", "noise", "profile", "method", "moves", "turns",
                     "wrong", "hidden", "sharp", "held", "misses", "mae", "last", "first_three"))
    initial = {p: dict(archived(drives(p), {}))[TIMES.start] for p in PROFILES}
    for texture, pair in generated(start):
        seed = texture+100
        for name, sample in (("white", digitize), ("shuffled", samples(noise, seed, True)),
                             ("native", samples(noise, seed, False))):
            for contrast, image in zip((32, 8), pair):
                for profile in PROFILES:
                    for method, weak in (("settled", "never"), ("temporal", "never"),
                                         ("temporal", "pooled"), ("temporal", "paired")):
                        rows, steps = run(np.asarray(image, float), seed, profile, initial[profile],
                                          method, gain=.125, sample=sample, weak=weak)
                        label = method if weak == "never" else "weak_"+weak
                        writer.writerow((texture, contrast, name, profile, label, *metrics(rows, steps, profile)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renders", type=Path, nargs="*",
                        help="two individual XNE TIFFs from the same still burst, or omit for generated noise")
    parser.add_argument("--seed", type=int, default=341000)
    args = parser.parse_args()
    if len(args.renders) not in (0, 2):
        parser.error("supply two renders or none")
    noise = read_pair(args.renders) if args.renders else correlated(args.seed+200)
    source = "rendered" if args.renders else "generated"
    print(f"{source} blocks={len(noise)} RMS={noise.std():.3f}", file=sys.stderr)
    report(noise, args.seed, sys.stdout)
