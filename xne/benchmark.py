import argparse
import json
from statistics import mean
from .sim import evaluate, reactive, velocity, Config

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--episodes",type=int,default=40)
    p.add_argument("--model")
    args=p.parse_args()
    if args.episodes < 1:
        p.error("episodes must be positive")
    policies={"reactive":reactive,"velocity":velocity}
    if args.model:
        from .model import load_policy
        policies["neural"]=load_policy(args.model)
    # Training defaults to seeds 10000+. Final benchmark defaults to 42+.
    results={}
    for name, policy in policies.items():
        rows=[evaluate(policy,args.seed+i,Config()) for i in range(args.episodes)]
        results[name]={k:mean(r[k] for r in rows) for k in rows[0]}
    print(json.dumps({"synthetic_only":True,"seed":args.seed,"episodes":args.episodes,
                      "metrics":results},indent=2))
if __name__=="__main__":
    main()
