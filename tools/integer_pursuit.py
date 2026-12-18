"""Run the freestanding XNE controller in a native, offline replay."""
import ctypes as c
from functools import lru_cache
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .check_xh1_pupil import valid_pair

ROOT = Path(__file__).resolve().parents[1]
UNIT = 1 << 19


@lru_cache(maxsize=1)
def _library():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "pursuit.so"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c99", "-O2", "-shared", "-fPIC",
                        "-Iruntime", "runtime/phase.c", "runtime/pursuit.c", "-x", "c", "-",
                        "-o", path], input='#include "pursuit.h"\n'
                        'unsigned state_bytes(void) { return sizeof(xne_pursuit); }\n',
                       text=True, cwd=ROOT, check=True)
        lib = c.CDLL(str(path))
    lib.state_bytes.restype = c.c_uint
    lib.xne_pursuit_init.argtypes = [c.c_void_p]
    lib.xne_pursuit_init.restype = None
    lib.xne_pursue.argtypes = [c.c_void_p, c.c_uint32, c.c_uint32, c.c_uint, c.c_int32,
                              c.c_uint, c.c_char_p, c.c_uint, c.POINTER(c.c_int32)]
    lib.xne_pursue.restype = c.c_uint
    lib.xne_phase.argtypes = [c.c_char_p, c.c_uint, c.c_uint, c.c_uint, c.POINTER(c.c_int16)]
    lib.xne_phase.restype = c.c_int
    lib.xne_fine.argtypes = [c.c_char_p, c.c_uint, c.POINTER(c.c_int16)]
    lib.xne_fine.restype = c.c_int
    lib.xne_near_focus.argtypes = [c.c_char_p, c.c_uint, c.POINTER(c.c_int16)]
    lib.xne_near_focus.restype = c.c_int
    return lib


def near_focus(data):
    """Signed residual or None. No controller history or position input."""
    error = c.c_int16()
    if _library().xne_near_focus(data, len(data) if data else 0, c.byref(error)):
        return error.value


class IntegerPursuit:
    """One fixed synthetic subject per replay, with a fresh pose after each move."""
    def __init__(self):
        self.lib = _library()
        self.state = c.create_string_buffer(self.lib.state_bytes())
        self.lib.xne_pursuit_init(self.state)

    def __call__(self, frame, pose, position, duration, pair):
        data = pair.tobytes() if valid_pair(pair) else None
        delta, used = self.observe(frame+1, pose, round(position*UNIT), round(duration*8), data)
        return delta/UNIT, used

    def observe(self, sequence, pose, origin, eighths, data):
        """Call the integer observer directly with one synthetic pair or a lost frame."""
        delta = c.c_int32(-1)
        used = self.lib.xne_pursue(self.state, sequence, 1, pose, origin, eighths,
                                    data, len(data) if data else 0, c.byref(delta))
        if used == 0:
            if delta.value != -1:
                raise ValueError("Rejected observation changed the proposal")
            return 0, 0
        if used not in (1, 2, 6):
            raise ValueError("Unexpected observation count")
        return delta.value, used

    def phase(self, data):
        """Repeat the native strict single-pair estimate without updating history."""
        if not data or len(data) != 2*48*64:
            return None
        error = c.c_int16()
        for pool in (0, 1):
            if not self.lib.xne_phase(data, len(data), pool, 0, c.byref(error)):
                return error.value

    def fine(self, data):
        """Independent gradient reading on the same pair. No history update."""
        error = c.c_int16()
        if self.lib.xne_fine(data, len(data) if data else 0, c.byref(error)):
            return None
        return error.value
