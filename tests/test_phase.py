"""Exercise the same synthetic paired views on a host or an ARM test runner."""
import os
from random import Random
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
    # A right-only feature at x=0 leaves the 44-column window at lag -7.
    # At x=62 its four-pixel difference enters at +7, weakening the peak.
    for lag, x, strict in ((-7, 0, -724), (7, 62, None)):
        pair = impulse(lag, lag)
        for row in (5, 29):
            pair[PAIR//2+row*64+x] = 48
        yield pair, 0, 0, strict
        yield pair*6, 1, 0, strict
        yield pair*6, 1, 1, 724 if lag > 0 else -724
    # An adjacent score too small to compete still shifts the fitted peak.
    # Test both signs and both sides of the peak in each matching mode.
    for side in (-1, 1):
        for value, expected in ((12, 5), (-12, -4)):
            pair = bytearray([128])*PAIR
            for row in (5, 29):
                a = row*64+24
                pair[a] = pair[PAIR//2+a] = 192
                pair[PAIR//2+a+side] += value
            yield pair, 0, 0, side*expected
            yield pair*6, 1, 1, side*expected
    # Repeated stripes maximize the sum of squares but have ambiguous peaks.
    stripes = bytes([0]*4+[255]*4)*8
    yield (stripes*12+stripes[::-1]*12)*24, 0, 0, None
    yield (stripes*12+stripes[::-1]*12)*24, 1, 1, None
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


def stream(seed, gain, count):
    """Noisy four-row bands with two pixels of synthetic disparity."""
    rng = Random(seed)
    field = [[rng.randrange(-gain, gain+1) for _ in range(64)] for _ in range(12)]
    for _ in range(count):
        yield bytes(128 + field[y//4][x-lag] + rng.randrange(-48, 49)
                    for lag in (0, 2) for y in range(48) for x in range(64))


def write_stream(folder):
    with (folder / "stream.h").open("w") as out:
        for name, frames in (("bright", stream(1, 24, 3)), ("faint", stream(5, 12, 8))):
            print(f"static const uint8_t {name}[][XNE_PAIR_BYTES] = {{", file=out)
            for data in frames:
                print("{", file=out)
                for i in range(0, len(data), 64):
                    print(",".join(map(str, data[i:i+64]))+",", file=out)
                print("},", file=out)
            print("};", file=out)


class PhaseTests(unittest.TestCase):
    def compile_test(self, source, prepare):
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            self.skipTest("no C compiler")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            prepare(folder)
            exe = folder / "phase"
            subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-DXNE_TEST_MAIN", "-Iruntime", "-I", folder,
                            source, "runtime/phase.c", "runtime/pursuit.c", "-o", exe],
                           cwd=ROOT, check=True)
            subprocess.run([*shlex.split(os.environ.get("XNE_RUNNER", "")), exe], check=True)

    def test_phase(self):
        self.compile_test("tests/arm_phase.c", lambda folder: write_cases(folder, vectors()))

    def test_stream(self):
        self.compile_test("tests/arm_phase_stream.c", write_stream)

    def test_pursuit(self):
        self.compile_test("tests/arm_pursuit.c", write_stream)

    def test_closed_loop(self):
        if os.environ.get("XNE_RUNNER") or not shutil.which(os.environ.get("CC", "cc")):
            self.skipTest("requires a native C compiler")
        try:
            import numpy as np
            import PIL
        except ImportError:
            self.skipTest("no NumPy or Pillow")
        from tools.check_xh1_integration import correlated, generated, trials, PROFILES, archived, drives, TIMES

        seed, pair = next(generated(372000))
        noise = correlated(seed+200)
        noise *= 3/noise.std()
        initial = {p: dict(archived(drives(p), {}))[TIMES.start] for p in PROFILES}
        for image in pair:
            for loss in (False, True):
                results = {(m, p): scores for m, p, scores in
                           trials(np.asarray(image, float), seed+100, noise, noise*.5,
                                  initial, loss=loss, integer=True)}
                for profile in PROFILES:
                    self.assertEqual(results["integer", profile], results["six", profile])

    def test_stream_reference(self):
        from collections import deque
        from tools.check_xh1_pursuit import observe
        try:
            import numpy as np
        except ImportError:
            self.skipTest("no NumPy")

        for frames, expected in ((stream(1, 24, 3), [(None, 0), (204, 2), (209, 1)]),
                                 (stream(5, 12, 8), [(None, 0)]*7 + [(211, 6)])):
            history = deque(maxlen=5)
            for i, (data, result) in enumerate(zip(frames, expected, strict=True)):
                pair = np.frombuffer(data, dtype=np.uint8).reshape(2, 48, 64)
                duration = .125 if i == 0 and len(expected) == 3 else .5
                self.assertEqual(observe(pair, i, 1022, duration, "temporal", "six", history), result)

    def test_noisy_views(self):
        try:
            import numpy
            import PIL
        except ImportError:
            self.skipTest("no NumPy or Pillow")
        self.compile_test("tests/arm_phase.c", lambda folder: write_cases(folder, noisy_vectors()))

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
