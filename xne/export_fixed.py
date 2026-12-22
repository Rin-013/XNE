"""Export a locally trained 4-16-16-1 FocusNet and measure quantization error."""
import argparse,json
from statistics import mean
from .fixed import quantize,predict,float_predict,save_header
from .sim import episode_means, samples, Config, evaluate, reactive, velocity

def checkpoint_layers(path):
    """Read a local checkpoint in the same layer order for export and replay."""
    import torch
    from .model import build
    net = build()
    net.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    return [(m.weight.detach().tolist(), m.bias.detach().tolist())
            for m in net if isinstance(m, torch.nn.Linear)]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkpoint")
    p.add_argument("--output",default="artifacts/focusnet_weights.h")
    p.add_argument("--seed",type=int,default=5000)
    p.add_argument("--episodes",type=int,default=20)
    a=p.parse_args()
    if a.episodes<1 or a.seed<0 or (a.seed<10160 and a.seed+a.episodes>10000):
        p.error("positive episode count and disjoint training seed range required")
    layers=checkpoint_layers(a.checkpoint)
    model=quantize(layers)
    errors=[abs(float_predict(layers,f)-predict(model,f)) for f,_ in samples(a.seed,a.episodes)]
    policies={"reactive":reactive,"velocity":velocity,"float":lambda f:float_predict(layers,f),
              "fixed":lambda f:predict(model,f)}
    scores={}
    for name,fn in policies.items():
        rows=[evaluate(fn,a.seed+i,Config()) for i in range(a.episodes)]
        scores[name]=episode_means(rows)
    report={"synthetic_only":True,"mean_output_error":mean(errors),"max_output_error":max(errors),
            "seed":a.seed,"episodes":a.episodes,"metrics":scores,
            "weight_bytes":336,"bias_bytes":132,"dense_macs":336}
    save_header(model,a.output)
    print(json.dumps(report,indent=2))
if __name__=="__main__":
    main()
