"""Synthetic 1-D focus tracking. Not a model of proprietary Fujifilm AF."""
from dataclasses import dataclass
from math import sin, tau
from random import Random
from statistics import mean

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

def episode(seed, cfg=Config()):
    r = Random(seed)
    if cfg.midrange:
        phase, period = r.uniform(0, tau), r.uniform(32, 64)
        truth = [.5 + .3 * sin(phase + tau*t/period) for t in range(cfg.steps + cfg.horizon)]
    else:
        truth = _reflecting_motion(r, cfg)
    obs = [clamp(x+cfg.bias+r.gauss(0,cfg.noise)) for x in truth]
    # Held-last observation simulates stale measurements, not actual PDAF dropout.
    if cfg.dropout:
        for t in range(1,len(obs)):
            if r.random() < cfg.dropout: obs[t] = obs[t-1]
    return truth, obs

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
    def __init__(self):
        self.history = []

    def __call__(self, f):
        self.history.append(f[0])
        self.history = self.history[-5:]
        n = len(self.history)
        if n == 1:
            return f[0]
        center = (n - 1) / 2
        slope = _slope(self.history)
        prediction = sum(self.history) / n + slope * (center + f[3] * 10)
        return 1 - abs(prediction % 2 - 1)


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


def samples(seed, n, cfg=Config()):
    for i in range(n):
        truth, obs = episode(seed+i,cfg)
        for t in range(2,cfg.steps):
            yield features(obs,t,cfg.horizon), truth[t+cfg.horizon]

def evaluate(policy, seed, cfg=Config()):
    truth, obs = episode(seed,cfg)
    lens, errors, movement, first = .5, [], 0., None
    streak = reversals = direction = 0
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
    return dict(mae=mean(errors), in_focus=mean(e<=cfg.tolerance for e in errors),
                movement=movement, acquisition_ticks=cfg.steps if first is None else first,
                acquisition_failed=int(first is None), reversals=reversals,
                sustained_ticks=cfg.steps if confirmed is None else confirmed,
                sustained_failed=int(confirmed is None))


def episode_means(rows):
    """Preserve legacy first-hit scores, condition sustained latency on success."""
    scores = {k: mean(r[k] for r in rows) for k in rows[0] if k != "sustained_ticks"}
    confirmed = [r["sustained_ticks"] for r in rows if not r["sustained_failed"]]
    scores["sustained_ticks"] = mean(confirmed) if confirmed else None
    return scores
