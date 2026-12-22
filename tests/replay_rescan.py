"""Stress the host tracking handoff at recorded AF-C mode ticks. No guest I/O."""
import csv
import os
import select
import signal
import sys
from itertools import groupby

from tests.test_pursuit_watchdog import pulse
from tools.check_xh1_response import rescans
from tools.pursuit_watchdog import FRAME, RETURN, UNIT, WINDOW, PursuitWatchdog


def collect(owner, tick, expected=None):
    # Stage outside simulated time, as in bench_pursuit. This is not a
    # measurement of processing time or of the guest's image interface.
    for channel in owner.channel, owner.verifier:
        if not select.select([channel], [], [], 5)[0]:
            raise TimeoutError("Missing native reply")
    if not owner.collect(tick+FRAME//16):
        raise ValueError("Unexpected rejection")
    if expected is not None and owner.replies[0] != RETURN.pack(tick//FRAME+1, 1, expected*UNIT):
        raise ValueError("Unexpected staged correction")


def stage(owner, tick, pose, origin, pair, expected):
    if not owner.submit(tick//FRAME, pose, origin, 4, pair):
        raise ValueError("Could not dispatch a fresh settled exposure")
    collect(owner, tick, expected)


def window(owner, row, pose, case):
    tick = row["frame"]
    frame = tick//FRAME
    origin = row["position"]*UNIT
    # The alternative yields on *any* contrast read in this window.
    # A read alone does not establish that a scan will follow.
    trigger = row["read" if case == "read" else "mode"]
    deadline = tick+WINDOW
    pair = pulse(0 if case == "hold" else 48)
    if row["reply"] >= tick-3*FRAME//2 or tick+FRAME//16 >= trigger:
        raise ValueError("Invalid exposure or delivery timing")
    with owner.worker() as child:
        # One fine reading holds. A repeated reading would move 42 units.
        stage(owner, tick-FRAME, pose, origin, pair, 0)
        if owner.decide(frame-1, deadline-FRAME, pose, origin, origin) != (origin, False):
            raise ValueError("First sample reused an earlier confirmation")
        if case == "stall":
            os.kill(child.pid, signal.SIGSTOP)
            if not os.WIFSTOPPED(os.waitpid(child.pid, os.WUNTRACED)[1]):
                raise RuntimeError("Primary did not stop")
            if not owner.submit(frame, pose, origin, 4, pair) or owner.collect(tick+FRAME//16):
                raise ValueError("Stalled primary produced a decision")
        else:
            stage(owner, tick, pose, origin, pair, 0 if case == "hold" else 42)

        # Dispatch in timestamp order. Never supply the upcoming guest
        # destination as a short-step fallback, nor look ahead to veto a move.
        if trigger <= deadline:
            if not owner.yield_to_guest(trigger):
                raise ValueError("Could not yield to the guest")
            if owner.decide(frame, deadline, pose, origin, origin) is not None:
                raise ValueError("Retired decision escaped")
            result = "preempted"
        else:
            dest, changed = owner.decide(frame, deadline, pose, origin, origin)
            if changed:
                if case != "ready" or dest != origin+42*UNIT:
                    raise ValueError("Unexpected tracking move")
                return "diverged"  # No subsequent archived event is valid here.
            if case in ("ready", "read") or dest != origin or not owner.yield_to_guest(trigger):
                raise ValueError("Unexpected fallback")
            result = "held"
        if owner.channel or owner.verifier or owner.pending or owner.aborted:
            raise ValueError("Retired history is still active or abort latched")
        # The actual scan exceeds the short-step limits. It stays outside
        # the tracker. A poll on the following frame must not arm a job.
        if owner.submit(frame+1, pose, row["following"]*UNIT, 4, pair) or owner.pending:
            raise ValueError("Accepted input during the guest drive")
        return result


def replay():
    for run, records in groupby(rescans(), key=lambda item: item[0]):
        rows = list(records)
        for case in ("ready", "hold", "stall", "read"):
            owner = PursuitWatchdog()
            for pose, (_, destination, row) in enumerate(rows, 1):
                if pose > 1:
                    previous = rows[pose-2][2]
                    if not previous["drive"] < row["request"] or not owner.confirm_guest(
                            row["reply"], pose, row["position"]*UNIT, start=row["request"],
                            end=row["end"], destination=destination*UNIT):
                        raise ValueError("Could not resume on a confirmed guest approach")
                result = window(owner, row, pose, case)
                deadline = row["frame"]+WINDOW
                yield (run, case, pose, row["read"]-deadline, row["mode"]-deadline,
                       row["drive"]-deadline, result)
                if result == "diverged":
                    break


if __name__ == "__main__":
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("run", "case", "pose", "read_minus_deadline", "mode_minus_deadline",
                  "drive_minus_deadline", "result"))
    out.writerows(replay())
