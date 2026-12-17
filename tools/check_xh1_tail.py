"""Interrupt synthetic tracking and compare to the uninterrupted guest schedule."""
import argparse
import csv
import socket
import sys

from .check_xh1_interrupt import DATA, FRAME, PROFILES, launch, records
from .xh1_watchdog import PROPOSAL


def schedules():
    with (DATA / "xh1-af-next.csv").open() as file:
        follow = {row["run"]: row for row in csv.DictReader(file)}
    for record in records():
        scan, _, result = record
        if result[-2] != PROPOSAL:
            continue
        row = follow[scan["run"]]
        if (int(row["request"]), int(row["guest"])) != (scan["tick"], scan["guest"]):
            raise ValueError("Unpaired guest schedule")
        yield record, row


def replay_guest(drive, row):
    """Replay one fresh request. If busy, discard it and try the post-release one."""
    token = drive.last_request
    for index, key in enumerate(("next", "release"), 1):
        tick = int(row[key+"_tick"])
        pos = int(row[key+"_position"])
        if drive.handoff(token+index, tick, 2*pos, deadline=tick):
            if (drive.poll(drive.return_at) != (drive.halt.position, 0.)
                    or drive.poll(drive.return_at + drive.returned.duration + 1/FRAME) != (pos, 0.)):
                raise ValueError("Discontinuous guest handoff")
            return key
        if drive.handoff(token+index, tick+FRAME, 2*pos, deadline=tick+FRAME):
            raise ValueError("Reused a discarded guest request")
    raise ValueError("Still busy after release")


def sustain(drive, until):
    """Synthetic observations every half period, delivered one eighth period later."""
    arrival = drive.motion.restart + .5
    while arrival < until:
        if not drive.refresh(arrival-.125, arrival):
            raise ValueError("Timely tracking observation rejected")
        arrival += .5


def trial(record, row, profile, rate, delay, fraction):
    channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with channel, peer:
        drive = launch(channel, peer, record, profile)
        start = drive.motion.restart
        if not drive.start_tracking(rate, capture=start-.25, arrival=start-.125,
                                    limit_to_feedback=False):
            raise ValueError("Expected a synthetic tracking move")
        m = drive.motion
        fault = start + fraction*(m.brake+m.ramp)
        sustain(drive, fault)
        x, _ = drive.poll(fault)
        drive.owner.abort()
        detected = fault + delay
        drive.poll(detected)
        h = drive.halt
        # Later fault times are useful for mechanics only. Never backdate a request.
        next_at = (int(row["next_tick"])-drive.epoch)/FRAME
        received = replay_guest(drive, row) if detected <= next_at else None
        return (abs(h.position-x), max(0, h.rest-fault), h.ready-fault, h.position, received)


def report(output):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["run", "profile", "rate", "delay", "cases", "max_travel", "max_stop",
                     "max_ready", "min_position", "max_position", "next", "release", "unscored"])
    for record, row in schedules():
        for name, profile in PROFILES.items():
            for rate in (-64, 64):
                for delay in (0, .25):
                    cases = [trial(record, row, profile, rate, delay, i/128) for i in range(129)]
                    travel, stop, ready, pos, handoff = zip(*cases, strict=True)
                    values = max(travel), max(stop), max(ready), min(pos), max(pos)
                    writer.writerow([row["run"], name, rate, delay, len(cases),
                                     *(round(v, 8) for v in values),
                                     *(handoff.count(k) for k in ("next", "release", None))])


def windows(output):
    """Run with no poll after launch until the independently recorded next request."""
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["run", "profile", "rate", "limited", "update", "launched",
                     "travel_at_request", "ready_after_restart", "handoff"])
    for record, row in schedules():
        for name, profile in PROFILES.items():
            for rate in (-64, 64):
                for limited in (False, True):
                    for update in ("fresh", "missing", "late", "stale"):
                        channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
                        with channel, peer:
                            d = launch(channel, peer, record, profile)
                            start = d.motion.restart
                            capture = start - (1 if update == "stale" else .25)
                            arrival = None if update == "missing" else start - .125
                            if update == "late":
                                arrival = start
                            active = d.start_tracking(rate, capture=capture, arrival=arrival,
                                                      limit_to_feedback=limited)
                            pos, _ = d.motion.sample((int(row["next_tick"])-d.epoch)/FRAME)
                            travel = abs(pos-d.motion.endpoint)
                            ready = d.motion.ramp + d.motion.brake + profile.pause if active else 0
                            handoff = replay_guest(d, row)
                            writer.writerow([row["run"], name, rate, int(limited), update,
                                             int(active), round(travel, 8), round(ready, 8), handoff])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--windows", action="store_true", help="compare tracking without further polls")
    (windows if parser.parse_args().windows else report)(sys.stdout)
