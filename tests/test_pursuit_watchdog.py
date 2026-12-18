"""Independent, nonblocking fallback for the simulated paired-view tracker."""
import os
import select
import shutil
import signal
import socket
import subprocess
import unittest
from unittest.mock import patch

from tests.test_phase import stream
from tools.check_xh1_sequence import drives
from tools.pursuit_watchdog import (FRAME, JOB, LIMIT, PAIR, READ_PAUSE, RETURN, UNIT, WINDOW,
                                    PursuitWatchdog, native_worker)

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
    def connection(self):
        local, peer = socket.socketpair()
        self.addCleanup(local.close)
        self.addCleanup(peer.close)
        local.setblocking(False)
        return local, peer

    def attach(self, w):
        w.channel, primary = self.connection()
        w.verifier, replica = self.connection()
        return primary, replica

    def staged(self, packet=None, *, origin=ORIGIN, frame=0, phase=0):
        w = PursuitWatchdog(phase=phase)
        self.peers = self.attach(w)
        self.assertTrue(w.submit(frame, 1, origin, 4, pulse(lag=1)))
        for peer in self.peers:
            self.assertEqual(peer.recv(JOB.size+PAIR), JOB.pack(frame+1, 1, origin, 4)+pulse(lag=1))
            if packet is not None:
                peer.sendall(packet)
        return w

    def test_read_requires_a_whole_fresh_exposure_even_after_restart(self):
        for duration in (1, 4):
            for shift in (-1, 0, 1):
                w = PursuitWatchdog(phase=FRAME//8)
                tick = w.capture_tick(2)
                start = tick-duration*(FRAME//8)
                self.attach(w)
                self.assertTrue(w.observe_contrast(1))
                self.assertTrue(w.observe_contrast(start-READ_PAUSE+shift))
                w._retire()
                peers = self.attach(w)
                self.assertTrue(w.submit(2, 1, ORIGIN, duration, pulse(lag=1)))
                for peer in peers:
                    peer.sendall(RETURN.pack(3, 1, 103*UNIT))
                self.assertTrue(w.collect(tick+1))
                expected = (ORIGIN+103*UNIT, True) if shift < 0 else (ORIGIN, False)
                self.assertEqual(w.decide(2, tick+WINDOW, 1, ORIGIN, ORIGIN), expected)

    def test_read_never_masks_guest_travel_fault_or_handoff(self):
        for packet in (None, RETURN.pack(1, 1, 103*UNIT)):
            w = self.staged(packet)
            self.assertEqual(w.collect(1), packet is not None)
            self.assertTrue(w.observe_contrast(WINDOW))
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
            self.assertIsNone(w.channel)
            self.assertGreater(w.settled, WINDOW)
            self.assertTrue(w.observe_contrast(WINDOW+1))
            self.assertFalse(w.yield_to_guest(WINDOW+2))
            self.assertTrue(w.aborted)
        w = self.staged(RETURN.pack(1, 1, 103*UNIT))
        self.assertTrue(w.observe_contrast(1))
        self.assertTrue(w.collect(2))
        self.assertTrue(w.yield_to_guest(3))
        self.assertFalse(w.observe_contrast(FRAME))
        self.assertIsNone(w.decide(0, FRAME, 1, ORIGIN, ORIGIN))
        self.assertIsNotNone(w.handoff)
        self.assertFalse(w.observe_contrast(FRAME-1))
        self.assertTrue(w.aborted)

    def test_phase_moves_capture_and_deadline_together(self):
        for invalid in (-1, True, .125, FRAME-WINDOW):
            with self.assertRaises(ValueError):
                PursuitWatchdog(phase=invalid)
        packet = RETURN.pack(1, 1, 103*UNIT)
        for phase in (FRAME//16, FRAME//8):
            w = self.staged(packet, phase=phase)
            self.assertEqual(w.tick, phase)
            self.assertTrue(w.collect(phase+WINDOW-1))
            self.assertIsNone(w.decide(0, phase+WINDOW-1, 1, ORIGIN, GUEST))
            self.assertEqual(w.decide(0, phase+WINDOW, 1, ORIGIN, GUEST), (ORIGIN+103*UNIT, True))
            self.assertFalse(w.submit(2, 2, ORIGIN+103*UNIT, 4, pulse()))
            w = self.staged(packet, phase=phase)
            self.assertFalse(w.collect(phase+WINDOW))
            self.assertEqual(w.decide(0, phase+WINDOW, 1, ORIGIN, GUEST), (GUEST, False))

    def test_shifted_exposure_obeys_unshifted_guest_feedback(self):
        for offset in (-1, 0):
            phase = FRAME//8
            w = self.staged(phase=phase)
            self.assertTrue(w.yield_to_guest(phase+WINDOW))
            self.assertFalse(w.submit(2, 1, ORIGIN, 4, pulse()))
            self.assertEqual(w.tick, 2*FRAME+phase)
            reply = 4*FRAME+phase-FRAME//2+offset
            self.assertTrue(w.confirm_guest(reply, 2, GUEST, start=FRAME, end=3*FRAME,
                                            destination=GUEST))
            self.attach(w)
            self.assertEqual(w.submit(4, 2, GUEST, 4, pulse()), offset < 0)

    def test_both_arrival_orders_and_missing_replies(self):
        packet = RETURN.pack(1, 1, 103*UNIT)
        for side in (0, 1):
            for delay in (-1, 0, None):
                w = self.staged()
                self.peers[side].sendall(packet)
                self.assertFalse(w.collect(1))
                if delay is not None:
                    self.peers[1-side].sendall(packet)
                    self.assertEqual(w.collect(WINDOW+delay), delay == -1)
                expected = (ORIGIN+103*UNIT, True) if delay == -1 else (GUEST, False)
                self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), expected)
                if delay != -1:
                    self.assertIsNone(w.channel)
                    self.assertIsNone(w.verifier)

    def test_one_corrupt_reply_or_late_duplicate_discards_both_histories(self):
        packet = RETURN.pack(1, 1, 103*UNIT)
        for side in (0, 1):
            for bad in (RETURN.pack(1, 1, 103*UNIT+1), RETURN.pack(1, 2, 103*UNIT),
                        RETURN.pack(1, 1, -103*UNIT), packet[:-1], b""):
                w = self.staged()
                self.peers[1-side].sendall(packet)
                if bad:
                    self.peers[side].sendall(bad)
                else:
                    self.peers[side].close()
                self.assertFalse(w.collect(1))
                self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
                self.assertIsNone(w.channel)
                self.assertIsNone(w.verifier)
            for extra in (packet, b""):
                w = self.staged(packet)
                self.assertTrue(w.collect(1))
                if extra:
                    self.peers[side].sendall(extra)
                else:
                    self.peers[side].close()
                self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
                self.assertIsNone(w.channel)
                self.assertIsNone(w.verifier)

    def test_each_single_bit_fault_preserves_the_guest(self):
        # Final replies only. Prior frames are exercised in the process tests.
        guest = ORIGIN-8*UNIT
        for sequence, used, delta in ((1, 1, 103*UNIT), (1, 1, -103*UNIT), (1, 1, 0),
                                      (1, 0, 0), (2, 1, 42*UNIT), (2, 1, 123353648),
                                      (2, 2, 204*UNIT), (8, 6, 211*UNIT)):
            packet = RETURN.pack(sequence, used, delta)
            frame = sequence-1
            deadline = frame*FRAME+WINDOW
            for side in (0, 1):
                for bit in range(8*RETURN.size):
                    with self.subTest(packet=packet, side=side, bit=bit):
                        w = self.staged(frame=frame)
                        bad = bytearray(packet)
                        bad[bit//8] ^= 1 << (bit % 8)
                        self.peers[side].sendall(bad)
                        self.peers[1-side].sendall(packet)
                        self.assertFalse(w.collect(deadline-1))
                        self.assertEqual(w.decide(frame, deadline, 1, ORIGIN, guest), (guest, False))
                        self.assertIsNone(w.channel)
                        self.assertIsNone(w.verifier)
                    self.doCleanups()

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

    def test_unrelated_decision_cannot_hide_a_clock_reversal(self):
        w = self.staged(RETURN.pack(1, 1, 103*UNIT))
        self.assertIsNone(w.decide(1, WINDOW+1, 1, ORIGIN, GUEST))
        self.assertFalse(w.collect(WINDOW-1))
        self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
        self.assertTrue(w.aborted)

    def test_proposal_cannot_mask_a_guest_move_outside_the_fixture(self):
        w = self.staged(RETURN.pack(1, 1, 103*UNIT))
        self.assertTrue(w.collect(1))
        far = ORIGIN+300*UNIT
        self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, far), (far, False))
        self.assertTrue(w.aborted)

    def test_hold_and_abstention_never_cancel_guest_motion(self):
        for count in (0, 1):
            w = self.staged(RETURN.pack(1, count, 0))
            self.assertTrue(w.collect(1))
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
            self.assertIsNone(w.channel)

    def test_mode_preempts_staged_or_partial_work_including_deadline_ties(self):
        packet = RETURN.pack(1, 1, 103*UNIT)
        for tick in (WINDOW-1, WINDOW):
            for replies in (0, 1, 2):
                w = self.staged()
                for peer in self.peers[:replies]:
                    peer.sendall(packet)
                self.assertEqual(w.collect(1), replies == 2)
                self.assertTrue(w.yield_to_guest(tick))
                self.assertIsNone(w.pending)
                self.assertEqual(w.replies, [None, None])
                self.assertFalse(w.collect(tick))
                self.assertIsNone(w.decide(0, WINDOW, 1, ORIGIN, GUEST))
                self.assertFalse(w.submit(1, 1, ORIGIN, 4, pulse()))
                self.assertIsNone(w.pending)
                with self.assertRaises(RuntimeError), w.worker():
                    pass
                self.assertFalse(w.aborted)

    def test_confirmation_cannot_use_an_old_pose_or_unmatched_reply(self):
        for start, end, tick, pose, origin in (
                (WINDOW, FRAME, 2*FRAME, 2, GUEST), (FRAME, FRAME, 2*FRAME, 2, GUEST),
                (FRAME, 2*FRAME, 2*FRAME, 2, GUEST), (FRAME, 2*FRAME, 3*FRAME, 1, GUEST),
                (FRAME, 2*FRAME, 3*FRAME, 2, GUEST+1), (FRAME, 2*FRAME, 3*FRAME, True, GUEST)):
            w = self.staged()
            self.assertTrue(w.yield_to_guest(WINDOW-1))
            self.assertTrue(w.yield_to_guest(WINDOW))
            self.assertFalse(w.confirm_guest(tick, pose, origin, start=start, end=end, destination=GUEST))
            self.assertIsNotNone(w.handoff)
            self.assertFalse(w.submit(4, 2, GUEST, 4, pulse()))
            self.assertIsNone(w.pending)

    def test_confirmation_pins_new_pose_and_strict_exposure_start(self):
        for offset, pose, origin, ok in ((0, 2, ORIGIN, False), (-1, 1, ORIGIN, False),
                                         (-1, 2, GUEST, False), (-1, 2, ORIGIN, True)):
            w = self.staged()
            self.assertTrue(w.yield_to_guest(WINDOW))
            # A return to the same numeric position is still a fresh pose.
            reply = 4*FRAME-FRAME//2+offset
            self.assertTrue(w.confirm_guest(reply, 2, ORIGIN, start=FRAME, end=3*FRAME,
                                            destination=ORIGIN))
            self.attach(w)
            self.assertEqual(w.submit(4, pose, origin, 4, pulse()), ok)

    def test_handoff_cannot_clear_abort_or_undo_committed_motion(self):
        w = self.staged()
        self.assertTrue(w.yield_to_guest(WINDOW))
        w.abort()
        self.assertFalse(w.confirm_guest(3*FRAME, 2, GUEST, start=FRAME, end=2*FRAME,
                                         destination=GUEST))
        self.assertTrue(w.aborted)
        w = self.staged(RETURN.pack(1, 1, 103*UNIT))
        self.assertTrue(w.collect(1))
        self.assertTrue(w.decide(0, WINDOW, 1, ORIGIN, GUEST)[1])
        self.assertFalse(w.yield_to_guest(WINDOW+1))
        self.assertTrue(w.aborted)
        self.assertEqual(w.expected, (1, ORIGIN+103*UNIT, True))

    def test_guest_move_survives_timeout_hold_and_worker_replacement(self):
        for packet in (None, RETURN.pack(1, 0, 0), RETURN.pack(1, 1, 0)):
            for frame, pose, origin, ok in ((1, 2, GUEST, False), (2, 1, GUEST, False),
                                            (2, 2, ORIGIN, False), (2, 2, GUEST, True)):
                w = self.staged(packet)
                self.assertEqual(w.collect(1), packet is not None)
                self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (GUEST, False))
                self.assertIsNone(w.channel)
                self.attach(w)
                self.assertEqual(w.submit(frame, pose, origin, 1, pulse()), ok)

    def test_late_launch_and_unmodeled_guest_travel(self):
        w = self.staged()
        self.assertEqual(w.decide(0, WINDOW+FRAME//2, 1, ORIGIN, GUEST), (GUEST, False))
        self.attach(w)
        self.assertFalse(w.submit(2, 2, GUEST, 4, pulse()))
        w = self.staged()
        self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, 0), (0, False))
        self.assertTrue(w.aborted)

    def test_settling_at_a_fraction_of_a_tick(self):
        # The larger move settles 0.0016 ticks after exposure start.
        for frame in (0, 2**24, 2**32-4):
            for delta, ok in ((52022476, True), (52022477, False)):
                w = self.staged(RETURN.pack(frame+1, 1, delta), frame=frame)
                self.assertTrue(w.collect(frame*FRAME+1))
                self.assertTrue(w.decide(frame, frame*FRAME+WINDOW, 1, ORIGIN, ORIGIN)[1])
                self.assertEqual(w.submit(frame+2, 2, ORIGIN+delta, 4, pulse()), ok)


@unittest.skipUnless(os.name == "posix" and not os.environ.get("XNE_RUNNER")
                     and shutil.which(os.environ.get("CC", "cc")), "native POSIX worker")
class WorkerTests(unittest.TestCase):
    def test_silent_loss_after_a_short_move_clears_velocity(self):
        for sign in (-1, 1):
            for lag, frame, expect_lead in ((1, 2, True), (1, 3, False),
                                            (2, 3, True), (2, 4, False)):
                with self.subTest(sign=sign, lag=lag, frame=frame):
                    w = PursuitWatchdog()
                    with w.worker():
                        self.stage(w, 0, pulse(lag=sign*lag))
                        dest, changed = w.decide(0, WINDOW, 1, ORIGIN, ORIGIN)
                        self.assertTrue(changed)
                        first = (w.settled + FRAME//8 + FRAME-1)//FRAME
                        self.assertEqual(frame == first, expect_lead)
                        tick = frame*FRAME
                        duration = 4 if tick-FRAME//2 >= w.settled else 1
                        self.assertTrue(w.submit(frame, 2, dest, duration, pulse(lag=sign)))
                        for channel in (w.channel, w.verifier):
                            self.assertTrue(select.select([channel], [], [], 5)[0])
                        self.assertTrue(w.collect(tick+WINDOW-1))
                        target, changed = w.decide(frame, tick+WINDOW, 2, dest, dest)
                        self.assertTrue(changed)
                        distance = sign*(target-dest)
                        if expect_lead:
                            self.assertGreater(distance, 103*UNIT)
                        else:
                            self.assertEqual(distance, 103*UNIT)

    def test_read_veto_drops_the_proposal_and_uses_the_next_view(self):
        for fresh in (pulse(), pulse(lag=-1), pulse(48)):
            w = PursuitWatchdog()
            with w.worker():
                for frame in (0, 1):
                    self.stage(w, frame, pulse(48))
                    deadline = frame*FRAME+WINDOW
                    if frame:
                        self.assertTrue(w.observe_contrast(deadline))
                        self.assertEqual(w.replies[0], RETURN.pack(2, 1, 42*UNIT))
                    self.assertEqual(w.decide(frame, deadline, 1, ORIGIN, ORIGIN), (ORIGIN, False))
                self.stage(w, 2, fresh)
                dest, changed = w.decide(2, 2*FRAME+WINDOW, 1, ORIGIN, ORIGIN)
                if fresh == pulse(lag=-1):
                    self.assertTrue(changed)
                    self.assertLess(dest, ORIGIN)
                else:
                    self.assertEqual((dest, changed), (ORIGIN, False))
                if fresh == pulse(48):
                    self.stage(w, 3, fresh)
                    self.assertEqual(w.decide(3, 3*FRAME+WINDOW, 1, ORIGIN, ORIGIN),
                                     (ORIGIN+42*UNIT, True))

    def test_shifted_captures_preserve_original_scoring_times(self):
        try:
            import numpy as np
            import PIL
        except ImportError:
            self.skipTest("requires Pillow and NumPy")
        from tests.replay_phase import PHASES, track, views
        from tools.check_xh1_integration import correlated, generated, samples
        from tools.check_xh1_pursuit import DISC, MOVE, render

        texture = np.asarray(dict(generated(432000))[432001][0], float)
        mixed, fraction = views(texture, "occluded", [(MOVE-1, 1022), (MOVE, 1022)])
        self.assertEqual(fraction, .5)
        np.testing.assert_allclose(mixed, (render(texture, [2], scale=DISC)+128)/2)
        bank = correlated(432200)
        bank *= 3/bank.std()
        sensors = [samples(data, 432101, False) for data in (bank, bank*.5)]
        # A better final frame can hide the loss of a three-frame hold.
        results = [track(texture, "move", 1022, phase, *sensors) for phase in PHASES]
        self.assertEqual([r[-3:] for r in results], [(18, 401, 1), (5, 421, 0), (4, 435, 0)])

    def test_guest_event_wins_at_each_stage_of_shifted_exposure(self):
        from tests.replay_phase import decision, rescans
        _, _, row = next(rescans())
        for phase in (0, FRAME//16, FRAME//8):
            tick = row["frame"]+phase
            for trigger, expected in ((tick, "before_submit"), (tick+FRAME//16, "before_reply"),
                                      (tick+WINDOW, "before_launch"), (tick+WINDOW+1, "launched"),
                                      (None, "launched")):
                self.assertEqual(decision(row, phase, trigger), expected)
            self.assertEqual(decision(row, phase, row["mode"]), "before_reply" if phase == FRAME//8
                             else "before_launch")

    def test_read_slack_and_ordinary_recovery(self):
        from tests.replay_phase import decision, rescans
        rows = [r for _, _, r in rescans()]
        late = [r for r in rows if r["mode"] > r["frame"]+WINDOW]
        self.assertEqual(len(late), 4)
        for row in late:
            tied = row["read"]+99464
            self.assertEqual(tied, row["frame"]+WINDOW)
            for signal in ("mode", "drive"):
                self.assertEqual(decision(row, 0, row[signal], read=tied), "paused")
                self.assertEqual(decision(row, 0, row[signal], read=tied+1), "launched")
            self.assertEqual(decision(row, 0, None, read=tied), "resumed")

    def test_recorded_rescans_with_native_workers(self):
        from collections import Counter
        from tests.replay_rescan import replay
        rows = list(replay())
        self.assertEqual(len(rows), 80)
        for case in ("ready", "hold", "stall", "read"):
            group = [r for r in rows if r[1] == case]
            self.assertEqual(len({r[0] for r in group}), 11)
            self.assertEqual(sum(r[2] == 2 for r in group), 9)
            trigger = 3 if case == "read" else 4
            self.assertTrue(all(r[5] > 0 and (r[trigger] <= 0) == (r[6] == "preempted")
                                for r in group))
            counts = Counter(r[6] for r in group)
            if case == "read":
                self.assertEqual(counts, {"preempted": 20})
            else:
                self.assertEqual(counts, {"preempted": 16, "diverged" if case == "ready" else "held": 4})

    def test_verifier_launch_failure_reaps_primary_and_allows_retry(self):
        w = PursuitWatchdog()
        exe = native_worker()
        launch = subprocess.Popen
        children = []

        def fail_second(*args, **kwargs):
            if children:
                raise OSError("simulated verifier startup failure")
            children.append(launch(*args, **kwargs))
            return children[0]

        with patch("tools.pursuit_watchdog.subprocess.Popen", side_effect=fail_second):
            with self.assertRaises(OSError), w.worker([exe]):
                self.fail("Started with only one worker")
        self.assertIsNotNone(children[0].returncode)
        self.assertIsNone(w.channel)
        self.assertIsNone(w.verifier)
        with w.worker():
            self.stage(w, 0, pulse(lag=1))
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (ORIGIN+103*UNIT, True))

    def test_worker_protocol_and_private_history(self):
        exe = native_worker()
        faint = b"".join(JOB.pack(i, 1, ORIGIN, 4)+data
                         for i, data in enumerate(stream(5, 12, 8), 1))
        result = subprocess.run([exe], input=faint, capture_output=True, check=True)
        self.assertEqual(list(RETURN.iter_unpack(result.stdout)),
                         [(i, 0, 0) for i in range(1, 8)]+[(8, 6, 211*UNIT)])
        # A new worker cannot combine the final frame with a previous session.
        last = faint[-(JOB.size+PAIR):]
        result = subprocess.run([exe], input=last, capture_output=True, check=True)
        self.assertEqual(result.stdout, RETURN.pack(8, 0, 0))
        for invalid in (last[:JOB.size-1], last[:-1], JOB.pack(1, 1, LIMIT+1, 4)+pulse()):
            result = subprocess.run([exe], input=invalid, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")

    def stage(self, w, frame, data, *, origin=ORIGIN, late=False):
        self.assertTrue(w.submit(frame, 1, origin, 4, data))
        # Wait only to stage the control outside the simulated clock.
        for channel in (w.channel, w.verifier):
            self.assertTrue(select.select([channel], [], [], 10)[0])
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

    def test_restarting_after_a_move_keeps_the_pose_check(self):
        w = PursuitWatchdog()
        with w.worker():
            self.stage(w, 0, pulse(lag=1))
            self.assertEqual(w.decide(0, WINDOW, 1, ORIGIN, GUEST), (ORIGIN+103*UNIT, True))
        with w.worker():
            self.assertFalse(w.submit(3, 1, ORIGIN, 4, pulse()))
