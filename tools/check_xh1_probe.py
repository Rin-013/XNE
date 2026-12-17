"""Compare virtual probe images at matched capture times. No device or firmware I/O."""
import argparse
import csv
import sys
from dataclasses import dataclass, field, replace
from math import ceil, sqrt
from statistics import mean

from .calibrate_xh1_restart import calibration
from .check_xh1_forecast import CONTINUING_MOTION
from .check_xh1_loop import END, FIRST, FRAME, STOP, Trace, fixture, observations, scores
from .xh1_chart import BAND_SIZE, defocus, measure
from .xh1_loop import (EARLY_RESTART, HOLD_RULES, INTERMEDIATE, LAG, MAX_STEP, PROBE, PROFILE, RETURN_RULES,
                       Step, Tracker, candidates, match)
from .xh1_travel import UPPER

METHODS = ("settled", "deferred", "queued")
PURSUIT = ("settled", "direct", "follow")
HANDOFF = ("follow", "margin", "handoff")
ARRIVAL = ("handoff", "lead", "refresh")
CONFIRM = ("handoff", "two", "three")
RECOVER = ("handoff", "pair", "triple")
GUARDS = ("handoff", "endpoints", "interim")
CLIPPING = ("handoff", "local", "local_guard")
ANCHOR = ("local_guard", "wait", "contrast", "stable")
LENGTHS = ("local_guard", "fixed128", "distance", "margin32")
VETO = ("local_guard", "pooled_veto")
COLUMNS = ("local_guard", "full", "shared")
EARLY = ("local_guard", "shared") + EARLY_RESTART
DURATIONS = (.125, .5)
INCOMING = ("local_guard", "matched", "incoming", "matched_incoming", "matched_adaptive")
HALF_PERIOD = ("local_guard", "matched", "half_period", "matched_half")
UNCLIPPED = ("local_guard", "half_period", "unclipped")
RESTART_CHECK = ("local_guard", "unclipped", "center_trim", "finish_trim")
GUIDED = ("local_guard", "unclipped", "guided_trim", "guided32")
TRIM_CHECKS = ("checked32", "pause32", "verify_return")


def exposure(frame, duration, position, probe=None):
    """Return physical times and lens positions, without any target information."""
    if duration not in DURATIONS:
        raise ValueError("Unknown virtual exposure")
    times = [frame - duration*(k+.5)/8 for k in reversed(range(8))]
    return [(t, probe.sample(t)[0] if probe else position) for t in times]


def correction(tracker, probe, frame, position, crop, deferred, *, end=END):
    """Try the one moving crop. A rejection preserves the settled fallback."""
    if (not probe.probe or not tracker.pending or tracker.pending[0] != frame-1
            or not probe.start < frame < probe.ready or frame+LAG > probe.ready
            or crop is None or len(crop) != 2*BAND_SIZE):
        return None
    distance = defocus(tracker.model, crop)
    floor = 64 if crop.count(0) >= 16 else 32
    if distance is None or distance <= floor:
        return None
    target = match(tracker.pending[1], candidates(position, distance), 1)
    endpoint = probe.origin + probe.delta
    if target is None or abs(target-endpoint) <= floor:
        return None
    start = frame+1+LAG if deferred else probe.ready
    if start >= end:
        return None
    delta = max(-MAX_STEP, min(MAX_STEP, target-endpoint))
    return Step(start, endpoint, delta)


def launch_margin(crop, start, frame, width):
    floor = 64 if crop.count(0) >= 16 else 32
    return floor if width is None else floor + 64*(start-(frame-width))


def continuation(tracker, step, frame, position, crop, *, width=None, end=END):
    """Only extend a capped direct move with a unique reachable observation."""
    if (tracker.direct_target is None or step.probe or abs(step.delta) != MAX_STEP
            or step.start != frame-1+LAG or frame+LAG > step.ready
            or crop is None or len(crop) != 2*BAND_SIZE):
        return None
    distance = defocus(tracker.model, crop)
    if distance is None:
        return None
    feasible = [y for y in candidates(position, distance)
                if abs(y-tracker.direct_target) <= 128]
    if len(feasible) != 1:
        return None
    endpoint = step.origin+step.delta
    delta = feasible[0]-endpoint
    floor = launch_margin(crop, step.ready, frame, width)
    if delta*step.delta <= 0 or abs(delta) <= floor or step.ready >= end:
        return None
    return Step(step.ready, endpoint, max(-MAX_STEP, min(MAX_STEP, delta)))


@dataclass(frozen=True)
class Handoff:
    decision: float
    position: float
    velocity: float
    previous_sign: int
    step: Step

    def sample(self, t):
        if t < self.decision:
            raise ValueError("Use the initial path before handoff")
        if t >= self.step.start:
            return self.step.sample(t)
        dt = min(t-self.decision, abs(self.velocity)/PROFILE.acceleration)
        v = self.velocity - self.previous_sign*PROFILE.acceleration*dt
        return self.position + .5*(self.velocity+v)*dt, v


@dataclass
class HandoffTrace(Trace):
    handoff: Handoff | None = None


@dataclass
class ArrivalTrace(HandoffTrace):
    extended: bool = False
    refreshed: bool = False
    arrival_error: float | None = None


@dataclass
class RecoveryTrace(ArrivalTrace):
    finishes: list[Step] = field(default_factory=list)
    extensions: list[Step] = field(default_factory=list)
    rechecks: list[Step] = field(default_factory=list)
    retreats: list[int] = field(default_factory=list)
    wrong_rechecks: int = 0
    wrong_starts: list[float] = field(default_factory=list)
    returns: list[Step] = field(default_factory=list)
    wrong_returns: int = 0
    shortened: list[Step] = field(default_factory=list)
    resized: list[Step] = field(default_factory=list)
    wrong_probes: int = 0
    wrong_shortened: int = 0
    trims: list[Step] = field(default_factory=list)
    wrong_trims: int = 0
    near_launches: int = 0
    redirects: list[Step] = field(default_factory=list)
    wrong_redirects: int = 0
    arrived: int = 0
    farther: int = 0
    withheld: list[Step] = field(default_factory=list)
    wrong_withheld: int = 0


def readings(position, crop, model):
    if crop is None or len(crop) != 2*BAND_SIZE:
        return set()
    distance = defocus(model, crop)
    return set() if distance is None else candidates(position, distance)


def intercept(step, velocity, midpoint, *, limits=(1024, 1792)):
    """Meet a receding target when the triangular motion ends, subject to the caps."""
    sign = 1 if step.delta > 0 else -1
    speed = min(64, velocity*sign)
    if speed <= 16 or abs(step.delta) == MAX_STEP:
        return step
    # Solve d = gap_at_start + 2 * speed * sqrt(d / acceleration).
    gap = abs(step.delta) + speed*(step.start-midpoint)
    u = speed/sqrt(PROFILE.acceleration)
    distance = (u + sqrt(gap + u*u))**2
    room = limits[1]-step.origin if sign > 0 else step.origin-limits[0]
    limit = min(distance, room, MAX_STEP)
    return replace(step, delta=sign*limit) if limit > abs(step.delta) else step


def incoming_return(probe, step, pending, middle, width, *, half_period=False):
    """Shorten a long return only when the estimated target is coming toward us."""
    prior, before = pending
    frame = ceil(probe.ready+width)
    if (not probe.probe or probe.start != prior+LAG or step.start != frame+LAG
            or step.origin != probe.origin+probe.delta or step.delta*probe.delta >= 0
            or not PROBE < abs(step.delta) < MAX_STEP or not middle):
        return step
    # The last pre-settle image can include the end of the mandatory pause.
    gap = frame-1-prior
    mid = match(before, middle, gap)
    if mid is None:
        return step
    first = match({mid}, before, gap)
    target = step.origin+step.delta
    if first is None or match({mid}, candidates(step.origin, abs(step.delta)), 1) != target:
        return step
    v1, v2 = (mid-first)/gap, target-mid
    velocity = (target-first)/(frame-prior)
    if (v1*v2 <= 0 or abs(v1-v2) > 32 or not 32 <= abs(velocity) <= 64
            or velocity*step.delta >= 0):
        return step
    # Aim at the first fully settled observation of the proposed drive.
    delta = step.delta + velocity*(ceil(step.ready+width)-frame)
    if delta*step.delta <= 0 or abs(delta) <= 32:
        return step
    if half_period:
        # Keep eligibility identical. Limit the adjustment to 16–32 units.
        delta = step.delta + velocity*.5
    return replace(step, delta=delta)


def clean_distance(tracker, crop):
    if crop is None or len(crop) != 2*BAND_SIZE or crop.count(0) >= 16:
        return None
    return tracker.distance(crop)


def weak_warning(tracker, crop):
    """An unclipped warning still consistent with near-focus calibration."""
    distance = clean_distance(tracker, crop)
    return distance is not None and 32 < distance <= calibration(tracker.model)[False][-1]


def fine_band(crop):
    if crop is None or len(crop) != 2*BAND_SIZE or crop.count(0) >= 16:
        return None
    bands = measure(crop)
    return bands[0] if bands else None


def worsened(before, pause, after):
    """Use the pause image only to reject a reversal based on a settled reading."""
    return (None not in (before, pause, after) and before > after
            and 2*abs(pause-after) <= abs(pause-before))


def guide_trim(residual, remaining, distance, *, fixed):
    """Test which side of the planned stop the in-flight chart favors."""
    if distance is None or abs(distance-remaining) <= 8:
        return None
    first, delta = residual
    if fixed:
        delta = 32 if delta > 0 else -32
    return first, delta if distance > remaining else -delta


def confirmed(first, middle, last, delta):
    """Reject a gap, an unresolved sign or a change in direction or speed."""
    feasible = [y for y in middle if abs(y-first) <= 128]
    if len(feasible) != 1:
        return False
    sign = 1 if delta > 0 else -1
    v1 = sign*(feasible[0]-first)
    v2 = sign*(last-feasible[0])
    return 16 < v1 <= 96 and 16 < v2 <= 96 and abs(v2-v1) <= 32


def refresh(step, target, frame, position, crop, width, model, *,
            allow_settled=False, middle=None, end=END):
    """Use one reading two periods after the initial decision."""
    start = max(step.ready, frame+LAG)
    if (frame != int(step.start)+2 or start >= end
            or frame-width < step.start or (not allow_settled and frame-width >= step.ready)):
        return None
    feasible = [y for y in readings(position, crop, model) if abs(y-target) <= 192]
    if len(feasible) != 1:
        return None
    velocity = (feasible[0]-target)/2
    endpoint = step.origin + step.delta
    delta = feasible[0]-endpoint
    margin = launch_margin(crop, start, frame, width)
    if middle is not None:
        if not confirmed(target, middle, feasible[0], step.delta):
            return None
        margin = calibration(model)[crop.count(0) >= 16][-1] + 64*(start-(frame-width))
    if (velocity*step.delta <= 0 or abs(velocity) <= 16 or delta*step.delta <= 0
            or abs(delta) <= margin):
        return None
    drive = Step(start, endpoint, max(-MAX_STEP, min(MAX_STEP, delta)))
    return intercept(drive, velocity, frame-width/2)


def early_move(approach, frame, position, crop, width, model, *, choices=None, end=END):
    """Cancel only the tracking tail, with a full stop before the next drive."""
    decision = frame+LAG
    tail = approach.tail
    elapsed = decision-approach.epoch
    if elapsed < tail.duration or crop is None or len(crop) != 2*BAND_SIZE:
        return None
    if choices is None:
        choices = readings(position, crop, model)
    if len(choices) != 1:
        return None
    target, = choices
    if round(abs(target-position)) <= PROBE:
        return None
    x, v = approach.sample(decision)
    brake = abs(v)/PROFILE.acceleration
    rest = x + .5*v*brake
    if elapsed <= tail.restart or not tail.velocity:
        sign = -1 if tail.endpoint < UPPER else 0
        start = max(decision, approach.epoch+tail.restart)
    else:
        sign = 1 if tail.velocity > 0 else -1
        stop = min(decision+brake, approach.epoch+tail.restart+tail.brake+tail.ramp)
        start = max(decision, stop+PROFILE.pause)
    delta = target-rest
    if (delta*(target-position) <= 0 or abs(delta) <= launch_margin(crop, start, frame, width)
            or start >= end):
        return None
    step = Step(start, rest, max(-MAX_STEP, min(MAX_STEP, delta)))
    return Handoff(decision, x, v, sign, step)


def replay(initial, ready, sign, model, method, delays, image, duration, approach=None, *,
           end=END, probe_sign=None):
    predict = method in ("lead", "refresh")
    delayed = method in ("two", "three")
    finish = method if method in RECOVER[1:] + GUARDS[1:] else None
    return_rule = method if method in RETURN_RULES else None
    guided = method in GUIDED[2:] + TRIM_CHECKS
    clean_only = method in RESTART_CHECK[1:] or guided
    half_period = method in HALF_PERIOD[2:] or clean_only
    incoming = method in INCOMING[2:] or half_period
    if method in ("matched_incoming", "matched_adaptive", "matched_half"):
        return_rule = "matched"
    if method == "probe_lead":
        return_rule = "corroborated"
    local_guard = incoming or method in ANCHOR + LENGTHS + VETO + COLUMNS + EARLY_RESTART or return_rule is not None
    if local_guard:
        finish = "interim"
    if method in ("extend",) + HOLD_RULES:
        local_guard = True
        finish = method
    handoff = method in CLIPPING or bool(finish) or predict or delayed
    direct = method in HANDOFF or handoff
    columns = "shared" if method in EARLY_RESTART else method
    tracker = Tracker("direct" if method == "direct" or direct else "guarded", model,
                      finish=finish, exposure=duration, local=method == "local" or local_guard,
                      restart=method if method in ANCHOR[1:] + EARLY_RESTART else None,
                      probe_rule=method if method in LENGTHS[1:] else None,
                      return_rule=return_rule,
                      columns=columns if columns in COLUMNS[1:] else None)
    trace_type = ArrivalTrace if handoff else HandoffTrace if direct else Trace
    if finish:
        trace_type = RecoveryTrace
    trace = trace_type([], [], sign, ready)
    previous = set()
    middle = set() if method == "three" else None
    refresh_frame = target = None
    queued = []
    return_image = None
    eligible = True
    residual = None
    before_trim = pause_band = None
    for i in range(FIRST, end+1):
        current = trace.steps[-1] if trace.steps else None
        position = current.sample(i)[0] if current else initial[i-FIRST]
        trace.positions.append(position)
        early = handoff and not current and (i < FIRST+2 or i-duration < ready)
        midway = method == "three" and refresh_frame == i+1
        if (i < FIRST+2 and not early and not midway) or i == end:
            continue
        during_probe = method in ("queued", "deferred") and current and current.probe
        during_direct = (direct and tracker.direct_target is not None
                         and current and abs(current.delta) == MAX_STEP)
        recheck = i == refresh_frame and len(trace.steps) == 1 and (delayed or i-duration < ready)
        survey = finish in INTERMEDIATE and tracker.remainder is not None and i < ready
        check_probe = return_rule in ("corroborated", "matched") and tracker.trend is not None and i < ready
        check_return = (incoming and eligible and current and current.probe and tracker.pending
                        and i == ceil(ready+duration)-1)
        guide = guided and residual is not None and i == int(current.start)+1
        after_trim = method in TRIM_CHECKS and bool(trace.trims) and current is trace.trims[-1]
        pause = after_trim and method == "pause32" and i == int(current.start)+1
        in_flight = (during_probe or during_direct) and current.start < i-duration and i < current.ready
        moving = pause or guide or survey or check_return or check_probe or midway or recheck or in_flight
        if not early and not moving and i-duration < ready:
            continue
        delay = delays[i]
        crop = None
        if delay is not None and 0 <= delay < LAG*FRAME:
            path = approach if early else current if moving else None
            if midway:
                # A long exposure may begin while braking before the new drive.
                path = trace.handoff
            samples = exposure(i, duration, position, path)
            position = mean(x for _, x in samples)
            crop = image(i, samples)
        if pause:
            pause_band = fine_band(crop)
            continue
        if guide:
            remaining = abs(current.origin+current.delta-position)
            residual = guide_trim(residual, remaining, clean_distance(tracker, crop),
                                  fixed=method != "guided_trim")
            continue
        if clean_only:
            # A probe starts a new three-image check. Missing or clipped
            # evidence during this probe leaves its normal return intact.
            clean = duration == .125 and crop is not None and crop.count(0) < 16
            eligible = clean and (not tracker.pending or eligible)
        if survey:
            tracker.survey(i, position, crop)
            continue
        if check_probe or check_return:
            if check_probe:
                tracker.survey_probe(i, position, crop)
            if check_return:
                d = tracker.distance(crop) if crop is not None and len(crop) == 2*BAND_SIZE else None
                return_image = candidates(position, d) if d is not None else None
            continue
        if midway:
            middle = readings(position, crop, model)
            continue
        if early:
            choices = readings(position, crop, model)
            change = early_move(approach, i, position, crop, duration, model, choices=choices, end=end)
            if not change:
                previous = choices
                continue
            target, = choices
            if predict:
                before = [y for y in previous if abs(y-target) <= 128]
                if len(before) == 1:
                    step = intercept(change.step, target-before[0], i-duration/2)
                    trace.extended = step != change.step
                    change = replace(change, step=step)
            if method == "refresh" or delayed:
                refresh_frame = i+2
            trace.handoff = change
            trace.previous_sign = change.previous_sign
            step = change.step
            queued.append(step)
        elif moving:
            if recheck:
                step = refresh(current, target, i, position, crop, duration, model,
                               allow_settled=delayed, middle=middle, end=end)
                trace.refreshed = step is not None
            elif during_direct:
                width = None if method == "follow" else duration
                step = continuation(tracker, current, i, position, crop, width=width, end=end)
                tracker.direct_target = None
            else:
                step = correction(tracker, current, i, position, crop, method == "deferred", end=end)
            if step:
                tracker.pending = None
                queued.append(step)
            elif recheck and i-duration >= ready:
                step = tracker.observe(i, position, crop)
        else:
            pending = tracker.pending
            trend = tracker.trend
            reading = tracker.last_reading
            step = tracker.observe(i, position, crop)
            if after_trim and step is None and i == ceil(current.ready+duration):
                # A weak pair prompted the small move. Test whether contrast
                # has worsened on the very first fully settled observation.
                distance = clean_distance(tracker, crop)
                if (distance is not None and calibration(model)[False][-1] < distance <= 64
                        and (method != "pause32" or worsened(before_trim, pause_band, fine_band(crop)))):
                    delta = -distance if current.delta > 0 else distance
                    if method == "verify_return" and probe_sign is not None:
                        # Only the sign of this already eligible probe can change.
                        direction = probe_sign(i, samples)
                        if direction in (-1, 1):
                            delta = direction * distance
                    step = Step(i+LAG, position, delta, probe=method == "verify_return")
                    if step.probe:
                        # Match the next settled view against both possible
                        # targets. Do not forecast a second shortened move.
                        tracker.pending = i, candidates(position, distance)
                        eligible = False
                    tracker.warning = None
                    trace.rechecks.append(step)
            if residual is not None:
                first, delta = residual
                if i not in (first, first+1) or not weak_warning(tracker, crop):
                    residual = None
                elif i == first+1:
                    residual = None
                    if step and step.probe:
                        # Replace a new search only once. This short move has
                        # no pending sign measurement or automatic return.
                        if method == "center_trim":
                            delta = abs(delta) if step.delta > 0 else -abs(delta)
                        step = Step(step.start, position, delta)
                        tracker.pending = None
                        trace.trims.append(step)
                        if method == "pause32":
                            before_trim, pause_band = fine_band(crop), None
            if (method == "matched_adaptive" and step and step.probe and current
                    and trace.redirects and current is trace.redirects[-1]
                    and i == ceil(current.ready+duration)+1 and reading
                    and reading[:2] == (i-1, position)):
                distance = tracker.last_reading[2]
                if abs(distance-reading[2]) <= 16 and distance < abs(step.delta):
                    step = replace(step, delta=distance if step.delta > 0 else -distance)
                    trace.resized.append(step)
            if tracker.redirected and method == "probe_lead":
                velocity = (step.origin+step.delta-trend.target)/(i-trend.frame)
                step = intercept(step, velocity, i-duration/2)
            if tracker.rechecked:
                trace.rechecks.append(step)
            if tracker.retreated:
                trace.retreats.append(i)
            if finish and pending and i - pending[0] <= 3 and step and not step.probe:
                if incoming and eligible:
                    adjusted = incoming_return(current, step, pending, return_image, duration,
                                               half_period=half_period)
                    if adjusted != step:
                        if guided or method in RESTART_CHECK[2:]:
                            residual = ceil(adjusted.ready+duration), step.delta-adjusted.delta
                        step = adjusted
                        trace.shortened.append(step)
                trace.returns.append(step)
                if tracker.redirected:
                    trace.redirects.append(step)
            if tracker.finished:
                # Only reconsider a proposed final move. The tracker has already
                # cleared the pending return, so a veto cannot queue a retry.
                if method == "pooled_veto" and crop.count(0) >= 16:
                    pooled = defocus(model, crop)
                    if pooled is not None and pooled <= 32:
                        trace.withheld.append(step)
                        continue
                trace.finishes.append(step)
                if tracker.extended_return:
                    trace.extensions.append(step)
        if step:
            return_image = None
            trace.steps.append(step)
            ready = step.ready
    return trace, queued


def trial(scan, model, light, mode, seed, sign, *, methods=METHODS,
          noise_profile="constant", durations=DURATIONS, end=END):
    initial, ready, previous, delays, noise, render, scene, approach = fixture(
        scan, model, light, mode, seed, sign, noise_profile=noise_profile, end=end)
    result = {}
    for duration in durations:
        # Share pixels only for identical exposure paths in this episode.
        cache = {}
        def image(i, samples):
            key = i, tuple(samples)
            if key not in cache:
                frozen = (samples if mode in CONTINUING_MOTION
                          else [(min(t, STOP), x) for t, x in samples])
                cache[key] = render(i, None, noise=noise[i-FIRST], exposure=frozen,
                                    flat=mode == "flat")
            return cache[key]

        paths = {}
        for method in methods:
            paths[method] = replay(initial, ready, previous, model, method, delays, image,
                                   duration, approach, end=end)
        # Only the scorer sees the independent truth at a command start.
        truth = [scene(i) for i in range(FIRST, end+1)]
        traces = {name: trace for name, (trace, _) in paths.items()}
        for trace in traces.values():
            if isinstance(trace, ArrivalTrace) and trace.handoff:
                first = trace.handoff.step
                actual = scene(first.start + 2*first.ramp)
                trace.arrival_error = abs(first.origin+first.delta-actual)
            if isinstance(trace, RecoveryTrace):
                trace.wrong_rechecks = sum((scene(s.start)-s.origin)*s.delta <= 0
                                           for s in trace.rechecks)
                trace.wrong_starts = [s.start for s in trace.finishes
                                      if (scene(s.start)-s.origin)*s.delta <= 0]
                trace.wrong_returns = sum((scene(s.start)-s.origin)*s.delta <= 0
                                          for s in trace.returns)
                trace.wrong_probes = sum((scene(s.start)-s.origin)*s.delta <= 0
                                         for s in trace.steps if s.probe)
                trace.near_launches = sum(abs(s.origin-scene(s.start)) <= 32
                                          for s in trace.steps if s.probe)
                trace.wrong_trims = sum((scene(s.start)-s.origin)*s.delta <= 0
                                        for s in trace.trims)
                trace.wrong_shortened = sum((scene(s.start)-s.origin)*s.delta <= 0
                                            for s in trace.shortened)
                trace.wrong_redirects = sum((scene(s.start)-s.origin)*s.delta <= 0
                                            for s in trace.redirects)
                for step in trace.redirects:
                    arrival = step.start + 2*step.ramp
                    if arrival <= end:
                        gap = scene(arrival)-step.origin
                        trace.arrived += 1
                        trace.farther += int(abs(gap-step.delta) > abs(gap))
                trace.wrong_withheld = sum((scene(s.start)-s.origin)*s.delta <= 0
                                           for s in trace.withheld)
        starts = {name: [(s.start, s.origin, s.delta, scene(s.start)) for s in queued]
                  for name, (_, queued) in paths.items()}
        result[duration] = truth, traces, starts
    return result


def report(seeds, output, *, pursuit=False, handoff=False, arrival=False, confirm=False,
           recover=False):
    confirm = confirm or recover
    arrival = arrival or confirm
    methods = HANDOFF if handoff else PURSUIT if pursuit else METHODS
    modes = ("moving", "blind_reverse", "slow", "still", "flat")
    columns = ["handoffs", "prefix_holds"] if handoff or arrival else []
    if arrival:
        methods = CONFIRM if confirm else ARRIVAL
        modes += ("turn_stop", "double_turn")
        if confirm:
            modes += ("variable_stop", "variable_turn")
        columns += ["extended", "refreshed", "capped", "arrived", "arrival_mae"]
    if recover:
        methods = RECOVER
        columns += ["finishes", "before_stop", "wrong_finish"]
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["light", "motion", "model", "exposure", "method", "n", "moving_pct",
                     "moving_mae", "stop_pct", "stop_mae", "stop_p95", "failed", "median_delay",
                     "p95_delay", "held", "moves", "probes", "extra_travel", "reversals",
                     "post_stop", "late", "early_success", "renewed", "queued", "wrong_way"]
                    + columns)
    for name, model in (("move_1", "gaussian"), ("delayed-move", "disc")):
        _, scan = [s for s in observations() if s[0]["run"] == name]
        for light in ("normal", "dim"):
            for mode in modes:
                signs = (0,) if mode in ("still", "flat") else (-1, 1)
                cases = [trial(scan, model, light, mode, seed, sign, methods=methods)
                         for sign in signs for seed in seeds]
                for duration in DURATIONS:
                    rows = [case[duration] for case in cases]
                    for method in methods:
                        starts = [s for _, _, moves in rows for s in moves[method]]
                        wrong = sum((y-x)*d <= 0 for _, x, d, y in starts)
                        extra = []
                        if handoff or arrival:
                            changes = sum(t[method].handoff is not None for _, t, _ in rows)
                            holds = sum(all(abs(round(x)-y) <= 32 for x, y in
                                            zip(t[method].positions[:3], truth[:3], strict=True))
                                        for truth, t, _ in rows)
                            extra = [changes, holds]
                        if arrival:
                            active = [t[method] for _, t, _ in rows if t[method].handoff]
                            errors = [t.arrival_error for t in active]
                            extra.extend([sum(t.extended for t in active),
                                          sum(t.refreshed for t in active),
                                          sum(abs(t.handoff.step.delta) == MAX_STEP for t in active),
                                          sum(e <= 32 for e in errors),
                                          round(mean(errors), 2) if errors else ""])
                        if recover:
                            paths = [t[method] for _, t, _ in rows
                                     if isinstance(t[method], RecoveryTrace)]
                            finishes = [s for path in paths for s in path.finishes]
                            extra.extend([len(finishes), sum(s.start < STOP for s in finishes),
                                          sum(len(path.wrong_starts) for path in paths)])
                        writer.writerow([light, mode, model, duration, method,
                                         *scores([(y, t) for y, t, _ in rows], method),
                                         len(starts), wrong, *extra])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    studies = parser.add_mutually_exclusive_group()
    studies.add_argument("--pursuit", action="store_true", help="test early direct drives")
    studies.add_argument("--handoff", action="store_true", help="test early tracking corrections")
    studies.add_argument("--arrival", action="store_true", help="predict position at arrival")
    studies.add_argument("--confirm", action="store_true", help="confirm motion before leading")
    studies.add_argument("--recover", action="store_true", help="finish capped probe returns")
    args = parser.parse_args()
    start = 117000 if args.handoff else 114000 if args.pursuit else 111000
    if args.arrival or args.confirm:
        start = 123000 if args.confirm else 120000
    if args.recover:
        start = 133000
    seeds = range(start, start+100) if args.validation else range(start-1000, start-980)
    report(seeds, sys.stdout, pursuit=args.pursuit, handoff=args.handoff,
           arrival=args.arrival, confirm=args.confirm, recover=args.recover)
