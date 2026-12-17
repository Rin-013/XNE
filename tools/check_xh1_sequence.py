"""Replay virtual AF-C drives through S1 release, holding later requests fixed."""
import csv
import json
import socket

from .check_xh1_interrupt import DATA, records
from .xh1_live_view import FRAME, RELEASE, score_tracking, travel_position
from .xh1_watchdog import STOP, SelectionWatchdog

RENDERS = range(2_786_400_000, 3_060_800_001, FRAME)


def drives(profile):
    with (DATA / "xh1-af-sequence.csv").open() as file:
        rows = [tuple(map(int, fields)) for name, *fields in list(csv.reader(file))[1:]
                if name == profile]
    previous, ready = 256, 0
    for start, origin, goal, end in rows:
        if not ready <= start < end or origin != previous:
            raise ValueError("Discontinuous archived drives")
        previous, ready = goal, end
    if not rows or ready < RELEASE:
        raise ValueError("Incomplete archived sequence")
    return rows


def decisions(profile, rows, *, drop=None, gaussian=False):
    """Advance one watchdog lazily. Never use scans after a change."""
    scans = [item for item in records(gaussian=gaussian) if item[0]["run"] == profile + "_1"]
    if len(scans) != 2:
        raise ValueError("Expected both archived decisions")
    requests = {t: goal for t, _, goal, _ in rows}
    channel, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with channel, peer:
        owner = SelectionWatchdog(channel, max_delta=512, min_interval=FRAME,
                                  max_age=9*FRAME, min_confidence=3072, gaussian=gaussian)
        for index, (scan, timing, result) in enumerate(scans):
            tick, token, guest = scan["tick"], result[0], scan["guest"]
            if requests.get(tick) != guest:
                raise ValueError("Unpaired scan and virtual drive")
            owner.verify_scan(token, int(timing["decision"]), int(timing["frame"]),
                              scan["points"], scan["later"], confidence=4096)
            if index != drop:
                peer.send(STOP.pack(*result))
            picked = owner.sample(token, tick, 2*guest, 512, deadline=tick)
            if picked is None or picked % 2:
                raise ValueError("Invalid virtual position")
            yield tick, guest, picked//2
            if picked != 2*guest:
                return


def selection(profile, rows, *, drop=None, gaussian=False):
    for tick, guest, chosen in decisions(profile, rows, drop=drop, gaussian=gaussian):
        if chosen != guest:
            return {tick: chosen}
    return {}


def render(rows, change):
    """All drives here settle before the next request. Carry the new endpoint."""
    motions = []
    position = rows[0][1]
    for start, _, goal, end in rows:
        goal = change.get(start, goal)
        motions.append((start, position, goal, end))
        position = goal
    index = 0
    for tick in RENDERS:
        while index+1 < len(motions) and motions[index+1][0] <= tick:
            index += 1
        yield tick, travel_position(tick, *motions[index])


def compare():
    reference = json.loads((DATA / "xh1-af-tracking.json").read_text())["runs"]
    for profile, original in reference.items():
        rows = drives(profile)
        baseline = score_tracking(render(rows, {}), profile)
        if any(original[key] != value for key, value in baseline.items()):
            raise ValueError("Replay disagrees with archived tracking")
        change = selection(profile, rows)
        result = score_tracking(render(rows, change), profile)
        yield dict(profile=profile, change=change, baseline=baseline, replay=result)


if __name__ == "__main__":
    for row in compare():
        print(json.dumps(row))
