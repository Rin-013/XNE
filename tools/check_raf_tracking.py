"""Measure known crop translations on local copies of two public X-H1 samples."""
import argparse
import hashlib
import json
from math import dist
from pathlib import Path
from statistics import mean

from xne.photos import read_frame
from xne.tracking import Tracker


def compare(image, shifts):
    # Moving the crop origin by -dx, -dy shifts the same texture by dx, dy.
    def view(dx, dy):
        return image.crop((16-dx, 16-dy, image.width-16-dx, image.height-16-dy))

    anchor = view(0, 0)
    errors = []
    for dx, dy in shifts:
        moved = view(dx, dy)
        for x in (80, 440, 800, 1160, 1520):
            for y in (120, 480, 840):
                tracker = Tracker(anchor, (x, y, x+320, y+320))
                crop = tracker.locate(moved)
                if crop is not None:
                    errors.append([dist(box[:2], (x+dx, y+dy)) for box in (tracker.box, crop)])
    print(f"{len(errors)}/{15*len(shifts)} matched")
    for name, values in zip(("grid", "refined"), zip(*errors)):
        print(f"{name} mean {mean(values):.3f} max {max(values):.3f} px")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory with 2537.RAF and 2538.RAF")
    folder = parser.parse_args().folder
    evidence = Path(__file__).resolve().parents[1]/"evidence"/"hardware.json"
    samples = json.loads(evidence.read_text())["public_raf_previews"]["samples"]
    for sample in samples:
        name = sample["source"].split("getfile.php/")[1].split("/")[0]
        path = folder/f"{name}.RAF"
        with path.open("rb") as source:
            digest = hashlib.sha256()
            for block in iter(lambda: source.read(1024*1024), b""):
                digest.update(block)
        if digest.hexdigest() != sample["sha256"]:
            parser.error(f"Expected the public sample {name}")
        preview = read_frame(path)
        print(name, "off grid")
        compare(preview, [(2, 6), (-3, -7), (7, -1), (-8, 3)])
        print(name, "controls")
        compare(preview, [(0, 0), (5, -5)])
