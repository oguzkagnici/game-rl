"""Matches between two players.  A player is a dict:

    {"kind": "mcts", "evaluator": f, "sims": 60, "deals": 2}    tree search (f = a network, or engine.heuristic_evaluator)
    {"kind": "policy", "evaluator": f}                          the network's first choice, no search
    {"kind": "random"}
"""
import numpy as np

from .engine import DECKS, Pool, _lib


def play_match(a, b, games, seed=0, decks=None, *, scores=None):
    """Player a against b.  Returns (wins, losses, draws) of a, and a 4x4 table [a's deck][b's deck] of
    (score of a, games).  Optional scores receives one score per game in reset order."""
    decks = decks or DECKS
    nd = len(decks)
    pool = Pool(games, seed=seed + 17)
    rng = np.random.default_rng(seed)
    seat, da, db = [0] * games, [0] * games, [0] * games       # seat: the player number of a
    for g in range(games):
        seat[g], da[g], db[g] = g % 2, (g // 2) % nd, (g // (2 * nd)) % nd
        if nd > 4:                                             # many decks: a random pairing, played once from each seat
            if g % 2 == 0: pair = (int(rng.integers(nd)), int(rng.integers(nd)))
            da[g], db[g] = pair if g % 2 == 0 else pair[::-1]
        d = (decks[da[g]], decks[db[g]]) if seat[g] == 0 else (decks[db[g]], decks[da[g]])
        pool.reset(g, d[0], d[1], (g // (2 * nd * nd)) % 2 if games > 2 * nd * nd else int(rng.integers(2)), seed * 7919 + g + 1)
    alive, res = list(range(games)), [0, 0, 0]
    table = np.zeros((nd, nd, 2))
    while alive:
        turn = {g: pool.info(g)["player"] == seat[g] for g in alive}
        moves = {}
        for who, mine in ((a, True), (b, False)):
            gs = [g for g in alive if turn[g] == mine]
            if not gs:
                continue
            _lib.hw_forget_arch(int(who.get("forget_archives", 0)))     # comparison switch, see search.h
            if who["kind"] == "random":
                for g in gs:
                    moves[g] = int(rng.choice(np.nonzero(pool.legal(g))[0]))
            elif who["kind"] == "policy":
                f = [pool.features(g) for g in gs]
                logits, _ = who["evaluator"](np.stack([x[0] for x in f]), np.stack([x[1] for x in f]))
                for k, g in enumerate(gs):
                    moves[g] = int(np.where(pool.legal(g) > 0, logits[k], -1e9).argmax())
            else:
                for g in gs:
                    pool.begin(g, who["sims"], who.get("deals", 1))
                pool.run(who["evaluator"])
                pool.finished()
                for g in gs:
                    moves[g] = int(pool.result(g)[0].argmax())
        still = []
        for g in alive:
            w = pool.step(g, moves[g])
            if w < 0:
                still.append(g)
                continue
            k = 2 if w == 2 else int(w != seat[g])
            res[k] += 1
            if scores is not None:
                scores[g] = (1.0, 0.0, 0.5)[k]
            table[da[g], db[g]] += ((1.0, 0.0, 0.5)[k], 1)
        alive = still
    return tuple(res), table
