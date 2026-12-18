"""Exercise the same synthetic paired views on a host or an ARM test runner."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAIR = 2*48*64


def impulse(top, bottom, level=16):
    pair = bytearray(PAIR)
    for row, lag in ((5, top), (29, bottom)):
        a = row*64+24
        pair[a] = pair[PAIR//2+a+lag] = level
    return pair


def boundary(a, b, noise):
    # Opposite signs cancel the column mean. The right-hand power
    # is proportional to a*a + b*b + sum(x*x for x in noise).
    pair = bytearray([128])*PAIR
    for base in (0, 24):
        for row, sign in ((base, 1), (base+4, -1)):
            pair[row*64+20] += sign*16
            pair[(row+48)*64+20] += sign*a
            pair[(row+48)*64+26] += sign*b
        for j, x in enumerate(noise):
            pair[(48+base+2*j)*64+40] += x
            pair[(49+base+2*j)*64+40] -= x
    return pair


def vectors():
    yield impulse(1, 1), 0, 0, 103
    yield bytes(PAIR), 0, 0, None
    for lag, expected in ((-8, None), (-7, -724), (-1, -103), (0, 0), (7, 724), (8, None)):
        yield impulse(lag, lag), 0, 0, expected
    yield impulse(1, -1), 0, 0, None
    yield impulse(1, 1, 1), 0, 0, 103
    yield impulse(1, 1, 1)+bytes(PAIR), 0, 0, None
    yield impulse(-1, -1)*2, 1, 0, -103
    yield impulse(1, 1)*6, 1, 1, 103
    # Repeated stripes maximize the sum of squares but have ambiguous peaks.
    stripes = bytes([0]*4+[255]*4)*8
    yield (stripes*12+stripes[::-1]*12)*24, 0, 0, None
    # Inclusive peak of 11/20 and gap of (15-12)/25, then just below each.
    yield boundary(11, 0, [15, 7, 2, 1]), 0, 0, 0
    yield boundary(11, 0, [15, 7, 2, 2]), 0, 0, None
    yield boundary(15, 12, [16]), 0, 0, 0
    yield boundary(15, 12, [17]), 0, 0, None


def noisy_vectors():
    import numpy as np
    from tools.check_xh1_pursuit import DISC, digitize, estimate, generated, render

    seed, textures = next(generated(360005))
    # The two-frame case is close to a half-unit rounding boundary.
    # Only the weak six-frame retry recovers the lower contrast texture.
    for image, gain, n in ((textures[0], 1., 2), (textures[1], .125, 6)):
        ref = render(np.asarray(image, float), [-32], scale=DISC)
        views = [digitize(ref, seed+100, i, gain) for i in range(n)]
        for weak in (0, 1):
            error = estimate(views[0], DISC, refine=True, center=True, pool=True,
                             sensitive=weak, history=views[1:])
            yield b"".join(v.tobytes() for v in views), 1, weak, error


def write_cases(folder, cases):
    with (folder / "phase_cases.h").open("w") as out:
        print("static const struct sample cases[] = {", file=out)
        for data, pool, weak, value in cases:
            expected = "REJECT" if value is None else value
            print(f"{{{len(data)}, {pool}, {weak}, {expected}, (const uint8_t[]){{", file=out)
            for i in range(0, len(data), 64):
                print(",".join(map(str, data[i:i+64]))+",", file=out)
            print("}},", file=out)
        print("};", file=out)


class PhaseTests(unittest.TestCase):
    def check_cases(self, cases):
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            self.skipTest("no C compiler")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_cases(folder, cases)
            exe = folder / "phase"
            subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-DXNE_TEST_MAIN", "-Iruntime", "-I", folder,
                            "tests/arm_phase.c", "runtime/phase.c", "-o", exe],
                           cwd=ROOT, check=True)
            subprocess.run([*shlex.split(os.environ.get("XNE_RUNNER", "")), exe], check=True)

    def test_phase(self):
        self.check_cases(vectors())

    def test_noisy_views(self):
        try:
            import numpy
            import PIL
        except ImportError:
            self.skipTest("no NumPy or Pillow")
        self.check_cases(noisy_vectors())

    def test_reference(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("no NumPy")
        from tools.check_xh1_pursuit import DISC, estimate
        for i, (data, pool, weak, value) in enumerate(vectors()):
            views = np.frombuffer(data, dtype=np.uint8).reshape(-1, 2, 48, 64)
            with self.subTest(case=i):
                self.assertEqual(estimate(views[0], DISC, refine=True, center=True,
                                          pool=pool, sensitive=weak, history=tuple(views[1:])), value)
