"""Head-to-head matches between agents, many games in parallel.

An agent is a dict:
    {"kind": "mcts", "evaluator": fn, "sims": 50, "deals": 4}   search: `sims` simulations in each of `deals` deals
                                                                + "oracle": True searches the true hidden cards (a cheat, for measuring)
    {"kind": "policy", "evaluator": fn}                         no search, best legal network output
    {"kind": "greedy"}                                          one-move-ahead scripted bot
    {"kind": "random"}                                          uniform random legal action
"""
import numpy as np

from .engine import Pool, heuristic_evaluator


def heuristic_agent(sims=50, deals=4):
    return {"kind": "mcts", "evaluator": heuristic_evaluator, "sims": sims, "deals": deals}


def play_match(a, b, games=64, seed=0):
    """Returns (wins_a, wins_b, draws, mean_turns).  Over each block of 4 games both agents are each player
    twice and move first twice."""
    rng = np.random.default_rng(seed)
    pool = Pool(games, seed=seed + 1)
    agents = (a, b)
    seat = [g % 2 for g in range(games)]              # seat[g] = which agent is player 0
    alive = list(range(games))
    wins, draws, lengths = [0, 0], 0, []
    for g in alive:
        pool.reset(g, (g // 2) % 2)
    while alive:
        moves = {}
        for k in (0, 1):
            mine = [g for g in alive if (seat[g] ^ pool.turn(g)) == k]
            ag = agents[k]
            if not mine:
                continue
            if ag["kind"] == "mcts":
                for g in mine:
                    pool.begin(g, ag["sims"], ag.get("deals", 1), oracle=ag.get("oracle", False))
                pool.run(ag["evaluator"])
                pool.finished()
                for g in mine:
                    moves[g] = int(pool.result(g)[0].argmax())
            elif ag["kind"] == "policy":
                logits, _ = ag["evaluator"](np.stack([pool.features(g) for g in mine]))
                for j, g in enumerate(mine):
                    moves[g] = int(np.where(pool.legal(g) > 0, logits[j], -1e9).argmax())
            elif ag["kind"] == "greedy":
                for g in mine:
                    moves[g] = pool.greedy(g)
            else:
                for g in mine:
                    moves[g] = int(rng.choice(np.nonzero(pool.legal(g))[0]))
        still = []
        for g in alive:
            w = pool.step(g, moves[g])
            if w < 0:
                still.append(g)
                continue
            lengths.append(pool.state(g)["nturn"])
            if w == 2:
                draws += 1
            else:
                wins[seat[g] ^ w] += 1
        alive = still
    return wins[0], wins[1], draws, float(np.mean(lengths))
