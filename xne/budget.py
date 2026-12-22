import argparse,json

def estimate(mmacs,fps,throughput):
    if min(mmacs,fps,throughput)<=0:
        raise ValueError("inputs must be positive")
    return {"hypothetical":True,"latency_ms":1000*mmacs/throughput,
            "compute_fraction":mmacs*fps/throughput,
            "max_fps":throughput/mmacs}
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("mmacs","fps","throughput"):
        p.add_argument("--"+name,type=float,required=True)
    a=p.parse_args()
    print(json.dumps(estimate(a.mmacs,a.fps,a.throughput),indent=2))
