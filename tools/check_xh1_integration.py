"""Compare exposure time and velocity estimates in a simulated low-light AF-C run."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_dim import (FRAME, LAG, PROFILES, RETURN, TIMES, archived, drives,
                            generated, metrics, run)
from .check_xh1_residuals import correlated, read_pair, samples


def trials(texture, seed, noise, quieter, initial, *, loss=False, faint=False, integer=False):
    short = samples(noise, seed, False)
    # Four times the integration, equal output brightness, hypothetical
    # twofold improvement in signal to noise. Index the same native blocks.
    long = samples(quieter, seed, False)
    methods = (
        ("pooled", "pooled", None, False),
        ("paired", "paired", None, False),
        ("anchor", "paired", None, True),
        ("duration", "paired", short, False),
        ("long", "paired", long, False),
        ("both", "paired", long, True),
        ("strict", "never", long, True),
    )
    if faint or integer:
        methods = (("strict", "never", long, True), ("six", "six", long, True))
    if integer:
        from .integer_pursuit import IntegerPursuit
        methods += (("integer", "six", long, True),)
    for name, weak, longer, anchor in methods:
        prefix = None
        for profile in PROFILES:
            rows, steps = run(texture, seed, profile, initial[profile], "temporal",
                              gain=.125, missing=seed % 4 if loss else None,
                              sample=short, weak=weak, longer=longer, anchor=anchor,
                              controller=IntegerPursuit() if name == "integer" else None)
            if profile in ("move", "reverse"):
                # Exposures through the start of the return leg are identical.
                # Include decisions made on that last exposure, even if launched later.
                early = ([r for r in rows if r[0] <= RETURN],
                         [s for s in steps if TIMES.start+round(s.start-LAG)*FRAME <= RETURN])
                if prefix is not None and early != prefix:
                    raise ValueError("Replay anticipated the return")
                prefix = early
            yield name, profile, metrics(rows, steps, profile)


def scenes(start, public):
    if public is None:
        for texture, pair in generated(start):
            for contrast, image in zip((32, 8), pair):
                yield texture, contrast, image
    else:
        from .check_xh1_bracket import textures
        for index, (_, pair) in enumerate(textures(public)):
            for part, image in enumerate(pair):
                yield start+2*index+part, "public", image.convert("L")


def report(noise, start, loss, output, *, public=None, faint=False, integer=False):
    import numpy as np

    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("texture", "contrast", "missing", "profile", "method", "moves", "turns",
                     "wrong", "hidden", "sharp", "held", "misses", "mae", "last", "first_three"))
    noise = noise*(3/noise.std())
    quieter = noise*.5
    initial = {p: dict(archived(drives(p), {}))[TIMES.start] for p in PROFILES}
    for texture, contrast, image in scenes(start, public):
        seed = texture+100
        for method, profile, scores in trials(np.asarray(image, float), seed, noise, quieter, initial,
                                              loss=loss, faint=faint, integer=integer):
            writer.writerow((texture, contrast, seed % 4 if loss else "", profile, method, *scores))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renders", type=Path, nargs="*", help="optional pair of native XNE TIFFs")
    parser.add_argument("--seed", type=int, default=348000)
    parser.add_argument("--public", type=Path, help="use textures from the two verified public X-H1 RAF previews")
    parser.add_argument("--loss", action="store_true", help="drop one exposure in four")
    parser.add_argument("--faint", action="store_true", help="compare strict matching with a six-frame retry")
    parser.add_argument("--integer", action="store_true",
                        help="compare strict and six-frame tracking with the native integer controller")
    args = parser.parse_args()
    if len(args.renders) not in (0, 2):
        parser.error("supply two renders or none")
    bank = read_pair(args.renders) if args.renders else correlated(args.seed+200)
    report(bank, args.seed, args.loss, sys.stdout, public=args.public, faint=args.faint,
           integer=args.integer)
