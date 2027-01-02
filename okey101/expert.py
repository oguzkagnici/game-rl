"""Learning from look-ahead: self-play positions, several actions each tried in the same reshuffled worlds, and the
network's policy moved towards what did better.  No human games.

The loss is linear in the look-ahead results, so their noise averages out over positions instead of being copied:
minimise  E_policy[-result / temp] + KL(policy || the policy we started from, flattened)."""
import argparse
import json
import os
import time

import numpy as np
import torch

import engine as E
import model as M
from arena import Bot, duel

NP = 52 * E.P + E.G                                                     # what the policy sees


class Actor:
    """A stream of self-play hands; gives positions with look-ahead results."""

    def __init__(self, cfg, rng):
        self.cfg, self.rng, n = cfg, rng, cfg.games
        self.pool, self.rules, self.script = E.Pool(n), np.zeros(n, int), np.zeros((n, 4), bool)
        self.ids, self.cur = np.arange(n), np.zeros(n, int)
        self.new(self.ids)

    def new(self, ids):
        r, c = self.rng, self.cfg
        self.rules[ids] = (r.random(len(ids)) < c.p_team) * E.TEAM + (r.random(len(ids)) < c.p_fixed) * E.FIXED
        self.script[ids] = (r.random((len(ids), 1)) < .3) & (r.random((len(ids), 4)) < .5)       # some seats: the careful bot
        for i in ids:
            self.pool.deal(i, r.integers(2 ** 32), int(self.rules[i]))
        self.cur[ids] = self.pool.step(ids, np.full(len(ids), -1))[:, 0]

    def round(self, net, ref):
        c, out, n = self.cfg, [], 0
        while n < c.positions:
            x, legal = self.pool.obs(self.ids)
            legal = legal.astype(bool)
            tx, tl = torch.from_numpy(x[:, :NP]), torch.from_numpy(legal)
            with torch.inference_mode():
                lo = net.policy(tx, tl)
                act = torch.distributions.Categorical(logits=lo).sample().numpy().astype(np.int32)
            s = self.script[self.ids, self.cur]
            if s.any():
                act[s] = self.pool.bot(self.ids[s], E.CAREFUL)
            look = np.flatnonzero(self.rng.random(len(self.ids)) < c.p_look)
            z = lo.numpy()[look].copy()
            top = np.argsort(-z, 1)[:, :c.top]
            np.put_along_axis(z, top, -1e9, 1)
            z = np.where(legal[look] & (z > -1e8), self.rng.random(z.shape), -1)                   # and a few random others
            cand = np.concatenate([top, np.argsort(-z, 1)[:, :c.extra]], 1).astype(np.int32)
            ok = np.take_along_axis(legal[look], cand.astype(np.int64), 1)
            ok[:, c.top:] &= np.take_along_axis(z, cand[:, c.top:].astype(np.int64), 1) >= 0
            cand[~ok] = -1
            v = self.pool.search(self.ids[look], cand, c.worlds, int(self.rng.integers(2 ** 31)))
            with torch.inference_mode():
                r = ref.policy(tx[look], tl[look]).gather(1, torch.from_numpy(np.maximum(cand, 0)).long()).numpy()
            v = np.where(ok, v, 0)
            v = np.where(ok, v - v.sum(1, keepdims=True) / ok.sum(1, keepdims=True), 0)
            out.append((x[look, :NP].astype(np.float16), cand.astype(np.int16), v.astype(np.float32), r.astype(np.float32)))
            n += len(look)
            rows = self.pool.step(self.ids, act)
            self.cur[self.ids] = rows[:, 0]
            over = self.ids[rows[:, 1] > 0]
            if len(over):
                self.new(over)
        return [np.concatenate(a) for a in zip(*out)]


def loss_fn(net, b, cfg):
    x, cand, v, r = b
    ok = cand >= 0
    lo = net.policy(x.float(), torch.ones(len(x), E.NA, dtype=torch.bool)).gather(1, cand.long().clamp(min=0))
    l = torch.log_softmax(lo.masked_fill(~ok, -1e9), 1)
    lr = torch.log_softmax((r * cfg.flat).masked_fill(~ok, -1e9), 1)
    p = l.exp()
    gain = (p * v).sum(1)
    kl = (p * (l - lr) * ok).sum(1)
    return (kl - gain / cfg.temp).mean(), gain.mean()


def main():
    ap = argparse.ArgumentParser()
    for k, v in dict(run="runs/expert", start="runs/main/iter00398.pt").items():
        ap.add_argument("--" + k, default=v)
    for k, v in dict(hours=1.9, p_team=.5, p_fixed=.15, p_look=1., lr=3e-4, temp=3., flat=.5).items():
        ap.add_argument("--" + k.replace("_", "-"), type=float, default=v)
    for k, v in dict(games=768, positions=16000, top=6, extra=2, worlds=8, window=900000, reuse=6, batch=2048, eval_every=10, save_every=20).items():
        ap.add_argument("--" + k.replace("_", "-"), type=int, default=v)
    cfg = ap.parse_args()
    os.makedirs(cfg.run, exist_ok=True)
    torch.set_num_threads(os.cpu_count())
    path = f"{cfg.run}/latest.pt"
    ref, _ = M.load(cfg.start)
    net, ck = M.load(path if os.path.exists(path) else cfg.start)
    it, hours, seen = (ck["iteration"], ck["hours"], ck["seen"]) if "seen" in ck else (0, 0., 0)
    params = [p for k, p in net.named_parameters() if not k.startswith(("v.", "val."))]
    opt = torch.optim.AdamW(params, lr=cfg.lr, eps=1e-5, weight_decay=1e-3, fused=True)
    if "opt" in ck and "seen" in ck:
        opt.load_state_dict(ck["opt"])
        opt.param_groups[0]["lr"] = cfg.lr
    rng = np.random.default_rng(it + 777)
    torch.manual_seed(it)
    actor = Actor(cfg, rng)
    W, used, at, buf = cfg.window, 0, 0, None
    t0, h0 = time.time(), hours
    while time.time() - t0 < cfg.hours * 3600:
        t = time.time()
        net.eval()
        d = [torch.from_numpy(a) for a in actor.round(net, ref)]
        with torch.inference_mode():
            fresh = np.mean([float(loss_fn(net, [a[i:i + 4096] for a in d], cfg)[1]) for i in range(0, len(d[0]), 4096)])     # gain on positions not yet trained on
            base = float((torch.softmax(d[3].masked_fill(d[1] < 0, -1e9), 1) * d[2]).sum(1).mean())
        if buf is None:
            buf = [torch.empty((W, *a.shape[1:]), dtype=a.dtype) for a in d]
        idx = (at + torch.arange(len(d[0]))) % W
        for b, a in zip(buf, d):
            b[idx] = a
        at, used, seen = (at + len(d[0])) % W, min(W, used + len(d[0])), seen + len(d[0])
        t1 = time.time()
        net.train()
        ls = []
        for _ in range(cfg.reuse * len(d[0]) // cfg.batch):
            i = torch.randint(used, (cfg.batch,))
            l, _ = loss_fn(net, [b[i] for b in buf], cfg)
            opt.zero_grad()
            l.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            ls.append(float(l.detach()))
        it, hours = it + 1, h0 + (time.time() - t0) / 3600
        rec = dict(iter=it, hours=round(hours, 3), seen=seen, loss=round(float(np.mean(ls)), 4), gain=round(float(fresh), 2), start_gain=round(base, 2), play_s=round(t1 - t, 1), train_s=round(time.time() - t1, 1))
        if it % cfg.eval_every == 0:
            me = M.Player(net)
            for k, team in (("careful_solo", False), ("careful_team", True)):
                rec[k] = round(float(duel(me, Bot(E.CAREFUL), 1000, team=team)[0].mean()), 1)
        ex = dict(iteration=it, hours=hours, seen=seen)
        if it % cfg.save_every == 0:
            M.save(net, f"{cfg.run}/iter{it:05d}.pt", **ex)
        M.save(net, path + ".tmp", opt=opt.state_dict(), **ex)
        os.replace(path + ".tmp", path)
        with open(f"{cfg.run}/log.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)


if __name__ == "__main__":
    main()
