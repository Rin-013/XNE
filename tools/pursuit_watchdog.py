"""Single-owner watchdog for offline settled tracking. No camera or device I/O."""
from contextlib import contextmanager
import socket
import struct
import subprocess
import sys

from .integer_pursuit import IntegerPursuit, ROOT, UNIT
from .xh1_live_view import FRAME
from .xh1_loop import LAG, MAX_STEP, Step, UPPER

# Private stream per worker. Send the input, never the fallback destination.
JOB = struct.Struct("<4I")
RETURN = struct.Struct("<2Ii")
PAIR = 2*48*64
LIMIT = UPPER*UNIT
WINDOW = round(LAG*FRAME)


def serve():
    """Only this process owns the mutable history. Exit on any incomplete job."""
    tracker = IntegerPursuit()
    while packet := sys.stdin.buffer.read(JOB.size+PAIR):
        if len(packet) != JOB.size+PAIR:
            return
        sequence, pose, origin, duration = JOB.unpack_from(packet)
        delta, used = tracker.observe(sequence, pose, origin, duration, packet[JOB.size:])
        sys.stdout.buffer.write(RETURN.pack(sequence, used, delta))
        sys.stdout.buffer.flush()


class PursuitWatchdog:
    """One fixed subject, one job per settled frame. All times are simulated
    ticks from frame zero. Positions are absolute Q19 virtual lens units.
    A fault permanently retires the worker. Attach a fresh process outside
    the decision path. Never reset the owner's clock or frame watermark.
    """

    def __init__(self):
        self.channel = self.pending = self.ready = None
        self.frame = self.tick = -1
        self.running = self.aborted = False
        self.settled = None
        self.expected = None

    def _retire(self):
        self.ready = self.expected = None
        if self.channel is not None:
            self.channel.close()
            self.channel = None

    def abort(self):
        self.aborted = True
        self._retire()

    @contextmanager
    def worker(self, command=None):
        """Start and reap outside simulated time. Never recycle a channel."""
        if self.aborted or self.running or self.pending is not None:
            raise RuntimeError("Cannot start another pursuit worker")
        command = command or [sys.executable, "-m", "tools.pursuit_watchdog"]
        local, peer = socket.socketpair()
        with local, peer:
            local.setblocking(False)
            child = subprocess.Popen(command, cwd=ROOT, stdin=peer, stdout=peer)
            peer.close()
            self.channel = local
            self.running = True
            try:
                yield child
            finally:
                self._retire()
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
                self.running = False

    def _advance(self, tick):
        if type(tick) is not int or tick < self.tick:
            self.abort()
            return False
        self.tick = tick
        return True

    def submit(self, frame, pose, origin, duration, data):
        """Dispatch at exposure end. Even on failure, decide at the deadline."""
        if (self.pending is not None or type(frame) is not int or
                not self.frame < frame < 2**32-1):
            self.abort()
            return False
        self.frame = frame
        self.pending = (pose, origin, frame*FRAME+WINDOW)
        self.ready = None
        if (not self._advance(frame*FRAME) or self.channel is None or
                type(pose) is not int or not 0 < pose < 2**32 or
                type(origin) is not int or not 0 <= origin <= LIMIT or
                type(duration) is not int or duration not in (1, 4) or
                not isinstance(data, bytes) or len(data) != PAIR):
            self._retire()
            return False
        # Replacing a worker cannot shorten a move already in progress.
        if self.settled is not None and frame-duration/8 < self.settled:
            self._retire()
            return False
        if self.expected is not None:
            old_pose, destination, moved = self.expected
            if origin != destination or (pose != old_pose) != moved:
                self._retire()
                return False
        packet = JOB.pack(frame+1, pose, origin, duration) + data
        try:
            if self.channel.send(packet) == len(packet):
                return True
        except OSError:
            pass
        self._retire()
        return False

    def collect(self, tick):
        """One nonblocking read before launch. Silence can be polled again."""
        if not self._advance(tick) or self.pending is None or self.channel is None:
            return False
        _, origin, deadline = self.pending
        if tick >= deadline or self.ready is not None:
            return False
        try:
            packet = self.channel.recv(RETURN.size+1)
        except BlockingIOError:
            return False
        except OSError:
            packet = b""
        if len(packet) == RETURN.size:
            sequence, used, delta = RETURN.unpack(packet)
            if (sequence == self.frame+1 and used in (0, 1, 2, 6)
                    and (used or not delta) and 0 <= origin+delta <= LIMIT
                    and (not delta or 32*UNIT < abs(delta) <= MAX_STEP*UNIT)
                    and (used == 1 or not delta or abs(delta) > 64*UNIT)):
                self.ready = delta
                return True
        self._retire()
        return False

    def decide(self, frame, tick, pose, origin, guest):
        """Return (absolute destination, substituted) once, or None before
        the request or on duplicates. A zero proposal leaves the guest alone.
        """
        if self.pending is None or type(frame) is not int or frame != self.frame:
            return None
        expected_pose, expected_origin, deadline = self.pending
        timely = self._advance(tick)
        if timely and tick < deadline:
            return None
        delta = self.ready
        self.pending = self.ready = None
        if type(guest) is not int or not 0 <= guest <= LIMIT:
            self.abort()
            return None
        if (not timely or tick != deadline or delta is None or
                type(pose) is not int or pose != expected_pose or
                type(origin) is not int or origin != expected_origin):
            self._retire()
            return guest, False
        if not delta:
            # Preserve weak-frame history only if the lens stays put.
            if guest != origin:
                self._retire()
            else:
                self.expected = pose, origin, False
            return guest, False
        destination = origin+delta
        if abs(destination-guest) > MAX_STEP*UNIT:
            self._retire()
            return guest, False
        step = Step(frame+LAG, origin/UNIT, delta/UNIT)
        self.settled = step.ready
        self.expected = pose, destination, True
        return destination, destination != guest


if __name__ == "__main__":
    serve()
