"""How well does a hosted decision model (toybattle/decision.py) choose Toy Battle moves, with no training?

    export DECISION_URL=https://host/v1/systemone DECISION_KEY_FILE=/path/to/key
    python decision_test.py positions --n 160                 # text vs image vs both, on fixed positions
    python decision_test.py games --mode text --vs random --games 32

positions: positions from games of the trained network against itself (with some random moves); each is
judged by a deep search of that network (4 deals x 200 simulations).  For every way of showing the position
it reports how often the decision model picks the search's move, and the regret: the search's value of its
own move minus its value of the model's move (0 = as good, 2 = a win thrown away).

Results go to runs/decision/.
"""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import torch

from toybattle import decision as D
from toybattle import model as M
from toybattle.engine import Pool
from toybattle.terrains import NAMES

OUT = "runs/decision"


def sample_positions(ev, n, seed):
    """n positions (raw dumps) with at least 3 legal moves, spread over the terrains."""
    rng = np.random.default_rng(seed)
    games = 64
    pool = Pool(games, seed=seed)
    for g in range(games):
        pool.reset(g, g % 8, (g // 8) % 2)
    alive, seen = list(range(games)), {t: [] for t in range(8)}
    while alive:
        for g in alive:
            pool.preset(g, None)
            pool.begin(g, 40, 4)
        pool.run(ev)
        pool.finished()
        still = []
        for g in alive:
            legal = np.nonzero(pool.legal(g))[0]
            if len(legal) >= 3:
                seen[g % 8].append(pool.raw(g))
            a = int(rng.choice(legal)) if rng.random() < 0.15 else int(pool.result(g)[0].argmax())
            if pool.step(g, a) < 0:
                still.append(g)
        alive = still
    out = []
    for t in range(8):
        idx = rng.choice(len(seen[t]), n // 8, replace=False)
        out += [seen[t][i] for i in idx]
    return out


def judge(ev, raws):
    """Deep search on each position: (visits, q) per position."""
    pool = Pool(len(raws), seed=5)
    for i, r in enumerate(raws):
        pool.set_raw(i, r)
        pool.preset(i, None)
        pool.begin(i, 200, 4)
    pool.run(ev)
    pool.finished()
    return pool, [pool.result(i, with_q=True) for i in range(len(raws))]


def cmd_positions(cfg):
    net, _ = M.load(cfg.net)
    ev = M.NetEvaluator(net)
    raws = sample_positions(ev, cfg.n, cfg.seed)
    pool, ref = judge(ev, raws)
    logits, _ = ev(np.stack([pool.features(i) for i in range(len(raws))]))
    client = D.Client(cfg.model)
    modes = cfg.modes.split(",")
    reqs = {(i, m): D.request(pool, i, m) for i in range(len(raws)) for m in modes}

    def call(key):
        body, legal = reqs[key]
        try:
            pr = client.ask(body)["answers"]["move"]["probabilities"]
            return key, {a: float(pr.get(f"m{a}", 0.0)) for a in legal}
        except RuntimeError as e:
            return key, str(e)

    with ThreadPoolExecutor(cfg.threads) as ex:
        ans = dict(ex.map(call, reqs))
    rows, stats = [], {m: [] for m in modes + ["random", "scripted", "network"]}
    for i in range(len(raws)):
        visits, _, q = ref[i]
        legal = np.nonzero(pool.legal(i))[0]
        best = int(visits.argmax())
        floor = min(q[a] for a in legal if visits[a] > 0)
        val = {int(a): float(q[a] if visits[a] > 0 else floor) for a in legal}     # unvisited moves: no better than the worst visited
        row = {"terrain": NAMES[pool.state(i)["ter"]], "legal": len(legal), "best": best}
        picks = {"scripted": pool.greedy(i), "network": int(np.where(pool.legal(i) > 0, logits[i], -1e9).argmax())}
        for m in modes:
            a = ans[(i, m)]
            if isinstance(a, str):
                row[m] = {"error": a}
                continue
            picks[m] = max(a, key=a.get)
            row[m] = {"pick": picks[m], "p_best": round(a[best], 4)}
        stats["random"].append((1 / len(legal), float(np.mean([val[best] - v for v in val.values()]))))
        for k, a in picks.items():
            stats[k].append((float(a == best), val[best] - val[int(a)]))
            row.setdefault(k, {}) if k in modes else row.update({k: int(a)})
        rows.append(row)
    summary = {"model": cfg.model, "positions": len(raws), "calls": client.calls, "input_tokens": client.tokens,
               "seconds_per_call": round(client.seconds / max(client.calls, 1), 1)}
    for k, v in stats.items():
        v = np.array(v)
        summary[k] = {"n": len(v), "same_move": round(float(v[:, 0].mean()), 3), "regret": round(float(v[:, 1].mean()), 3)}
    print(json.dumps(summary, indent=1))
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/positions_{cfg.model}.json", "w") as f:
        json.dump({"summary": summary, "rows": rows}, f)


def cmd_games(cfg):
    """The decision model alone (its most probable move, no search) against another player."""
    net, _ = M.load(cfg.net)
    ev = M.NetEvaluator(net)
    client = D.Client(cfg.model)
    rng = np.random.default_rng(cfg.seed)
    n = cfg.games
    pool = Pool(n, seed=cfg.seed + 1)
    seat = [g % 2 for g in range(n)]                      # seat[g] = player number of the decision model
    for g in range(n):
        pool.reset(g, (g // 4) % 8, (g // 2) % 2)
    alive, wins, failed = list(range(n)), [0, 0, 0], 0
    while alive:
        moves = {}
        mine = [g for g in alive if pool.turn(g) == seat[g]]
        theirs = [g for g in alive if pool.turn(g) != seat[g]]
        reqs = {g: D.request(pool, g, cfg.mode) for g in mine}

        def call(g):
            body, legal = reqs[g]
            if len(legal) == 1:
                return g, legal[0]
            try:
                pr = client.ask(body)["answers"]["move"]["probabilities"]
                return g, max(legal, key=lambda a: pr.get(f"m{a}", 0.0))
            except RuntimeError:
                return g, None
        with ThreadPoolExecutor(cfg.threads) as ex:
            for g, a in ex.map(call, mine):
                if a is None:
                    failed += 1
                    a = int(rng.choice(reqs[g][1]))
                moves[g] = int(a)
        if cfg.vs == "model":
            for g in theirs:
                pool.preset(g, None)
                pool.begin(g, cfg.sims, cfg.deals)
            pool.run(ev)
            pool.finished()
        for g in theirs:
            moves[g] = (int(pool.result(g)[0].argmax()) if cfg.vs == "model" else pool.greedy(g) if cfg.vs == "scripted"
                        else int(rng.choice(np.nonzero(pool.legal(g))[0])))
        still = []
        for g in alive:
            w = pool.step(g, moves[g])
            if w < 0:
                still.append(g)
            else:
                wins[2 if w == 2 else int(w != seat[g])] += 1
        alive = still
        print(f"alive {len(alive)}  wins {wins}  calls {client.calls}", flush=True)
    rec = {"model": cfg.model, "mode": cfg.mode, "vs": cfg.vs + (f" {cfg.deals}x{cfg.sims}" if cfg.vs == "model" else ""),
           "games": n, "wins": wins[0], "losses": wins[1], "draws": wins[2], "calls": client.calls, "failed_calls": failed,
           "input_tokens": client.tokens, "seconds_per_call": round(client.seconds / max(client.calls, 1), 1)}
    print(json.dumps(rec))
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/games.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["positions", "games"])
    ap.add_argument("--model", default="clef")
    ap.add_argument("--net", default="runs/main/latest.pt")
    ap.add_argument("--n", type=int, default=160)
    ap.add_argument("--modes", default="text,image,both")
    ap.add_argument("--mode", default="text")
    ap.add_argument("--vs", default="random", choices=["random", "scripted", "model"])
    ap.add_argument("--games", type=int, default=32)
    ap.add_argument("--sims", type=int, default=40)
    ap.add_argument("--deals", type=int, default=4)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    cfg = ap.parse_args()
    torch.set_num_threads(4)
    cmd_positions(cfg) if cfg.what == "positions" else cmd_games(cfg)
