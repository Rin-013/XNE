"""Single-owner watchdog for offline settled tracking. No camera or device I/O."""
import atexit
from contextlib import ExitStack, contextmanager
from functools import lru_cache
from math import ceil
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from .integer_pursuit import IntegerPursuit, ROOT, UNIT
from .xh1_live_view import FRAME
from .xh1_loop import LAG, MAX_STEP, Step, UPPER

# Private stream per worker. Send the input, never the fallback destination.
JOB = struct.Struct("<4I")
RETURN = struct.Struct("<2Ii")
PAIR = 2*48*64
LIMIT = UPPER*UNIT
WINDOW = round(LAG*FRAME)
READ_PAUSE = FRAME//4  # Assumed warning interval in the offline replay.


@lru_cache(maxsize=1)
def native_worker():
    """Build once before the replay. Only the executable survives a restart."""
    folder = TemporaryDirectory(prefix="xne-pursuit-")
    atexit.register(folder.cleanup)
    exe = Path(folder.name) / "worker"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c99", "-O2", "-Wall", "-Wextra",
                    "-Werror", "-Iruntime", "tools/pursuit_worker.c", "runtime/phase.c",
                    "runtime/pursuit.c", "-o", exe], cwd=ROOT, check=True)
    # Pay cold launch cost in setup. A featureless pair must be rejected.
    # This probe process exits before the first observation.
    probe = JOB.pack(1, 1, LIMIT//2, 4) + bytes(PAIR)
    reply = subprocess.run([exe], input=probe, stdout=subprocess.PIPE, check=True, timeout=5)
    if reply.stdout != RETURN.pack(1, 0, 0):
        raise RuntimeError("Unexpected reply from native tracking worker")
    return exe


def serve():
    """Python reference worker for host comparisons."""
    tracker = IntegerPursuit()
    while packet := sys.stdin.buffer.read(JOB.size+PAIR):
        if len(packet) != JOB.size+PAIR:
            return
        sequence, pose, origin, duration = JOB.unpack_from(packet)
        delta, used = tracker.observe(sequence, pose, origin, duration, packet[JOB.size:])
        sys.stdout.buffer.write(RETURN.pack(sequence, used, delta))
        sys.stdout.buffer.flush()


def _launch(command, stop, reap):
    local, peer = socket.socketpair()
    stop.enter_context(local)
    with peer:
        local.setblocking(False)
        child = subprocess.Popen(command, cwd=ROOT, stdin=peer, stdout=peer)
    reap.callback(child.wait, timeout=5)
    stop.callback(child.kill)
    return local, child


class PursuitWatchdog:
    """One fixed subject, one job per settled frame. All times are simulated
    ticks from frame zero. Positions are absolute Q19 virtual lens units.
    A fault retires both workers. Attach fresh processes outside
    the decision path. Never reset the owner's clock or frame watermark.
    """

    def __init__(self, *, phase=0):
        # Move the entire acquisition schedule, never just the deadline.
        if type(phase) is not int or not 0 <= phase < FRAME-WINDOW:
            raise ValueError("Exposure and decision must fit in one frame period")
        self._phase = phase
        self.channel = self.verifier = self.pending = None
        self.replies = [None, None]
        self.frame = self.tick = -1
        self.running = self.aborted = False
        self.settled = None
        self.expected = None
        self.handoff = None
        self._read_until = None
        self._exposure_start = None

    def capture_tick(self, frame):
        """End of this session's exposure, on the unshifted guest clock."""
        return frame*FRAME+self._phase

    def _retire(self):
        # The lens keeps moving even when the process disappears.
        self.replies = [None, None]
        for channel in (self.channel, self.verifier):
            if channel is not None:
                channel.close()
        self.channel = self.verifier = None

    def abort(self):
        self.aborted = True
        self._retire()

    def observe_contrast(self, tick):
        """Temporarily veto tracking on a read, without inferring a scan.

        Deliver before a same-tick decision. Only a later, entirely fresh
        exposure may qualify. A read cannot clear a handoff or stop travel.
        """
        if not self._advance(tick) or self.aborted or self.handoff is not None:
            return False
        self._read_until = tick + READ_PAUSE
        return True

    def yield_to_guest(self, tick):
        """Yield to a guest scan before any same-tick tracking decision.

        This cancels only uncommitted work. The replay must stop if an
        earlier drive is still underway. Guest drives run independently.
        """
        if not self._advance(tick) or self.aborted:
            return False
        if self.settled is not None and tick < self.settled:
            self.abort()
            return False
        previous = self.pending or self.expected
        old_pose = previous[0] if previous else None
        if self.handoff is not None:
            _, old_pose = self.handoff
        self.handoff = tick, old_pose
        self.pending = None
        self._retire()
        return True

    def confirm_guest(self, tick, pose, position, *, start, end, destination):
        """Resume only after a later archived drive and its matching reply.

        The caller supplies the guest command and independent feedback.
        Neither worker may provide the timing or establish a new pose.
        """
        if not self._advance(tick) or self.aborted or self.handoff is None or self.running:
            return False
        since, old_pose = self.handoff
        if (type(start) is not int or type(end) is not int or not since < start < end < tick
                or type(pose) is not int or not 0 < pose < 2**32 or pose == old_pose
                or type(destination) is not int or not 0 <= destination <= LIMIT
                or type(position) is not int or position != destination):
            return False
        self.handoff = None
        self.settled = tick+1  # Exposure must start strictly after confirmation.
        self.expected = pose, position, False
        return True

    @contextmanager
    def worker(self, command=None):
        """Run a primary and a private native replica outside the owner.
        Their histories start and end together. Only the owner knows the
        guest destination. The replica cannot detect shared model errors.
        """
        if self.aborted or self.running or self.pending is not None or self.handoff is not None:
            raise RuntimeError("Cannot start another pursuit worker")
        native = [native_worker()]
        # Stop both children before waiting for either. Also clean up
        # the first process if the second launch fails.
        with ExitStack() as reap, ExitStack() as stop:
            primary, child = _launch(command or native, stop, reap)
            verifier, _ = _launch(native, stop, reap)
            self.channel, self.verifier = primary, verifier
            self.running = True
            try:
                yield child
            finally:
                self._retire()
                self.running = False

    def _advance(self, tick):
        if type(tick) is not int or tick < 0 or tick < self.tick:
            self.abort()
            return False
        self.tick = tick
        return True

    def _at_pose(self, pose, origin):
        if self.expected is None:
            return True
        old_pose, destination, moved = self.expected
        return origin == destination and (pose != old_pose) == moved

    def submit(self, frame, pose, origin, duration, data):
        """Dispatch at exposure end. Even on failure, decide at the deadline."""
        if self.handoff is not None:
            # No new fallback belongs to us while the guest owns the lens.
            self._advance(self.capture_tick(frame) if type(frame) is int else None)
            return False
        if (self.pending is not None or type(frame) is not int or
                not self.frame < frame < 2**32-1):
            self.abort()
            return False
        self.frame = frame
        tick = self.capture_tick(frame)
        self.pending = (pose, origin, tick+WINDOW)
        self.replies = [None, None]
        if (not self._advance(tick) or self.channel is None or self.verifier is None or
                type(pose) is not int or not 0 < pose < 2**32 or
                type(origin) is not int or not 0 <= origin <= LIMIT or
                type(duration) is not int or duration not in (1, 4) or
                not isinstance(data, bytes) or len(data) != PAIR):
            self._retire()
            return False
        # Replacing a worker cannot shorten a move already in progress.
        self._exposure_start = tick-duration*(FRAME//8)
        if self.settled is not None and self._exposure_start < self.settled:
            self._retire()
            return False
        if not self._at_pose(pose, origin):
            self._retire()
            return False
        packet = JOB.pack(frame+1, pose, origin, duration) + data
        try:
            if (self.channel.send(packet) == len(packet) and
                    self.verifier.send(packet) == len(packet)):
                return True
        except OSError:
            pass
        self._retire()
        return False

    def collect(self, tick):
        """Sample each missing reply once. A lone answer cannot authorize a move."""
        if not self._advance(tick) or self.pending is None or self.channel is None:
            return False
        _, origin, deadline = self.pending
        if tick >= deadline or None not in self.replies:
            return False
        for i, channel in enumerate((self.channel, self.verifier)):
            if self.replies[i] is not None:
                continue
            try:
                packet = channel.recv(RETURN.size+1)
            except BlockingIOError:
                continue
            except OSError:
                packet = b""
            if len(packet) != RETURN.size:
                self._retire()
                return False
            self.replies[i] = packet
        if None in self.replies:
            return False
        primary, replica = self.replies
        sequence, used, delta = RETURN.unpack(primary)
        if (primary == replica and sequence == self.frame+1 and used in (0, 1, 2, 6)
                and (used or not delta) and 0 <= origin+delta <= LIMIT
                and (not delta or 32*UNIT < abs(delta) <= MAX_STEP*UNIT)
                and (used == 1 or not delta or abs(delta) > 64*UNIT)):
            return True
        self._retire()
        return False

    def _proposal(self):
        primary, replica = self.replies
        if primary is None or primary != replica:
            return None
        # Neither worker should send a second reply or exit between
        # staging and launch. Sample both streams without waiting.
        for channel in (self.channel, self.verifier):
            try:
                channel.recv(1)
            except BlockingIOError:
                continue
            except OSError:
                return None
            return None
        return RETURN.unpack(primary)[2]

    def decide(self, frame, tick, pose, origin, guest):
        """Return (absolute destination, substituted) once, or None before
        the request or on duplicates. A zero proposal leaves the guest alone.
        """
        # Even a duplicate or unrelated request consumes time.
        timely = self._advance(tick)
        if self.pending is None or type(frame) is not int or frame != self.frame:
            return None
        expected_pose, expected_origin, deadline = self.pending
        if timely and tick < deadline:
            return None
        delta = self._proposal()
        self.pending = None
        self.replies = [None, None]
        if type(guest) is not int or not 0 <= guest <= LIMIT:
            self.abort()
            return None
        if (not timely or tick >= 2**32*FRAME or
                type(pose) is not int or not 0 < pose < 2**32 or pose != expected_pose or
                type(origin) is not int or not 0 <= origin <= LIMIT or origin != expected_origin or
                not self._at_pose(pose, origin)):
            self.abort()
            return guest, False
        if (abs(guest-origin) > MAX_STEP*UNIT or tick != deadline or delta is None or
                (delta and abs(origin+delta-guest) > MAX_STEP*UNIT)):
            self._retire()
            delta = None
        elif self._read_until is not None and self._exposure_start <= self._read_until:
            # Retain valid observations at this pose, never queue a move.
            delta = None
        destination = origin+delta if delta else guest
        travel = destination-origin
        if travel and not delta:
            # Never reuse weak-frame history across a guest move.
            self._retire()
        if travel:
            if abs(travel) > MAX_STEP*UNIT or (self.settled is not None and tick < self.settled):
                # The guest is independent. Stop prediction if its motion
                # cannot be represented by the settled-step fixture.
                self.abort()
                return guest, False
            # Round only the short travel interval. Absolute frame times
            # lose the fractional tick at large sequence numbers.
            step = Step(0, origin/UNIT, travel/UNIT)
            self.settled = tick + ceil(step.ready*FRAME)
        self.expected = pose, destination, bool(travel)
        return destination, destination != guest


if __name__ == "__main__":
    serve()
