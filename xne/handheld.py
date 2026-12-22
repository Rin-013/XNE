"""Estimate a small translation, roll and uniform scale between handheld frames."""
import math

import numpy as np
from PIL import Image

from .tracking import _correlation, _peak_offset


def _affine(factor, origin):
    # Complex multiplication combines a rotation and a uniform scale.
    return factor.real, -factor.imag, origin.real, factor.imag, factor.real, origin.imag


def _matches(first, other, factor, origin, grid, radius):
    """Measure offsets on a grid after applying the current transform locally."""
    w, h = first.size
    half = min(160 if grid == 1 else 48, min(w, h)//12)
    edge = half + radius
    src, dst = [], []

    def centers(length):
        if grid == 1:
            return (length//2,)
        if grid == 6:  # Validate halfway between the seven fitting positions.
            return np.linspace(edge, length-edge, 13, dtype=int)[1::2]
        return np.linspace(edge, length-edge, grid, dtype=int)

    for y in centers(h):
        for x in centers(w):
            z = complex(x, y)
            corner = origin + factor*(z-complex(edge, edge))
            patch = np.asarray(first.crop((x-half, y-half, x+half, y+half)), float)
            if patch.std() < 5:
                continue
            area = other.transform((2*edge, 2*edge), Image.Transform.AFFINE,
                                   _affine(factor, corner), Image.Resampling.BILINEAR)
            scores = _correlation(np.asarray(area, float), patch-patch.mean())
            j, i = np.unravel_index(scores.argmax(), scores.shape)
            best = scores[j, i]
            if best < .75 or min(i, j) == 0 or max(i, j) == 2*radius:
                continue
            shift = complex(i-radius, j-radius)
            # A perfect correlation is already at the maximum. Unequal
            # neighbors can otherwise pull an exact match off its pixel.
            if best < 1-1e-12:
                shift += complex(_peak_offset(scores[j], i), _peak_offset(scores[:, i], j))
            # Discard distant competing peaks, including periodic textures.
            gap = min(half//3, radius//2)
            scores[max(j-gap, 0):j+gap+1, max(i-gap, 0):i+gap+1] = -1
            if best-scores.max() < .04:
                continue
            src.append(z)
            dst.append(origin+factor*(z+shift))
    return np.asarray(src, complex), np.asarray(dst, complex)


def _fit(src, dst, size):
    """Fit the largest group of agreeing patches, then refine by least squares."""
    if len(src) < 6:
        raise ValueError("too few distinctive patches for handheld alignment")
    i, j = np.triu_indices(len(src), 1)
    factors = (dst[i]-dst[j])/(src[i]-src[j])
    origins = dst[i]-factors*src[i]
    errors = np.abs(factors[:, None]*src + origins[:, None]-dst)
    inliers = errors < 1.5
    keep = inliers[inliers.sum(axis=1).argmax()]
    u, v = src[keep], dst[keep]
    if (len(u) < max(6, .7*len(src)) or np.ptp(u.real) < .4*size[0]
            or np.ptp(u.imag) < .4*size[1]):
        raise ValueError("handheld matches do not agree across the frame")
    centered = u-u.mean()
    factor = np.vdot(centered, v-v.mean()) / np.vdot(centered, centered).real
    return factor, v.mean()-factor*u.mean()


def register(first, other):
    """Return a Pillow output-to-input transform and conservative overlap."""
    w, h = first.size
    step = math.ceil(max(w, h)/800)
    if min(w, h) < 300*step:
        raise ValueError("handheld alignment needs a larger, less narrow frame")
    a, b = first.reduce(step), other.reduce(step)
    factor, origin = _fit(*_matches(a, b, 1, 0, 7, 36), a.size)
    # Average sensor noise and keep a useful patch size on large JPEGs.
    fine = math.ceil(max(w, h)/2000)
    a, b = first.reduce(fine), other.reduce(fine)
    factor, origin = _fit(*_matches(a, b, factor, origin*step/fine, 7, 12), a.size)
    # Check additional positions in original pixel units before allowing a merge.
    src, dst = _matches(a, b, factor, origin, 6, 12)
    if len(src) < 6 or np.mean(np.abs(factor*src+origin-dst)*fine <= 1.5) < .8:
        raise ValueError("handheld alignment left inconsistent detail")
    origin *= fine
    # A moving subject can disagree with an otherwise stationary background.
    src, dst = _matches(first, other, factor, origin, 1, 12)
    if not len(src) or abs(factor*src[0]+origin-dst[0]) > 1.5:
        raise ValueError("could not confirm handheld alignment at the center")
    shifts = [(factor-1)*z+origin for z in (0, w, h*1j, complex(w, h))]
    dx = math.ceil(max(abs(z.real) for z in shifts)) + 8
    dy = math.ceil(max(abs(z.imag) for z in shifts)) + 8
    if dx > .15*w or dy > .15*h or abs(abs(factor)-1) > .03:
        raise ValueError("too much movement for handheld alignment")
    return _affine(factor, origin), (dx, dy, w-dx, h-dy)
