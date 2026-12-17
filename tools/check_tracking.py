"""Compare fixed, tracked and known crops on generated bursts only."""
import argparse
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from PIL import Image, ImageFilter

from .check_low_light import scene
from xne.burst_check import overlap
from xne.sharpness import detail, rank, rank_tracked


def generate(folder, seed, mode, *, large=False):
    rng = np.random.default_rng([seed, 11])
    background = scene(seed)
    target = scene(seed+10000).crop((259, 97, 403, 225))
    scale = 8 if large else 1
    if large:
        background = background.resize((6000, 4000))
        target = target.resize((144*scale, 128*scale))
    labels = {}
    # In ordinary trials keep at least one sharp frame outside the short gap.
    radii = rng.permutation([.4, .7, 1.2, 1.5, 1.8, 2., 2.2, 2.6])
    if max(radii[3:5]) <= .7:
        radii[3], radii[6] = radii[6], radii[3]
    gap = mode in ("gap", "copies", "replacement")
    if gap:
        slots = rng.choice([0, 1, 6, 7], size=2, replace=False)
        for radius, index in zip((.4, .7), slots):
            old = int(np.argmin(abs(radii-radius)))
            radii[old], radii[index] = radii[index], radii[old]
    # Pair the same pixels with two possible explanations, a brief switch
    # to another subject and an actual sidestep by the original subject.
    displaced = mode in ("cross", "hop", "nearby", "same")
    if displaced:
        motion = np.random.default_rng([seed, 12])
        count = int(motion.integers(1, 4))
        start = int(motion.integers(2, 7-count))
        stop = start+count
        shift = int(motion.choice([-1, 1])) * int(motion.integers(24, 49))
        if mode == "nearby":
            shift = int(shift/3)
        if mode == "same":
            shift = 0
        # Put the sharpest patch in the test interval and the runner-up outside.
        sharp = int(motion.integers(start, stop))
        backup = int(motion.choice([j for j in range(8) if not start <= j < stop]))
        for radius, index in ((.4, sharp), (.7, backup)):
            old = int(np.argmin(abs(radii-radius)))
            radii[old], radii[index] = radii[index], radii[old]
    for i, blur in enumerate(radii):
        image = background.copy()
        x, y = 24, 160
        if mode != "still":
            x += 55*(min(i, 8-i) if mode == "reverse" else i)
            y += (0, 9, 23, 24, 17, 0, -10, -18)[i]
        if mode == "gentle":
            x = 24 + 25*min(i, 8-i)
        if displaced and start <= i < stop:
            y += shift
        x, y = x*scale, y*scale
        truth = (x+16*scale, y+16*scale, x+128*scale, y+112*scale)
        decoy = None
        if displaced and start <= i < stop and mode != "hop":
            truth, decoy = None, truth
        if gap and 2 <= i < 6:
            truth = None
        elif mode in ("hidden", "twin", "parallel") and i in (3, 4):
            truth = None
            if mode != "hidden":
                # The decoy either turns back or continues on a similar path.
                dx, dy = ((134-24*(i-2))*scale, (183+21*(i-2))*scale)
                if mode == "parallel":
                    dx, dy = x, y+30*scale
                image.paste(target, (dx, dy))
                decoy = (dx+16*scale, dy+16*scale, dx+128*scale, dy+112*scale)
        else:
            patch = target.filter(ImageFilter.GaussianBlur(float(blur)))
            if mode == "turn":
                patch = patch.rotate(4*i, resample=Image.Resampling.BICUBIC, fillcolor=128)
            image.paste(patch, (x, y))
            if mode == "copies" and i == 6:
                image.paste(patch, (79*scale, 169*scale))
                decoy = (95*scale, 185*scale, 207*scale, 281*scale)
            if mode == "replacement" and i >= 6:
                truth, decoy = None, truth
        pixels = np.asarray(image, dtype=np.float32)*.25
        sigma = rng.uniform(10, 14)
        pixels += rng.standard_normal(pixels.shape, dtype=np.float32)*sigma
        frame = Image.fromarray(np.rint(pixels).clip(0, 255).astype("uint8"))
        path = folder / f"{i}.jpg"
        (frame.convert("RGB") if large else frame).save(path, quality=92)
        labels[path] = (truth, decoy, float(blur))
    return labels


def trial(folder, seed, mode, *, large=False, steady=False, reacquire=False):
    labels = generate(folder, seed, mode, large=large)
    paths = list(labels)
    first = labels[paths[0]][0]
    methods = ("track", "steady", "known") if steady else ("fixed", "track", "known")
    if reacquire:
        methods = ("track", "reacquire", "known")
    for method in methods if seed % 2 else reversed(methods):
        start = perf_counter()
        if method == "fixed":
            rows = [(s, path, first) for s, path in rank(paths, first, low_light=True)]
        elif method in ("track", "steady", "reacquire"):
            try:
                rows, _ = rank_tracked(paths, first, low_light=True, steady=method == "steady",
                                       reacquire=method == "reacquire")
            except ValueError as error:
                if "too little contrast" not in str(error):
                    raise
                rows = []
        else:
            rows = []
            for path, (box, _, _) in labels.items():
                if box:
                    with Image.open(path) as image:
                        rows.append((detail(image, box, low_light=True)[0], path, box))
            rows.sort(key=lambda row: row[0], reverse=True)
        elapsed = 1000*(perf_counter()-start)/len(paths)
        boxes = {path: box for _, path, box in rows}
        winner = rows[0][1] if rows else None
        for i, (path, (truth, decoy, blur)) in enumerate(labels.items()):
            box = boxes.get(path)
            matched = overlap(box, truth) >= .75
            yield [seed, mode, method, i, blur, int(truth is not None), int(box is not None),
                   int(matched), int(overlap(box, decoy) >= .75), int(winner == path),
                   int(winner == path and matched and blur <= .7), round(elapsed, 4)]


def recent_trials(folder):
    """Choose frame five as the action moment before generating any matches."""
    from xne.review import detours, follow, suggested

    for mode in ("move", "reverse", "turn", "hidden", "parallel", "gap", "hop"):
        for seed in range(220000, 220040):
            labels = generate(folder, seed, mode)
            paths = list(labels)
            matches = list(follow(paths, labels[paths[0]][0], low_light=True))
            chosen = suggested(matches, set(), ending_at=4)

            def sharp(i):
                truth, _, blur = labels[paths[i]]
                return truth is not None and blur <= .7

            available = any(sharp(i) for i in range(1, 5))
            correct = chosen is not None and overlap(
                matches[chosen].box, labels[paths[chosen]][0]) >= .75
            flagged = chosen is not None and (matches[chosen].after_gap or chosen in detours(matches))
            yield (seed, mode, int(sharp(4)), int(available), chosen,
                   int(correct and sharp(chosen)), int(chosen is not None and not correct), int(flagged))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true", help="use held-out patterns")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--large", action="store_true", help="6000 × 4000 RGB moving bursts")
    group.add_argument("--steady", action="store_true", help="compare short detours and switches")
    group.add_argument("--recent", action="store_true", help="check the reviewer's last four files")
    parser.add_argument("--reacquire", action="store_true", help="compare searches after a long gap")
    args = parser.parse_args()
    if args.steady and args.reacquire:
        parser.error("select one tracking comparison at a time")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    if args.recent:
        if args.reacquire or args.validation:
            parser.error("--recent uses fixed seeds and default search")
        writer.writerow(["seed", "mode", "latest", "available", "index", "keeper", "unmatched", "flagged"])
        with TemporaryDirectory() as directory:
            writer.writerows(recent_trials(Path(directory)))
        sys.exit()
    writer.writerow(["seed", "mode", "method", "index", "blur", "visible", "scored",
                     "matched", "decoy", "selected", "keeper", "ms_per_image"])
    modes = ("still", "move", "hidden", "twin", "parallel", "turn", "reverse")
    seeds = range(152000, 152040) if args.validation else range(151000, 151008)
    if args.large:
        modes = ("move",)
        seeds = range(153000, 153004) if args.validation else [151010]
    if args.steady:
        modes += ("gentle", "cross", "hop", "nearby", "same")
        seeds = range(155000, 155040) if args.validation else range(154000, 154008)
    if args.reacquire:
        modes = ("gap",) if args.large else (*modes, "gap", "copies", "replacement")
        seeds = range(214000, 214040) if args.validation else range(213000, 213008)
        if args.large:
            seeds = range(216000, 216004) if args.validation else [213010]
    with TemporaryDirectory() as directory:
        for mode in modes:
            for seed in seeds:
                writer.writerows(trial(Path(directory), seed, mode, large=args.large,
                                       steady=args.steady, reacquire=args.reacquire))
