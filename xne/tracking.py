"""Match a user-selected detail across an ordered burst of local images."""
from math import ceil

import numpy as np
from PIL import Image, ImageFilter


def _proxy(image, box, size):
    patch = image.crop(box).convert("L").resize(size, Image.Resampling.BILINEAR)
    return np.asarray(patch.filter(ImageFilter.GaussianBlur(1.4)), dtype=float)


def _correlation(scene, template, rotations=()):
    """Zero-mean normalized correlation for all fully contained windows."""
    h, w = template.shape

    def sums(values):
        table = np.pad(values.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        return table[h:, w:] - table[:-h, w:] - table[h:, :-w] + table[:-h, :-w]

    # Only the valid shifts are used, so no wrapped pixels enter the result.
    a = np.fft.rfft2(scene)
    energy = np.maximum(0., sums(scene**2) - sums(scene)**2 / template.size)

    def scores(patch):
        b = np.fft.rfft2(patch, s=scene.shape, axes=(0, 1))
        dots = np.fft.irfft2(a*b.conj(), s=scene.shape, axes=(0, 1))
        scale = np.sqrt(energy * (patch**2).sum())
        return np.divide(dots[:scale.shape[0], :scale.shape[1]], scale,
                         out=np.zeros_like(scale), where=scale > 0)

    result = scores(template)
    # Competing positions must clear the margin across all orientations.
    # Require stronger evidence for a rotated match.
    for patch in rotations:
        np.maximum(result, scores(patch) - .05, out=result)
    return result


def _peak_offset(line, index):
    """Interpolate a strict interior maximum between adjacent search samples."""
    if index == 0 or index == len(line)-1:
        return 0.
    left, center, right = line[index-1:index+2]
    if center <= max(left, right):
        return 0.
    return .5*(right-left)/((center-left)+(center-right))


class Tracker:
    """Keep the initial appearance fixed and search near the last good match."""

    def __init__(self, image, box, *, reacquire=False, rotate=False):
        x, y, r, b = box
        self.w, self.h = r-x, b-y
        step = max(1, ceil(max(self.w, self.h)/64))
        # Only refine when grid rounding can exceed one source pixel.
        self.refine = step > 2
        self.size = round(self.w/step), round(self.h/step)
        if min(self.size) < 16:
            raise ValueError("track a larger, less narrow region with distinctive detail")
        patch = _proxy(image, box, self.size)
        if patch.std() < 3:
            raise ValueError("too little contrast to track in the first frame")
        self.template = patch - patch.mean()
        self.rotations = []
        if rotate:
            # Zero fill on the centered template represents its mean intensity.
            anchor = Image.fromarray(self.template.astype("float32"))
            for angle in (-24, -12, 12, 24):
                turned = np.asarray(anchor.rotate(angle, Image.Resampling.BILINEAR), dtype=float)
                self.rotations.append(turned-turned.mean())
        self.box = box
        self.reacquire = reacquire
        self.missed = 0
        self.velocity = (0., 0.)

    def locate(self, image):
        x, y, r, b = self.box
        w, h = self.size
        # Search once across the whole area so distant look-alikes compete
        # with nearby matches. A successful match restores the normal radius.
        radius = min(4 if self.reacquire else 2, self.missed+1)
        left, top = max(0, x-radius*self.w), max(0, y-radius*self.h)
        right = min(image.width, r+radius*self.w)
        bottom = min(image.height, b+radius*self.h)
        size = round((right-left)*w/self.w), round((bottom-top)*h/self.h)
        scene = _proxy(image, (left, top, right, bottom), size)
        scores = _correlation(scene, self.template, self.rotations)
        j, i = np.unravel_index(scores.argmax(), scores.shape)
        best = scores[j, i]
        if self.refine:
            sx = _peak_offset(scores[j], i)
            sy = _peak_offset(scores[:, i], j)
        # Ignore the shoulders of this peak when checking for a competing match.
        scores[max(0, j-h//3):j+h//3+1, max(0, i-w//3):i+w//3+1] = -1
        new_x = min(image.width-self.w, left + round(i*(right-left)/size[0]))
        new_y = min(image.height-self.h, top + round(j*(bottom-top)/size[1]))
        # Briefly abstain on abrupt reversals instead of immediately switching
        # to a similar detail. Drop the motion prior after two misses.
        dx = (new_x-x)/((self.missed+1)*self.w)
        dy = (new_y-y)/((self.missed+1)*self.h)
        vx, vy = self.velocity
        reversal = dx*vx+dy*vy < 0 and (dx-vx)**2+(dy-vy)**2 > .6**2
        if best < .65 or best - scores.max() < .08 or (self.missed < 2 and reversal):
            self.missed += 1
            return None
        self.velocity = (dx, dy)
        self.box = new_x, new_y, new_x+self.w, new_y+self.h
        self.missed = 0
        if not self.refine:
            return self.box
        # Refine only the displayed and scored crop. Keep the search history
        # and reversal tests on the same grid as the competing peaks.
        px = min(image.width-self.w, left + round((i+sx)*(right-left)/size[0]))
        py = min(image.height-self.h, top + round((j+sy)*(bottom-top)/size[1]))
        return px, py, px+self.w, py+self.h


def excursions(boxes):
    """Flag short departures from a smooth path in a completed, evenly spaced burst."""
    if not boxes:
        return set()
    x, y, r, b = boxes[0]
    # Use box widths and heights as the two components of each displacement.
    positions = [None if p is None else complex((p[0]-x)/(r-x), (p[1]-y)/(b-y))
                 for p in boxes]
    suspect = set()
    # Two observations on either side establish the incoming and outgoing motion.
    for start in range(2, len(positions)-2):
        for end in range(start+1, min(start+4, len(positions)-1)):
            if None in positions[start-2:end+2]:
                break
            left, right = positions[start-1], positions[end]
            velocity = (right-left)/(end-start+1)
            incoming = left-positions[start-2]
            outgoing = positions[end+1]-right
            if max(abs(incoming-velocity), abs(outgoing-velocity), abs(incoming-outgoing)) > .35:
                continue
            # A smooth bend can also deviate from a straight line. Require
            # changes of velocity at both boundaries of the suspected switch.
            enter = positions[start]-left
            leave = right-positions[end-1]
            if min(abs(enter-incoming), abs(leave-outgoing)) < .12:
                continue
            # Require the whole interval to lie on the same side of the path.
            offsets = [positions[i]-left-velocity*(i-start+1) for i in range(start, end)]
            direction = sum(offsets)
            if all((z*direction.conjugate()).real > .2*abs(direction) for z in offsets):
                suspect.update(range(start, end))
                break
    return suspect
