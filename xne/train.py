import argparse
from pathlib import Path
import torch
from torch.utils.data import DataLoader,TensorDataset
from .model import build
from .sim import samples

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--epochs",type=int,default=12)
    p.add_argument("--output",default="artifacts/focusnet.pt")
    p.add_argument("--device",default="cpu")
    args=p.parse_args()
    torch.manual_seed(42)
    pairs=list(samples(10000,160))
    xs,ys=zip(*pairs)
    data=TensorDataset(torch.tensor(xs,dtype=torch.float32),
                       torch.tensor(ys,dtype=torch.float32).reshape(-1,1))
    loader=DataLoader(data,batch_size=256,shuffle=True)
    net=build().to(args.device)
    opt=torch.optim.Adam(net.parameters(),lr=.002)
    for ep in range(args.epochs):
        total=0
        for x,y in loader:
            x,y=x.to(args.device),y.to(args.device)
            loss=torch.nn.functional.mse_loss(net(x),y)
            opt.zero_grad()
            loss.backward()
            opt.step()
            total+=loss.item()*len(x)
        print(f"epoch={ep+1} train_mse={total/len(data):.6f}")
    output=Path(args.output)
    output.parent.mkdir(parents=True,exist_ok=True)
    torch.save(net.cpu().state_dict(),output)
if __name__=="__main__":
    main()
