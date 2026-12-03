"""Policy/value network.

A position arrives as a short list of (index, value) pairs (see search.h), so the first layer is a weighted sum of
table rows; a residual MLP follows.  Every card has its own rows and its own outputs, wherever it is.
"""
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from .engine import NA, NX


class Block(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.n, self.f1, self.f2 = nn.LayerNorm(d), nn.Linear(d, d), nn.Linear(d, d)

    def forward(self, x):
        return x + self.f2(F.gelu(self.f1(self.n(x))))


class HubNet(nn.Module):
    def __init__(self, dim=384, blocks=4):
        super().__init__()
        self.dim, self.n_blocks = dim, blocks
        self.table = nn.EmbeddingBag(NX, dim, mode="sum", padding_idx=0)
        nn.init.normal_(self.table.weight, std=0.1)
        self.bias = nn.Parameter(torch.zeros(dim))
        self.blocks = nn.ModuleList(Block(dim) for _ in range(blocks))
        self.norm = nn.LayerNorm(dim)
        self.policy = nn.Linear(dim, NA)
        self.v1, self.v2 = nn.Linear(dim, 128), nn.Linear(128, 1)

    def forward(self, idx, val):
        x = self.table(idx, per_sample_weights=val) + self.bias
        for b in self.blocks:
            x = b(x)
        x = self.norm(x)
        return self.policy(x), torch.tanh(self.v2(F.gelu(self.v1(x)))).squeeze(1)


class NetEvaluator:
    def __init__(self, net):
        self.net = net

    def __call__(self, idx, val, heur=None):
        self.net.eval()
        with torch.inference_mode():
            logits, v = self.net(torch.from_numpy(idx.astype(np.int64)), torch.from_numpy(val))
        return logits.numpy(), v.numpy()


def save(net, path, **extra):
    torch.save({"dim": net.dim, "blocks": net.n_blocks, "state": net.state_dict(), **extra}, path)


def load(path):
    ck = torch.load(path, map_location="cpu", weights_only=False)
    net = HubNet(ck["dim"], ck["blocks"])
    net.load_state_dict(ck["state"])
    net.eval()
    return net, ck
