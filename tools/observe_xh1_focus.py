"""Offline contrast observer. Accept only completed frame-position replies and read statistics."""
from fractions import Fraction
from math import log2
import re


def contrast_peak(points):
    """Fit a local parabola only when distinct lens samples bracket a unique peak."""
    if len(points) < 3 or any(a[0] >= b[0] for a, b in zip(points, points[1:])):
        return None
    scores = [score for _, score in points]
    peak = max(scores)
    i = scores.index(peak)
    if i == 0 or i == len(points) - 1 or scores.count(peak) != 1:
        return None
    (left, low), (mid, high), (right, last) = points[i-1:i+2]
    # Preserve exact half ties for integer scans with uneven spacing.
    if all(isinstance(v, int) for v in (left, mid, right, low, high, last)):
        rise = Fraction(high - low, mid - left)
        fall = Fraction(last - high, right - mid)
    else:
        rise = (high - low) / (mid - left)
        fall = (last - high) / (right - mid)
    # The secant slopes equal the derivative at the two interval midpoints.
    return round((left + mid + (right - left) * rise / (rise - fall)) / 2)


def checked_peak(points, later_scores):
    """Require stable contrast at the virtual endpoint before trusting a fit."""
    if not points or len(later_scores) < 2:
        return None
    scores = [points[-1][1], *later_scores]
    if min(scores) <= 0 or 10 * (max(scores) - min(scores)) > max(scores):
        return None
    return contrast_peak(points)


def gaussian_peak(points, later_scores):
    """Independent log fit for the eight-pixel Gaussian fixture only."""
    if not 4 <= len(points) <= 7 or checked_peak(points, later_scores) is None:
        return None
    if any(not 0 <= x <= 2048 or not 0 < score < 2**32 for x, score in points):
        return None
    logs = [(x, int(4096*log2(score))) for x, score in points]
    center = contrast_peak(logs)
    if center is None:
        return None
    # Undo the fixture's calibrated loss. Reject inconsistent peak heights.
    heights = [y + ((7290*(x-center)**2) >> 18) for x, y in logs]
    return center if max(heights)-min(heights) <= 622 else None


def check_new_output(points, later, frame, decision, output):
    """Allow an extra simulator observation to veto, never to create or redate a peak."""
    if output is None or checked_peak(points, later) is None:
        return None
    produced, position, score = output
    if not frame < produced < decision or position != points[-1][0]:
        return None
    return checked_peak(points, [*later, score])


def _after_endpoint(frame, reads, decision, frame_ticks):
    """Assume the virtual lens holds its final position until the next command."""
    scores = []
    for tick in sorted(reads):
        if tick <= frame or tick >= decision or reads[tick][0] >= decision:
            continue
        if reads[tick][0] < tick or tick != frame + frame_ticks:
            return []
        scores.append(reads[tick][1])
        frame = tick
    return scores if decision - frame <= 10 * frame_ticks else []


def rescan_observations(log, reads, frame_ticks):
    """Freeze inputs at the approach command, before its destination is known."""
    points = pending = snapshot = command = None
    for line in log.splitlines():
        lens = re.match(r"XH1 lens tick=(\d+) id=0x(55|56) data=(0x[0-9a-f]+)", line)
        if lens:
            tick, code, data = int(lens[1]), lens[2], int(lens[3], 16)
            if code == "55":
                command = data
                snapshot = None
                if command == 0x1211 and points is not None:
                    available = [(x, score) for x, score, ready in points if ready < tick]
                    later = []
                    if (valid and pending is None and available and len(available) == len(points)
                            and available[-1][0] == endpoint):
                        later = _after_endpoint(frame, reads, tick, frame_ticks)
                    snapshot = available, later
                points = None
                continue
            if snapshot is not None:
                yield tick, data, *snapshot
            if command == 0x1210:
                points, endpoint, valid, frame = [], data, True, None
            command = pending = snapshot = None
        elif points is not None and line.startswith("XH1 sample "):
            sample = re.fullmatch(r"XH1 sample tick=(\d+) value=(\d+)", line)
            if not sample or pending is not None:
                valid = False
            pending = (int(sample[1]), int(sample[2])) if sample else None
        elif points is not None and line.startswith("XH1 callback ") and " pc=0x1a3de7c " in line:
            match = re.fullmatch(r"XH1 callback tick=(\d+) pc=0x1a3de7c a=0 b=(\d+)", line)
            if not match:
                raise ValueError("Unexpected sample callback")
            if pending is None:
                valid = False
                continue
            sample_tick, position = pending
            pending = None
            tick = sample_tick - sample_tick % frame_ticks
            if (int(match[2]) != position or int(match[1]) < sample_tick
                    or (frame is not None and tick <= frame) or tick not in reads):
                valid = False
                continue
            frame = tick
            read_tick, score = reads[frame]
            if read_tick < frame:
                valid = False
                continue
            points.append((position, score, max(read_tick, int(match[1]))))


def observe_rescans(log, reads, frame_ticks):
    """Original ungated comparator for the recorded rescan study."""
    for at, guest, points, _ in rescan_observations(log, reads, frame_ticks):
        yield at, guest, contrast_peak(points)
