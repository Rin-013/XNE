"""Combine a focus bracket or denoise a same-focus burst into a new PNG."""
import argparse
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

from .sharpness import edge_map


def _load(path):
    with Image.open(path, formats=("JPEG", "PNG")) as source:
        if (source.mode not in ("RGB", "L") or getattr(source, "n_frames", 1) != 1
                or "transparency" in source.info):
            raise ValueError("use single, opaque 8-bit RGB or grayscale images")
        image = ImageOps.exif_transpose(source)
        profile = source.info.get("icc_profile")
        if image.mode == "L":
            if profile:
                raise ValueError("convert profiled grayscale images to RGB first")
            image = image.convert("RGB")
        image.info.clear()
        return image, profile


def _proxy(image):
    gray = image.convert("L")
    gray.thumbnail((600, 600), Image.Resampling.LANCZOS)
    return gray.filter(ImageFilter.GaussianBlur(2))


def _matrix(size, scale, dx, dy):
    w, h = size
    return scale, 0, w * ((1 - scale) / 2 + dx), 0, scale, h * ((1 - scale) / 2 + dy)


def _register(reference, gray):
    """Estimate small changes in magnification and translation relative to frame one."""
    w, h = reference.size
    box = (w // 12, h // 12, w - w // 12, h - h // 12)
    target = reference.crop(box)

    def error(params):
        warped = gray.transform(gray.size, Image.Transform.AFFINE, _matrix(gray.size, *params),
                                Image.Resampling.BILINEAR)
        return ImageStat.Stat(ImageChops.difference(target, warped.crop(box))).mean[0]

    identity = (1., 0., 0.)
    best = identity
    initial = loss = error(best)
    if not initial:
        return identity
    for step in (4, 2, 1, 0.5, 0.25, 0.125):
        for axis, delta in ((1, step / w), (2, step / h), (0, 2 * step / max(w, h))):
            center = best
            for direction in (-1, 1):
                candidate = list(center)
                candidate[axis] += direction * delta
                if abs(candidate[axis] - identity[axis]) > 0.03:
                    continue
                score = error(candidate)
                if score < loss:
                    best, loss = tuple(candidate), score
    return best if loss < initial * 0.98 else identity


def _score(image):
    return edge_map(image).filter(ImageFilter.BoxBlur(5))


def _coarse(image):
    # Defocus usually changes fine detail more than broad brightness patterns.
    return image.convert("L").reduce(4).filter(ImageFilter.GaussianBlur(1.5))


def _stable_mask(first, image):
    import numpy as np

    # Take absolute differences before reducing so a moving texture cannot
    # cancel itself out. Check every channel for equal-brightness color motion.
    diff = ImageChops.difference(first, image).reduce(3)
    red, green, blue = diff.split()
    peak = ImageChops.lighter(red, ImageChops.lighter(green, blue))
    # Measure a quiet portion of the scene, even if much of it moved.
    local = peak.filter(ImageFilter.BoxBlur(1))
    hist = np.cumsum(local.histogram())
    quiet = np.searchsorted(hist, hist[-1] / 10)
    threshold = min(28, max(8, 1.45 * quiet))
    stable = local.point(lambda x: int(x <= threshold)).filter(ImageFilter.MinFilter(3))
    # Keep edge blocks aligned when either dimension isn't divisible by three.
    w, h = image.size
    return np.asarray(stable).repeat(3, axis=0).repeat(3, axis=1)[:h, :w]


class _BurstMean:
    """Average only regions consistent with the first frame, in exported RGB."""

    def __init__(self, first):
        import numpy as np

        self.first = first
        self.total = np.array(first, dtype=np.uint32)
        self.count = np.ones(self.total.shape[:2], dtype=np.uint32)

    def add(self, image):
        import numpy as np

        mask = _stable_mask(self.first, image)
        self.total += np.asarray(image) * mask[:, :, None]
        self.count += mask

    def result(self):
        self.total += (self.count // 2)[:, :, None]
        self.total //= self.count[:, :, None]
        return Image.fromarray(self.total.astype("uint8"))


def stack(paths, align=False, *, denoise=False, handheld=False):
    """Keep a running composite or a motion-masked mean across the burst."""
    if len(paths) < 2:
        raise ValueError("provide at least two frames")
    if handheld and (not denoise or align):
        raise ValueError("use --handheld with --denoise and without --align")
    result, profile = _load(paths[0])
    w, h = result.size
    box = overlap = (0, 0, w, h)
    reference = _proxy(result) if align else None
    if handheld:
        from .handheld import register
        reference = result.convert("L")
    if denoise:
        burst = _BurstMean(result)
    else:
        original = _coarse(result)
        best = _score(result)
    for index, path in enumerate(paths[1:], 2):
        image, current = _load(path)
        if image.size != result.size or current != profile:
            raise ValueError("use matching dimensions and color profiles")
        if handheld:
            try:
                affine, bounds = register(reference, image.convert("L"))
            except ValueError as error:
                raise ValueError(f"frame {index} — {error}") from error
            overlap = tuple(op(a, b) for op, a, b in zip((max, max, min, min), overlap, bounds))
            image = image.transform(image.size, Image.Transform.AFFINE, affine,
                                    Image.Resampling.BICUBIC)
        elif align:
            params = _register(reference, _proxy(image))
            if params != (1., 0., 0.):
                affine = _matrix(image.size, *params)
                scale, _, x, _, _, y = affine
                image = image.transform(image.size, Image.Transform.AFFINE, affine,
                                        Image.Resampling.BICUBIC)
                # Keep black transform borders out of the local contrast windows.
                left, top, right, bottom = overlap
                overlap = (max(left, math.ceil(-x / scale) + 8),
                           max(top, math.ceil(-y / scale) + 8),
                           min(right, math.floor((w - x) / scale) - 8),
                           min(bottom, math.floor((h - y) / scale) - 8))
                if overlap[0] >= overlap[2] or overlap[1] >= overlap[3]:
                    raise ValueError("no usable overlap after alignment")
        if denoise:
            burst.add(image)
            continue
        score = _score(image)
        mask = ImageChops.subtract(score, best).point(lambda x: 255 if x else 0)
        changed = ImageChops.difference(original, _coarse(image)).point(lambda x: 255 if x > 28 else 0)
        if changed.getbbox():
            changed = changed.filter(ImageFilter.MaxFilter(5)).resize(image.size, Image.Resampling.BILINEAR)
            mask = ImageChops.subtract(mask, changed)
        best.paste(score, mask=mask)
        result.paste(image, mask=mask.filter(ImageFilter.GaussianBlur(2)))
    if denoise:
        result = burst.result()
    if overlap != box:
        result = result.crop(overlap)
    if profile:
        result.info["icc_profile"] = profile
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path, nargs="+")
    parser.add_argument("--denoise", action="store_true", help="average a fixed-focus burst instead of focus stacking")
    parser.add_argument("--align", action="store_true", help="estimate small shifts and scale, crop to overlap")
    parser.add_argument("--handheld", action="store_true",
                        help="with --denoise, check shifts, roll and scale before merging")
    parser.add_argument("-o", "--output", type=Path, required=True, help="new PNG file")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("output must be a new .png file")
    try:
        image = stack(args.frames, args.align, denoise=args.denoise, handheld=args.handheld)
        with args.output.open("xb") as output:
            image.save(output, format="PNG")
    except ImportError:
        parser.error("--denoise requires NumPy")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Combined {len(args.frames)} frames into {image.width} × {image.height} pixels at {args.output}")


if __name__ == "__main__":
    main()
