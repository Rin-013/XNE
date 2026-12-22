"""Reproduce automatic picks on the labeled, generated gap and motion fixtures."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .check_tracking import generate
from xne.burst_check import Label, compare


def report(folder, output, *, returns=False, rotate=False):
    counts = defaultdict(Counter)
    modes = ("still", "move", "hidden", "twin", "parallel", "turn", "reverse",
             "gap", "copies", "replacement")
    for size, scenes, seeds in (("small", modes, range(214000, 214040)),
                                ("large", ("gap",), range(216000, 216004))):
        for mode in scenes:
            for seed in seeds:
                images = generate(folder, seed, mode, large=size == "large")
                labels = [Label("sharp" if blur <= .7 else "soft", box) if box else Label("absent")
                          for box, _, blur in images.values()]
                steps = compare(images, labels, low_light=True, rotate=rotate)
                try:
                    while True:
                        next(steps)
                except StopIteration as done:
                    result = done.value
                for method, scores in result["methods"].items():
                    row = counts[size, mode, method]
                    row["bursts"] += 1
                    if returns:
                        for event in scores["returns"]:
                            row["returns"] += 1
                            row[event["result"]] += 1
                            row["with_absent_hits"] += event["false_matches"] > 0
                            row["clean"] += event["clean"]
                        continue
                    row["visible"] += result["visible_after_first"]
                    row["absent"] += result["labels"][1:].count("absent")
                    row["first_picked"] += scores["pick"] == 1
                    row["picked_"+scores["outcome"]] += 1
                    for key in ("matched", "missed", "off_target", "false_matches"):
                        row[key] += scores[key]

    fields = ("bursts", "visible", "matched", "missed", "off_target", "absent", "false_matches",
              "first_picked", "picked_sharp", "picked_soft", "picked_off_target", "picked_false_match")
    if returns:
        fields = ("bursts", "returns", "matched", "missed", "off_target", "with_absent_hits", "clean")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["size", "mode", "method", *fields])
    for key, row in sorted(counts.items()):
        writer.writerow([*key, *(row[name] for name in fields)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--returns", action="store_true", help="score first matches after a labeled absence")
    parser.add_argument("--rotate", action="store_true", help="include the rotated template searches")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        report(Path(temp), sys.stdout, returns=args.returns, rotate=args.rotate)
