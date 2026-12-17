"""Replay the virtual AF-C hold with spatial residuals from public RAF 2538."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np

from .check_xh1_chart import chart
from .check_xh1_response import events
from .check_xh1_sequence import drives, selection
from .check_xh1_stationary import observe
from .xh1_chart import measure
from .xh1_live_view import FRAME, RELEASE


def mosaic(path):
    """Fixed layout only for the checked public sample. No general RAW decoder."""
    catalog = Path(__file__).resolve().parents[1]/"evidence"/"hardware.json"
    samples = json.loads(catalog.read_text())["public_raf_previews"]["samples"]
    sample, = (s for s in samples if "/2538/" in s["source"])
    with path.open("rb") as source:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(1024*1024), b""):
            digest.update(block)
        if digest.hexdigest() != sample["sha256"]:
            raise ValueError("Expected the uncompressed public X-H1 sample 2538")
        # TIFF base plus FujiIFD StripOffsets, with dimensions from 0xf001/2.
        source.seek(935936+2048)
        raw = np.fromfile(source, dtype="<u2", count=4032*6160)
    return raw.reshape(4032, 6160)[16:4016, 16:6016]


def residual(values):
    """Remove one plane per 48 x 64 phase using orthogonal centered axes."""
    y, x = np.indices((48, 64))
    z = values - values.mean(axis=(-2, -1), keepdims=True)
    for axis in (x-31.5, y-23.5):
        z -= axis * ((z*axis).sum(axis=(-2, -1), keepdims=True)/(axis**2).sum())
    rms = np.sqrt((z*z).mean(axis=(-2, -1), keepdims=True))
    if np.any(rms < 1e-6):
        raise ValueError("Flat phase")
    return z/rms, rms


def pairs(image):
    """Select native regions before splitting them into adjacent chart crops."""
    for row in range(0, image.shape[0]-287, 288):
        for col in range(0, image.shape[1]-383, 384):
            tile = image[row:row+288, col:col+384]
            if tile.min() == 0 or tile.max() >= 16000:
                continue
            try:
                screen, _ = residual(tile[1::6, 1::6])
                if (abs(screen).max() > 5 or abs((screen[:, 1:]*screen[:, :-1]).mean()) >= .1
                        or abs((screen[1:]*screen[:-1]).mean()) >= .1):
                    continue
                phases = tile.reshape(48, 6, 64, 6).transpose(1, 3, 0, 2)
                z, rms = residual(phases)
            except ValueError:
                continue
            native = z.transpose(2, 0, 3, 1).reshape(288, 384)
            print(f"region {col},{row} range {tile.min()}..{tile.max()} "
                  f"phase RMS {rms.min():.2f}..{rms.max():.2f}", file=sys.stderr)
            yield from native.reshape(6, 48, 3, 2, 64).transpose(0, 2, 3, 1, 4).reshape(18, 2, 48, 64)


def patterns(bank, first, count, rng):
    remaining = np.delete(np.arange(len(bank)), first)
    order = [first, *rng.choice(remaining, count-1, replace=False)]
    intact = bank[order]
    shuffled = rng.permuted(intact.reshape(count, 2, -1), axis=2).reshape(intact.shape)
    for name, data in (("intact", intact), ("shuffled", shuffled)):
        yield name, "fixed", np.broadcast_to(data[0], data.shape)
        yield name, "changing", data


def fine(noise, phases, error, light):
    pixels = chart(error, False, phases, noise, light, signal_noise=True, fine_period=4)
    return fine_score(pixels)


def fine_score(pixels):
    bands = measure(pixels, correct=True, local=True, columns="shared", fine_period=4)
    return None if bands is None else round(bands[0]*110*1024)


def pooled(left, right):
    if left is None or right is None:
        return None
    return round((left+right)/2)


def evaluate(row, scores, errors):
    readings = ((row["frame"]+i*FRAME, row["read"]+i*FRAME, value, None, False)
                for i, value in enumerate(scores))
    stop, _ = observe(row, readings, period=4)
    sharp = [abs(e) <= 32 for e in errors]
    accepted = sum(row["mode"]+i*FRAME < stop for i in range(len(errors)))
    kept = sum(sharp[:accepted])
    return int(stop == RELEASE), kept, sum(sharp), accepted-kept, len(errors)-sum(sharp)


def trial(row, position, noise, phases, light):
    still = [fine(pair[1], phases, position-1408, light) for pair in noise]
    for rate in (0, 8, 48):
        errors = [position-(1408+rate*i) for i in range(len(noise))]
        left = [fine(pair[0], phases, e, light) for pair, e in zip(noise, errors)]
        right = ([fine(pair[1], phases, e, light) for pair, e in zip(noise, errors)]
                 if rate else still)
        yield rate, "single", *evaluate(row, left, errors)
        yield rate, "both", *evaluate(row, map(pooled, left, right), errors)
        if rate:
            yield rate, "background", *evaluate(row, map(pooled, left, still), errors)


def centered_interval():
    (request, position), = selection("move", drives("move"), gaussian=True).items()
    row, = (r for profile, r in events() if profile == "move" and r["request"] == request)
    count = len(range(row["mode"], RELEASE, FRAME))
    if position != 1408 or count != 7:
        raise ValueError("Expected the centered seven-frame interval")
    return row, position, count


def compare(bank):
    if bank.shape != (108, 2, 48, 64):
        raise ValueError("Unexpected spatial sample count")
    row, position, count = centered_interval()
    for first in range(len(bank)):
        seed = 227000+first
        rng = np.random.default_rng(seed)
        phases = rng.uniform(0, math.tau, 2)
        for layout, timing, noise in patterns(bank, first, count, rng):
            for light in ("normal", "dim"):
                for result in trial(row, position, noise, phases, light):
                    yield seed, layout, timing, light, *result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path, help="local copy of public sample 2538.RAF")
    try:
        bank = np.stack(list(pairs(mosaic(parser.parse_args().sample))))
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(("seed", "layout", "timing", "light", "rate", "method", "full",
                      "kept", "sharp", "wrong", "outside"))
        out.writerows(compare(bank))
    except (ValueError, OSError) as error:
        parser.error(str(error))
