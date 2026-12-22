"""Bounded virtual braking and transfer to a new guest request."""
from math import ceil
import os
import socket
import unittest

from tools.check_xh1_interrupt import launch, records
from tools.xh1_travel import FRAME, PROFILES, UPPER, Profile, interrupt, plan, tracking


class BrakingTests(unittest.TestCase):
    def test_remaining_distance_survives_close_to_lower_limit(self):
        for p in PROFILES.values():
            m = plan(0, 0, p, 0)
            t = m.duration*(1-2**-28)
            x, speed = m.sample(t)
            self.assertLess(speed, 0)
            self.assertGreater(x, 0)
            self.assertTrue(0 <= interrupt(m, t, p).position <= x)

    def test_brake_both_ways_and_near_stops(self):
        for p in PROFILES.values():
            for start, goal in ((0, UPPER), (UPPER, 0), (1, 0), (2047, UPPER)):
                m = plan(goal, goal, p, 0, origin=start)
                self.assertEqual(m.travel(m.duration), abs(goal-start))
                for phase in (0, .05, .5, .9, .99, 1, 1.1):
                    t = phase*m.duration
                    h = interrupt(m, t, p)
                    x, v = m.sample(t)
                    self.assertEqual(h.sample(t), (x, v))
                    self.assertEqual(h.sample(t/2), m.sample(t/2))
                    self.assertLessEqual(h.rest, m.duration + 1e-10)
                    self.assertGreaterEqual(h.ready, t)
                    self.assertGreaterEqual(h.ready, h.rest + p.pause)
                    self.assertTrue(min(start, goal) <= h.position <= max(start, goal))
                    self.assertAlmostEqual(2*p.acceleration*abs(h.position-x), v*v, places=8)
                    if v:
                        mid, speed = h.sample((t+h.rest)/2)
                        self.assertAlmostEqual(speed, v/2)
                        self.assertAlmostEqual(mid, x + .75*(h.position-x))
                    for time in (h.rest, h.ready, h.ready+10):
                        self.assertEqual(h.sample(time), (h.position, 0.))

    def test_invalid_models_and_no_room_to_stop(self):
        p = PROFILES["pause"]
        with self.assertRaises(ValueError):
            plan(100, 100, p, 0, origin=-1)
        m = plan(0, 0, p, 0)
        for invalid in (Profile(320, 1, 0), Profile(1, 360, 0), Profile(320, 360, -1)):
            with self.assertRaises(ValueError):
                interrupt(m, m.duration/2, invalid)

    def test_queued_tracking_cancelled_before_or_during_dwell(self):
        p = PROFILES["pause"]
        m = plan(100, 164, p, 64)
        for t in (1, m.duration, m.restart-.01, m.restart):
            h = interrupt(m, t, p)
            self.assertEqual(h.sample(t), m.sample(t))
            self.assertEqual(h.sample(20), (h.position, 0))
            if t >= m.duration:
                self.assertEqual((h.position, h.rest, h.ready), (100, m.duration, m.restart))
            else:
                self.assertGreater(h.position, 100)

    def test_stop_in_each_tracking_phase_and_both_directions(self):
        for p in PROFILES.values():
            for rate in (-64, 64):
                m = tracking(1408, 4, rate, p)
                end = m.restart + m.brake + m.ramp
                for offset in (m.ramp/2, 1, m.brake, m.brake+m.ramp/2, 4):
                    t = m.restart + offset
                    x, v = m.sample(t)
                    h = interrupt(m, t, p)
                    self.assertEqual(h.sample(t), (x, v))
                    self.assertAlmostEqual(h.position, x + v*abs(v)/(2*p.acceleration))
                    self.assertAlmostEqual(h.rest, min(end, t + abs(v)/p.acceleration))
                    self.assertEqual(h.sample(h.ready+1), (h.position, 0))
                    if offset >= m.brake:
                        self.assertEqual(h.position, m.final)

    def test_tracking_stop_near_limits_and_short_windows(self):
        for p in PROFILES.values():
            for start, rate in ((6.5, -64), (4.5, -64), (UPPER-4.5, 64)):
                m = tracking(start, 4, rate, p)
                h = interrupt(m, m.restart + .99*(m.brake + m.ramp), p)
                self.assertTrue(0 <= h.position <= UPPER)
                self.assertAlmostEqual(h.position, 0 if rate < 0 else UPPER)
            for window in (0, .1, .5, .75, 1):
                m = tracking(1408, 4, 64, p, window=window)
                if window <= p.pause:
                    self.assertEqual(m.velocity, 0)
                else:
                    self.assertLessEqual(m.brake+m.ramp+p.pause, window+1e-12)
                    self.assertLessEqual(m.ramp, m.brake+1e-12)
                    self.assertLessEqual(m.velocity, 64)


@unittest.skipUnless(os.name == "posix", "Local ARM return replay")
class InterruptTests(unittest.TestCase):
    def launch(self, token):
        channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(channel.close)
        self.addCleanup(peer.close)
        return launch(channel, peer, list(records())[token-1], PROFILES["pause"])

    def test_original_guest_motion_survives_abort(self):
        for i in range(1, 21):
            d = self.launch(i)
            self.assertEqual(d.substituted, i in (4, 8))
            if d.substituted:
                continue
            self.assertFalse(d.start_tracking(64, capture=3, arrival=3.5))
            d.owner.abort()
            self.assertEqual(d.poll(1), d.motion.sample(1))
            self.assertEqual(d.poll(10), d.motion.sample(10))
            self.assertIsNone(d.halt)

    def test_only_timely_feedback_can_start_tracking(self):
        for offset, delay, rate in ((.25, None, 64), (1, .1, 64), (.25, .25, 64),
                                    (.25, -.1, 64), (.25, .1, 65), (.25, .1, -65)):
            d = self.launch(4)
            t = d.motion.restart-offset
            arrival = t+delay if delay is not None else None
            self.assertFalse(d.start_tracking(rate, capture=t, arrival=arrival))
            self.assertTrue(d.owner.aborted)
            self.assertFalse(d.start_tracking(64, capture=t, arrival=t))
            self.assertEqual(d.poll(8), (1434, 0))

    def test_expiry_cannot_be_reversed_by_late_feedback(self):
        d = self.launch(4)
        t = d.motion.restart
        self.assertTrue(d.start_tracking(64, capture=t-.25, arrival=t-.125, limit_to_feedback=False))
        self.assertTrue(d.refresh(t+.25, t+.5))
        self.assertFalse(d.refresh(t+.25, t+.75))
        self.assertFalse(d.refresh(t+1, t+1.25))
        self.assertTrue(d.owner.aborted)
        self.assertAlmostEqual(d.halt.position, 1434+64*1.25)
        self.assertFalse(d.refresh(t+1.5, t+1.75))
        self.assertEqual(d.poll(12), (d.halt.position, 0))

    def test_no_poll_until_next_guest_command(self):
        for limited in (False, True):
            d = self.launch(8)
            t = d.motion.restart
            self.assertTrue(d.start_tracking(-64, capture=t-.25, arrival=t-.125,
                                             limit_to_feedback=limited))
            tick = 3029827094
            self.assertEqual(d.handoff(9, tick, 4096, deadline=tick), limited)
            self.assertTrue(d.owner.aborted)
            if limited:
                self.assertEqual(d.poll(15), (2048, 0))
            else:
                self.assertEqual(d.poll(15), (d.halt.position, 0))
                self.assertFalse(d.handoff(9, tick+10*FRAME, 4096, deadline=tick+10*FRAME))

    def test_abort_brakes_once_and_waits_for_fresh_guest(self):
        d = self.launch(4)
        d.owner.abort()
        self.assertEqual(d.poll(1), d.motion.sample(1))
        h = d.halt
        d.owner.abort()
        self.assertEqual(d.poll(h.rest), (h.position, 0))
        self.assertIs(d.halt, h)
        ready = d.epoch + ceil(h.ready*FRAME)
        self.assertFalse(d.handoff(5, ready-1, 2556, deadline=ready-1))
        self.assertFalse(d.handoff(5, ready, 2556, deadline=ready))
        self.assertFalse(d.handoff(6, ready, 2556, deadline=ready-1))
        self.assertFalse(d.handoff(7, ready, 4097, deadline=ready))
        self.assertEqual(d.poll(10), (h.position, 0))
        self.assertFalse(d.handoff(8, ready, 2556, deadline=ready))
        tick = d.epoch + 10*FRAME
        # The new guest target can be different, even in the opposite direction.
        self.assertTrue(d.handoff(9, tick, 4000, deadline=tick))
        self.assertEqual(d.poll(10), (h.position, 0))
        self.assertGreater(d.poll(11)[1], 0)
        self.assertEqual(d.poll(20), (2000, 0))
        self.assertTrue(d.owner.aborted)
        self.assertFalse(d.handoff(10, tick+1, 2556, deadline=tick+1))

    def test_missing_reply_trips_watchdog_during_motion(self):
        d = self.launch(8)
        tick = d.epoch + FRAME
        self.assertEqual(d.owner.sample(9, tick, 2556, 512, deadline=tick), 2556)
        self.assertTrue(d.owner.aborted)
        with self.assertRaises(ValueError):
            d.poll(.75)
        d.poll(1.25)
        self.assertEqual(d.halt.detected, 1.25)
        self.assertFalse(d.handoff(9, tick, 2556, deadline=tick))
        self.assertEqual(d.poll(8), (d.halt.position, 0))
        with self.assertRaises(ValueError):
            d.poll(1)
        later = d.epoch + 8*FRAME
        self.assertTrue(d.handoff(10, later, 2556, deadline=later))
        self.assertEqual(d.poll(20), (1278, 0))

    def test_guest_arriving_at_detection_cannot_queue_a_restart(self):
        d = self.launch(4)
        d.owner.abort()
        tick = d.epoch + FRAME
        self.assertFalse(d.handoff(5, tick, 2556, deadline=tick))
        later = tick + 3*FRAME
        self.assertFalse(d.handoff(5, later, 2556, deadline=later))
        self.assertEqual(d.poll(4), (d.halt.position, 0))
        self.assertIsNone(d.returned)
