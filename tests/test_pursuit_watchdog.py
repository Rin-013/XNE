"""Independent, nonblocking fallback for the simulated paired-view tracker."""
import os
import select
import shutil
import signal
import socket
import unittest

from tools.check_xh1_sequence import drives
from tools.pursuit_watchdog import FRAME, JOB, LIMIT, PAIR, RETURN, UNIT, WINDOW, PursuitWatchdog

ORIGIN = 1022*UNIT
GUEST = ORIGIN-40*UNIT


def pulse(part=0, lag=0):
    pair = bytearray(PAIR)
    for y in (5, 29):
        x = y*64+24
        pair[x] = 160
        other = x+PAIR//2+lag
        pair[other] = 160-part
        pair[other+1] = part
    return bytes(pair)


class WatchdogTests(unittest.TestCase):
    def staged(self, packet=None, *, origin=ORIGIN):
        w = PursuitWatchdog()
        w.channel, peer = socket.socketpair()
        self.addCleanup(w.channel.close)
        self.addCleanup(peer.close)
        w.channel.setblocking(False)
        self.assertTrue(w.submit(0, 1, origin, 4, pulse(lag=1)))
        self.assertEqual(peer.recv(JOB.size+PAIR), JOB.pack(1, 1, origin, 4)+pulse(lag=1))
        if packet is not None:
            peer.sendall(packet)
        return w

    def test_only_a_fresh_bounded_result_can_replace_a_request(self):
        delta = 103*UNIT
        packet = RETURN.pack(1, 1, delta)
        for bad in (None, packet[:-1], packet+b'x', RETURN.pack(2, 1, delta),
                    RETURN.pack(1, 3, delta), RETURN.pack(1, 0, delta),
                    RETURN.pack(1, 1, 32*UNIT), RETURN.pack(1, 6, -64*UNIT),
                    RETURN.pack(1, 1, 256*UNIT+1), RETURN.pack(1, 2, -2**31)):
            w = self.staged(bad)
            self.assertFalse(w.collect(WINDOW-1))
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
            self.assertIsNone(w.channel)
        for origin, pose, dest, delay in ((LIMIT, 1, LIMIT, 0), (ORIGIN, 2, GUEST, 0),
                                           (ORIGIN, 1, 0, 0), (ORIGIN, 1, GUEST, 1)):
            w = self.staged(packet, origin=origin)
            w.collect(WINDOW-1)
            self.assertEqual(w.decide(0, WINDOW+delay, pose, origin, dest), (dest, False))
            self.assertIsNone(w.channel)
        w = self.staged(packet)
        self.assertTrue(w.collect(WINDOW-1))
        self.assertIsNone(w.decide(0, WINDOW-1, 1, ORIGIN, GUEST))
        self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (ORIGIN+delta, True))
        self.assertIsNone(w.decide(0, WINDOW, 1, ORIGIN, GUEST))

    def test_abort_clock_reversal_and_expired_results(self):
        for reason in ("abort", "clock", "tied", "changed", "duplicate"):
            w = self.staged(RETURN.pack(1, 1, 100*UNIT))
            self.assertEqual(w.collect(WINDOW if reason == "tied" else WINDOW-1), reason != "tied")
            if reason == "abort":
                w.abort()
            elif reason == "clock":
                w.collect(0)
            elif reason == "duplicate":
                self.assertFalse(w.submit(0, 1, ORIGIN, 4, pulse()))
            pos = ORIGIN+int(reason == "changed")
            self.assertEqual(w.decide(0, WINDOW, 1, pos, GUEST), (GUEST, False))
            self.assertIsNone(w.channel)
            if reason in ("abort", "clock", "duplicate"):
                with self.assertRaises(RuntimeError), w.worker():
                    pass

    def test_motion_and_pose_guards(self):
        # Frame two starts just before settling for a long exposure.
        for frame, pose, origin, duration, accepted in (
                (1, 2, ORIGIN+103*UNIT, 1, False), (2, 2, ORIGIN+103*UNIT, 4, False),
                (2, 1, ORIGIN+103*UNIT, 1, False),
                (2, 2, ORIGIN, 1, False),
                (2, 2, ORIGIN+103*UNIT, 1, True)):
            w = self.staged(RETURN.pack(1, 1, 103*UNIT))
            self.assertTrue(w.collect(1))
            self.assertTrue(w.decide(0, WINDOW, 1, ORIGIN, GUEST)[1])
            self.assertEqual(w.submit(frame, pose, origin, duration, pulse()), accepted)

    def test_hold_and_abstention_never_cancel_guest_motion(self):
        for count in (0, 1):
            w = self.staged(RETURN.pack(1, count, 0))
            self.assertTrue(w.collect(1))
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
            self.assertIsNone(w.channel)


@unittest.skipUnless(os.name == "posix" and not os.environ.get("XNE_RUNNER")
                     and shutil.which(os.environ.get("CC", "cc")), "native POSIX worker")
class WorkerTests(unittest.TestCase):
    def stage(self, w, frame, data, *, origin=ORIGIN, late=False):
        self.assertTrue(w.submit(frame, 1, origin, 4, data))
        # Wait only to stage the control outside the simulated clock.
        self.assertTrue(select.select([w.channel], [], [], 10)[0])
        self.assertEqual(w.collect(frame*FRAME+WINDOW-int(not late)), not late)

    def test_discard_stalled_worker_and_recover_on_fresh_frames(self):
        w = PursuitWatchdog()
        with w.worker() as child:
            self.stage(w, 0, pulse(48))
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, ORIGIN), (ORIGIN, False))
            os.kill(child.pid, signal.SIGSTOP)
            self.assertTrue(os.WIFSTOPPED(os.waitpid(child.pid, os.WUNTRACED)[1]))
            self.assertTrue(w.submit(1, 1, ORIGIN, 4, pulse(48)))
            self.assertFalse(w.collect(FRAME+WINDOW-1))
            self.assertEqual(w.decide(1, FRAME+WINDOW, 1, ORIGIN, ORIGIN), (ORIGIN, False))
            with self.assertRaises(RuntimeError), w.worker():
                pass
        with w.worker():
            for frame, delta in ((2, 0), (3, 42*UNIT)):
                self.stage(w, frame, pulse(48))
                self.assertEqual(w.decide(frame, frame*FRAME+WINDOW, 1, ORIGIN, ORIGIN),
                                 (ORIGIN+delta, bool(delta)))

    def test_replay_first_guest_destination_with_synthetic_observations(self):
        # Only origin and destination are archived. Exposure and deadline
        # are synthetic. Never assume the next guest request after a change.
        _, origin, goal, _ = drives("move")[0]
        origin, guest = origin*UNIT, goal*UNIT
        for late in (False, True):
            w = PursuitWatchdog()
            with w.worker():
                self.stage(w, 0, pulse(lag=-1), origin=origin, late=late)
                self.assertEqual(w.decide(0, WINDOW, 1, origin, guest),
                                 (guest, False) if late else (origin-103*UNIT, True))

    def test_late_velocity_does_not_affect_next_frame(self):
        w = PursuitWatchdog()
        with w.worker():
            self.stage(w, 0, pulse(), late=True)
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, ORIGIN), (ORIGIN, False))
        with w.worker():
            self.stage(w, 1, pulse(lag=1))
            self.assertEqual(w.decide(1, FRAME+WINDOW, 1, ORIGIN, GUEST),
                             (ORIGIN+103*UNIT, True))
