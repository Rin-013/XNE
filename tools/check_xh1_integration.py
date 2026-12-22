"""Compare exposure time and velocity estimates in a simulated low-light AF-C run."""
import argparse
import csv
from pathlib import Path
import sys

from .check_xh1_dim import (FRAME, LAG, PROFILES, RETURN, TIMES, archived, drives,
                            generated, metrics, run)
from .check_xh1_pursuit import MOVE, RELEASE, RETRIES, track_target
from .check_xh1_residuals import correlated, read_pair, samples


def held_stops(rows, profile):
    """Score both stops on the same reversal trial, including a stationary lens."""
    if profile != "reverse":
        return "", ""

    def hold(start, end):
        ticks = range(start+8*FRAME, end, FRAME)
        samples = [(t, x) for t, x in rows if ticks.start <= t < end]
        if [t for t, _ in samples] != list(ticks):
            raise ValueError("Incomplete stop")
        errors = [abs(x-track_target(profile, t)) for t, x in samples]
        return int(any(max(errors[i:i+3]) <= 32 for i in range(len(errors)-2)))

    return hold(MOVE, RETURN), hold(RETURN, RELEASE)


def moving_scores(rows, profile):
    """Count the outbound leg once. A strict hold ends before the stop."""
    if profile not in ("move", "reverse"):
        return "", ""
    start = MOVE if profile == "move" else RETURN
    errors = [abs(x-track_target(profile, t)) for t, x in rows if start < t <= start+8*FRAME]
    if len(errors) != 8:
        raise ValueError("Incomplete moving leg")
    return sum(errors), int(any(max(errors[i:i+3]) <= 32 for i in range(5)))


def trials(texture, seed, noise, quieter, initial, *, loss=False, faint=False,
           integer=False, gradient=False, flow=False):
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
    if gradient:
        methods = tuple((rule, rule, long, True) for rule in RETRIES)
    if flow:
        from .check_xh1_flow import Flow, RULES
        methods = tuple((rule, "six", long, True) for rule in RULES)
    for name, weak, longer, anchor in methods:
        prefix = None
        for profile in PROFILES:
            controller = IntegerPursuit() if name == "integer" else None
            if flow:
                controller = Flow(name)
            rows, steps = run(texture, seed, profile, initial[profile], "temporal",
                              gain=.125, missing=seed % 4 if loss else None,
                              sample=short, weak=weak, longer=longer, anchor=anchor,
                              controller=controller)
            if profile in ("move", "reverse"):
                # Exposures through the start of the return leg are identical.
                # Include decisions made on that last exposure, even if launched later.
                early = ([r for r in rows if r[0] <= RETURN],
                         [s for s in steps if TIMES.start+round(s.start-LAG)*FRAME <= RETURN])
                if prefix is not None and early != prefix:
                    raise ValueError("Replay anticipated the return")
                prefix = early
            scores = metrics(rows, steps, profile)
            if gradient or flow:
                scores += held_stops(rows, profile)
            if flow:
                scores += (*moving_scores(rows, profile), controller.extra)
            yield name, profile, scores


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


def stale(noise, start, output):
    """Challenge the six-pair fallback alone with a changed final view."""
    import numpy as np
    from .check_xh1_pursuit import DISC, corroborates, estimate, gradient_support, render

    bank = noise*(1.5/noise.std())
    counts = {}
    for seed, (_, faint) in generated(start):
        texture = np.asarray(faint, float)
        sample = samples(bank, seed+100, False)
        focus = render(texture, [0], scale=DISC)
        for sign in (-1, 1):
            near = render(texture, [sign*16], scale=DISC)
            for size in (96, 128, 256, 384):
                view = render(texture, [sign*size], scale=DISC)
                cases = dict(same=view, blank=np.full_like(view, 128), opposite=view[::-1],
                             focused=focus, shifted=np.roll(view, 20, axis=2), near=near)
                for frame in range(5, 48, 6):
                    past = [sample(view, seed, i, .125) for i in range(frame-5, frame)]
                    for name, current in cases.items():
                        row = counts.setdefault((sign, name), [0]*7)
                        row[0] += 1
                        pair = sample(current, seed, frame, .125)
                        val = estimate(pair, DISC, refine=True, pool=True, center=True,
                                       history=past, sensitive=True)
                        if val is None or abs(val) <= 64:
                            continue
                        row[1] += 1
                        base = corroborates(pair, past)
                        gradient = gradient_support(pair, past, val)
                        ends = base or gradient_support(pair, past, val, endpoints=True)
                        row[2] += int(base)
                        row[3] += int(base or gradient)
                        row[4] += int(ends)
                        row[5] += int(base and gradient)
                        row[6] += int((gradient or ends) and sign*val < 0)
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("sign", "case", "trials", "candidates", *RETRIES, "against_history"))
    for key, row in counts.items():
        writer.writerow((*key, *row))


def report(noise, start, loss, output, *, public=None, faint=False, integer=False,
           gradient=False, flow=False):
    import numpy as np

    writer = csv.writer(output, lineterminator="\n")
    header = ("texture", "contrast", "missing", "profile", "method", "moves", "turns",
              "wrong", "hidden", "sharp", "held", "misses", "mae", "last", "first_three")
    if gradient or flow:
        header += ("out_stop", "back_stop")
    if flow:
        header += ("moving_error", "before_stop", "extra_proposals")
    writer.writerow(header)
    noise = noise*(3/noise.std())
    quieter = noise*.5
    initial = {p: dict(archived(drives(p), {}))[TIMES.start] for p in PROFILES}
    for texture, contrast, image in scenes(start, public):
        seed = texture+100
        for method, profile, scores in trials(np.asarray(image, float), seed, noise, quieter, initial,
                                              loss=loss, faint=faint, integer=integer,
                                              gradient=gradient, flow=flow):
            writer.writerow((texture, contrast, seed % 4 if loss else "", profile, method, *scores))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renders", type=Path, nargs="*", help="optional pair of native XNE TIFFs")
    parser.add_argument("--seed", type=int, default=348000)
    parser.add_argument("--public", type=Path, help="use textures from the two verified public X-H1 RAF previews")
    parser.add_argument("--loss", action="store_true", help="drop one exposure in four")
    parser.add_argument("--faint", action="store_true", help="compare strict matching with a six-frame retry")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--flow", action="store_true", help="compare three-frame motion forecasts")
    mode.add_argument("--gradient", action="store_true", help="test additional direction evidence")
    mode.add_argument("--stale", action="store_true", help="change the newest pair after five faint views")
    mode.add_argument("--integer", action="store_true",
                      help="compare strict and six-frame tracking with the native integer controller")
    args = parser.parse_args()
    if len(args.renders) not in (0, 2):
        parser.error("supply two renders or none")
    if args.stale and (args.public or args.faint or args.loss):
        parser.error("stale controls use generated textures and complete windows")
    bank = read_pair(args.renders) if args.renders else correlated(args.seed+200)
    if args.stale:
        stale(bank, args.seed, sys.stdout)
    else:
        report(bank, args.seed, args.loss, sys.stdout, public=args.public, faint=args.faint,
               integer=args.integer, gradient=args.gradient, flow=args.flow)
