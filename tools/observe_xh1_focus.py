"""Offline contrast observer. Accept only completed frame-position replies and read statistics."""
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
    rise = (high - low) / (mid - left)
    fall = (last - high) / (right - mid)
    # The secant slopes equal the derivative at the two interval midpoints.
    return round((left + mid + (right - left) * rise / (rise - fall)) / 2)


def observe_rescans(log, reads, frame_ticks):
    """Compare proposals with the next 0x1211 request, before looking up scene truth."""
    points = None
    command = frame = None
    for line in log.splitlines():
        lens = re.match(r"XH1 lens tick=(\d+) id=0x(55|56) data=(0x[0-9a-f]+)", line)
        if lens:
            tick, code, data = lens.groups()
            if code == "55":
                command = int(data, 16)
                decision = int(tick)
                continue
            if command == 0x1211 and points is not None:
                available = [(x, score) for x, score, ready in points if ready < decision]
                yield int(tick), int(data, 16), contrast_peak(available)
            points = [] if command == 0x1210 else None
            command = frame = None
        elif points is not None and line.startswith("XH1 sample "):
            tick = int(line.split()[2].split("=")[1])
            frame = tick - tick % frame_ticks
        elif points is not None and line.startswith("XH1 callback ") and " pc=0x1a3de7c " in line:
            match = re.fullmatch(r"XH1 callback tick=(\d+) pc=0x1a3de7c a=0 b=(\d+)", line)
            if not match:
                raise ValueError("Unexpected sample callback")
            position = int(match[2])
            if frame in reads:
                read_tick, score = reads[frame]
                points.append((position, score, max(read_tick, int(match[1]))))
            frame = None
