"""Offset the paired-view exposure, keeping guest events and scoring on their own clock."""
import argparse
from collections import Counter
import csv
from math import ceil
from pathlib import Path
import sys

from tests.replay_rescan import collect, stage
from tests.test_pursuit_watchdog import pulse
from tools.check_xh1_response import rescans
from tools.pursuit_watchdog import FRAME, UNIT, WINDOW, PursuitWatchdog
from tools.xh1_loop import MAX_STEP, Step

PHASES = (0, FRAME//16, FRAME//8)


def decision(row, phase, trigger):
    """Fork once at a confirmed approach. No later archive after a change."""
    owner = PursuitWatchdog(phase=phase)
    frame = row["frame"]//FRAME
    tick = owner.capture_tick(frame)
    ready, deadline = tick+FRAME//16, tick+WINDOW
    origin = row["position"]*UNIT
    if tick-3*FRAME//2 <= row["reply"]:
        raise ValueError("Unconfirmed exposure")
    with owner.worker():
        stage(owner, tick-FRAME, 1, origin, pulse(48), 0)
        if owner.decide(frame-1, deadline-FRAME, 1, origin, origin) != (origin, False):
            raise ValueError("Unexpected first move")

        # Process an external event first on ties, even when it arrives
        # before this exposure closes. Do not pass a future event to the owner.
        if trigger is not None and trigger <= tick:
            if not owner.yield_to_guest(trigger) or owner.submit(frame, 1, origin, 4, pulse(48)):
                raise ValueError("Started tracking after takeover")
            state = "before_submit"
        else:
            if not owner.submit(frame, 1, origin, 4, pulse(48)):
                raise ValueError("Unexpected dispatch failure")
            if trigger is not None and trigger <= ready:
                if not owner.yield_to_guest(trigger) or owner.collect(ready):
                    raise ValueError("Collected a retired result")
                state = "before_reply"
            else:
                collect(owner, tick, 42)
                if trigger is None or trigger > deadline:
                    if owner.decide(frame, deadline, 1, origin, origin) != (origin+42*UNIT, True):
                        raise ValueError("Missing control correction")
                    return "launched"
                if not owner.yield_to_guest(trigger):
                    raise ValueError("Failed to cancel a staged move")
                state = "before_launch"
        if owner.decide(frame, deadline, 1, origin, origin) is not None or owner.aborted:
            raise ValueError("Invalid handoff")
        return state


def timing(output):
    out = csv.writer(output, lineterminator="\n")
    out.writerow("offset case windows before_submit before_reply before_launch launched".split())
    rows = [row for _, _, row in rescans()]
    for phase in PHASES:
        for case in ("mode", "mode_25k", "mode_50k", "drive", "ordinary_read", "ordinary_mode"):
            counts = Counter()
            for r in rows:
                # Only the two ordinary controls omit both mode and drive.
                # One yields on the read alone. The other ignores that read.
                trigger = {"mode": r["mode"], "mode_25k": r["mode"]+25000,
                           "mode_50k": r["mode"]+50000, "drive": r["drive"],
                           "ordinary_read": r["read"], "ordinary_mode": None}[case]
                counts[decision(r, phase, trigger)] += 1
            out.writerow((phase, case, len(rows), *(counts[key] for key in
                         ("before_submit", "before_reply", "before_launch", "launched"))))


def views(texture, profile, points):
    """Weight partial occlusion by the fraction of the shutter spent hidden."""
    import numpy as np
    from tools.check_xh1_pursuit import DISC, MOVE, VISIBLE, render, track_target

    errors = [track_target(profile, t)-x for t, x in points
              if not (profile == "occluded" and MOVE <= t < VISIBLE)]
    if not errors:
        return np.full((2, 48, 64), 128.), 0
    visible = len(errors)/len(points)
    image = render(texture, errors, scale=DISC)
    return (image if visible == 1 else image*visible+128*(1-visible)), visible


def track(texture, profile, initial, phase, short, long):
    """No rescans. Sample the simulated lens at the original evaluation ticks."""
    from tools.check_xh1_integration import TIMES, RELEASE, moving_scores, track_target
    from tools.check_xh1_pursuit import exposure, score_tracking

    owner = PursuitWatchdog(phase=phase)
    rows, moves = [], []
    origin, pose = initial*UNIT, 1
    # Leave room for even the longest move and its full settling pause.
    reserve = ceil(Step(0, 0, MAX_STEP).ready*FRAME)
    hidden = mixed = wrong = 0
    with owner.worker():
        for i, tick in enumerate(TIMES):
            x = moves[-1].sample(i)[0] if moves else initial
            rows.append((tick, round(x)))
            frame = tick//FRAME
            capture = owner.capture_tick(frame)
            launch = capture+WINDOW
            settled = owner.settled or 0
            if launch+reserve > RELEASE or capture-FRAME//8 < settled:
                continue
            duration = 4 if capture-FRAME//2 >= settled else 1
            points = [(capture+round(t*FRAME), x) for t, x in exposure(0, duration/8, origin/UNIT)]
            image, visible = views(texture, profile, points)
            sensor = long if duration == 4 else short
            data = sensor(image, None, i, .125).tobytes()
            if not owner.submit(frame, pose, origin, duration, data):
                raise ValueError("Rejected settled observation")
            collect(owner, capture)
            dest, changed = owner.decide(frame, launch, pose, origin, origin)
            if changed:
                delta = (dest-origin)/UNIT
                moves.append(Step((launch-TIMES.start)/FRAME, origin/UNIT, delta))
                hidden += visible == 0
                mixed += 0 < visible < 1
                wrong += delta*(track_target(profile, launch)-origin/UNIT) <= 0
                origin, pose = dest, pose+1
    scores = score_tracking(rows, profile)
    return (len(moves), hidden, mixed, wrong, scores["reversals"], scores["missed_frames"],
            scores["release_error"], *moving_scores(rows, profile))


def motion(output, renders):
    import numpy as np
    from tools.check_xh1_integration import (PROFILES, TIMES, archived, correlated, drives,
                                             generated, read_pair, samples)
    start = 433000 if renders else 432000
    noise = read_pair(renders) if renders else correlated(start+200)
    noise *= 3/noise.std()
    initial = {p: dict(archived(drives(p), {}))[TIMES.start] for p in PROFILES}
    out = csv.writer(output, lineterminator="\n")
    out.writerow("seed contrast profile offset moves hidden mixed wrong turns misses last error held".split())
    for seed, pair in generated(start):
        short, long = (samples(bank, seed+100, False) for bank in (noise, noise*.5))
        for contrast, image in zip((32, 8), pair):
            for profile in PROFILES:
                for phase in PHASES:
                    result = track(np.asarray(image, float), profile, initial[profile], phase, short, long)
                    out.writerow((seed, contrast, profile, phase, *result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--motion", action="store_true", help="ordinary motion with generated noise")
    mode.add_argument("--renders", type=Path, nargs=2, help="ordinary motion with rendered noise")
    args = parser.parse_args()
    if args.motion or args.renders:
        motion(sys.stdout, args.renders)
    else:
        timing(sys.stdout)
