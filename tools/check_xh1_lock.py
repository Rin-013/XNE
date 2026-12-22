"""Compare guest AF indicators with the virtual grating on the same 720x480 frames."""
import argparse
import hashlib
import math
from pathlib import Path


# Green border mask from the visually checked sweep frame 145. The moving
# background affects the antialiased dot edge, so check only its solid centre.
BOX = "f03a2443f936326780e017126aed61bf7cb0fb98c803397dfae0faacf57d69b0"


def green_mask(image, rect):
    pixels = iter(image.crop(rect).convert("RGB").tobytes())
    return bytes(g > r + 50 and g > b + 50 for r, g, b in zip(pixels, pixels, pixels))


def frame_contrast(folder, rect):
    from PIL import Image, ImageStat

    frames = sorted(folder.glob("bank0-??????.png"))
    if len(frames) < 154:
        raise ValueError("Expected a full late X-H1 replay")
    values = {}
    hits = {}
    for path in frames[110:]:
        with Image.open(path) as image:
            if image.size != (720, 480):
                raise ValueError("Unexpected X-H1 frame size")
            index = int(path.stem[-6:])
            patch = image.crop(rect).convert("L")
            values[index] = round(ImageStat.Stat(patch).stddev[0], 2)
            if (hashlib.sha256(green_mask(image, (320, 200, 400, 280))).hexdigest() == BOX
                    and all(green_mask(image, (96, 417, 104, 425)))):
                hits[index] = values[index]
    return values, hits


def indicated_contrast(folder):
    return frame_contrast(folder, (216, 164, 296, 196))[1]


def scan_contrast(folder):
    """Measure image detail inside the box independently of the guest statistics."""
    values, hits = frame_contrast(folder, (328, 216, 392, 264))
    peak = max(values.values())
    held = min(hits.values()) if hits else None
    return len(hits), peak, held, values[max(values)]


def ideal_grating():
    """Unblurred 64x48 center crop at neutral chroma, after integer Y to RGB conversion."""
    luma = [round(126 + 96 * math.cos(math.tau * x / 8)) for x in range(8)]
    return bytes((298 * (y - 16) + 128) >> 8 for y in luma) * (8 * 48)


def check_peak(folder):
    """Require sustained guest lock and exact zero-blur pixels through the last frame."""
    from PIL import Image

    _, hits = frame_contrast(folder, (328, 216, 392, 264))
    if len(hits) < 2 or len(hits) != max(hits) - min(hits) + 1:
        raise ValueError("Expected consecutive green frames")
    last = max(int(p.stem[-6:]) for p in folder.glob("bank0-??????.png"))
    expected = ideal_grating()
    frames = [folder / f"bank0-{i:06d}.png" for i in range(min(hits), last + 1)]
    for path in [*frames, folder / "latest-bank0.png"]:
        with Image.open(path) as image:
            if image.crop((328, 216, 392, 264)).convert("L").tobytes() != expected:
                raise ValueError(f"{path.name} differs from the unblurred grating")
    return len(hits), last - min(hits) + 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="+")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--check-peak", action="store_true",
                        help="require the unblurred central grating from green through the last frame")
    checks.add_argument("--check-false-lock", action="store_true",
                        help="require the known 1c0 sweep failure in each supplied folder")
    args = parser.parse_args()
    for folder in args.folder:
        if args.check_peak:
            try:
                green, held = check_peak(folder)
            except (OSError, ValueError) as error:
                parser.error(f"{folder.name}: {error}")
            print(folder.name, "green frames", green, "frames at ideal rendered focus", held)
            continue
        hits = indicated_contrast(folder)
        print(folder.name, "green indicator frames and crop contrast", hits)
        if args.check_false_lock and hits != dict.fromkeys(range(142, 154), 0.0):
            parser.error("Expected the known green indication on a blurred target")
