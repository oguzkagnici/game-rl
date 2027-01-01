"""Self-play training for 101 Okey: actor-critic (PPO) without tree search and without human games.

Every round plays whole hands (solo and team tables, rising and fixed thresholds), some of them against earlier
versions, and reinforces choices by how many points better than the table the hand went than the value expected.
"""
import argparse
import copy
import glob
import json
import os
import time

import numpy as np
import torch

import engine as E
import model as M
from arena import Bot, duel

SCALE = 100.0


def rollout(net, old, cfg, rng):
    """Play cfg.games hands to the end; returns the learner's decisions with advantages and value targets."""
    n = cfg.games
    pool = E.Pool(n)
    team = rng.random(n) < cfg.p_team
    rules = team * E.TEAM + (rng.random(n) < cfg.p_fixed) * E.FIXED
    for i in range(n):
        pool.deal(i, rng.integers(2 ** 32), int(rules[i]))
    mine = np.ones((n, 4), bool)                                     # which seats the learner plays
    which = np.full(n, -1)
    if old:
        lg = rng.random(n) < cfg.p_league
        which[lg] = rng.integers(len(old), size=lg.sum())
        s = rng.integers(4, size=n)
        for i in np.flatnonzero(lg):
            mine[i] = False
            mine[i, s[i]] = True
            if team[i]:
                mine[i, s[i] ^ 2] = True
            elif rng.random() < .5:
                mine[i, rng.integers(4)] = True
    ids = np.arange(n)
    score = np.zeros((n, 4), np.int32)
    rows = pool.step(ids, np.full(n, -1))
    steps, stats = [], {"turns": [], "win": 0, "open": [], "pairs": [], "pen": [], "league": []}
    while True:
        u = E.utility(rows[:, 5:9] - score[ids], team[ids]) / SCALE
        score[ids] = rows[:, 5:9]
        if steps:
            steps[-1]["u"] = u
        over = rows[:, 1] > 0
        if over.any():
            o, f = rows[over], ids[over]
            m = mine[f]
            stats["turns"] += o[:, 4].tolist()
            stats["win"] += int((o[:, 2] >= 0).sum())
            stats["open"].append((o[:, 13:17][m] > 0).mean()), stats["pairs"].append((o[:, 13:17][m] == 2).mean()), stats["pen"].append(o[:, 9:13][m].mean())
            lg = which[f] >= 0
            if lg.any():
                uu = E.utility(o[lg][:, 5:9], team[f][lg])
                stats["league"] += ((uu * m[lg]).sum(1) / m[lg].sum(1)).tolist()
        ids, rows = ids[~over], rows[~over]
        if not len(ids):
            break
        cur = rows[:, 0]
        x, legal = pool.obs(ids)
        tx, tl = torch.from_numpy(x), torch.from_numpy(legal).bool()
        act, lp, val = np.zeros(len(ids), np.int32), np.zeros(len(ids), np.float32), np.zeros(len(ids), np.float32)
        me = mine[ids, cur]
        with torch.inference_mode():
            for k in [-1] + list(range(len(old))):
                sel = np.flatnonzero(me if k < 0 else ~me & (which[ids] == k))
                if not len(sel):
                    continue
                f = net if k < 0 else old[k]
                l = torch.log_softmax(f.policy(tx[sel], tl[sel]), 1)
                a = torch.multinomial(l.exp(), 1)[:, 0]
                act[sel] = a.numpy()
                if k < 0:
                    lp[sel], val[sel] = l.gather(1, a[:, None])[:, 0].numpy(), net.value(tx[sel]).numpy()
        steps.append(dict(ids=ids, cur=cur, me=me, x=x[me].astype(np.float16), legal=legal[me].astype(bool), act=act[me], lp=lp[me], val=val))
        rows = pool.step(ids, act)
    nv, adv, acc = (np.zeros((n, 4), np.float32) for _ in range(3))
    for s in reversed(steps):
        i, c = s["ids"], s["cur"]
        acc[i] += s["u"]
        d = acc[i, c] + nv[i, c] - s["val"]
        g = d + cfg.lam * adv[i, c]
        adv[i, c], nv[i, c], acc[i, c] = g, s["val"], 0
        s["adv"] = g[s["me"]]
        s["ret"] = (g + s["val"])[s["me"]]
        s["v"] = s["val"][s["me"]]
    data = {k: torch.from_numpy(np.concatenate([s[k] for s in steps])) for k in ("x", "legal", "act", "lp", "adv", "ret", "v")}
    ex = 1 - float((data["ret"] - data["v"]).var() / data["ret"].var())
    return data, {"positions": len(data["act"]), "turns": round(float(np.mean(stats["turns"])), 1), "finished": round(stats["win"] / n, 3),
                  "open": round(float(np.mean(stats["open"])), 3), "pairs": round(float(np.mean(stats["pairs"])), 3),
                  "pen": round(float(np.mean(stats["pen"])), 1), "vs_old": round(float(np.mean(stats["league"])), 1) if stats["league"] else None, "explained": round(ex, 3)}


def update(net, opt, d, cfg):
    n = len(d["act"])
    adv = (d["adv"] - d["adv"].mean()) / (d["adv"].std() + 1e-6)
    out, stop = [], False
    for _ in range(cfg.epochs):
        for idx in torch.randperm(n).split(cfg.batch):
            if len(idx) < cfg.batch // 2:
                continue
            x = d["x"][idx].float()
            l = torch.log_softmax(net.policy(x, d["legal"][idx]), 1)
            lp = l.gather(1, d["act"][idx].long()[:, None])[:, 0]
            r = lp - d["lp"][idx]
            a = adv[idx]
            pl = -torch.min(r.exp() * a, r.exp().clamp(1 - cfg.clip, 1 + cfg.clip) * a).mean()
            vl = torch.nn.functional.mse_loss(net.value(x), d["ret"][idx])
            ent = -(l.exp() * l.clamp(min=-30)).sum(1).mean()
            loss = pl + cfg.v_coef * vl - cfg.ent * ent
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            kl = float((r.exp() - 1 - r).detach().mean())
            out.append((float(pl.detach()), float(vl.detach()), float(ent.detach()), kl))
            if kl > cfg.max_kl:
                stop = True
                break
        if stop:
            break
    return dict(zip(("p", "v", "ent", "kl"), (round(float(x), 4) for x in np.mean(out, 0))), steps=len(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/main")
    ap.add_argument("--hours", type=float, default=1.0, help="length of this block")
    ap.add_argument("--games", type=int, default=3072)
    ap.add_argument("--dim", type=int, default=256)
    ap.add_argument("--p-team", type=float, default=.5)
    ap.add_argument("--p-fixed", type=float, default=.15)
    ap.add_argument("--p-league", type=float, default=.25)
    ap.add_argument("--league-size", type=int, default=5)
    ap.add_argument("--lam", type=float, default=.95)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch", type=int, default=4096)
    ap.add_argument("--lr", type=float, default=4e-4)
    ap.add_argument("--clip", type=float, default=.2)
    ap.add_argument("--ent", type=float, default=.01)
    ap.add_argument("--v-coef", type=float, default=.5)
    ap.add_argument("--max-kl", type=float, default=.05)
    ap.add_argument("--save-every", type=int, default=50)
    ap.add_argument("--eval-every", type=int, default=25)
    cfg = ap.parse_args()
    os.makedirs(cfg.run, exist_ok=True)
    torch.set_num_threads(os.cpu_count())
    path, log = f"{cfg.run}/latest.pt", f"{cfg.run}/log.jsonl"
    net, it, hours, games = M.Net(cfg.dim, vdim=cfg.dim), 0, 0.0, 0
    opt = torch.optim.Adam(net.parameters(), lr=cfg.lr, eps=1e-5, fused=True)
    if os.path.exists(path):
        net, ck = M.load(path)
        it, hours, games = ck["iteration"], ck["hours"], ck["games"]
        opt = torch.optim.Adam(net.parameters(), lr=cfg.lr, eps=1e-5, fused=True)
        if "opt" in ck:
            opt.load_state_dict(ck["opt"])
            opt.param_groups[0]["lr"] = cfg.lr
    rng = np.random.default_rng(it + 12345)
    torch.manual_seed(it)

    def league():
        ps = sorted(glob.glob(f"{cfg.run}/iter*.pt"))
        k = cfg.league_size
        pick = ps if len(ps) <= k else ps[-2:] + [ps[i] for i in rng.choice(len(ps) - 2, k - 2, replace=False)]
        return [M.load(p)[0] for p in pick]
    old, t0, h0 = league(), time.time(), hours
    while time.time() - t0 < cfg.hours * 3600:
        t = time.time()
        net.eval()
        d, st = rollout(net, old, cfg, rng)
        t1 = time.time()
        net.train()
        st.update(update(net, opt, d, cfg))
        it, games, hours = it + 1, games + cfg.games, h0 + (time.time() - t0) / 3600
        rec = {"iter": it, "hours": round(hours, 3), "games": games, **st, "play_s": round(t1 - t, 1), "train_s": round(time.time() - t1, 1)}
        if it % cfg.eval_every == 0:
            me = M.Player(copy.deepcopy(net))
            rec["careful_solo"] = round(float(duel(me, Bot(E.CAREFUL), 500)[0].mean()), 1)
            rec["careful_team"] = round(float(duel(me, Bot(E.CAREFUL), 500, team=True)[0].mean()), 1)
        if it % cfg.save_every == 0:
            M.save(net, f"{cfg.run}/iter{it:05d}.pt", iteration=it, hours=hours, games=games)
            old = league()
        M.save(net, path + ".tmp", iteration=it, hours=hours, games=games, opt=opt.state_dict())
        os.replace(path + ".tmp", path)
        with open(log, "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)


if __name__ == "__main__":
    main()
