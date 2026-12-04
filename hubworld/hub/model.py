"""Policy/value network.

A position arrives as a short list of (index, value) pairs (see search.h), so the first layer is a weighted sum of
table rows; a residual MLP follows.  Every card has its own rows and its own outputs, wherever it is.
"""
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from .engine import NA, NX, PLAIN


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
        # The value sees only the inputs in PLAIN, through a small network of its own.  Given the cards as well,
        # it learns to recognise the game a position comes from (and its result) instead of judging the position.
        sel = torch.zeros(NX, len(PLAIN))
        sel[PLAIN, torch.arange(len(PLAIN))] = 1.0
        self.register_buffer("sel", sel, persistent=False)
        self.v1, self.v2, self.v3 = nn.Linear(len(PLAIN), 192), nn.Linear(192, 96), nn.Linear(96, 2)   # who wins; margin in agents / 3

    def forward(self, idx, val):
        x = self.table(idx, per_sample_weights=val) + self.bias
        for b in self.blocks:
            x = b(x)
        x = self.norm(x)
        plain = F.embedding_bag(idx, self.sel, per_sample_weights=val, mode="sum", padding_idx=0)
        out = torch.tanh(self.v3(F.gelu(self.v2(F.gelu(self.v1(plain))))))
        return self.policy(x), out[:, 0], out[:, 1]


class NetEvaluator:
    """For the search: a position is worth mostly the chance to win, partly the expected margin in agents
    (a steadier signal than the bare result, and it tells a close game from a lost one)."""

    def __init__(self, net, margin=0.25):
        self.net, self.margin = net, margin

    def __call__(self, idx, val, heur=None):
        self.net.eval()
        with torch.inference_mode():
            logits, v, m = self.net(torch.from_numpy(idx.astype(np.int64)), torch.from_numpy(val))
        return logits.numpy(), ((1 - self.margin) * v + self.margin * m).numpy()


def save(net, path, **extra):
    torch.save({"dim": net.dim, "blocks": net.n_blocks, "state": net.state_dict(), **extra}, path)


def load(path):
    ck = torch.load(path, map_location="cpu", weights_only=False)
    net = HubNet(ck["dim"], ck["blocks"])
    net.load_state_dict(ck["state"])
    net.eval()
    return net, ck
