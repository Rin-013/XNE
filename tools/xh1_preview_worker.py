"""Isolated contrast fits for offline, single-owner POSIX replay only."""
import json
import socket
import struct
import subprocess
import sys
from pathlib import Path

from .observe_xh1_focus import checked_peak

# Local datagrams preserve message boundaries. Never transmit guest or truth.
LIMIT = 1024
REPLY = struct.Struct("!QI")


def serve(channel):
    while True:
        payload = channel.recv(LIMIT+1)
        if not payload or payload == b"quit":
            return
        token, points, later = json.loads(payload)
        fit = checked_peak(points, later)
        # An invalid Q12 value makes an abstention distinct from position zero.
        channel.send(REPLY.pack(token, 4097 if fit is None else 2*fit))


class PreviewWorker:
    """Start and stop outside the timed replay. Never wait on the fit at a tick."""

    def __init__(self):
        self.pending = None
        self.last = 0
        self.open_token = None
        self.channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with peer:
            self.channel.setblocking(False)
            self.process = subprocess.Popen(
                [sys.executable, "-m", "tools.xh1_preview_worker", str(peer.fileno())],
                cwd=Path(__file__).resolve().parents[1], pass_fds=(peer.fileno(),))

    def submit(self, token, points, later):
        """One job at a time. Drop a late reply before offering new work."""
        if type(token) is not int or not self.last < token < (1 << 64):
            return False
        self.last = token
        self.open_token = None
        if self.pending is not None:
            self._receive()
            if self.pending is not None:
                return False
        payload = json.dumps((token, points, later), separators=(",", ":")).encode()
        if len(payload) > LIMIT:
            return False
        try:
            if self.channel.send(payload) != len(payload):
                return False
        except OSError:
            return False
        self.pending = self.open_token = token
        return True

    def sample(self, token):
        """Close the current job even on silence. Never wait for a late reply."""
        if self.open_token is None or token != self.open_token:
            return None
        self.open_token = None
        return self._receive()

    def _receive(self):
        try:
            reply = self.channel.recv(REPLY.size+1)
        except OSError:
            return None
        previous, self.pending = self.pending, None
        if len(reply) != REPLY.size:
            return None
        received, value = REPLY.unpack(reply)
        return value if received == previous == self.last and value <= 4096 else None

    def close(self):
        try:
            self.channel.send(b"quit")
            self.process.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait(timeout=5)
        finally:
            self.channel.close()


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[1])) as peer:
        serve(peer)
