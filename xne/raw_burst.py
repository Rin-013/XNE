"""Develop an X-H1 RAF or denoise one handheld RAW burst locally on macOS."""
import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .burst_check import snapshot
from .handheld import register
from .photos import _preview
from .stack import _stable_mask


def _capture(path):
    with Image.open(_preview(path), formats=("JPEG",)) as image:
        fields = image.getexif().get_ifd(0x8769)
        # Exposure time, aperture, ISO and focal length from the camera preview.
        return tuple(fields.get(tag) for tag in (33434, 33437, 34855, 37386))


def _pixels(path, *, writable=False):
    """Map only fresh develop.swift output. Pillow's RGBA view loses the low byte."""
    with Image.open(path, formats=("TIFF",)) as image, path.open("rb") as stream:
        w, h = image.size
        tags = image.tag_v2
        profile = image.info.get("icc_profile")
        expected = {258: (16,)*4, 259: 1, 262: 2, 274: 1, 277: 4,
                    284: 1, 338: (1,), 339: (1,)*4}
        if (image.n_frames != 1 or not profile or sorted((w, h)) != [4000, 6000]
                or any(tags.get(k) != v for k, v in expected.items())):
            raise ValueError("expected a full-size native RGBA16 TIFF")
        rows = tags.get(278, 0)
        if (rows <= 0 or tags.get(273) != tuple(8+y*w*8 for y in range(0, h, rows))
                or tags.get(279) != tuple(min(rows, h-y)*w*8 for y in range(0, h, rows))
                or path.stat().st_size < 8+w*h*8):
            raise ValueError("unexpected native TIFF strip layout")
        dtype = ">u2" if stream.read(2) == b"MM" else "<u2"
    pixels = np.memmap(path, dtype, "r+" if writable else "r", offset=8, shape=(h, w, 4))
    if not np.all(pixels[:, :, 3] == 65535):
        raise ValueError("expected opaque native TIFF pixels")
    return pixels, profile


# Display P3 uses the sRGB transfer curve. Average in linear display light.
_values = np.arange(65536, dtype=np.float32)/65535
_LINEAR = np.where(_values <= .04045, _values/12.92, ((_values+.055)/1.055)**2.4)


def _encode(light):
    signal = np.where(light <= .0031308, light*12.92, 1.055*light**(1/2.4)-.055)
    return np.rint(signal*65535).astype(np.uint16)


def _proxy(pixels):
    return Image.fromarray((pixels[:, :, :3] >> 8).astype(np.uint8))


class _Merge:
    def __init__(self, first):
        self.reference = _proxy(first)
        self.total = _LINEAR[first[:, :, :3]]
        self.count = np.ones(first.shape[:2], dtype=np.uint8)

    def add(self, pixels):
        image = _proxy(pixels)
        affine, (l, t, r, b) = register(self.reference.convert("L"), image.convert("L"))
        warp = (image.size, Image.Transform.AFFINE, affine, Image.Resampling.BICUBIC)
        mask = _stable_mask(self.reference, image.transform(*warp))
        mask[:t] = mask[b:] = 0
        mask[:, :l] = mask[:, r:] = 0
        if not mask.any():
            raise ValueError("no stable regions to average")
        self.count += mask
        # Transform each linear channel as float32, never the 8-bit proxy.
        for c in range(3):
            channel = Image.fromarray(_LINEAR[pixels[:, :, c]])
            aligned = np.asarray(channel.transform(*warp))
            self.total[:, :, c] += np.clip(aligned, 0, 1)*mask

    def finish(self, first):
        # Keep the reference exactly where no other frame was accepted.
        for y in range(0, len(first), 128):
            tile = slice(y, y+128)
            n = self.count[tile, :, None]
            rgb = _encode(self.total[tile]/n)
            np.copyto(first[tile, :, :3], rgb, where=n > 1)
        return np.mean(self.count > 1)


def denoise(paths, output, ev=0., *, highlights=False, original=None):
    if not 2 <= len(paths) <= 8:
        raise ValueError("choose two to eight X-H1 RAF files")
    return _export(paths, output, ev, highlights, original)


def develop(path, output, ev=0., *, highlights=False, original=None):
    """Render one full frame with the same source and output guards as a burst."""
    _export([path], output, ev, highlights, original)


def _proof(pixels, profile):
    """Count full-scale TIFF pixels before reducing the display copy to sRGB."""
    from io import BytesIO
    from PIL import ImageCms

    h, w = pixels.shape[:2]
    small = np.empty((h//4, w//4, 3), dtype=np.uint8)
    mask = np.empty(small.shape[:2], dtype=np.uint8)
    count = 0
    for y in range(0, h, 128):
        rows = slice(y//4, y//4+32)
        tile = pixels[y:y+128]
        # Ignore opaque alpha. A pixel hitting several limits counts once.
        clipped = tile[:, :, 0] == 65535
        for c in (1, 2):
            clipped |= tile[:, :, c] == 65535
        count += np.count_nonzero(clipped)
        mask[rows] = 255*clipped.reshape(-1, 4, w//4, 4).any(axis=(1, 3))
        # Average 4x4 blocks before rounding to the 8-bit display copy.
        vertical = tile[::4].astype(np.uint32)
        for offset in (1, 2, 3):
            vertical += tile[offset::4]
        total = vertical[:, ::4]+vertical[:, 1::4]+vertical[:, 2::4]+vertical[:, 3::4]
        small[rows] = (total[:, :, :3]+8*257)//(16*257)
    try:
        rgb = ImageCms.profileToProfile(Image.fromarray(small), BytesIO(profile),
                                        ImageCms.createProfile("sRGB"))
    except ImageCms.PyCMSError as error:
        raise ValueError("Cannot convert the TIFF color profile for preview.") from error
    return rgb, Image.fromarray(mask), int(count), w*h


def preview(path, ev=0., *, highlights=False, original=None):
    """Use the export path for one frame and retain only a small display copy."""
    with TemporaryDirectory() as tmp:
        result = Path(tmp)/"preview.tif"
        develop(path, result, ev, highlights=highlights, original=original)
        return _proof(*_pixels(result))


def _export(paths, output, ev, highlights, original):
    if any(p.suffix.lower() != ".raf" for p in paths):
        raise ValueError("choose X-H1 RAF files")
    if output.suffix.lower() not in (".tif", ".tiff") or output.exists():
        raise ValueError("choose a new .tif or .tiff filename")
    if not -5 <= ev <= 5:
        raise ValueError("exposure adjustment must be between -5 and 5 stops")
    before = snapshot(paths)
    if original is not None and before != original:
        raise ValueError("a source file changed, reopen the photos")
    if len({s[:2] for s in before}) != len(paths):
        raise ValueError("each frame must be a separate file")
    if len(paths) > 1:
        settings = _capture(paths[0])
        if None in settings or any(_capture(p) != settings for p in paths[1:]):
            raise ValueError("use matching shutter speed, aperture, ISO and focal length")
    options = [str(ev)]
    if highlights:
        options.append("--highlights")
    with TemporaryDirectory(dir=output.parent) as tmp:
        tool = Path(tmp)/"develop"
        source = Path(__file__).resolve().parents[1]/"tools/develop.swift"
        try:
            subprocess.run(["swiftc", "-O", str(source), "-o", tool], check=True)
        except (FileNotFoundError, subprocess.CalledProcessError) as error:
            raise ValueError("RAW development requires Swift and Core Image on macOS") from error
        result = Path(tmp)/"reference.tif"
        for i, path in enumerate(paths, 1):
            frame = result if i == 1 else Path(tmp)/"next.tif"
            run = subprocess.run([tool, path, frame, *options], capture_output=True)
            if run.returncode:
                reason = run.stderr.decode(errors="replace").strip()
                raise ValueError(f"frame {i} — {reason if reason.startswith('XNE:') else 'RAW decode failed'}")
            if len(paths) == 1:
                # Swift verified the TIFF. No pixel mapping or merge required.
                break
            if i == 1:
                first, profile = _pixels(result, writable=True)
                merge = _Merge(first)
                continue
            pixels, current = _pixels(frame)
            if pixels.shape != first.shape or current != profile:
                raise ValueError("use matching dimensions and color profiles")
            try:
                merge.add(pixels)
            except ValueError as error:
                raise ValueError(f"frame {i} — {error}") from error
            del pixels
            frame.unlink()
        fraction = None
        if len(paths) > 1:
            fraction = merge.finish(first)
            first.flush()
        if snapshot(paths) != before:
            raise ValueError("a source file changed during development")
        # Publish the completed TIFF atomically without replacing an existing file.
        os.link(result, output)
        return fraction


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path, nargs="+", help="put the sharp reference first")
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--ev", type=float, default=0., help="apply the same exposure adjustment to all frames")
    parser.add_argument("--highlights", action="store_true", help="compress bright tones before merging")
    args = parser.parse_args()
    try:
        fraction = denoise(args.frames, args.output, args.ev, highlights=args.highlights)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Saved 16-bit Display P3 TIFF. Multiple frames contributed to {fraction:.1%} of pixels.")


if __name__ == "__main__":
    main()
