"""Compare two X-T2 field hypotheses with an existing X-H1 RAF focus bracket."""
import argparse
import json
from pathlib import Path
import re
import struct

from PIL import Image

from xne.bracket import measure, sequence
from xne.burst_check import snapshot
from xne.photos import _preview, is_raf


def candidate_fields(path):
    """Read only two little-endian words inside the declared RAFData entry."""
    with path.open("rb") as stream:
        header = stream.read(108)
        if (len(header) != 108 or header[:16] != b"FUJIFILMCCD-RAW "
                or header[28:60].rstrip(b"\0 ") != b"X-H1"):
            raise ValueError("Expected X-H1 RAF files.")
        jpeg, size, offset, length = struct.unpack_from(">IIII", header, 84)
        if (offset < max(108, jpeg+size) or not 4 <= length <= 1024*1024
                or offset+length > stream.seek(0, 2)):
            raise ValueError("Invalid RAF directory range.")
        stream.seek(offset)
        block = None
        count, = struct.unpack(">I", stream.read(4))
        end = offset+length
        for _ in range(count):
            if stream.tell()+4 > end:
                raise ValueError("Truncated RAF directory.")
            tag, size = struct.unpack(">HH", stream.read(4))
            start = stream.tell()
            if start+size > end:
                raise ValueError("RAF entry outside directory.")
            if tag == 0xc000:
                if block is not None or size < 0x2552:
                    raise ValueError("Ambiguous or short RAFData entry.")
                block = start, size
            stream.seek(start+size)
        if block is None:
            raise ValueError("No RAFData entry.")
        start, size = block
        stream.seek(start+0x2550)
        distance, = struct.unpack("<H", stream.read(2))
        stream.seek(start+0x20e4)
        position, = struct.unpack("<H", stream.read(2))
        return size, distance, position


def settings(path):
    with Image.open(_preview(path), formats=("JPEG",)) as image:
        exif = image.getexif()
        version = re.fullmatch(r"Digital Camera X-H1 Ver([0-9]\.[0-9]{2})", str(exif.get(305, "")).rstrip("\0 "))
        if exif.get(272) != "X-H1" or not version:
            raise ValueError("Unknown X-H1 model or software version in preview.")
        fields = exif.get_ifd(0x8769)
        lens = fields.get(0xa434)
        focal = fields.get(0x920a)
        if not isinstance(lens, str) or not lens.strip("\0 ") or not focal:
            raise ValueError("Missing lens model or focal length.")
        return version[1], lens.strip("\0 "), focal


def trend(values):
    return {"up": sum(b > a for a, b in zip(values, values[1:])),
            "down": sum(b < a for a, b in zip(values, values[1:])),
            "same": sum(b == a for a, b in zip(values, values[1:]))}


def compare(paths, near, far):
    paths = sequence(paths)
    if not all(is_raf(p) for p in paths):
        raise ValueError("Select one original RAF focus bracket.")
    before = snapshot(paths)
    setup = settings(paths[0])
    if setup[0] < "1.10":
        raise ValueError("The reported version predates X-H1 focus bracketing.")
    if any(settings(p) != setup for p in paths[1:]):
        raise ValueError("Use a single firmware version, lens model and focal length.")
    sizes, distances, positions = zip(*(candidate_fields(p) for p in paths))
    if len(set(sizes)) != 1:
        raise ValueError("RAFData layout changed within the bracket.")
    optical = measure(paths, near, far)
    if snapshot(paths) != before:
        raise ValueError("Files changed during analysis.")
    return dict(reported_firmware=setup[0], detail_order=optical["detail_order"],
                frames=len(paths), below_xt2_range=sum(d < 256 for d in distances),
                candidate_0x2550=trend(distances), candidate_0x20e4=trend(positions),
                interpretation="Unverified field changes only. No calibrated lens position or distance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", nargs="+", type=Path)
    for name in ("--near", "--far"):
        parser.add_argument(name, type=int, nargs=4, required=True,
                            metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.frames, args.near, args.far), indent=2))
    except (OSError, ValueError, struct.error) as error:
        parser.error(str(error))
