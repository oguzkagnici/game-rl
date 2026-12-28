"""Train an optional linear tactical policy on engine-verified one-delve puzzles."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from hub import engine as E
from hub.model import greedy_player, load

ACTION, WINDOW, ENCOUNTER, CONTINUE, HEAT, BARRIER, SCRAP = [
    E.KINDS.index(k)
    for k in (
        "action",
        "instant window",
        "encounter",
        "continue the delve",
        "generate heat",
        "pay the barrier",
        "pay the scrap cost",
    )
]
AGENT = {c for c, card in E.CARDS.items() if card["type"] == "Agent"}
FEATURES = (
    "grid",
    "archives",
    "network",
    "unaffordable",
    "barrier",
    "continue",
    "encounter",
    "secure",
    "skip_heat",
    "block",
    "save_shards",
)


def signals(idx, val):
    """Yield (action, feature) from the acting player's observation only."""
    kind = int(idx[0]) - E._xk
    if kind not in (ACTION, WINDOW, ENCOUNTER, CONTINUE, HEAT, BARRIER, SCRAP):
        return
    card = int(idx[1]) - (E._xk + len(E.KINDS))
    if kind == SCRAP:
        if card in AGENT:
            yield E.A_YES, "secure"
            return
    g = E._xg
    if kind == WINDOW and not np.any(idx == g + 4):
        return
    visible = (idx > 0) & (idx < E.NXP)
    x = dict(zip(idx[visible].tolist(), val[visible].tolist()))
    row = next((r for r in range(4) if g + 6 + r in x), 0)
    path = next((k for k in range(3) if g + 10 + k in x), 0)
    # During defense the threatened cards are our own.
    owner = E._xp + (0 if kind == WINDOW else E._xps)
    attacker = E._xp + (E._xps if kind == WINDOW else 0)
    shards = round(10 * x.get(attacker, 0))
    grid = owner + E._xpg
    slots = {divmod(i - grid, E._xgs) for i in x if grid <= i < grid + 9 * E._xgs}
    agents = {slot for slot, cid in slots if cid in AGENT}
    if kind == WINDOW:
        slot = row * 3 + path
        if row < 3 and any(k % 3 == path and k > slot for k in agents):
            yield E.A_FORGE + slot, "block"
        return
    if kind == SCRAP:
        if g + 5 in x and any(k % 3 == path and k // 3 > row for k in agents):
            yield E.A_PASS, "save_shards"
        return
    if kind == BARRIER and card in AGENT:
        yield E.A_YES, "barrier"
        return
    if kind == HEAT:
        # With heat already available, preserve shards for a known top card.
        if (
            path in (0, 2)
            and x.get(owner + 1, 0)
            and any(E.NXP - (3 - path) * E.NC + c in x for c in AGENT)
        ):
            yield E.A_PASS, "skip_heat"
        return
    for k in (range(3) if kind == ACTION else [path]):
        cost = 0
        found = None
        for r in range(row + int(kind == CONTINUE), 3):
            slot = r * 3 + k
            base = grid + slot * E._xgs + E.NC
            if base in x and base + 1 not in x:
                cost += round(5 * x.get(base + 5, 0))
            if slot in agents:
                cost += round(6 * x.get(base + 6, 0))
                found = "grid"
                break
        if not found and k == 0 and any(E.NXP - 3 * E.NC + c in x for c in AGENT):
            found = "archives"
        if not found and k == 2:
            top = next((c for c in AGENT if E.NXP - E.NC + c in x), None)
            if top:
                found = "network"
                cost += E.CARDS[top]["presence"]
        if not found:
            continue
        if found != "grid" and not x.get(owner + 1, 0):
            cost += 1
        if kind == ACTION:
            yield E.A_DELVE + k, found if cost <= shards else "unaffordable"
        elif cost <= shards:
            yield E.A_YES, {BARRIER: "barrier", CONTINUE: "continue", ENCOUNTER: "encounter"}[kind]


def player(net, weights):
    base = greedy_player(net)["evaluator"]

    def evaluate(idx, val):
        logits, _ = base(idx, val)
        for i in range(len(idx)):
            for a, key in signals(idx[i], val[i]):
                logits[i, a] += weights[key]
        return logits, None

    return dict(kind="policy", evaluator=evaluate)


def example(p, action):
    return (*p.features(0), p.legal(0), action)


def finish(p, att):
    """Script the rest of one delve. The defender declines optional responses."""
    steps = []
    for _ in range(35):
        info = p.info(0)
        if info["check"] or info["bug"]:
            raise RuntimeError(info)
        if info["winner"] >= 0:
            return info["winner"] == att, steps
        if not p.view(0)["delve"]:
            return False, steps
        kind = info["kind"]
        legal = p.legal(0)
        a = E.A_PASS
        if info["player"] == att:
            if kind in (CONTINUE, BARRIER, ENCOUNTER) or (kind == SCRAP and info["card"] in AGENT):
                a = E.A_YES
            if kind in (CONTINUE, BARRIER, ENCOUNTER, HEAT, SCRAP):
                steps.append(example(p, a))
        if not legal[a]:
            return None, []
        p.step(0, a)
    return None, []


def puzzle(pool, fork, rng, decks, mode):
    att = int(rng.integers(2))
    rival = 1 - att
    deck = decks[rng.integers(len(decks))]
    other = decks[rng.integers(len(decks))]
    pool.reset(0, *((deck, other) if att else (other, deck)), att, rng.integers(1, 2**31))
    pool.step(0, E.A_PASS)
    pool.step(0, E.A_PASS)
    if pool.info(0)["kind"] != WINDOW:
        return []
    for q in range(2):
        pool.clear_hand(0, q)
        pool.setv(0, q, acted=1, seeker_exhausted=1)
    cards = rng.permutation(deck[1:7])
    for c in cards[:2]:
        pool.put(0, rival, c, "secured")
    target = int(cards[2])
    path = int(rng.integers(3))
    shards = int(rng.integers(6, 11))
    if mode in ("known_top", "known_archives"):
        path = 2 if mode == "known_top" else 0
        pool.put(0, rival, target, mode)
    else:
        row = 1 if mode in ("block", "barrier") else int(rng.integers(3))
        pool.put(0, rival, target, "grid", row * 3 + path, 1)
        if mode in ("block", "barrier"):
            obstacles = [
                int(c)
                for c in deck[7:]
                if E.CARDS[c]["type"] == "Obstacle" and E.CARDS[c]["barrier"] > 0
            ]
            if not obstacles:
                return []
            pool.put(0, rival, rng.choice(obstacles), "grid", path, int(mode == "barrier"))
            if mode == "block":
                shards = E.CARDS[target]["barrier"] + E.CARDS[target]["presence"]
    # Add a competing exposed agent whose printed costs can exceed our budget.
    decoy = int(cards[3])
    if E.CARDS[decoy]["barrier"] + E.CARDS[decoy]["presence"] > shards:
        pool.put(0, rival, decoy, "grid", (path + 1) % 3, 1)
    pool.setv(0, att, shards=shards)
    pool.setv(0, rival, shards=9, heat=1)
    pool.step(0, E.A_PASS)
    action = E.A_DELVE + path
    if pool.info(0)["kind"] != ACTION or not pool.legal(0)[action]:
        return []
    start = example(pool, action)
    pool.step(0, action)
    if mode == "block":
        forge = E.A_FORGE + path
        if pool.info(0)["player"] != rival or not pool.legal(0)[forge]:
            return []
        fork.copy_game(0, pool, 0)
        defend = example(fork, forge)
        fork.step(0, forge)
        if finish(fork, att)[0] is not False:
            return []
        return [defend] if finish(pool, att)[0] else []
    won, steps = finish(pool, att)
    return [start] + steps if won else []


def dataset(net, decks, seed, count):
    rng = np.random.default_rng(seed)
    p, f = E.Pool(1), E.Pool(1)
    labels, records = [], []
    for mode in ("grid", "known_top", "known_archives", "barrier", "block"):
        n = 0
        for _ in range(count * 20):
            steps = puzzle(p, f, rng, decks, mode)
            if steps:
                labels.append((mode, len(records), len(records) + len(steps)))
                records.extend(steps)
                n += 1
                if n == count:
                    break
        if n != count:
            raise RuntimeError(f"only generated {n} {mode} puzzles")
    idx, val, legal, actions = map(np.stack, zip(*records))
    base = greedy_player(net)["evaluator"]
    scores = np.concatenate(
        [base(idx[i : i + 512], val[i : i + 512])[0] for i in range(0, len(idx), 512)]
    )
    scores[legal == 0] = -1e9
    inputs = np.zeros((*scores.shape, len(FEATURES)), np.float32)
    for i in range(len(idx)):
        for a, name in signals(idx[i], val[i]):
            inputs[i, a, FEATURES.index(name)] = 1
    return (
        labels,
        torch.from_numpy(scores),
        torch.from_numpy(inputs),
        torch.as_tensor(actions, dtype=torch.long),
    )


def train(data):
    _, scores, x, y = data
    w = torch.zeros(len(FEATURES), requires_grad=True)
    opt = torch.optim.LBFGS([w], max_iter=60, line_search_fn="strong_wolfe")

    def closure():
        opt.zero_grad()
        loss = torch.nn.functional.cross_entropy(scores + x @ w, y) + 0.0005 * w.square().sum()
        loss.backward()
        return loss

    opt.step(closure)
    return w.detach()


def report(data, weights):
    labels, scores, x, y = data
    before = scores.argmax(1) == y
    after = (scores + x @ weights).argmax(1) == y
    for name in sorted(set(k for k, _, _ in labels)):
        spans = [(i, j) for k, i, j in labels if k == name]
        counts = [sum(int(hit[i:j].all()) for i, j in spans) for hit in (before, after)]
        print(f"{name}: {counts[0]} -> {counts[1]} / {len(spans)} complete lines")


if __name__ == "__main__":
    torch.set_num_threads(2)
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint")
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    net = load(args.checkpoint)[0]
    weights = train(dataset(net, E.DECKS, 6125, 256))
    report(dataset(net, E.COMMUNITY_DECKS, 6126, 128), weights)
    args.output.write_text(json.dumps(dict(zip(FEATURES, weights.tolist())), indent=2) + "\n")
