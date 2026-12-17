"""Interrupt verified virtual approaches. Archived ARM returns only, no device I/O."""
import csv
from dataclasses import replace
import json
from math import ceil, isfinite
from pathlib import Path
import socket
import sys

from .xh1_travel import FRAME, PROFILES, UPPER, interrupt, plan, tracking
from .xh1_watchdog import PROPOSAL, STOP, SelectionWatchdog

DATA = Path(__file__).resolve().parents[1] / "evidence"


class VirtualDrive:
    """Replay one selector decision with an independent stop and guest handoff."""

    def __init__(self, owner, profile, token, tick, guest, budget, *, deadline):
        picked = owner.sample(token, tick, guest, budget, deadline=deadline)
        if picked is None:
            raise ValueError("No new selector decision")
        self.owner = owner
        self.epoch = tick
        self.profile = profile
        self.substituted = picked != guest
        self.motion = plan(picked/2, picked/2, profile, 0)
        self.halt = self.returned = None
        self.capture = None
        self.elapsed = 0.
        self.last_request = token

    def poll(self, elapsed):
        """Observe the abort latch at this many frame periods after launch."""
        if (not isfinite(elapsed) or elapsed < self.elapsed
                or elapsed < (self.owner.last_tick-self.epoch)/FRAME):
            raise ValueError("Invalid elapsed time")
        self.elapsed = elapsed
        if self.returned is not None:
            return self.returned.sample(elapsed - self.return_at)
        if self.capture is not None and elapsed >= self.capture + 1:
            self.owner.abort()
        if self.substituted and self.owner.aborted and self.halt is None:
            self.halt = interrupt(self.motion, elapsed, self.profile)
        if self.halt is not None:
            return self.halt.sample(elapsed)
        return self.motion.sample(elapsed)

    def start_tracking(self, rate, *, capture, arrival, limit_to_feedback=True, start=None):
        """At the scheduled restart, check a single synthetic tracking update.

        Times are relative to launch, in frame periods. A missed update leaves
        the lens stopped. No queued correction survives a failed check.
        """
        if start is None:
            start = self.motion.restart
        if not isfinite(start) or start < self.motion.restart:
            raise ValueError("Tracking cannot shorten the required dwell")
        if (not self.substituted or self.halt is not None or self.motion.velocity
                or self.elapsed > start):
            return False
        self.poll(start)
        if self.owner.aborted:
            return False
        x = self.motion.endpoint
        if (type(rate) is not int or not 0 < abs(rate) <= 64 or not 0 <= x+rate <= UPPER
                or type(capture) not in (float, int) or type(arrival) not in (float, int)
                or not start-1 < capture <= arrival < start):
            self.owner.abort()
            self.poll(start)
            return False
        window = capture + 1 - start if limit_to_feedback else None
        tail = tracking(x, self.motion.duration, rate, self.profile, window=window)
        self.motion = replace(tail, restart=start)
        if not self.motion.velocity:
            self.owner.abort()
            self.poll(start)
            return False
        self.capture = capture
        return True

    def refresh(self, capture, arrival):
        """Keep the watchdog current. A refresh cannot extend the programmed move."""
        if (self.capture is None or self.halt is not None
                or type(arrival) not in (float, int) or not isfinite(arrival)
                or arrival < self.elapsed):
            return False
        self.poll(arrival)
        if (self.owner.aborted or type(capture) not in (float, int)
                or not self.capture < capture <= arrival):
            return False
        self.capture = capture
        return True

    def handoff(self, token, tick, guest, *, deadline):
        """Only a new, on-time guest request after settling can leave the hold."""
        if (self.returned is not None or type(token) is not int
                or not self.last_request < token < 2**64):
            return False
        # Discard even a premature request. It cannot be saved for later.
        self.last_request = token
        if type(tick) is not int or tick < self.owner.last_tick:
            return False
        elapsed = (tick - self.epoch) / FRAME
        if elapsed < self.elapsed:
            return False
        if (self.substituted and token > self.owner.last_token and type(deadline) is int
                and tick == deadline and type(guest) is int and 0 <= guest <= 4096):
            # A new guest request also preempts tracking. Never queue it while busy.
            self.owner.abort()
        self.poll(elapsed)
        if (self.halt is None or type(deadline) is not int or tick != deadline
                or tick < self.epoch + ceil(self.halt.ready * FRAME)):
            return False
        value = self.owner.sample(token, tick, guest, 1, deadline=deadline)
        if value is None or value != guest:
            return False
        self.return_at = elapsed
        self.returned = plan(value/2, value/2, self.profile, 0, origin=self.halt.position)
        return True


def records(*, gaussian=False):
    scans = json.loads((DATA / "xh1-af-observer.json").read_text())
    source = "xne-arm-gaussian-returns.csv" if gaussian else "xne-arm-selector-returns.csv"
    with (DATA / "xh1-af-observer-timing.csv").open() as timing, \
            (DATA / source).open() as returns:
        for i, (scan, row, result) in enumerate(zip(scans, csv.DictReader(timing),
                                                    csv.DictReader(returns), strict=True), 1):
            if (i, scan["run"], scan["tick"]) != (int(result["token"]), row["run"], int(row["request"])):
                raise ValueError("Unpaired ARM return and scan")
            yield scan, row, tuple(map(int, result.values()))


def launch(channel, peer, record, profile):
    scan, timing, result = record
    owner = SelectionWatchdog(channel, max_delta=512, min_interval=FRAME,
                              max_age=9*FRAME, min_confidence=3072)
    token = result[0]
    owner.verify_scan(token, int(timing["decision"]), int(timing["frame"]),
                      scan["points"], scan["later"], confidence=4096)
    peer.send(STOP.pack(*result))
    return VirtualDrive(owner, profile, token, scan["tick"], 2*scan["guest"], 512,
                        deadline=scan["tick"])


def trial(record, profile, fraction, delay):
    scan, _, result = record
    token = result[0]
    channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with channel, peer:
        drive = launch(channel, peer, record, profile)
        if not drive.substituted:
            raise ValueError("Expected a verified override")
        fault = fraction * drive.motion.duration
        x, _ = drive.poll(fault)
        drive.owner.abort()
        drive.poll(fault + delay)
        halt = drive.halt
        # A hypothetical fresh guest request repeats the recorded destination.
        # The separate tracking replay uses the uninterrupted guest schedule.
        tick = drive.epoch + ceil(halt.ready * FRAME) + 1
        if not drive.handoff(token+1, tick, 2*scan["guest"], deadline=tick):
            raise ValueError("Failed to hand control back to the guest")
        back = drive.returned
        if (drive.poll(drive.return_at) != (halt.position, 0.)
                or drive.poll(drive.return_at + back.duration + 1/FRAME) != (scan["guest"], 0.)):
            raise ValueError("Guest motion missed its requested position")
        return (abs(x-halt.position), halt.rest-fault, halt.ready-fault, halt.position,
                (tick-drive.epoch)/FRAME + back.duration - fault)


def report(output):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["token", "run", "profile", "delay", "cases", "max_travel", "max_stop",
                     "max_ready", "min_position", "max_position", "max_guest_arrival"])
    for record in records():
        scan, _, result = record
        if result[-2] != PROPOSAL:
            continue
        for name, profile in PROFILES.items():
            for delay in (0, .25):
                cases = [trial(record, profile, i/128, delay) for i in range(129)]
                distance, stop, ready, position, arrival = zip(*cases, strict=True)
                values = max(distance), max(stop), max(ready), min(position), max(position), max(arrival)
                writer.writerow([result[0], scan["run"], name, delay, len(cases),
                                 *(round(v, 8) for v in values)])


if __name__ == "__main__":
    report(sys.stdout)
