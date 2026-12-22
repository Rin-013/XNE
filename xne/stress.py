"""Repeatable synthetic scenario evaluation; no actual camera performance claims."""
import argparse,json
from dataclasses import replace
from statistics import mean,median
from random import Random
from .sim import Config, reactive, velocity, AlphaBeta, WindowVelocity, TurnVelocity, AdaptiveTurn, evaluate

SCENARIOS={
    "nominal":Config(),
    "low_signal":replace(Config(),noise=.05),
    "fast_motion":replace(Config(),acceleration=.035,motion_period=7),
    "stale_observations":replace(Config(),dropout=.25),
    "slow_lens":replace(Config(),lens_step=.025,horizon=5),
    "biased_observation":replace(Config(),bias=.025),
    "compound":replace(Config(),noise=.035,dropout=.15,lens_step=.035,horizon=4,
                        acceleration=.025,motion_period=8),
}

def percentile(values,p):
    values=sorted(values)
    x=(len(values)-1)*p
    i=int(x)
    return values[i]+(values[min(i+1,len(values)-1)]-values[i])*(x-i)

def paired_intervals(candidate, baseline, draws=2000):
    """Resample matched whole episodes. Positive differences favor the baseline."""
    if not candidate or len(candidate) != len(baseline):
        raise ValueError("paired episodes required")
    rng = Random(56000)
    n = len(candidate)
    errors, times = [], []
    for _ in range(draws):
        indices = rng.choices(range(n), k=n)
        errors.append(sum(candidate[i]["mae"] - baseline[i]["mae"] for i in indices) / n)
        a, b = ([rows[i]["sustained_ticks"] for i in indices if not rows[i]["sustained_failed"]]
                for rows in (candidate, baseline))
        if a and b:
            times.append(median(a) - median(b))

    def interval(values):
        return [percentile(values, p) for p in (.025, .975)] if values else None

    return {"draws": draws, "valid_latency_draws": len(times),
            "mae_delta_ci95": interval(errors), "median_ticks_delta_ci95": interval(times)}


def report(seed,episodes,extra=None,*,paired=False):
    if episodes<1 or seed<0 or (seed<10160 and seed+episodes>10000):
        raise ValueError("positive episode count and disjoint training seeds required")
    policies={"reactive":lambda:reactive,"velocity":lambda:velocity,"alpha_beta":AlphaBeta,"window_velocity":WindowVelocity,
              "turn_velocity":TurnVelocity, "adaptive_turn":AdaptiveTurn,
              "local_turn":lambda: AdaptiveTurn(learn_center=True)}
    if extra: policies.update(extra)
    results={}
    comparisons = {}
    adaptive = {}
    local = {}
    scenarios = dict(SCENARIOS)
    if paired:
        scenarios["midrange_control"] = Config(midrange=True)
        scenarios["midrange_noisy"] = Config(midrange=True, noise=.05, dropout=.15)
        scenarios["midrange_irregular"] = Config(irregular=True)
        scenarios["midrange_offset"] = Config(midrange=True, center=.29, amplitude=.18)
        scenarios["midrange_mirror"] = replace(scenarios["midrange_offset"], mirror=True)
        scenarios["midrange_stop"] = replace(scenarios["midrange_offset"], stop_tick=90)
    for scenario,cfg in scenarios.items():
        scores={}
        runs={}
        for name,factory in policies.items():
            rows=[evaluate(factory(),seed+i,cfg) for i in range(episodes)]
            runs[name] = rows
            sustained = [r["sustained_ticks"] for r in rows if not r["sustained_failed"]]
            acquired=[r["acquisition_ticks"] for r in rows if not r["acquisition_failed"]]
            scores[name]={"mae":mean(r["mae"] for r in rows),
                "p95_episode_mae":percentile([r["mae"] for r in rows],.95),
                "in_focus":mean(r["in_focus"] for r in rows),
                "movement":mean(r["movement"] for r in rows),
                "reversals":mean(r["reversals"] for r in rows),
                "sustained_failure_rate":mean(r["sustained_failed"] for r in rows),
                "median_sustained_ticks":median(sustained) if sustained else None,
                "p95_sustained_ticks":percentile(sustained,.95) if sustained else None,
                "p99_sustained_ticks":percentile(sustained,.99) if sustained else None,
                "acquisition_failure_rate":mean(r["acquisition_failed"] for r in rows),
                "median_acquired_ticks":median(acquired) if acquired else None,
                "p95_acquired_ticks":percentile(acquired,.95) if acquired else None}
            if cfg.midrange or cfg.irregular:
                scores[name]["reversal_mae"] = mean(r["reversal_mae"] for r in rows)
            if cfg.stop_tick is not None:
                for key in ("stationary_mae", "stationary_reversals"):
                    scores[name][key] = mean(r[key] for r in rows)
        results[scenario]=scores
        if paired:
            comparisons[scenario] = paired_intervals(runs["turn_velocity"], runs["window_velocity"])
            adaptive[scenario] = {name: paired_intervals(runs["adaptive_turn"], runs[name])
                                  for name in ("velocity", "window_velocity", "turn_velocity")}
            local[scenario] = {name: paired_intervals(runs["local_turn"], runs[name])
                               for name in ("adaptive_turn", "neural") if name in runs}
    return {"schema":"xne.synthetic.stress.v4","synthetic_only":True,
            "local_minus_baseline":local,
            "adaptive_minus_baseline":adaptive,
            "turn_minus_window":comparisons,
            "seed":seed,"episodes_per_scenario":episodes,"scenarios":results}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=int,default=2000)
    p.add_argument("--episodes",type=int,default=40)
    p.add_argument("--model")
    p.add_argument("--paired", action="store_true",
                   help="Include midrange reversals and paired bootstrap comparisons")
    a=p.parse_args()
    extra={}
    if a.model:
        from .model import load_policy
        policy=load_policy(a.model)
        extra["neural"]=lambda:policy
    print(json.dumps(report(a.seed,a.episodes,extra,paired=a.paired),indent=2))
if __name__=="__main__":
    main()
