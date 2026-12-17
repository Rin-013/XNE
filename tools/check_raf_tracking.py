"""Check crop translations or focus metadata on two public X-H1 samples."""
import argparse
import hashlib
import json
from math import dist
from pathlib import Path
from statistics import mean
import struct

from PIL import Image

from xne.photos import _preview, read_frame, review_frame
from xne.tracking import Tracker


def focus_fields(path):
    """Check two sibling-model hypotheses on the hash-verified public files only."""
    preview, point = review_frame(path)
    with Image.open(_preview(path)) as source:
        exif = source.getexif().get_ifd(0x8769)
        present = 0x9206 in exif
        distance_range = exif.get(0xa40c)
    with path.open("rb") as stream:
        stream.seek(92)
        offset, length = struct.unpack(">II", stream.read(8))
        stream.seek(offset)
        directory = stream.read(length)
    count, = struct.unpack_from(">I", directory)
    pos = 4
    for _ in range(count):
        tag, size = struct.unpack_from(">HH", directory, pos)
        pos += 4
        if tag == 0xc000:
            block = directory[pos:pos+size]
            candidate, = struct.unpack_from("<H", block, 0x2550)
            position, = struct.unpack_from("<H", block, 0x20e4)
            print(path.stem, "preview", preview.size, "FocusPixel", point,
                  "SubjectDistance present", present, "SubjectDistanceRange", distance_range,
                  "RAFData bytes", size, "X-T2 candidate at 0x2550", candidate)
            return position
        pos += size
    raise ValueError("Missing RAFData in public sample")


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
    parser.add_argument("--focus", action="store_true", help="check reported focus fields only")
    args = parser.parse_args()
    positions = []
    evidence = Path(__file__).resolve().parents[1]/"evidence"/"hardware.json"
    samples = json.loads(evidence.read_text())["public_raf_previews"]["samples"]
    for sample in samples:
        name = sample["source"].split("getfile.php/")[1].split("/")[0]
        path = args.folder/f"{name}.RAF"
        with path.open("rb") as source:
            digest = hashlib.sha256()
            for block in iter(lambda: source.read(1024*1024), b""):
                digest.update(block)
        if digest.hexdigest() != sample["sha256"]:
            parser.error(f"Expected the public sample {name}")
        if args.focus:
            positions.append(focus_fields(path))
            continue
        preview = read_frame(path)
        print(name, "off grid")
        compare(preview, [(2, 6), (-3, -7), (7, -1), (-8, 3)])
        print(name, "controls")
        compare(preview, [(0, 0), (5, -5)])
    if args.focus:
        print("X-T2 candidate at 0x20e4 differs across samples", len(set(positions)) > 1)
