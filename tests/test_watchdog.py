"""Offline ARM stop records, including interrupted but plausible proposals."""
import csv
import os
from pathlib import Path
import socket
import unittest

from tools.xh1_watchdog import GUEST, PROPOSAL, STOP, SelectionWatchdog


@unittest.skipUnless(os.name == "posix", "Local datagram replay")
class WatchdogTests(unittest.TestCase):
    def owner(self):
        channel, supervisor = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(channel.close)
        self.addCleanup(supervisor.close)
        return SelectionWatchdog(channel, max_delta=512, min_interval=800000), supervisor

    @staticmethod
    def result(token, *, error=0, used=127, pc=100, sp=8000, source=PROPOSAL, position=2868):
        return STOP.pack(token, error, used, 100, pc, 8000, sp, source, position)

    def test_recorded_arm_interruptions(self):
        path = Path(__file__).resolve().parents[1] / "evidence/xne-arm-selector-stops.csv"
        with path.open() as source:
            rows = list(csv.reader(source))[1:]
        self.assertEqual(len(rows), 129)
        plausible = []
        for i, row in enumerate(rows):
            budget, *record = map(int, row)
            self.assertEqual(budget, i)
            if i < 127 and record[-2:] == [PROPOSAL, 2868]:
                plausible.append(i)
            channel, supervisor = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
            with channel, supervisor:
                owner = SelectionWatchdog(channel, max_delta=512, min_interval=800000)
                supervisor.send(STOP.pack(4, *record))
                pick = owner.sample(4, 3025107416, 2556, budget, deadline=3025107416)
                self.assertEqual(pick, 2556 if i < 127 else 2868, i)
                self.assertEqual(owner.aborted, i < 127)
        self.assertEqual(plausible, [125, 126])

    def test_invalid_requests_clock_reversal_and_stale_result(self):
        owner, peer = self.owner()
        self.assertIsNone(owner.sample(0, 1, 2556, 127, deadline=1))
        peer.send(self.result(1))
        self.assertEqual(owner.sample(1, 800000, 2556, 127, deadline=800000), 2868)
        peer.send(self.result(2))
        self.assertEqual(owner.sample(2, 0, 2556, 127, deadline=0), 2556)
        self.assertTrue(owner.aborted)
        self.assertIsNone(owner.sample(3, 1, 4097, 127, deadline=1))
        owner, peer = self.owner()
        peer.send(self.result(1))
        self.assertEqual(owner.sample(2, 0, 2556, 127, deadline=0), 2556)
        self.assertTrue(owner.aborted)

    def test_late_owner_rejects_a_complete_return(self):
        owner, peer = self.owner()
        peer.send(self.result(1))
        self.assertIsNone(owner.sample(1, 9, 2556, 127, deadline=10))
        self.assertEqual(owner.sample(1, 10, 2556, 127, deadline=10), 2868)
        peer.send(self.result(2))
        self.assertEqual(owner.sample(2, 900001, 2556, 127, deadline=900000), 2556)
        self.assertTrue(owner.aborted)

    def test_completed_return_and_limits(self):
        owner, peer = self.owner()
        for token, tick, position, source in [
            (1, 0, 2556, GUEST), (2, 1, 2868, PROPOSAL), (3, 800001, 2044, PROPOSAL)
        ]:
            peer.send(self.result(token, position=position, source=source))
            self.assertEqual(owner.sample(token, tick, 2556, 127, deadline=tick), position)
            self.assertIsNone(owner.sample(token, tick, 2556, 127, deadline=tick))
            self.assertFalse(owner.aborted)
        peer.send(self.result(4))
        self.assertEqual(owner.sample(4, 800002, 2556, 127, deadline=800002), 2556)
        self.assertTrue(owner.aborted)

    def test_invalid_stop_latches_guest(self):
        for packet in [b"bad", self.result(1)+b"!", self.result(2), self.result(1, error=1),
                       self.result(1, used=0), self.result(1, used=128), self.result(1, pc=96),
                       self.result(1, sp=7992), self.result(1, source=GUEST),
                       self.result(1, position=3069), self.result(1, position=4097)]:
            with self.subTest(packet=packet):
                owner, peer = self.owner()
                peer.send(packet)
                self.assertEqual(owner.sample(1, 0, 2556, 127, deadline=0), 2556)
                self.assertTrue(owner.aborted)
                peer.send(self.result(2))
                self.assertEqual(owner.sample(2, 800000, 2556, 127, deadline=800000), 2556)

    def test_silence_abort_and_isolated_restart(self):
        old, peer = self.owner()
        self.assertEqual(old.sample(1, 0, 2556, 127, deadline=0), 2556)
        self.assertTrue(old.aborted)
        peer.send(self.result(1))
        self.assertIsNone(old.sample(1, 0, 2556, 127, deadline=0))
        new, fresh = self.owner()
        fresh.send(self.result(2, source=GUEST, position=2556))
        self.assertEqual(new.sample(2, 0, 2556, 127, deadline=0), 2556)
        self.assertFalse(new.aborted)
        fresh.send(self.result(3))
        self.assertEqual(new.sample(3, 800000, 2556, 127, deadline=800000), 2868)
        fresh.send(self.result(4))
        new.abort()
        self.assertEqual(new.sample(4, 1600000, 2556, 127, deadline=1600000), 2556)
