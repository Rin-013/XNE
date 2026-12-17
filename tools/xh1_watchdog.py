"""Independent owner for offline ARM selector replay. No camera or firmware I/O."""
import socket
import struct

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

    def __init__(self, channel, *, max_delta, min_interval):
        if (channel.family != socket.AF_UNIX
                or channel.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_DGRAM):
            raise ValueError("Expected a local datagram socket")
        if (type(max_delta) is not int or not 1 <= max_delta <= 4096
                or type(min_interval) is not int or min_interval <= 0):
            raise ValueError("Invalid virtual limits")
        channel.setblocking(False)
        self.channel = channel
        self.max_delta = max_delta
        self.min_interval = min_interval
        self.last_token = 0
        self.last_tick = self.changed = None
        self.aborted = False

    def abort(self):
        self.aborted = True

    def sample(self, token, tick, guest, budget, *, deadline):
        """Return a Q12 position or None for early, invalid or duplicate requests."""
        if type(token) is not int or not self.last_token < token < (1 << 64):
            return None
        if type(tick) is not int or type(deadline) is not int or tick < 0 or deadline < 0:
            self.abort()
        elif self.last_tick is not None and tick < self.last_tick:
            self.abort()
        else:
            self.last_tick = tick
            if tick < deadline:
                return None
            if tick > deadline:
                self.abort()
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
        if (source != PROPOSAL or position > 4096
                or not 0 < abs(guest - position) <= self.max_delta
                or (self.changed is not None and tick - self.changed < self.min_interval)):
            self.abort()
            return guest
        self.changed = tick
        return position
