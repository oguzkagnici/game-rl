"""Networks for 101 Okey.  The four colours are interchangeable, so each colour goes through the same weights
and the colours talk to each other only through their mean."""
import numpy as np
import torch
import torch.nn as nn

import engine as E

P, Q, G, H, NK = E.P, E.Q, E.G, E.H, E.NK


class Block(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.n, self.f1, self.f2 = nn.LayerNorm(d), nn.Linear(2 * d, 2 * d), nn.Linear(2 * d, d)
        nn.init.zeros_(self.f2.weight), nn.init.zeros_(self.f2.bias)

    def forward(self, h):
        z = self.n(h)
        return h + self.f2(torch.relu(self.f1(torch.cat([z, z.mean(1, keepdim=True).expand_as(z)], 2))))


class Body(nn.Module):
    def __init__(self, per_tile, glob, d, blocks):
        super().__init__()
        self.c, self.g = nn.Linear(13 * per_tile, d), nn.Linear(glob, d)
        self.blocks = nn.ModuleList(Block(d) for _ in range(blocks))
        self.n = nn.LayerNorm(d)

    def forward(self, t, g):
        with torch.autocast("cpu", dtype=torch.bfloat16, enabled=self.training):      # 3x faster updates on CPUs with AMX
            h = self.c(t.flatten(2)) + self.g(g)[:, None]
            for b in self.blocks:
                h = b(h)
        return self.n(h.float())


class Net(nn.Module):
    """The policy sees what the player sees.  The value, used only in training, also sees the other hands and the next tiles."""

    def __init__(self, dim=256, blocks=3, vdim=256, vblocks=2):
        super().__init__()
        self.cfg = dict(dim=dim, blocks=blocks, vdim=vdim, vblocks=vblocks)
        self.pi, self.v = Body(P, G, dim, blocks), Body(P + Q, G + H, vdim, vblocks)
        self.tile, self.rest, self.val = nn.Linear(dim, 26), nn.Linear(dim, 9), nn.Linear(vdim, 1)
        for l in (self.tile, self.rest, self.val):
            nn.init.normal_(l.weight, std=0.01), nn.init.zeros_(l.bias)

    def policy(self, x, legal):
        n = len(x)
        h = self.pi(x[:, :52 * P].view(n, 4, 13, P), x[:, 52 * P:52 * P + G])
        t, r = self.tile(h), self.rest(h.mean(1))
        l = torch.cat([r[:, :7], t[:, :, :13].flatten(1), r[:, 7:8], t[:, :, 13:].flatten(1), r[:, 8:]], 1)
        return l.masked_fill(~legal, -1e9)

    def value(self, x):
        n, a = len(x), 52 * P + G
        t = torch.cat([x[:, :52 * P].view(n, 4, 13, P), x[:, a:a + 52 * Q].view(n, 4, 13, Q)], 3)
        return self.val(self.v(t, torch.cat([x[:, 52 * P:a], x[:, a + 52 * Q:]], 1)).mean(1))[:, 0]


class Player:
    """Plays from the network's first choice (greedy) or by drawing from its probabilities."""

    def __init__(self, net, greedy=True):
        self.net, self.greedy = net.eval(), greedy

    def act(self, pool, ids):
        x, legal = pool.obs(ids)
        with torch.inference_mode():
            l = self.net.policy(torch.from_numpy(x), torch.from_numpy(legal).bool())
            a = l.argmax(1) if self.greedy else torch.distributions.Categorical(logits=l).sample()
        return a.numpy().astype(np.int32)


def save(net, path, **extra):
    torch.save({"cfg": net.cfg, "state": net.state_dict(), **extra}, path)


def load(path):
    ck = torch.load(path, map_location="cpu", weights_only=True)
    net = Net(**ck["cfg"])
    for k, extra in (("pi.c.weight", 0), ("v.c.weight", Q)):                  # checkpoints from before new tile features
        w = ck["state"][k]
        p = w.shape[1] // 13 - extra
        if p < P:
            w = w.view(len(w), 13, p + extra)
            ck["state"][k] = torch.cat([w[..., :p], w.new_zeros(len(w), 13, P - p), w[..., p:]], 2).flatten(1)
            ck.pop("opt", None)
    net.load_state_dict(ck["state"])
    return net.eval(), ck
