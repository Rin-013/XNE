"""Analytic motion of the virtual chart lens. No device or firmware interface."""
from dataclasses import dataclass
from math import isfinite, sqrt

from .check_xh1_forecast import FRAME, TRAVEL

UPPER = 2048
NOMINAL = TRAVEL / FRAME


@dataclass(frozen=True)
class Profile:
    """Simulator units per frame period, per period squared, and periods."""
    speed: float
    acceleration: float
    pause: float


PROFILES = {
    "ramp": Profile(320, 360, 0),
    "pause": Profile(320, 360, .25),
    "slow": Profile(240, 180, .5),
}


@dataclass(frozen=True)
class Motion:
    """An approach from rest, a pause, then one short tracking segment."""
    endpoint: float
    duration: float
    restart: float
    velocity: float
    ramp: float
    brake: float
    origin: float = UPPER

    def sample(self, time):
        """Position and signed velocity at time in periods from the request."""
        if not isfinite(time) or time < 0:
            raise ValueError("Invalid virtual sample time")
        if time < self.duration:
            u = time / self.duration
            delta = self.endpoint - self.origin
            if u > .5:
                # Near the lower stop, subtracting almost the entire drive
                # from the origin can lose the remaining braking distance.
                left = (self.duration - time) / self.duration
                return (self.endpoint - delta*left*left*(3-2*left),
                        delta*6*left*(1-left)/self.duration)
            return (self.origin + delta*u*u*(3-2*u), delta*6*u*(1-u)/self.duration)
        t = time - self.restart
        if t <= 0 or not self.velocity:
            return self.endpoint, 0.
        if t < self.ramp:
            speed = self.velocity * (t/self.ramp)
            return self.endpoint + .5*speed*t, speed
        if t < self.brake:
            return self.endpoint + self.velocity*(t - .5*self.ramp), self.velocity
        # During braking, measure backwards from the point of rest.
        remaining = max(0., self.brake + self.ramp - t)
        speed = self.velocity * (remaining/self.ramp)
        return self.endpoint + self.velocity*self.brake - .5*speed*remaining, speed

    def travel(self, time):
        """Unsigned distance, including the approach even if tracking reverses."""
        position, _ = self.sample(time)
        if time <= self.duration:
            return abs(self.origin - position)
        return abs(self.origin - self.endpoint) + abs(position - self.endpoint)


@dataclass(frozen=True)
class Halt:
    """Cancel a single virtual approach, brake from its current velocity, then hold."""
    motion: Motion
    detected: float
    rest: float
    position: float
    ready: float

    def sample(self, time):
        if not isfinite(time) or time < 0:
            raise ValueError("Invalid virtual sample time")
        if time <= self.detected:
            return self.motion.sample(time)
        if time >= self.rest:
            return self.position, 0.
        _, v = self.motion.sample(self.detected)
        left = self.rest - time
        speed = v * left / (self.rest - self.detected)
        return self.position - .5*speed*left, speed


def interrupt(motion, detected, profile):
    """Stop a rest-to-rest approach. This model has no queued tracking tail."""
    if motion.velocity or not (isfinite(profile.acceleration) and profile.acceleration > 0
                               and isfinite(profile.speed) and profile.speed > 0
                               and isfinite(profile.pause) and profile.pause >= 0):
        raise ValueError("Expected an approach and valid braking limits")
    x, v = motion.sample(detected)
    duration = abs(v) / profile.acceleration
    position = x + .5*v*duration
    if abs(v) > profile.speed + 1e-9 or not 0 <= position <= UPPER:
        raise ValueError("Cannot brake within the simulated limits")
    # A late poll may discover that the original approach has already stopped.
    rest = motion.duration if detected >= motion.duration else detected + duration
    return Halt(motion, detected, rest, position, max(detected, rest + profile.pause))


def plan(first, second, profile, limit, *, compensate=False, origin=UPPER):
    """Plan from forecasts alone. All physical quantities here are assumptions."""
    v, a, pause = profile.speed, profile.acceleration, profile.pause
    if not (0 <= origin <= UPPER and 0 <= first <= UPPER and 0 <= second <= UPPER and 0 <= limit <= 64
            and all(isfinite(x) for x in (v, a, pause)) and v > 0 and a > 0 and pause >= 0):
        raise ValueError("Invalid virtual travel inputs")
    requested = min(limit, max(-limit, second-first))
    endpoint = first
    if compensate:
        offset = requested * (pause + .5*abs(requested)/a)
        endpoint = min(UPPER, max(0, first + offset))
    distance = abs(origin - endpoint)
    # Peak cubic smoothstep speed and acceleration are 1.5D/T and 6D/T².
    duration = max(NOMINAL, 1.5*distance/v, sqrt(6*distance/a))
    return tracking(endpoint, duration, requested, profile, origin=origin)


def tracking(endpoint, duration, requested, profile, *, origin=UPPER):
    """Finish a monotone approach with a pause and bounded tracking."""
    v, a, pause = profile.speed, profile.acceleration, profile.pause
    room = UPPER - endpoint if requested > 0 else endpoint
    # Symmetric acceleration and braking require speed² / a of total room.
    speed = min(abs(requested), v, sqrt(room*a), 3*a)
    ramp = speed/a
    brake = min(3., room/speed) if speed else 0.
    velocity = speed if requested > 0 else -speed
    return Motion(endpoint, duration, duration + pause, velocity, ramp, brake, origin)
