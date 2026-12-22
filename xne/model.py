"""Tiny host-side MLP; 369 parameters, not a target runtime."""
import torch
from torch import nn

def build():
    return nn.Sequential(nn.Linear(4,16),nn.ReLU(),nn.Linear(16,16),
                         nn.ReLU(),nn.Linear(16,1),nn.Sigmoid())

def load_policy(path):
    net=build()
    net.load_state_dict(torch.load(path,map_location="cpu",weights_only=True))
    net.eval()
    @torch.inference_mode()
    def predict(f):
        return net(torch.tensor(f,dtype=torch.float32)).item()
    return predict
