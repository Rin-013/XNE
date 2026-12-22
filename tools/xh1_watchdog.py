"""Independent owner for offline ARM selector replay. No camera or firmware I/O."""
import socket
import struct

from .observe_xh1_focus import checked_peak, gaussian_peak

# One local datagram per attempt from an independent emulator supervisor.
# Token, error (including timeout), instructions, entry LR, final PC,
# entry SP, final SP, source, Q12 position. Never trust the result alone.
STOP = struct.Struct("!Q8I")
GUEST, PROPOSAL = 1, 2


class SelectionWatchdog:
    """One owner per run. Sample once at the end of a simulated CPU slice.

    Supply a fresh private datagram channel for each run. After a fault,
    discard the controller and channel outside the decision path. Never
    resume partially executed state or share a channel across restarts.
    """

    def __init__(self, channel, *, max_delta, min_interval, max_age, min_confidence,
                 gaussian=False):
        if (channel.family != socket.AF_UNIX
                or channel.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_DGRAM):
            raise ValueError("Expected a local datagram socket")
        if (type(gaussian) is not bool
                or type(max_delta) is not int or not 1 <= max_delta <= 4096
                or type(min_interval) is not int or min_interval <= 0
                or type(max_age) is not int or max_age <= 0
                or type(min_confidence) is not int or not 1 <= min_confidence <= 4096):
            raise ValueError("Invalid virtual limits")
        channel.setblocking(False)
        self.channel = channel
        self.fit = gaussian_peak if gaussian else checked_peak
        self.max_delta = max_delta
        self.min_interval = min_interval
        self.max_age = max_age
        self.min_confidence = min_confidence
        self.pending = self.verified = None
        self.last_scan = self.last_capture = None
        self.last_token = 0
        self.last_tick = self.changed = None
        self.aborted = False

    def abort(self):
        self.aborted = True

    def _advance(self, tick):
        if type(tick) is not int or tick < 0 or (self.last_tick is not None and tick < self.last_tick):
            self.abort()
            return False
        self.last_tick = tick
        return True

    def verify_scan(self, token, tick, capture, points, later, *, confidence):
        """Stage an independent fit before selection. One scan per request.

        The owner supplies its own archived readings and simulated completion
        tick. Never derive these inputs from the selector's result packet.
        """
        self.verified = None
        if (not self._advance(tick) or self.aborted
                or type(token) is not int or not self.last_token < token < (1 << 64)
                or (self.last_scan is not None and token <= self.last_scan)
                or type(capture) is not int or not 0 <= capture <= tick
                or (self.last_capture is not None and capture <= self.last_capture)):
            self.abort()
            return False
        self.last_scan, self.last_capture = token, capture
        if (type(confidence) is not int or not self.min_confidence <= confidence <= 4096
                or tick - capture >= self.max_age):
            return False
        if (not isinstance(points, (list, tuple)) or not 3 <= len(points) <= 2049
                or not isinstance(later, (list, tuple)) or len(later) < 2
                or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in points)
                or any(type(x) is not int or not 0 <= x <= 2048
                       or type(y) is not int or not 0 <= y < 2**32 for x, y in points)
                or any(type(y) is not int or not 0 <= y < 2**32 for y in later)):
            return False
        fit = self.fit(points, later)
        if fit is None:
            return False
        self.verified = token, tick, capture, 2*fit
        return True

    def sample(self, token, tick, guest, budget, *, deadline):
        """Return a Q12 position or None for early, invalid or duplicate requests."""
        valid_time = self._advance(tick)
        if type(token) is not int or not self.last_token < token < (1 << 64):
            return None
        request = token, guest, budget, deadline
        if self.pending is not None and request != self.pending:
            self.abort()
            if token == self.pending[0]:
                _, guest, budget, deadline = self.pending
        if not valid_time or type(deadline) is not int or deadline < 0:
            self.abort()
        else:
            if tick < deadline:
                if self.pending is None:
                    self.pending = request
                return None
            if tick > deadline:
                self.abort()
        verified = self.verified
        self.pending = self.verified = None
        self.last_token = token
        if type(guest) is not int or not 0 <= guest <= 4096:
            self.abort()
            return None
        if type(budget) is not int or budget <= 0:
            self.abort()
        if self.aborted:
            return guest
        try:
            packet = self.channel.recv(STOP.size + 1, socket.MSG_DONTWAIT)
        except OSError:
            packet = b""
        if len(packet) != STOP.size:
            self.abort()
            return guest
        received, error, used, lr, pc, stack, sp, source, position = STOP.unpack(packet)
        if (received != token or error or not 0 < used <= budget
                or not lr or pc != lr or not stack or stack % 8 or sp != stack):
            self.abort()
            return guest
        if source == GUEST and position == guest:
            return guest
        if verified is None:
            self.abort()
            return guest
        scan, ready, capture, expected = verified
        if (source != PROPOSAL or position > 4096 or scan != token or ready >= deadline
                or tick - capture >= self.max_age or expected != position
                or not 0 < abs(guest - position) <= self.max_delta
                or (self.changed is not None and tick - self.changed < self.min_interval)):
            self.abort()
            return guest
        self.changed = tick
        return position
