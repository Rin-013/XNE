"""Synthetic 1-D focus tracking. Not a model of proprietary Fujifilm AF."""
from dataclasses import dataclass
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

def episode(seed, cfg=Config()):
    r = Random(seed)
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
    obs = [clamp(x+cfg.bias+r.gauss(0,cfg.noise)) for x in truth]
    # Held-last observation simulates stale measurements, not actual PDAF dropout.
    if cfg.dropout:
        for t in range(1,len(obs)):
            if r.random() < cfg.dropout: obs[t] = obs[t-1]
    return truth, obs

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
        slope = sum((i - center) * z for i, z in enumerate(self.history)) / (
            n * (n * n - 1) / 12
        )
        prediction = sum(self.history) / n + slope * (center + f[3] * 10)
        return 1 - abs(prediction % 2 - 1)


def samples(seed, n, cfg=Config()):
    for i in range(n):
        truth, obs = episode(seed+i,cfg)
        for t in range(2,cfg.steps):
            yield features(obs,t,cfg.horizon), truth[t+cfg.horizon]

def evaluate(policy, seed, cfg=Config()):
    truth, obs = episode(seed,cfg)
    lens, errors, movement, first = .5, [], 0., None
    # Commands arrive after horizon ticks; movement remains bounded.
    queue = [lens]*cfg.horizon
    for t in range(cfg.steps):
        queue.append(clamp(float(policy(features(obs,t,cfg.horizon)))))
        target = queue.pop(0)
        delta = clamp(target-lens,-cfg.lens_step,cfg.lens_step)
        lens += delta
        movement += abs(delta)
        err = abs(lens-truth[t])
        errors.append(err)
        if first is None and err <= cfg.tolerance:
            first = t
    return dict(mae=mean(errors), in_focus=mean(e<=cfg.tolerance for e in errors),
                movement=movement, acquisition_ticks=cfg.steps if first is None else first,
                acquisition_failed=int(first is None))
