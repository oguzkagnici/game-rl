"""Reading the table: where is each unseen tile?  Learned from self-play, where the answer is known afterwards."""
import argparse
import time

import numpy as np
import torch
import torch.nn as nn

import engine as E
import model as M
from arena import Bot

NP = 52 * E.P + E.G


class Belief(nn.Module):
    """Per tile, log-weights for the next three seats and the stock, on top of how many tiles each place holds."""

    def __init__(self, dim=256, blocks=3):
        super().__init__()
        self.cfg = dict(dim=dim, blocks=blocks)
        self.b, self.tile, self.wild = M.Body(E.P, E.G, dim, blocks), nn.Linear(dim, 13 * 4), nn.Linear(dim, 4)
        for l in (self.tile, self.wild):
            nn.init.zeros_(l.weight), nn.init.zeros_(l.bias)

    def forward(self, x):
        h = self.b(x[:, :52 * E.P].view(-1, 4, 13, E.P), x[:, 52 * E.P:NP])
        return torch.cat([self.tile(h).view(-1, 52, 4), self.wild(h.mean(1))[:, None]], 1)

    def weights(self, x):
        with torch.inference_mode():
            return torch.softmax(self(torch.from_numpy(x[:, :NP])), 2).numpy()


def truth(x):
    """Counts [n, NK, 4] of unseen tiles by place, from the full information in the features."""
    n = len(x)
    t, q = x[:, :52 * E.P].reshape(n, 52, E.P), x[:, NP:NP + 52 * E.Q].reshape(n, 52, E.Q)
    g, c = x[:, 52 * E.P:NP], x[:, NP + 52 * E.Q:]
    y = np.zeros((n, E.NK, 4), np.float32)
    y[:, :52, :3] = q[:, :, :3] * 2
    y[:, 52, :3] = c[:, [0, 6, 12]] * 2
    y[:, :52, 3] = t[:, :, 4] * 2 - y[:, :52, :3].sum(2)
    y[:, 52, 3] = 2 - g[:, 7:11].sum(1) - y[:, 52, :3].sum(1)
    return np.round(y)


def loss_fn(net, x, y):
    room = y.sum(1, keepdim=True)
    base = torch.log(room.clamp(min=1e-9))
    ce = lambda l: -(torch.log_softmax(l, 2) * y).sum() / y.sum()
    return ce(net(x) + base), ce(base.expand_as(y))


def collect(players, n, rng):
    pool = E.Pool(n)
    for i in range(n):
        pool.deal(i, rng.integers(2 ** 32), int(rng.random() < .5) * E.TEAM + int(rng.random() < .15) * E.FIXED)
    who = np.where(rng.random((n, 4)) < .25, 1, 0)
    ids, xs, ys = np.arange(n), [], []
    rows = pool.step(ids, np.full(n, -1))
    while True:
        k = rows[:, 1] == 0
        ids, rows = ids[k], rows[k]
        if not len(ids):
            return torch.from_numpy(np.concatenate(xs)), torch.from_numpy(np.concatenate(ys))
        x, legal = pool.obs(ids)
        xs.append(x[:, :NP].astype(np.float16)), ys.append(truth(x))
        with torch.inference_mode():
            act = players[0].policy(torch.from_numpy(x), torch.from_numpy(legal).bool()).argmax(1).numpy().astype(np.int32)
        m = who[ids, rows[:, 0]] == 1
        if m.any():
            act[m] = players[1].act(pool, ids[m])
        rows = pool.step(ids, act)


def load(path):
    ck = torch.load(path, map_location="cpu", weights_only=True)
    net = Belief(**ck["cfg"])
    net.load_state_dict(ck["state"])
    return net.eval()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", required=True)
    ap.add_argument("--out", default="runs/expert/belief.pt")
    ap.add_argument("--minutes", type=float, default=20)
    a = ap.parse_args()
    pol, net, rng = M.load(a.policy)[0], Belief(), np.random.default_rng(5)
    opt = torch.optim.AdamW(net.parameters(), lr=5e-4, fused=True)
    vx, vy = collect((pol, Bot(E.CAREFUL)), 512, np.random.default_rng(99))
    assert (vy >= 0).all()
    t0, buf, it = time.time(), [], 0
    while (done := (time.time() - t0) / 60 / a.minutes) < 1:
        buf = (buf + [collect((pol, Bot(E.CAREFUL)), 2048, rng)])[-12:]
        opt.param_groups[0]["lr"] = 5e-4 * min(1, 2 * (1 - done) + .05)
        net.train()
        for _ in range(60):
            x, y = buf[rng.integers(len(buf))]
            i = torch.randint(len(x), (2048,))
            l, _ = loss_fn(net, x[i].float(), y[i])
            opt.zero_grad()
            l.backward()
            opt.step()
        it += 1
        if it % 5 == 0:
            net.eval()
            with torch.inference_mode():
                l, b = loss_fn(net, vx.float(), vy)
            print(it, f"{(time.time() - t0) / 60:.1f} min  held out {float(l):.4f}  knowing nothing {float(b):.4f}", flush=True)
    torch.save(dict(cfg=net.cfg, state=net.state_dict()), a.out)
