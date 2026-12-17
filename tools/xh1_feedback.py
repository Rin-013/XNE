"""One simulated focus correction during a monotone approach. No device I/O."""
from dataclasses import dataclass
from math import sqrt

from .xh1_chart import BAND_SIZE, FRAME, defocus
from .xh1_travel import NOMINAL, UPPER, Motion, tracking


@dataclass(frozen=True)
class Preview:
    position: float
    captured: int
    displayed: int | None
    crop: bytes


def read_pair(model, pair, deadline):
    """Resolve defocus signs only within this chart's known motion envelope."""
    first, second = pair
    if second.captured - first.captured != FRAME:
        return None
    values = []
    for frame in pair:
        if (frame.displayed is None or len(frame.crop) != 2*BAND_SIZE
                or not 0 <= frame.captured <= frame.displayed < deadline
                or 2*(deadline-frame.captured) >= 3*FRAME or not 0 <= frame.position <= UPPER):
            return None
        distance = defocus(model, frame.crop)
        if distance is None:
            return None
        # Allow 32 units per measurement and one period of target motion.
        possible = {x for x in (frame.position-distance, frame.position+distance)
                    if 1024-32 <= x <= 1792+32 and (not values or abs(x-values[0]) <= 64+2*32)}
        if len(possible) != 1:
            return None
        values.append(possible.pop())
    return tuple(values)


@dataclass(frozen=True)
class Revision:
    original: Motion
    time: float
    peak: float
    acceleration: float
    brake: float
    tail: Motion

    def sample(self, time):
        if time <= self.time:
            return self.original.sample(time)
        if time >= self.tail.duration:
            return self.tail.sample(time)
        # Approach the lower stop. Integrate from the old state while
        # accelerating and backwards from rest during cruise and braking.
        x, v = self.original.sample(self.time)
        dt = time - self.time
        a = self.acceleration
        if -v + a*dt < self.peak:
            return x + v*dt - .5*a*dt*dt, v - a*dt
        left = self.brake + self.peak/a - time
        if time < self.brake:
            return self.tail.endpoint + self.peak*(left - .5*self.peak/a), -self.peak
        left = max(0., left)
        return self.tail.endpoint + .5*a*left*left, -a*left


def revise(original, time, destination, rate, profile):
    """Take the fastest monotone route, allowing room to stop at the new goal."""
    if not (0 <= time < original.duration and 0 <= destination <= UPPER and abs(rate) <= 64):
        raise ValueError("Invalid virtual correction")
    x, v = original.sample(time)
    speed = -v
    a = profile.acceleration
    if not (0 <= speed <= profile.speed and a > 0):
        raise ValueError("Incompatible incoming motion")
    # If the destination is already behind us, brake immediately.
    distance = max(x-destination, speed**2/(2*a))
    if distance > x:
        raise ValueError("Too little room to brake")
    peak = min(profile.speed, sqrt(a*distance + .5*speed**2))
    cruise = max(0., distance - (2*peak**2-speed**2)/(2*a))
    brake = time + (peak-speed)/a + (cruise/peak if peak else 0.)
    finish = max(NOMINAL, brake + peak/a)
    tail = tracking(x-distance, finish, rate, profile)
    return Revision(original, time, peak, a, brake, tail)


def correction(original, time, capture, values, clipped, profile, *, selective):
    """Project two delivered readings to the original nominal arrival."""
    if values is None or (selective and clipped):
        return None
    previous, latest = values
    change = latest - previous
    rate = 0 if abs(change) <= 12 else min(64, max(-64, change))
    proposal = latest + rate*(NOMINAL-capture)
    if selective and (abs(proposal-original.endpoint) <= 32
                      and abs(rate-original.velocity) <= 16):
        return None
    return revise(original, time, min(UPPER, max(0, proposal)), rate, profile)


def consensus(original, time, capture, anchor, values, clipped, profile, *, confirm):
    """Treat nearby readings as a stop before projecting the last change."""
    if anchor is None or values is None:
        return None
    a, b = values
    width = 64 if clipped else 24
    low, middle, high = sorted((anchor, a, b))
    if high-low <= width:
        return revise(original, time, middle, 0, profile)
    if confirm and ((a-anchor)*(b-a) <= 0 or abs(b-a) < width/2):
        if abs(b-a) <= width:
            return revise(original, time, (a+b)/2, 0, profile)
        return None
    return correction(original, time, capture, values, clipped, profile, selective=False)


def protect_drift(confirmed, capture, values, clipped, history, profile):
    """Compare preserving the original slow forecast with fitting recent motion."""
    if confirmed is None or confirmed.tail.velocity or values is None or clipped:
        return confirmed, confirmed
    old = confirmed.original
    remaining = NOMINAL-capture
    keep = confirmed
    if 0 < abs(old.velocity) <= 16 and all(
            abs(old.endpoint-old.velocity*(remaining+age)-value) <= 16
            for age, value in enumerate(reversed(values))):
        keep = None  # Leave the approach and tracking segment untouched.

    if len(history) != 3:
        raise ValueError("Expected capture slots six through eight")
    points = [(i-4, y) for i, y in enumerate((*history, *values)) if y is not None]
    if len(points) < 4:
        return keep, confirmed
    mx = sum(x for x, _ in points)/len(points)
    my = sum(y for _, y in points)/len(points)
    slope = sum((x-mx)*(y-my) for x, y in points)/sum((x-mx)**2 for x, _ in points)
    intercept = my - slope*mx
    if (abs(slope) > 16 or abs(slope*points[0][0]) < 16
            or any(abs(intercept + slope*x - y) > 12 for x, y in points)):
        return keep, confirmed
    destination = min(UPPER, max(0, intercept + remaining*slope))
    return keep, revise(old, confirmed.time, destination, slope, profile)
