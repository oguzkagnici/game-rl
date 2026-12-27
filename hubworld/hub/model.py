"""Policy/value network.

A position arrives as a short list of (index, value) pairs (see search.h), so the first layer is a weighted sum of
table rows; a residual MLP follows.  Every card has its own rows and its own outputs, wherever it is.
"""
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from .engine import NA, NC, NX, NXP, NZ, NSLOT, PLAIN, X_SLOT

ZD = 8          # numbers per card and zone that the value gets about the true deal


class Block(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.n, self.f1, self.f2 = nn.LayerNorm(d), nn.Linear(d, d), nn.Linear(d, d)

    def forward(self, x):
        return x + self.f2(F.gelu(self.f1(self.n(x))))


class HubNet(nn.Module):
    def __init__(self, dim=384, blocks=4, oracle=False, slots=False):
        super().__init__()
        self.dim, self.n_blocks, self.oracle, self.slots = dim, blocks, oracle, slots
        self.table = nn.EmbeddingBag(NXP, dim, mode="sum", padding_idx=0)
        nn.init.normal_(self.table.weight, std=0.1)
        with torch.no_grad():
            self.table.weight[NXP - 3 * NC:].zero_()
        self.bias = nn.Parameter(torch.zeros(dim))
        self.blocks = nn.ModuleList(Block(dim) for _ in range(blocks))
        self.norm = nn.LayerNorm(dim)
        self.policy = nn.Linear(dim, NA)
        # The value sees only the inputs in PLAIN, through a small network of its own.  Given the cards as well,
        # it learns to recognise the game a position comes from (and its result) instead of judging the position.
        sel = torch.zeros(NX, len(PLAIN))
        sel[PLAIN, torch.arange(len(PLAIN))] = 1.0
        self.register_buffer("sel", sel, persistent=False)
        nv = len(PLAIN)
        if oracle:
            # With `oracle`, the value also gets every card where it really is (inputs from NXP on), squeezed to
            # ZD numbers per zone so that it cannot simply recognise the game.  The policy never sees these.
            self.vtable = nn.Parameter(torch.randn(NZ, NC, ZD) * 0.05)
            nv += NZ * ZD
        if slots:                                # the true kind, barrier and costs of the card in each grid slot
            ss = torch.zeros(NX, NSLOT)
            ss[X_SLOT + torch.arange(NSLOT), torch.arange(NSLOT)] = 1.0
            self.register_buffer("ssel", ss, persistent=False)
            nv += NSLOT
        self.v1, self.v2, self.v3 = nn.Linear(nv, 192), nn.Linear(192, 96), nn.Linear(96, 2)   # who wins; margin in agents / 3

    def policy_logits(self, idx, val):
        x = self.table(idx.masked_fill(idx >= NXP, 0), per_sample_weights=val) + self.bias
        for b in self.blocks:
            x = b(x)
        return self.policy(self.norm(x))

    def forward(self, idx, val):
        logits = self.policy_logits(idx, val)
        plain = F.embedding_bag(idx, self.sel, per_sample_weights=val, mode="sum", padding_idx=0)
        if self.oracle:
            w = torch.zeros(NX, NZ, ZD, dtype=val.dtype, device=val.device)
            w[NXP:X_SLOT].view(NZ, NC, NZ, ZD)[torch.arange(NZ), :, torch.arange(NZ)] = self.vtable
            plain = torch.cat([plain, F.embedding_bag(idx, w.view(NX, NZ * ZD), per_sample_weights=val, mode="sum", padding_idx=0)], 1)
        if self.slots:
            plain = torch.cat([plain, F.embedding_bag(idx, self.ssel, per_sample_weights=val, mode="sum", padding_idx=0)], 1)
        out = torch.tanh(self.v3(F.gelu(self.v2(F.gelu(self.v1(plain))))))
        return logits, out[:, 0], out[:, 1]


def greedy_player(net):
    # No critic needed for first-choice matches.
    @torch.inference_mode()
    def evaluate(idx, val):
        logits = net.policy_logits(torch.from_numpy(idx.astype(np.int64)), torch.from_numpy(val))
        return logits.numpy(), None
    return dict(kind="policy", evaluator=evaluate)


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
    torch.save({"dim": net.dim, "blocks": net.n_blocks, "oracle": net.oracle, "slots": net.slots, "state": net.state_dict(), **extra}, path)


def load(path):
    ck = torch.load(path, map_location="cpu", weights_only=False)
    net = HubNet(ck["dim"], ck["blocks"], ck.get("oracle", False), ck.get("slots", False))
    table = ck["state"]["table.weight"]
    if table.shape[0] == NXP - 3 * NC:
        # Old checkpoints lack known Archives, Network and top-card rows.
        ck["state"]["table.weight"] = F.pad(table, (0, 0, 0, 3 * NC))
        # The old replay's oracle indices now fall inside the policy table.
        # Use these weights as --init, never resume with old replay or Adam slots.
        ck["_legacy_inputs"] = True
    net.load_state_dict(ck["state"])
    net.eval()
    return net, ck
