"""Synthetic 1-D focus tracking. Not a model of proprietary Fujifilm AF."""
from dataclasses import dataclass
from math import cos, pi, sin, tau
from random import Random
from statistics import mean, median

def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))

@dataclass(frozen=True)
class Config:
    steps: int = 180
    noise: float = 0.012
    lens_step: float = 0.055
    horizon: int = 3
    tolerance: float = 0.025
    acceleration: float = 0.018
    motion_period: int = 13
    bias: float = 0.0
    dropout: float = 0.0
    midrange: bool = False
    irregular: bool = False
    center: float = .5
    amplitude: float = .3
    stop_tick: int | None = None
    mirror: bool = False

def episode(seed, cfg=Config()):
    r = Random(seed)
    if cfg.irregular:
        truth = _irregular_motion(r, cfg.steps + cfg.horizon)
    elif cfg.midrange:
        phase, period = r.uniform(0, tau), r.uniform(32, 64)
        truth = [cfg.center + cfg.amplitude * sin(phase + tau*t/period)
                 for t in range(cfg.steps + cfg.horizon)]
    else:
        truth = _reflecting_motion(r, cfg)
    if cfg.stop_tick is not None:
        if not 0 < cfg.stop_tick <= cfg.steps - 90:
            raise ValueError("Need motion followed by 30 settling and 60 stationary ticks")
        truth[cfg.stop_tick:] = [truth[cfg.stop_tick-1]] * (len(truth) - cfg.stop_tick)
    obs = [clamp(x+cfg.bias+r.gauss(0,cfg.noise)) for x in truth]
    # Held-last observation simulates stale measurements, not actual PDAF dropout.
    if cfg.dropout:
        for t in range(1,len(obs)):
            if r.random() < cfg.dropout: obs[t] = obs[t-1]
    if cfg.mirror:
        return [1-x for x in truth], [1-z for z in obs]
    return truth, obs


def _irregular_motion(r, length):
    """Vary both the speed and distance of successive midrange turns."""
    near = r.choice((True, False))
    truth = [r.uniform(.12, .37) if near else r.uniform(.63, .88)]
    while len(truth) < length:
        near = not near
        start = truth[-1]
        end = r.uniform(.12, .37) if near else r.uniform(.63, .88)
        duration = r.randint(18, 35)
        truth.extend(start + (end - start) * (1 - cos(pi*i/duration)) / 2
                     for i in range(1, duration + 1))
    return truth[:length]


def _reflecting_motion(r, cfg):
    x, v = r.uniform(.2,.8), r.uniform(-.025,.025)
    truth = []
    for t in range(cfg.steps + cfg.horizon):
        if t % cfg.motion_period == 0:
            v = clamp(v + r.gauss(0,cfg.acceleration), -.065,.065)
        x += v
        if x < 0 or x > 1:
            x = clamp(x)
            v = -v
        truth.append(x)
    return truth

def features(obs, t, horizon):
    return (obs[t], obs[t]-obs[max(0,t-1)],
            obs[max(0,t-1)]-obs[max(0,t-2)], horizon/10)

def reactive(f):
    return f[0]

def velocity(f):
    return clamp(f[0]+(0.65*f[1]+0.35*f[2])*f[3]*10)

class AlphaBeta:
    """Stateful classical position/velocity filter; instantiate per episode."""
    def __init__(self, alpha=.70, beta=.20):
        self.alpha,self.beta=alpha,beta
        self.x=None
        self.v=0.
    def __call__(self,f):
        z=f[0]
        if self.x is None:
            self.x=z
        else:
            prior=self.x+self.v
            residual=z-prior
            self.x=clamp(prior+self.alpha*residual)
            self.v=clamp(self.v+self.beta*residual,-.1,.1)
        return clamp(self.x+self.v*f[3]*10)

def _slope(history):
    n = len(history)
    center = (n - 1) / 2
    return sum((i - center) * x for i, x in enumerate(history)) / (n * (n * n - 1) / 12)


class WindowVelocity:
    """Fit a line to recent observations and reflect at the simulator's bounds."""
    def __init__(self, window=5):
        if not isinstance(window, int) or window < 2:
            raise ValueError("A line needs at least two observations")
        self.window = window
        self.history = []

    def __call__(self, f):
        self.history.append(f[0])
        self.history = self.history[-self.window:]
        n = len(self.history)
        if n == 1:
            return f[0]
        center = (n - 1) / 2
        slope = _slope(self.history)
        prediction = sum(self.history) / n + slope * (center + f[3] * 10)
        return 1 - abs(prediction % 2 - 1)


class ArrivalTrend:
    """Check a five-sample line against the recent direction before projecting."""
    def __init__(self):
        self.history = []
        self.previous = None

    def __call__(self, f):
        self.history = (self.history + [f[0]])[-5:]
        xs = self.history
        prediction = median(xs[-3:])
        if len(xs) >= 3:
            trend = median((x - y) / (i - j) for i, x in enumerate(xs)
                           for j, y in enumerate(xs[:i]))
            a, b, c = xs[-3:]
            recent = (c - a) / 2
            horizon = f[3] * 10
            # Two consistent increments can signal a turn or new acceleration.
            if (abs(recent) > .010 and abs(b - (a+c)/2) < .4*abs(recent)
                    and (abs(recent) > 1.3*abs(trend) or recent*trend < 0)):
                prediction = clamp(c + recent*horizon)
            elif min(abs(trend), abs(recent)) >= .006 and trend*recent > 0:
                prediction = clamp(mean(xs) + _slope(xs) * ((len(xs)-1)/2 + horizon))
        if self.previous is None or abs(prediction - self.previous) > .008:
            self.previous = prediction
        return self.previous


class TurnVelocity:
    """Simulated edge turns only. Unfold the incoming track before fitting a line."""
    def __init__(self):
        self.history = []
        self.previous = self.command = None
        self.velocity = 0.
        self.repeats = 0

    def __call__(self, f):
        z = f[0]
        # A repeated interior value may be held input. Coast for at most two ticks.
        if z == self.previous and 0 < z < 1:
            self.repeats += 1
            if self.repeats <= 2:
                z = clamp(z + self.velocity * self.repeats)
            else:
                self.history.clear()
        else:
            self.previous, self.repeats = z, 0
        if self.history:
            last = self.history[-1]
            if self.velocity < -.01 and last < .045 and z > last:
                self.history = [-x for x in self.history]
            elif self.velocity > .01 and last > .955 and z < last:
                self.history = [2 - x for x in self.history]
        self.history.append(z)
        self.history = self.history[-7:]
        n = len(self.history)
        if n == 1:
            self.velocity, self.command = 0., z
            return z
        center = (n - 1) / 2
        slope = _slope(self.history)
        self.velocity = clamp(slope, -.065, .065)
        prediction = sum(self.history) / n + self.velocity * (center + f[3] * 10)
        reflected = 1 - abs(prediction % 2 - 1)
        if abs(reflected - self.command) > .012:
            self.command = reflected
        return self.command


class AdaptiveTurn:
    """Learn systematic overshoot from forecasts whose due tick has arrived."""
    def __init__(self, *, learn_center=False):
        self.learn_center = learn_center
        self.decay = .98 if learn_center else .97
        self.deadband = .020 if learn_center else .018
        self.base = TurnVelocity()
        self.delay = None
        self._clear()

    def _clear(self):
        self.pending = []
        self.cross = self.energy = 0.
        self.positions = self.residuals = self.weight = 0.
        self.command = None

    def _update(self, offset, error):
        self.cross = self.decay * self.cross + offset * error
        self.energy = self.decay * self.energy + offset * offset
        if self.learn_center:
            self.positions = self.decay * self.positions + offset
            self.residuals = self.decay * self.residuals + error
            self.weight = self.decay * self.weight + 1

    def _correction(self, offset):
        # Subtract the weighted means before fitting the local slope.
        center = self.positions / self.weight if self.weight else 0.
        bias = self.residuals / self.weight if self.weight else 0.
        covariance = self.cross - self.positions * bias
        variance = max(0., self.energy - self.positions * center)
        gain = clamp(covariance / (.01 + variance), 0., .6)
        # Reduce the intercept's effect when motion provides little evidence.
        return gain, gain * (offset - center) + min(1., 4 * gain) * bias

    def __call__(self, f):
        forecast = self.base(f)
        delay = round(f[3] * 10)
        if delay != self.delay or self.base.repeats > 2:
            self._clear()
            self.delay = delay
        if delay <= 0 or self.base.repeats > 2:
            return forecast

        # Discounted one-variable ridge fit. Skip repeated interior readings.
        if len(self.pending) == delay:
            past, offset = self.pending.pop(0)
            if not self.base.repeats:
                self._update(offset, past - f[0])
        # Mean of the last three readings, relative to the simulator's midpoint.
        offset = f[0] - (2 * f[1] + f[2]) / 3 - .5
        self.pending.append((forecast, offset))
        gain, correction = self._correction(offset)
        corrected = clamp(forecast - correction)
        if not gain or self.command is None or abs(corrected - self.command) > self.deadband:
            self.command = corrected
        return self.command


def reversal_error(truth, errors):
    """Mean error in complete six-tick windows beginning at interior turns."""
    windows = [mean(errors[t:t+6]) for t in range(1, len(errors)-5)
               if (truth[t] - truth[t-1]) * (truth[t+1] - truth[t]) < 0]
    return mean(windows) if windows else None


def samples(seed, n, cfg=Config()):
    for i in range(n):
        truth, obs = episode(seed+i,cfg)
        for t in range(2,cfg.steps):
            yield features(obs,t,cfg.horizon), truth[t+cfg.horizon]

def evaluate(policy, seed, cfg=Config()):
    truth, obs = episode(seed,cfg)
    lens, errors, movement, first = .5, [], 0., None
    streak = reversals = direction = 0
    stationary_direction = stationary_reversals = 0
    confirmed = None
    # Commands arrive after horizon ticks; movement remains bounded.
    queue = [lens]*cfg.horizon
    for t in range(cfg.steps):
        queue.append(clamp(float(policy(features(obs,t,cfg.horizon)))))
        target = queue.pop(0)
        delta = clamp(target-lens,-cfg.lens_step,cfg.lens_step)
        lens += delta
        movement += abs(delta)
        if delta:
            reversals += direction * delta < 0
            direction = 1 if delta > 0 else -1
            if cfg.stop_tick is not None and t >= cfg.steps - 60:
                stationary_reversals += stationary_direction * delta < 0
                stationary_direction = direction
        err = abs(lens-truth[t])
        errors.append(err)
        if first is None and err <= cfg.tolerance:
            first = t
        if t >= cfg.horizon and err <= cfg.tolerance:
            streak += 1
            if streak == 3 and confirmed is None:
                confirmed = t
        else:
            streak = 0
    result = dict(mae=mean(errors), in_focus=mean(e<=cfg.tolerance for e in errors),
                movement=movement, acquisition_ticks=cfg.steps if first is None else first,
                acquisition_failed=int(first is None), reversals=reversals,
                sustained_ticks=cfg.steps if confirmed is None else confirmed,
                sustained_failed=int(confirmed is None))
    if cfg.midrange or cfg.irregular:
        result["reversal_mae"] = reversal_error(truth, errors)
    if cfg.stop_tick is not None:
        result["stationary_mae"] = mean(errors[-60:])
        result["stationary_reversals"] = stationary_reversals
    return result


def episode_means(rows):
    """Preserve legacy first-hit scores, condition sustained latency on success."""
    scores = {k: mean(r[k] for r in rows) for k in rows[0]
              if k not in ("sustained_ticks", "reversal_mae")}
    if "reversal_mae" in rows[0]:
        values = [r["reversal_mae"] for r in rows if r["reversal_mae"] is not None]
        scores["reversal_mae"] = mean(values) if values else None
    confirmed = [r["sustained_ticks"] for r in rows if not r["sustained_failed"]]
    scores["sustained_ticks"] = mean(confirmed) if confirmed else None
    return scores
