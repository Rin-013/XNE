"""Repeated virtual chart feedback after an initial drive. No device interface."""
from dataclasses import dataclass
from math import ceil, isfinite, sqrt

from .calibrate_xh1_restart import calibration
from .xh1_chart import BAND_SIZE, column_weight, defocus, measure
from .xh1_travel import PROFILES, UPPER

PROFILE = PROFILES["pause"]
MAX_STEP = 256
PROBE = 160
LAG = .2
EARLY_RESTART = ("early", "confirmed")
HOLD_RULES = ("after_hold", "recheck", "retreat")
INTERMEDIATE = ("interim", "extend") + HOLD_RULES
RETURN_RULES = ("trend", "corroborated", "matched")


@dataclass(frozen=True)
class Step:
    """One symmetric triangular velocity profile from rest to rest."""
    start: float
    origin: float
    delta: float
    probe: bool = False

    def __post_init__(self):
        if not (isfinite(self.start) and 0 <= self.origin <= UPPER
                and 0 <= self.origin+self.delta <= UPPER and 0 < abs(self.delta) <= MAX_STEP
                and self.ramp*PROFILE.acceleration <= PROFILE.speed):
            raise ValueError("Outside virtual drive bounds")

    @property
    def ramp(self):
        return sqrt(abs(self.delta)/PROFILE.acceleration)

    @property
    def ready(self):
        return self.start + 2*self.ramp + PROFILE.pause

    def sample(self, time):
        if not isfinite(time):
            raise ValueError("Invalid sample time")
        a = PROFILE.acceleration if self.delta > 0 else -PROFILE.acceleration
        t = max(0., time-self.start)
        if t < self.ramp:
            return self.origin + .5*a*t*t, a*t
        left = max(0., 2*self.ramp-t)
        return self.origin + self.delta - .5*a*left*left, a*left


def candidates(position, distance):
    """Both signs of calibrated defocus with the chart's 32-unit margin."""
    return {y for y in (position-distance, position+distance) if 992 <= y <= 1824}


def match(before, after, gap):
    """Favor the smaller target displacement only when there is a clear margin."""
    scores = sorted((min(abs(y-x) for x in before), y) for y in after)
    if not scores or scores[0][0] > 64*gap + 64:
        return None
    if len(scores) > 1 and scores[1][0] - scores[0][0] <= 32:
        return None
    return scores[0][1]


@dataclass(frozen=True)
class Reachable:
    frame: int
    choices: set
    uncertainty: int

    def advance(self, frame, choices, uncertainty):
        if frame <= self.frame:
            raise ValueError("Chart readings must advance")
        limit = 64*(frame-self.frame) + self.uncertainty + uncertainty
        feasible = {y for y in choices if any(abs(y-x) <= limit for x in self.choices)}
        return Reachable(frame, feasible, uncertainty)


@dataclass(frozen=True)
class ProbeTrend:
    """Test the hypothesis that the subject is moving in the probe direction."""
    step: Step
    frame: int
    target: float
    velocity: float

    def agrees(self, frame, position, distance):
        predicted = self.target + (frame-self.frame)*self.velocity
        compatible = [x for x in candidates(position, distance) if abs(x-predicted) <= 32]
        return compatible[0] if len(compatible) == 1 else None


class Tracker:
    """Consume one settled crop per poll. The lens state is known in this fixture."""

    def __init__(self, method, model, *, finish=None, exposure=None, local=False, restart=None,
                 probe_rule=None, columns=None, return_rule=None):
        if method not in ("range", "immediate", "guarded", "calibrated", "fast", "persist", "rapid", "direct"):
            raise ValueError("Unknown chart controller")
        self.method = method
        self.model = model
        self.local = local
        self.columns = columns
        rules = ("wait", "contrast", "stable") + EARLY_RESTART
        if restart is not None and (method != "direct" or restart not in rules):
            raise ValueError("Expected a direct controller with a known restart rule")
        if restart in EARLY_RESTART and not (local and columns == "shared"):
            raise ValueError("Early restart needs the shared column estimate")
        self.restart = restart
        if probe_rule not in (None, "fixed128", "distance", "margin32"):
            raise ValueError("Unknown virtual probe length")
        self.probe_rule = probe_rule
        if return_rule is not None and (return_rule not in RETURN_RULES or exposure not in (.125, .5)):
            raise ValueError("Probe trend needs a known rule and exposure")
        self.return_rule = return_rule
        self.last_reading = self.trend = None
        self.middle_target = None
        self.redirected = False
        self.anchor = None
        if finish not in (None, "pair", "triple", "endpoints") + INTERMEDIATE:
            raise ValueError("Unknown probe return rule")
        if finish in ("endpoints",) + INTERMEDIATE and exposure not in (.125, .5):
            raise ValueError("Guard needs a known exposure")
        self.finish = finish
        self.exposure = exposure
        self.reachable = None
        self.remainder = None
        self.finished = False
        self.extended_return = False
        self.extension = None
        self.rechecked = False
        self.retreated = False
        self.held_probe = False
        self.held_at = self.last_sharp = None
        self.sharp_count = 0
        self.pending = None
        self.warning = None
        self.direct_target = None
        self.count = 0
        self.close = None

    def distance(self, crop):
        if self.local:
            return defocus(self.model, crop, local=True, columns=self.columns)
        return defocus(self.model, crop)

    def survey(self, frame, position, crop):
        """Narrow the possible directions without triggering a drive."""
        if self.finish not in INTERMEDIATE or not self.remainder:
            return
        step, _ = self.remainder
        if (not step.start <= frame-self.exposure < frame < step.ready
                or crop is None or len(crop) != 2*BAND_SIZE):
            return
        distance = self.distance(crop)
        if distance is not None:
            choices = candidates(position, distance)
            floor = 64 if crop.count(0) >= 16 else 32
            self.reachable = self.reachable.advance(frame, choices, floor)

    def survey_probe(self, frame, position, crop):
        """Use the in-flight image only as a check. Never drive from it."""
        trend = self.trend
        self.middle_target = None
        if (trend and self.pending and frame == trend.frame+1
                and trend.step.start <= frame-self.exposure < frame < trend.step.ready
                and crop is not None and len(crop) == 2*BAND_SIZE):
            distance = self.distance(crop)
            if distance is None:
                return
            middle = trend.agrees(frame, position, distance)
            if self.return_rule == "matched":
                if match(self.pending[1], candidates(position, distance), 1) != middle:
                    return
            self.middle_target = middle

    def wait_for_third(self, frame, position, crop, distance, clipped):
        """Defer a weak restart by at most one consecutive reading."""
        previous, self.anchor = self.anchor, None
        if not self.restart or self.restart in EARLY_RESTART or distance is None or not clipped:
            return False
        weak = 64 < distance <= 112
        if self.restart == "wait":
            return weak
        bands = measure(crop)
        if bands is None:
            return False
        consecutive = previous is not None and previous[:2] == (frame-1, position)
        if self.restart == "stable":
            if distance > 64:
                self.anchor = frame, position, bands[0], False
            return (weak and consecutive and min(previous[2], bands[0]) > .80
                    and abs(previous[2]-bands[0]) < .02)
        # Restore the two-reading response after sustained loss of contrast.
        if distance <= 64:
            self.anchor = frame, position, bands[0], False
        elif consecutive:
            _, _, reference, dropped = previous
            lower = reference - bands[0] >= .025
            self.anchor = frame, position, reference, lower
            return weak and not (lower and dropped)
        return weak

    def early_restart(self, crop, distance, clipped):
        """Allow one reading well beyond the sharp chart's simulated noise range."""
        if self.restart not in EARLY_RESTART or not clipped:
            return False
        # Clipped p99 in xh1-af-restart-calibration.csv plus 32 chart units.
        if distance < (96 if self.model == "disc" else 144) or not column_weight(crop):
            return False
        if self.restart == "confirmed":
            local = defocus(self.model, crop, local=True)
            return local is not None and local > 64
        return True

    def trigger(self, frame, distance, clipped, defer=False):
        self.count = self.count+1 if self.warning == frame-1 else 1
        self.warning = frame
        if defer:
            return self.count >= 3
        if self.method == "immediate":
            return True
        if self.method in ("fast", "rapid", "persist"):
            floor = calibration(self.model)[clipped][-1]
            if self.method != "persist" and distance > 2*floor:
                return True
            if (self.method != "fast" and clipped and 64 < distance <= floor
                    and self.close is not None and frame-self.close <= 4):
                return self.count >= 3
        return self.count >= 2

    def record_hold(self, frame, position, distance):
        """Use only consecutive settled estimates at the same lens position."""
        if self.held_at is not None:
            when, lens = self.held_at
            if position != lens or not 0 < frame-when <= 4 or distance is None:
                self.held_at = None
        if distance is None or distance > 32:
            self.last_sharp = None
            return
        self.sharp_count = self.sharp_count+1 if self.last_sharp == (frame-1, position) else 1
        self.last_sharp = frame, position
        if self.sharp_count >= 3:
            self.held_at = self.last_sharp

    def observe(self, frame, position, crop):
        self.direct_target = None
        reading, self.last_reading = self.last_reading, None
        trend, self.trend = self.trend, None
        middle, self.middle_target = self.middle_target, None
        self.redirected = False
        extension, self.extension = self.extension, None
        self.rechecked = False
        self.retreated = False
        previous, self.remainder = self.remainder, None
        reachable, self.reachable = self.reachable, None
        self.finished = False
        self.extended_return = False
        if self.pending and frame-self.pending[0] > 3:
            self.pending = None
        if crop is None or len(crop) != 2*BAND_SIZE:
            self.warning = self.anchor = None
            self.held_at = self.last_sharp = None
            return None
        distance = self.distance(crop)
        if self.return_rule and distance is not None:
            self.last_reading = frame, position, distance
        if self.finish in HOLD_RULES:
            self.record_hold(frame, position, distance)
        clipped = crop.count(0) >= 16
        defer = self.wait_for_third(frame, position, crop, distance, clipped)
        floor = 64 if clipped else 32
        if previous and distance is not None and distance > 32:
            step, target = previous
            sign = 1 if step.delta > 0 else -1
            forward = position + sign*distance
            choices = candidates(position, distance)
            if reachable:
                choices = reachable.advance(frame, choices, floor).choices
                if len(choices) != 1 or distance <= floor + 64*(LAG+self.exposure):
                    choices = set()
            # A moving target can outpace a capped return. Only follow a
            # farther estimate when the guarded path resolves its sign.
            extend = ((self.finish == "extend" or self.held_probe) and reachable is not None
                      and sign*(forward-target) > 32)
            if (step.ready <= frame <= int(step.start)+3
                    and position == step.origin+step.delta
                    and forward in choices and (extend or abs(forward-target) <= 32)):
                if (extend and self.finish == "retreat" and reachable.frame == frame-1
                        and len(reachable.choices) == 1):
                    last, = reachable.choices
                    self.retreated = sign*(last-forward) >= 16
                if not self.retreated:
                    self.finished = True
                    self.extended_return = extend
                    self.warning = self.close = self.anchor = None
                    remaining = distance if extend else min(distance, abs(target-position))
                    drive = Step(frame+LAG, position, sign*min(remaining, MAX_STEP))
                    if extend and self.finish in ("recheck", "retreat"):
                        self.extension = drive
                    return drive
        if not self.pending and self.method in ("calibrated", "fast"):
            floor = calibration(self.model)[clipped][-1]
        if distance is None or distance <= floor:
            if clipped and distance is not None and distance <= 32:
                self.close = frame
            self.warning = self.pending = None
            return None
        choices = candidates(position, distance)
        if not choices:
            self.warning = self.pending = self.anchor = None
            return None
        returning = self.pending is not None
        if returning:
            prior, before = self.pending
            self.pending = self.anchor = None
            target = match(before, choices, frame-prior)
            if target is None:
                return None
            if (trend and trend.frame == prior and len(choices) == 2
                    and (self.return_rule == "trend" or middle is not None)
                    and frame == ceil(trend.step.ready+self.exposure)
                    and position == trend.step.origin+trend.step.delta
                    and (target-position)*trend.velocity < 0
                    and floor+64*(LAG+self.exposure) < distance <= PROBE):
                # Keep the settled magnitude. Change only the sign of a
                # short return if the moving estimate supports the far side.
                forward = trend.agrees(frame, position, distance)
                if (forward is not None and forward != target
                        and (self.return_rule != "matched"
                             or match({middle}, choices, frame-prior-1) == forward)):
                    self.redirected = True
                    target = forward
        else:
            direct = self.method == "direct" and len(choices) == 1 and distance > PROBE
            # One chance to reverse on the first fully settled exposure.
            # Reserve one extra period of possible target motion before
            # skipping the second warning. Larger errors already drive.
            if (extension and frame == ceil(extension.ready+self.exposure)
                    and position == extension.origin+extension.delta
                    and floor + 64*(1+LAG+self.exposure) < distance <= PROBE
                    and len(choices) == 1):
                target, = choices
                if (target-position)*extension.delta < 0:
                    self.rechecked = True
                    self.warning = self.close = self.anchor = None
                    return Step(frame+LAG, position, target-position)
            if (not direct and not self.trigger(frame, distance, clipped, defer)
                    and not self.early_restart(crop, distance, clipped)):
                return None
            self.warning = self.close = self.anchor = None
            if len(choices) == 2:
                if self.method == "range":
                    return None
                # Move toward the chart center without assuming a defocus sign.
                self.pending = frame, choices
                self.held_probe = self.finish in HOLD_RULES and self.held_at is not None
                self.held_at = self.last_sharp = None
                length = PROBE
                if self.probe_rule and clipped and 64 < distance <= 112:
                    length = {"fixed128": 128, "distance": distance,
                              "margin32": distance+32}[self.probe_rule]
                step = Step(frame+LAG, position, length if position < 1408 else -length, True)
                if reading and reading[:2] == (frame-1, position):
                    growth = distance-reading[2]
                    if 32 <= growth <= 96:
                        sign = 1 if step.delta > 0 else -1
                        self.trend = ProbeTrend(step, frame, position+sign*distance,
                                                sign*min(64, growth))
                return step
            target, = choices
            if direct:
                self.direct_target = target
        step = Step(frame+LAG, position, max(-MAX_STEP, min(MAX_STEP, target-position)))
        if (returning and self.finish and abs(target-position) > MAX_STEP+32
                and (self.finish != "triple" or min(abs(x-target) for x in before) <= 32)):
            self.remainder = step, target
            if self.finish in ("endpoints",) + INTERMEDIATE:
                self.reachable = Reachable(frame, choices, floor)
        return step
