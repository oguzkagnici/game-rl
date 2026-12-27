"""Actor-critic self-play for Hubworld: Aidalon, without tree search (PPO).

The other way to train this network.  `train.py` improves the policy by imitating a tree search; here the
policy plays whole games by itself, many more of them, and each choice is pushed up or down by how the game
went on from there compared with what the value expected (generalised advantage estimation).  The value is
the same one as in `train.py` and may see the hidden cards, because it is only used for training (the
"perfect-information critic" of PerfectDou and Suphx).  Part of the games are played against earlier
snapshots so that the policy does not only learn to beat its current self.

    python ppo.py --run runs/ppo --init runs/slots/iter1000.pt --hours 2
"""
import argparse
import glob
import json
import os
import time

import numpy as np
import torch
import torch.nn.functional as F

from hub import model as M
from hub.engine import KINDS, NC, NXP, Pool, _xg, _xk, sample_deck


class Play:
    """Keeps `n` games going.  Seat `learner[i]` of game i is played by the learner; -1: both seats."""

    def __init__(self, n, cfg, seed):
        self.n, self.cfg = n, cfg
        self.pool = Pool(n, seed=seed)
        self.rng = np.random.default_rng(seed)
        self.traj = [[[], []] for _ in range(n)]     # per game and seat: (idx, val, legal, action, logp, v)
        self.learner = [-1] * n
        self.opp = [None] * n
        self.out = []
        self.stats = {"games": 0, "choices": 0, "league_games": 0, "league_score": 0.0}
        self.snapshots = []
        for i in range(n):
            self._new(i)

    def _new(self, i):
        (k0, _), (k1, _) = sample_deck(self.rng), sample_deck(self.rng)
        self.pool.reset(i, k0, k1, int(self.rng.integers(2)), int(self.rng.integers(1, 2 ** 31)))
        self.traj[i] = [[], []]
        if self.snapshots and self.rng.random() < self.cfg.p_league:
            self.learner[i], self.opp[i] = int(self.rng.integers(2)), self.snapshots[int(self.rng.integers(len(self.snapshots)))]
        else:
            self.learner[i], self.opp[i] = -1, None

    def _finish(self, i, winner):
        c = self.cfg
        n = 0
        for p in (0, 1):
            t = self.traj[i][p]
            n += len(t)
            if not t or (self.learner[i] >= 0 and self.learner[i] != p):
                continue
            z = 0.0 if winner == 2 else (1.0 if winner == p else -1.0)
            v = np.array([x[5] for x in t] + [z], np.float32)
            adv, g = np.zeros(len(t), np.float32), 0.0
            for k in range(len(t) - 1, -1, -1):          # no discount: only the end of the game pays
                g = (v[k + 1] - v[k]) + c.lam * g
                adv[k] = g
            for k, (idx, val, legal, a, logp, vk) in enumerate(t):
                self.out.append((idx, val, legal, a, logp, adv[k], adv[k] + vk, z))
        s = self.stats
        s["games"] += 1
        s["choices"] += n
        if self.learner[i] >= 0:
            s["league_games"] += 1
            s["league_score"] += 0.5 if winner == 2 else float(winner == self.learner[i])
        self._new(i)

    def play(self, net, n_positions):
        self.out, pool = [], self.pool
        while len(self.out) < n_positions:
            who = [pool.info(i)["player"] for i in range(self.n)]
            feats = [pool.features(i) for i in range(self.n)]
            if self.cfg.no_memory:
                for ids, weights in feats:
                    mask = (ids >= NXP - 3 * NC) & (ids < NXP)
                    ids[mask], weights[mask] = 0, 0
            legal = np.stack([pool.legal(i) > 0 for i in range(self.n)])
            idx = torch.from_numpy(np.stack([f[0] for f in feats]).astype(np.int64))
            val = torch.from_numpy(np.stack([f[1] for f in feats]))
            groups = {}
            for i in range(self.n):
                key = None if self.learner[i] < 0 or self.learner[i] == who[i] else self.opp[i]
                groups.setdefault(id(key), (key, []))[1].append(i)
            for key, gs in groups.values():
                with torch.inference_mode():
                    logits, v, _ = (net if key is None else key)(idx[gs], val[gs])
                    logits = logits.masked_fill(~torch.from_numpy(legal[gs]), -1e9)
                    lp = F.log_softmax(logits, 1)
                    a = torch.multinomial(lp.exp(), 1)[:, 0]
                    la = lp.gather(1, a[:, None])[:, 0]
                for k, i in enumerate(gs):
                    if key is None:
                        self.traj[i][who[i]].append((feats[i][0], feats[i][1].astype(np.float16), legal[i], int(a[k]), float(la[k]), float(v[k])))
                    w = pool.step(i, int(a[k]))
                    if w >= 0:
                        self._finish(i, w)
        return self.out

    def pop_stats(self):
        s, self.stats = self.stats, {k: 0 for k in self.stats}
        return s


def update(net, opt, samples, cfg, rng):
    idx = torch.from_numpy(np.stack([s[0] for s in samples]).astype(np.int64))
    val = torch.from_numpy(np.stack([s[1] for s in samples]).astype(np.float32))
    legal = torch.from_numpy(np.stack([s[2] for s in samples]))
    act = torch.tensor([s[3] for s in samples])
    logp0 = torch.tensor([s[4] for s in samples])
    adv = torch.tensor([s[5] for s in samples])
    ret = torch.tensor([s[6] for s in samples]).clamp(-1, 1)
    z = torch.tensor([s[7] for s in samples])
    adv = (adv - adv.mean()) / (adv.std() + 1e-6)
    # D_WINDOW with an active delve and a different attacker (search.h).
    defense = (idx[:, 0] == _xk + KINDS.index("instant window")) & (idx == _xg + 4).any(1)
    n = len(samples)
    net.train()
    st = {"p": 0.0, "v": 0.0, "ent": 0.0, "kl": 0.0, "clip": 0.0, "k": 0}
    stop = False
    for _ in range(cfg.epochs):
        perm = rng.permutation(n)
        for b in range(0, n - cfg.batch + 1, cfg.batch):
            j = torch.from_numpy(perm[b:b + cfg.batch])
            logits, v, m = net(idx[j], val[j])
            lp = F.log_softmax(logits.masked_fill(~legal[j], -1e9), 1)
            la = lp.gather(1, act[j][:, None])[:, 0]
            ratio = (la - logp0[j]).exp()
            p_loss = -torch.min(ratio * adv[j], ratio.clamp(1 - cfg.clip, 1 + cfg.clip) * adv[j]).mean()
            entropy = -(lp.exp() * lp.masked_fill(~legal[j], 0)).sum(1)
            ent = entropy.mean()
            # Encourage exploration only here, without rewarding playing a card.
            bonus = cfg.defense_entropy * (entropy * defense[j]).mean()
            v_loss = F.mse_loss(v, ret[j])
            m_loss = F.mse_loss(m, z[j])                 # the second output: here simply the result, a steadier companion
            opt.zero_grad()
            (p_loss + cfg.v_coef * (v_loss + 0.25 * m_loss) - cfg.ent_coef * ent - bonus).backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            kl = float((logp0[j] - la.detach()).mean())
            st["p"] += p_loss.item(); st["v"] += v_loss.item(); st["ent"] += ent.item(); st["kl"] += kl
            st["clip"] += float(((ratio - 1).abs() > cfg.clip).float().mean()); st["k"] += 1
            if kl > cfg.max_kl:
                stop = True
                break
        if stop:
            break
    net.eval()
    k = max(st.pop("k"), 1)
    metrics = {a: round(b / k, 4) for a, b in st.items()}
    metrics["defense_windows"] = int(defense.sum())
    if metrics["defense_windows"]:
        metrics["defense_pass"] = round(float((act[defense] == 0).float().mean()), 4)
    return metrics, float(1 - ((ret - torch.tensor([s[6] - s[5] for s in samples])) ** 2).mean() / ret.var())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/ppo")
    ap.add_argument("--init", default="", help="checkpoint to start a new run from")
    ap.add_argument("--hours", type=float, default=2.0)
    ap.add_argument("--games", type=int, default=512, help="parallel games")
    ap.add_argument("--iter-positions", type=int, default=120000)
    ap.add_argument("--lam", type=float, default=0.95)
    ap.add_argument("--clip", type=float, default=0.15)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch", type=int, default=4096)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--ent-coef", type=float, default=0.005)
    ap.add_argument("--v-coef", type=float, default=0.5)
    ap.add_argument("--max-kl", type=float, default=0.03)
    ap.add_argument("--p-league", type=float, default=0.3, help="share of games against an earlier snapshot")
    ap.add_argument("--league-size", type=int, default=8)
    ap.add_argument("--save-every", type=int, default=10)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--updates", type=int, help="fixed update budget instead of --hours")
    ap.add_argument("--no-memory", action="store_true", help="mask new known-zone inputs for a control run")
    ap.add_argument("--defense-entropy", type=float, default=0.0, help="additional entropy coefficient in defensive delve windows")
    ap.add_argument("--scratch", action="store_true", help="start without a checkpoint")
    ap.add_argument("--dim", type=int, default=384, help="scratch policy width")
    ap.add_argument("--blocks", type=int, default=4, help="scratch policy depth")
    ap.add_argument("--threads", type=int, default=4)
    cfg = ap.parse_args()
    torch.set_num_threads(cfg.threads)
    if cfg.seed is None:
        cfg.seed = int(time.time()) % 100000
    torch.manual_seed(cfg.seed)

    os.makedirs(cfg.run, exist_ok=True)
    ck_path, log_path = f"{cfg.run}/latest.pt", f"{cfg.run}/log.jsonl"
    if os.path.exists(ck_path):
        net, ck = M.load(ck_path)
        if cfg.no_memory != ck.get("no_memory", False):
            ap.error("Changing --no-memory requires a new --run with --init")
        it, elapsed, games = ck["iteration"], ck["elapsed"], ck.get("ppo_games", 0)
        print(f"resumed at iteration {it}", flush=True)
    else:
        if cfg.scratch and not cfg.init:
            net = M.HubNet(dim=cfg.dim, blocks=cfg.blocks, oracle=True, slots=True)
            it, elapsed, games = 0, 0.0, 0
        elif cfg.init and not cfg.scratch:
            net, ck = M.load(cfg.init)
            it, elapsed, games = ck["iteration"], ck["elapsed"], 0
        else:
            ap.error("choose --init CHECKPOINT or --scratch for a new run")
        if cfg.no_memory:
            with torch.no_grad():
                net.table.weight[NXP - 3 * NC:].zero_()
        M.save(net, f"{cfg.run}/iter{it:04d}.pt", iteration=it, elapsed=elapsed)
    opt = torch.optim.Adam(net.parameters(), lr=cfg.lr)
    net.eval()
    rng = np.random.default_rng(cfg.seed)
    play = Play(cfg.games, cfg, seed=cfg.seed)

    def load_league():
        paths = sorted(glob.glob(f"{cfg.run}/iter*.pt"))
        pick = [paths[0]] + paths[1:][-(cfg.league_size - 1):] if paths else []       # the starting point always stays in
        play.snapshots = [M.load(p)[0].eval() for p in pick]
    load_league()
    deadline = time.time() + cfg.hours * 3600
    end = it + cfg.updates if cfg.updates is not None else None
    while (it < end if end is not None else time.time() < deadline):
        t0 = time.time()
        samples = play.play(net, cfg.iter_positions)
        t1 = time.time()
        st, ev = update(net, opt, samples, cfg, rng)
        it += 1
        elapsed += time.time() - t0
        s = play.pop_stats()
        games += s["games"]
        rec = {"seed": cfg.seed, "memory": not cfg.no_memory, "defense_entropy": cfg.defense_entropy, "iter": it, "hours": round(elapsed / 3600, 3), "ppo_games": games, "games": s["games"], "positions": len(samples),
               "avg_choices": round(s["choices"] / max(s["games"], 1), 1),
               "vs_snapshots": round(s["league_score"] / max(s["league_games"], 1), 3), "explained": round(ev, 3), **st,
               "play_s": round(t1 - t0), "train_s": round(time.time() - t1)}
        M.save(net, ck_path, iteration=it, elapsed=elapsed, ppo_games=games, no_memory=cfg.no_memory)
        if it % cfg.save_every == 0:
            M.save(net, f"{cfg.run}/iter{it:04d}.pt", iteration=it, elapsed=elapsed)
            load_league()
        with open(log_path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
