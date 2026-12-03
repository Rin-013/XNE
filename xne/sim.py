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

def episode(seed, cfg=Config()):
    r = Random(seed)
    x, v = r.uniform(.2,.8), r.uniform(-.025,.025)
    truth = []
    for t in range(cfg.steps + cfg.horizon):
        if t % 13 == 0:
            v = clamp(v + r.gauss(0,.018), -.065,.065)
        x += v
        if x < 0 or x > 1:
            x = clamp(x)
            v = -v
        truth.append(x)
    obs = [clamp(x+r.gauss(0,cfg.noise)) for x in truth]
    return truth, obs

def features(obs, t, horizon):
    return (obs[t], obs[t]-obs[max(0,t-1)],
            obs[max(0,t-1)]-obs[max(0,t-2)], horizon/10)

def reactive(f):
    return f[0]

def velocity(f):
    return clamp(f[0]+(0.65*f[1]+0.35*f[2])*f[3]*10)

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
