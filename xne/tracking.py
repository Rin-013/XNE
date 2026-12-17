"""Match a user-selected detail across an ordered burst of local images."""
from math import ceil

import numpy as np
from PIL import Image, ImageFilter


def _proxy(image, box, size):
    patch = image.crop(box).convert("L").resize(size, Image.Resampling.BILINEAR)
    return np.asarray(patch.filter(ImageFilter.GaussianBlur(1.4)), dtype=float)


def _correlation(scene, template):
    """Zero-mean normalized correlation for all fully contained windows."""
    h, w = template.shape

    def sums(values):
        table = np.pad(values.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        return table[h:, w:] - table[:-h, w:] - table[h:, :-w] + table[:-h, :-w]

    # Only the valid shifts are used, so no wrapped pixels enter the result.
    a = np.fft.rfft2(scene)
    b = np.fft.rfft2(template, s=scene.shape, axes=(0, 1))
    dots = np.fft.irfft2(a*b.conj(), s=scene.shape, axes=(0, 1))
    energy = sums(scene**2) - sums(scene)**2 / template.size
    scale = np.sqrt(np.maximum(0., energy) * (template**2).sum())
    return np.divide(dots[:scale.shape[0], :scale.shape[1]], scale,
                     out=np.zeros_like(scale), where=scale > 0)


class Tracker:
    """Keep the initial appearance fixed and search near the last good match."""

    def __init__(self, image, box):
        x, y, r, b = box
        self.w, self.h = r-x, b-y
        step = max(1, ceil(max(self.w, self.h)/64))
        self.size = round(self.w/step), round(self.h/step)
        if min(self.size) < 16:
            raise ValueError("track a larger, less narrow region with distinctive detail")
        patch = _proxy(image, box, self.size)
        if patch.std() < 3:
            raise ValueError("too little contrast to track in the first frame")
        self.template = patch - patch.mean()
        self.box = box
        self.missed = 0
        self.velocity = (0., 0.)

    def locate(self, image):
        x, y, r, b = self.box
        w, h = self.size
        radius = 2 if self.missed else 1
        left, top = max(0, x-radius*self.w), max(0, y-radius*self.h)
        right = min(image.width, r+radius*self.w)
        bottom = min(image.height, b+radius*self.h)
        size = round((right-left)*w/self.w), round((bottom-top)*h/self.h)
        scene = _proxy(image, (left, top, right, bottom), size)
        scores = _correlation(scene, self.template)
        j, i = np.unravel_index(scores.argmax(), scores.shape)
        best = scores[j, i]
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
        return self.box
