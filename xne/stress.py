"""Repeatable synthetic scenario evaluation; no actual camera performance claims."""
import argparse,json
from dataclasses import replace
from statistics import mean,median
from .sim import Config,reactive,velocity,AlphaBeta,WindowVelocity,evaluate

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

def report(seed,episodes,extra=None):
    if episodes<1 or seed<0 or (seed<10160 and seed+episodes>10000):
        raise ValueError("positive episode count and disjoint training seeds required")
    policies={"reactive":lambda:reactive,"velocity":lambda:velocity,"alpha_beta":AlphaBeta,"window_velocity":WindowVelocity}
    if extra: policies.update(extra)
    results={}
    for scenario,cfg in SCENARIOS.items():
        scores={}
        for name,factory in policies.items():
            rows=[evaluate(factory(),seed+i,cfg) for i in range(episodes)]
            acquired=[r["acquisition_ticks"] for r in rows if not r["acquisition_failed"]]
            scores[name]={"mae":mean(r["mae"] for r in rows),
                "p95_episode_mae":percentile([r["mae"] for r in rows],.95),
                "in_focus":mean(r["in_focus"] for r in rows),
                "movement":mean(r["movement"] for r in rows),
                "acquisition_failure_rate":mean(r["acquisition_failed"] for r in rows),
                "median_acquired_ticks":median(acquired) if acquired else None,
                "p95_acquired_ticks":percentile(acquired,.95) if acquired else None}
        results[scenario]=scores
    return {"schema":"xne.synthetic.stress.v1","synthetic_only":True,
            "seed":seed,"episodes_per_scenario":episodes,"scenarios":results}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=int,default=2000)
    p.add_argument("--episodes",type=int,default=40)
    p.add_argument("--model")
    a=p.parse_args()
    extra={}
    if a.model:
        from .model import load_policy
        policy=load_policy(a.model)
        extra["neural"]=lambda:policy
    print(json.dumps(report(a.seed,a.episodes,extra),indent=2))
if __name__=="__main__":
    main()
