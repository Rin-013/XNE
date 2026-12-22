"""Offline ARM stop records, including interrupted but plausible proposals."""
import csv
import json
import os
from pathlib import Path
import socket
import unittest

from tools.xh1_watchdog import GUEST, PROPOSAL, STOP, SelectionWatchdog


DATA = Path(__file__).resolve().parents[1] / "evidence"
LIMITS = dict(max_delta=512, min_interval=800000, max_age=7200000, min_confidence=3072)


@unittest.skipUnless(os.name == "posix", "Local datagram replay")
class WatchdogTests(unittest.TestCase):
    def owner(self):
        channel, supervisor = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(channel.close)
        self.addCleanup(supervisor.close)
        return SelectionWatchdog(channel, **LIMITS), supervisor

    @staticmethod
    def result(token, *, error=0, used=127, pc=100, sp=8000, source=PROPOSAL, position=2868):
        return STOP.pack(token, error, used, 100, pc, 8000, sp, source, position)

    @staticmethod
    def stage(owner, token, tick, position=2868, *, confidence=3072):
        x = position // 2
        return owner.verify_scan(token, tick, tick, [(x-1, 1), (x, 2), (x+1, 1)], [1, 1],
                                 confidence=confidence)

    def test_recorded_arm_interruptions(self):
        path = DATA / "xne-arm-selector-stops.csv"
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
                owner = SelectionWatchdog(channel, **LIMITS)
                self.assertTrue(self.stage(owner, 4, 3025054119))
                supervisor.send(STOP.pack(4, *record))
                pick = owner.sample(4, 3025107416, 2556, budget, deadline=3025107416)
                self.assertEqual(pick, 2556 if i < 127 else 2868, i)
                self.assertEqual(owner.aborted, i < 127)
        self.assertEqual(plausible, [125, 126])

    def test_recorded_returns_against_independent_contrast(self):
        self.check_recorded(False, 2868, 2816)
        self.check_recorded(True, 2816, 2868)

    def check_recorded(self, gaussian, expected, other):
        scans = json.loads((DATA / "xh1-af-observer.json").read_text())
        with (DATA / "xh1-af-observer-timing.csv").open() as file:
            times = list(csv.DictReader(file))
        source_file = "xne-arm-gaussian-returns.csv" if gaussian else "xne-arm-selector-returns.csv"
        with (DATA / source_file).open() as file:
            records = list(csv.reader(file))[1:]
        self.assertEqual(len(records), 20)
        for i, (row, timing, record) in enumerate(zip(scans, times, records, strict=True), 1):
            token, *stop, source, position = map(int, record)
            tick, guest = row["tick"], 2*row["guest"]
            self.assertEqual((token, row["run"], tick), (i, timing["run"], int(timing["request"])))
            eligible = i in (4, 8)
            self.assertEqual((source, position), (PROPOSAL, expected) if eligible else (GUEST, guest))
            # For each isolated fault, keep the supervisor's completion record intact.
            variants = [(source, position, True)]
            variants.extend((source, position ^ (1 << bit), False) for bit in range(16))
            variants.extend([(PROPOSAL, expected, eligible), (PROPOSAL, guest+2, False),
                             (PROPOSAL, other, False)])
            for kind, value, valid in variants:
                channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
                with channel, peer, self.subTest(token=i, source=kind, position=value):
                    owner = SelectionWatchdog(channel, gaussian=gaussian, **LIMITS)
                    staged = owner.verify_scan(i, int(timing["decision"]), int(timing["frame"]),
                                               row["points"], row["later"], confidence=4096)
                    self.assertEqual(staged, eligible or (i == 18 and not gaussian))
                    peer.send(STOP.pack(i, *stop, kind, value))
                    self.assertEqual(owner.sample(i, tick, guest, 512, deadline=tick),
                                     position if valid else guest)
                    self.assertEqual(owner.aborted, not valid)

    def test_scan_must_be_fresh_confirmed_and_on_time(self):
        for token, ready, confidence, deadline in [
            (None, 1, 4096, 2), (2, 1, 4096, 2), (1, 1, 3071, 2), (1, 1, 4097, 2),
            (1, 2, 4096, 2), (1, 1, 4096, 7200001),
        ]:
            owner, peer = self.owner()
            if token is not None:
                self.stage(owner, token, ready, confidence=confidence)
            peer.send(self.result(1))
            self.assertEqual(owner.sample(1, deadline, 2556, 127, deadline=deadline), 2556)
            self.assertTrue(owner.aborted)

    def test_new_scan_invalidates_previous_and_cannot_reuse_capture(self):
        for capture in (0, 1):
            owner, peer = self.owner()
            self.assertTrue(self.stage(owner, 1, 0))
            self.assertFalse(owner.verify_scan(2, 1, capture, [(1, 1), (2, 2), (3, 1)],
                                               [1, 1], confidence=0))
            self.assertEqual(owner.aborted, capture == 0)
            peer.send(self.result(1))
            self.assertEqual(owner.sample(1, 2, 2556, 127, deadline=2), 2556)
            self.assertTrue(owner.aborted)

    def test_matching_scan_still_respects_move_bound(self):
        owner, peer = self.owner()
        self.assertTrue(self.stage(owner, 1, 0, 3070))
        peer.send(self.result(1, position=3070))
        self.assertEqual(owner.sample(1, 1, 2556, 127, deadline=1), 2556)
        self.assertTrue(owner.aborted)

    def test_duplicate_still_advances_clock_and_early_request_is_fixed(self):
        owner, peer = self.owner()
        peer.send(self.result(1, source=GUEST, position=2556))
        self.assertEqual(owner.sample(1, 1, 2556, 127, deadline=1), 2556)
        self.assertTrue(self.stage(owner, 2, 2))
        self.assertIsNone(owner.sample(1, 10, 2556, 127, deadline=1))
        peer.send(self.result(2))
        self.assertEqual(owner.sample(2, 9, 2556, 127, deadline=9), 2556)
        self.assertTrue(owner.aborted)
        for guest, budget, deadline in [(2556, 127, 2), (2556, 127, 11),
                                        (2558, 127, 10), (2556, 128, 10)]:
            owner, peer = self.owner()
            self.assertTrue(self.stage(owner, 1, 0))
            peer.send(self.result(1))
            self.assertIsNone(owner.sample(1, 1, 2556, 127, deadline=10))
            self.assertIsNone(owner.sample(1, 2, guest, budget, deadline=deadline))
            self.assertEqual(owner.sample(1, 10, guest, budget, deadline=deadline), 2556)
            self.assertTrue(owner.aborted)

    def test_invalid_requests_clock_reversal_and_stale_result(self):
        owner, peer = self.owner()
        self.assertIsNone(owner.sample(0, 1, 2556, 127, deadline=1))
        peer.send(self.result(1))
        self.assertTrue(self.stage(owner, 1, 2))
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
        self.assertTrue(self.stage(owner, 1, 8))
        self.assertIsNone(owner.sample(1, 9, 2556, 127, deadline=10))
        self.assertEqual(owner.sample(1, 10, 2556, 127, deadline=10), 2868)
        peer.send(self.result(2))
        self.assertTrue(self.stage(owner, 2, 899999))
        self.assertEqual(owner.sample(2, 900001, 2556, 127, deadline=900000), 2556)
        self.assertTrue(owner.aborted)

    def test_completed_return_and_limits(self):
        owner, peer = self.owner()
        for token, tick, position, source in [
            (1, 0, 2556, GUEST), (2, 1, 2868, PROPOSAL), (3, 800001, 2044, PROPOSAL)
        ]:
            if source == PROPOSAL:
                self.assertTrue(self.stage(owner, token, tick-1, position))
            peer.send(self.result(token, position=position, source=source))
            self.assertEqual(owner.sample(token, tick, 2556, 127, deadline=tick), position)
            self.assertIsNone(owner.sample(token, tick, 2556, 127, deadline=tick))
            self.assertFalse(owner.aborted)
        self.assertTrue(self.stage(owner, 4, 800001))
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
                self.assertTrue(self.stage(owner, 1, 0))
                peer.send(packet)
                self.assertEqual(owner.sample(1, 1, 2556, 127, deadline=1), 2556)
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
        self.assertTrue(self.stage(new, 3, 799999))
        fresh.send(self.result(3))
        self.assertEqual(new.sample(3, 800000, 2556, 127, deadline=800000), 2868)
        fresh.send(self.result(4))
        self.assertTrue(self.stage(new, 4, 1599999))
        new.abort()
        self.assertEqual(new.sample(4, 1600000, 2556, 127, deadline=1600000), 2556)
