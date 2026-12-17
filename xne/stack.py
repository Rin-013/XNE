"""Combine sharp regions from a stationary focus bracket into a new PNG."""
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


def stack(paths, align=False):
    """Keep one running composite and a per-pixel best score across the bracket."""
    if len(paths) < 2:
        raise ValueError("provide at least two focus bracket frames")
    result, profile = _load(paths[0])
    w, h = result.size
    box = overlap = (0, 0, w, h)
    reference = _proxy(result) if align else None
    original = _coarse(result)
    best = _score(result)
    for path in paths[1:]:
        image, current = _load(path)
        if image.size != result.size or current != profile:
            raise ValueError("use matching dimensions and color profiles")
        if align:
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
        score = _score(image)
        mask = ImageChops.subtract(score, best).point(lambda x: 255 if x else 0)
        changed = ImageChops.difference(original, _coarse(image)).point(lambda x: 255 if x > 28 else 0)
        if changed.getbbox():
            changed = changed.filter(ImageFilter.MaxFilter(5)).resize(image.size, Image.Resampling.BILINEAR)
            mask = ImageChops.subtract(mask, changed)
        best.paste(score, mask=mask)
        result.paste(image, mask=mask.filter(ImageFilter.GaussianBlur(2)))
    if overlap != box:
        result = result.crop(overlap)
    if profile:
        result.info["icc_profile"] = profile
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path, nargs="+")
    parser.add_argument("--align", action="store_true", help="estimate small shifts and scale, crop to overlap")
    parser.add_argument("-o", "--output", type=Path, required=True, help="new PNG file")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("output must be a new .png file")
    try:
        image = stack(args.frames, args.align)
        with args.output.open("xb") as output:
            image.save(output, format="PNG")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Combined {len(args.frames)} frames into {image.width} × {image.height} pixels at {args.output}")


if __name__ == "__main__":
    main()
