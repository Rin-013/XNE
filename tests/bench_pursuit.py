"""Offline POSIX host timings. Keep the simulated clock independent of host load."""
import argparse
import csv
import os
import select
import signal
import sys
from time import perf_counter_ns as now

from tests.test_phase import stream
from tests.test_pursuit_watchdog import ORIGIN, pulse
from tools.pursuit_watchdog import FRAME, UNIT, WINDOW, PursuitWatchdog, native_worker


def sample(owner, frame, pair, change, *, position=ORIGIN, pose=1, stalled=False):
    deadline = frame*FRAME+WINDOW
    start = now()
    if not owner.submit(frame, pose, position, 4, pair):
        raise RuntimeError("Frame dispatch failed")
    sent = now()
    if not stalled:
        for channel in (owner.channel, owner.verifier):
            if not select.select([channel], [], [], 5)[0]:
                raise TimeoutError("Worker failed to respond")
    valid = owner.collect(deadline-1)
    staged = now()
    result = owner.decide(frame, deadline, pose, position, position)
    end = now()
    if valid == stalled or result != (position+change*UNIT, bool(change)):
        raise RuntimeError((frame, valid, result))
    return sent-start, staged-sent, end-staged, end-start


def trial(command, fine, faint):
    owner = PursuitWatchdog()
    start = now()
    with owner.worker(command) as child:
        sample(owner, 0, fine, 0)
        first = now()-start
        os.kill(child.pid, signal.SIGSTOP)
        if not os.WIFSTOPPED(os.waitpid(child.pid, os.WUNTRACED)[1]):
            raise RuntimeError("Worker was not suspended")
        stopped = now()
        sample(owner, 1, fine, 0, stalled=True)
        fallback = now()
    reaped = now()
    with owner.worker(command):
        # A leaked confirmation would move 42 units one frame too soon.
        sample(owner, 2, fine, 0)
        recovered = now()
        warm = sample(owner, 3, fine, 42)
        for i, pair in enumerate(faint):
            weak = sample(owner, 6+i, pair, 211 if i == 7 else 0,
                          position=ORIGIN+42*UNIT, pose=2)
    return (first, fallback-stopped, reaped-fallback, recovered-reaped, recovered-stopped,
            *warm, *weak)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", action="store_true", help="rebuild C in each Python child")
    parser.add_argument("--trials", type=int, default=32)
    args = parser.parse_args()
    fine, faint = pulse(48), list(stream(5, 12, 8))
    command = [sys.executable, "-m", "tools.pursuit_watchdog"] if args.python else None
    start = now()
    native_worker()  # The verifier is native even with a Python primary.
    print("setup_ns", now()-start, file=sys.stderr)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["trial", "start_ns", "fallback_ns", "reap_ns", "fresh_ns", "recovery_ns",
                  *(f"{mode}_{part}_ns" for mode in ("fine", "six")
                    for part in ("send", "reply", "decide", "total"))])
    for i in range(args.trials):
        out.writerow([i, *trial(command, fine, faint)])


if __name__ == "__main__":
    main()
