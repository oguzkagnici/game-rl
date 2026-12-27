"""AlphaZero-style training for Hubworld: Aidalon on the four starter decks.

Loop:  self-play with tree search guided by the current network  ->  train the network to predict the
search's move distribution and the game result  ->  repeat.  Every game draws both decks and the first
player at random, so one network learns to play all decks against all decks.

    python train.py --hours 6            # resumes automatically from runs/main
"""
import argparse
import json
import os
import time

import numpy as np
import torch
import torch.nn.functional as F

from hub import model as M
from hub.arena import play_match
from hub.engine import ALL_DECKS, DECKS, NA, XK, Pool, heuristic_evaluator, sample_deck


class SelfPlay:
    """Keeps `n` games going and yields finished training positions.

    Playout-cap randomisation: most choices get a cheap search, about one in twelve gets a full search with
    exploration noise and only those are policy targets.  (The engine itself plays forced choices.)

    Only a few random positions of each game are value targets.  A game has hundreds of positions that share
    its cards; shown the result for many of them, the network learns to recognise the game instead of judging
    the position (error 0.1 on trained positions, 0.9 on new ones).
    """

    def __init__(self, n, cfg, seed):
        self.cfg, self.n = cfg, n
        self.pool = Pool(n, seed=seed)
        self.rng = np.random.default_rng(seed)
        self.traj = [[] for _ in range(n)]
        self.count = [0] * n
        self.full = [False] * n
        self.decks = [(0, 0)] * n
        self.first = [0] * n
        self.out = []
        self.wins = np.zeros((4, 4, 2))               # [deck of player 0][deck of player 1] -> score of player 0, games
        self.stats = {"games": 0, "rounds": 0, "draws": 0, "first_wins": 0, "choices": 0}
        for i in range(n):
            self._new(i)
            self._begin(i)

    def _new(self, i):
        if self.cfg.starters_only:
            d0, d1 = (int(x) for x in self.rng.integers(0, len(DECKS), 2))
            k0, k1, g0, g1 = DECKS[d0], DECKS[d1], d0, d1
        else:                                         # groups: 0 starter, 1 community, 2 random legal deck
            (k0, g0), (k1, g1) = sample_deck(self.rng), sample_deck(self.rng)
        self.decks[i], self.first[i] = (g0, g1), int(self.rng.integers(2))
        self.pool.reset(i, k0, k1, self.first[i], int(self.rng.integers(1, 2 ** 31)))
        self.traj[i], self.count[i] = [], 0

    def _begin(self, i):
        c = self.cfg
        # a full search more often where there is something to decide (most instant windows are a plain pass)
        self.full[i] = self.rng.random() < (c.p_full_window if self.pool.info(i)["kind"] in (3, 4) else c.p_full)
        if self.full[i]:
            self.pool.begin(i, c.full_sims, c.full_deals, c.noise_eps, c.noise_alpha)
        else:
            self.pool.begin(i, c.fast_sims, c.fast_deals)

    def _step(self, i, a):
        winner = self.pool.step(i, a)
        self.count[i] += 1
        if winner >= 0:
            secured = [len(p["score"]) for p in self.pool.view(i)["players"]]
            n = len(self.traj[i])
            judged = set(self.rng.choice(n, min(n, self.cfg.value_per_game), replace=False).tolist())
            # Value target.  The bare result is a very noisy signal for a position hundreds of choices before the
            # end, so part of the target is what the search thought a little later (a lambda-return over the
            # following choices, ending in the result).  g: the return from player 0's side.
            lam, mix, g, ret = self.cfg.td_lambda, self.cfg.td_mix, (0.0 if winner == 2 else (1.0 if winner == 0 else -1.0)), [0.0] * n
            for k in range(n - 1, -1, -1):
                ret[k] = g
                tk, qk = self.traj[i][k][3], float(self.traj[i][k][4])
                g = lam * g + (1 - lam) * (qk if tk == 0 else -qk)
            for k, (idx, val, pi, t, q, full) in enumerate(self.traj[i]):
                if full or k in judged:
                    z = 0.0 if winner == 2 else (1.0 if t == winner else -1.0)
                    if mix > 0: z = (1 - mix) * z + mix * (ret[k] if t == 0 else -ret[k])
                    self.out.append((idx, val, pi, z, q, full, k in judged, (secured[t] - secured[1 - t]) / 3.0))
            s = self.stats
            s["games"] += 1
            s["rounds"] += self.pool.info(i)["round"]
            s["draws"] += winner == 2
            s["first_wins"] += winner == self.first[i]
            s["choices"] += self.count[i]
            d0, d1 = self.decks[i]
            self.wins[d0, d1] += ((1.0, 0.0, 0.5)[winner], 1)
            self._new(i)

    def play(self, evaluator, n_positions):
        self.out, pool = [], self.pool
        while len(self.out) < n_positions:
            m = pool.collect()
            if m:
                pool.apply(*evaluator(pool.idx[:m], pool.val[:m]))
            for i in pool.finished():
                visits, q = pool.result(i)
                pi = visits / visits.sum()
                # early choices are sampled for variety; later ones take the search's first choice, because a
                # game of hundreds of sampled cheap searches is decided by its slips and teaches the value nothing
                a = int(self.rng.choice(NA, p=pi)) if self.count[i] < self.cfg.temp_choices else int(visits.argmax())
                idx, val = pool.features(i)
                self.traj[i].append((idx, val, pi.astype(np.float16), pool.info(i)["player"], q, self.full[i]))
                self._step(i, a)
                self._begin(i)
        return self.out

    def pop_stats(self):
        s, self.stats = self.stats, {k: 0 for k in self.stats}
        w, self.wins = self.wins, np.zeros((4, 4, 2))
        # how each deck did, counting both seats
        score = [w[d, :, 0].sum() + (w[:, d, 1] - w[:, d, 0]).sum() for d in range(4)]
        games = [w[d, :, 1].sum() + w[:, d, 1].sum() for d in range(4)]
        s["deck_score"] = [round(float(a / max(b, 1)), 3) for a, b in zip(score, games)]
        return s


class Replay:
    def __init__(self, capacity):
        self.cap, self.size, self.ptr, self.total = capacity, 0, 0, 0
        self.idx = np.zeros((capacity, XK), np.uint16)
        self.val = np.zeros((capacity, XK), np.float16)
        self.pi = np.zeros((capacity, NA), np.float16)
        self.z = np.zeros(capacity, np.float32)
        self.q = np.zeros(capacity, np.float32)
        self.full = np.zeros(capacity, np.bool_)
        self.judged = np.zeros(capacity, np.bool_)
        self.m = np.zeros(capacity, np.float32)

    def add(self, samples):
        for idx, val, pi, z, q, full, judged, m in samples:
            j = self.ptr
            self.m[j] = m
            self.idx[j], self.val[j], self.pi[j], self.z[j], self.q[j], self.full[j], self.judged[j] = idx, val, pi, z, q, full, judged
            self.ptr = (self.ptr + 1) % self.cap
            self.size = min(self.size + 1, self.cap)
            self.total += 1

    def sample(self, batch, rng):
        window = int(min(self.size, max(40000, self.total * 0.5)))      # the most recent half of everything
        i = (self.ptr - 1 - rng.integers(0, window, 6 * batch)) % self.cap
        i = np.concatenate([i[self.full[i]][:batch], i[self.judged[i]][:batch // 4]])     # policy targets, then value targets (few: each is used about once)
        return (torch.from_numpy(self.idx[i].astype(np.int64)), torch.from_numpy(self.val[i].astype(np.float32)),
                torch.from_numpy(self.pi[i].astype(np.float32)), torch.from_numpy(self.z[i]), torch.from_numpy(self.q[i]),
                torch.from_numpy(self.full[i]), torch.from_numpy(self.judged[i]), torch.from_numpy(self.m[i]))

    def save(self, path):
        n = self.size
        o = (self.ptr - n + np.arange(n)) % self.cap
        np.savez(path, idx=self.idx[o], val=self.val[o], pi=self.pi[o], z=self.z[o], q=self.q[o], full=self.full[o], judged=self.judged[o], m=self.m[o], total=self.total)

    def load(self, path):
        d = np.load(path)
        n = len(d["z"])
        self.idx[:n], self.val[:n], self.pi[:n], self.z[:n], self.q[:n], self.full[:n] = d["idx"], d["val"], d["pi"], d["z"], d["q"], d["full"]
        self.judged[:n], self.m[:n] = d["judged"], d["m"]
        self.size, self.ptr, self.total = n, n % self.cap, int(d["total"])


def fresh_loss(net, samples, cfg):
    """Losses on positions the network has not trained on yet."""
    idx = torch.from_numpy(np.stack([s[0] for s in samples]).astype(np.int64))
    val = torch.from_numpy(np.stack([s[1] for s in samples]))
    pi = torch.from_numpy(np.stack([s[2] for s in samples]))
    z = torch.tensor([s[3] for s in samples], dtype=torch.float32)
    full, judged = torch.tensor([s[5] for s in samples]), torch.tensor([s[6] for s in samples])
    m = torch.tensor([s[7] for s in samples], dtype=torch.float32)
    with torch.inference_mode():
        logits, v, mp = net(idx, val)
        ce = -(pi * F.log_softmax(logits, dim=1)).sum(1)
    return float(ce[full].mean()), float(F.mse_loss(v[judged], z[judged])), float(F.mse_loss(mp[judged], m[judged]))


def train_steps(net, opt, replay, steps, cfg, rng):
    net.train()
    pl = vl = ml = 0.0
    for _ in range(steps):
        idx, val, pi, z, q, full, judged, m = replay.sample(cfg.batch, rng)
        logits, v, mp = net(idx, val)
        ce = -(pi * F.log_softmax(logits, dim=1)).sum(1)
        w = full.float()
        p_loss = (ce * w).sum() / w.sum().clamp(min=1)
        j = judged.float()
        v_loss = (((v - z) ** 2) * j).sum() / j.sum().clamp(min=1)
        m_loss = (((mp - m) ** 2) * j).sum() / j.sum().clamp(min=1)
        opt.zero_grad()
        (p_loss + v_loss + m_loss).backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        opt.step()
        pl += p_loss.item()
        vl += v_loss.item()
        ml += m_loss.item()
    net.eval()
    return pl / steps, vl / steps, ml / steps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/main")
    ap.add_argument("--hours", type=float, default=6.0)
    ap.add_argument("--games", type=int, default=192, help="parallel self-play games")
    ap.add_argument("--iter-positions", type=int, default=4000)
    ap.add_argument("--value-per-game", type=int, default=16, help="positions of a game used as value targets")
    ap.add_argument("--full-sims", type=int, default=400, help="simulations per deal in a full search")
    ap.add_argument("--full-deals", type=int, default=1)
    ap.add_argument("--fast-sims", type=int, default=10)
    ap.add_argument("--fast-deals", type=int, default=1)
    ap.add_argument("--p-full", type=float, default=0.07)
    ap.add_argument("--p-full-window", type=float, default=0.01, help="the same for instant windows and reactions")
    ap.add_argument("--noise-eps", type=float, default=0.25)
    ap.add_argument("--noise-alpha", type=float, default=0.5)
    ap.add_argument("--temp-choices", type=int, default=30)
    ap.add_argument("--batch", type=int, default=512)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--reuse", type=float, default=2.0, help="times each position is trained on")
    ap.add_argument("--capacity", type=int, default=500000)
    ap.add_argument("--dim", type=int, default=384)
    ap.add_argument("--blocks", type=int, default=4)
    ap.add_argument("--starters-only", action="store_true", help="self-play with the four starter decks only")
    ap.add_argument("--oracle", action="store_true", help="the value also gets the cards the player cannot see (new runs only)")
    ap.add_argument("--td-lambda", type=float, default=0.985, help="weight kept per choice when looking ahead for the value target")
    ap.add_argument("--td-mix", type=float, default=0.0, help="share of the value target taken from later search values (0: the result only)")
    ap.add_argument("--slots", action="store_true", help="the value also gets the true kind, barrier and costs of the card in each grid slot (new runs only)")
    ap.add_argument("--init", default="", help="checkpoint to start a new run from")
    ap.add_argument("--eval-every", type=int, default=20)
    ap.add_argument("--eval-games", type=int, default=64)
    ap.add_argument("--eval-sims", type=int, default=120)
    ap.add_argument("--eval-deals", type=int, default=1)
    cfg = ap.parse_args()

    os.makedirs(cfg.run, exist_ok=True)
    ck_path, buf_path, log_path = f"{cfg.run}/latest.pt", f"{cfg.run}/replay.npz", f"{cfg.run}/log.jsonl"
    rng = np.random.default_rng(int(time.time()))
    replay = Replay(cfg.capacity)
    it, elapsed = 0, 0.0
    if os.path.exists(ck_path):
        net, ck = M.load(ck_path)
        if ck.get("_legacy_inputs"):
            raise ValueError("Old replay/optimizer layout. Start a fresh --run with --init " + ck_path)
        it, elapsed = ck["iteration"], ck["elapsed"]
        if os.path.exists(buf_path):
            replay.load(buf_path)
        print(f"resumed at iteration {it}, {replay.size} positions in replay", flush=True)
    else:
        net, ck = M.HubNet(cfg.dim, cfg.blocks, cfg.oracle, cfg.slots), None
        if cfg.init:                             # start from another run's weights; inputs the old value did not have start at zero
            old, ock = M.load(cfg.init)
            it, elapsed = ock["iteration"], ock["elapsed"]
            st, mine = old.state_dict(), net.state_dict()
            for k, v in st.items():
                if mine[k].shape == v.shape:
                    mine[k] = v
                else:
                    mine[k] = torch.zeros_like(mine[k])
                    mine[k][:, :v.shape[1]] = v
            net.load_state_dict(mine)
    opt = torch.optim.AdamW(net.parameters(), lr=cfg.lr, weight_decay=1e-4)
    if ck:
        if "opt" in ck:
            opt.load_state_dict(ck["opt"])
        for g in opt.param_groups:               # the command line decides the learning rate
            g["lr"] = cfg.lr
    evaluator = M.NetEvaluator(net)
    sp = SelfPlay(cfg.games, cfg, seed=int(time.time()) % 100000)
    deadline = time.time() + cfg.hours * 3600

    while time.time() < deadline:
        t0 = time.time()
        samples = sp.play(evaluator, cfg.iter_positions)
        fp, fv, fm = fresh_loss(net, samples, cfg)
        replay.add(samples)
        t1 = time.time()
        steps = int(sum(s[5] for s in samples) * cfg.reuse / cfg.batch)
        p_loss, v_loss, m_loss = train_steps(net, opt, replay, steps, cfg, rng)
        t2 = time.time()
        it += 1
        elapsed += t2 - t0
        s = sp.pop_stats()
        g = max(s["games"], 1)
        rec = {"iter": it, "hours": round(elapsed / 3600, 3), "positions": replay.total, "games": s["games"],
               "avg_rounds": round(s["rounds"] / g, 1), "draws": round(s["draws"] / g, 3),
               "first_winrate": round(s["first_wins"] / g, 3), "avg_choices": round(s["choices"] / g, 1),
               "deck_score": s["deck_score"], "p_loss": round(p_loss, 4), "v_loss": round(v_loss, 4), "m_loss": round(m_loss, 4),
               "fresh_p": round(fp, 4), "fresh_v": round(fv, 4), "fresh_m": round(fm, 4),
               "selfplay_s": round(t1 - t0), "train_s": round(t2 - t1)}
        if it % cfg.eval_every == 0 or it == 1:
            me = {"kind": "mcts", "evaluator": evaluator, "sims": cfg.eval_sims, "deals": cfg.eval_deals}
            base = {"kind": "mcts", "evaluator": heuristic_evaluator, "sims": cfg.eval_sims, "deals": cfg.eval_deals}
            score = lambda r: round((r[0] + r[2] / 2) / cfg.eval_games, 3)       # (wins + draws / 2) / games
            ed = DECKS if cfg.starters_only else ALL_DECKS
            rec["vs_plain_search"] = score(play_match(me, base, cfg.eval_games, seed=it, decks=ed)[0])
            rec["policy_vs_plain_search"] = score(play_match({"kind": "policy", "evaluator": evaluator}, base, cfg.eval_games, seed=it, decks=ed)[0])
            rec["eval_s"] = round(time.time() - t2)
            elapsed += time.time() - t2
        M.save(net, ck_path, iteration=it, elapsed=elapsed, opt=opt.state_dict())
        if it % 5 == 0:
            M.save(net, f"{cfg.run}/iter{it:04d}.pt", iteration=it, elapsed=elapsed)
        if it % 2 == 0:                          # the machine may be restarted at any time
            replay.save(buf_path + ".tmp.npz")
            os.replace(buf_path + ".tmp.npz", buf_path)
        with open(log_path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)
    replay.save(buf_path)
    print("done", flush=True)


if __name__ == "__main__":
    torch.set_num_threads(4)
    main()
