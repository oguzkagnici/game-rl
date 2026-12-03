"""Checkpoints of one run against each other, to measure progress once the scripted bot is beaten every game.

    python3 ladder.py runs/main 118 200 287 --games 128            # the newest against each older one
    python3 ladder.py runs/main 287 287 --a-search 4,200           # same network, more search on one side

Each result is appended to <run>/ladder.jsonl.
"""
import argparse
import json
import os
import time

import torch

from duel.arena import play_match
from duel.model import NetEvaluator, load


def agent(path, search):
    deals, sims = (int(x) for x in search.split(","))
    net, _ = load(path)
    return {"kind": "mcts", "evaluator": NetEvaluator(net), "sims": sims, "deals": deals}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("rounds", type=int, nargs="+", help="older rounds first; the last one plays each of the others")
    ap.add_argument("--games", type=int, default=128)
    ap.add_argument("--a-search", default="2,60", help="deals,sims for the newest checkpoint")
    ap.add_argument("--b-search", default="2,60", help="deals,sims for the older ones")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    torch.set_num_threads(os.cpu_count())
    path = lambda r: os.path.join(args.run, f"iter{r:04d}.pt")
    new = args.rounds[-1]
    a = agent(path(new), args.a_search)
    for old in args.rounds[:-1]:
        t = time.time()
        wa, wb, d, turns = play_match(a, agent(path(old), args.b_search), args.games, seed=args.seed + old)
        row = {"a": new, "b": old, "a_search": args.a_search, "b_search": args.b_search, "games": args.games,
               "a_wins": wa, "b_wins": wb, "draws": d, "a_score": round((wa + d / 2) / args.games, 3),
               "turns": round(float(turns), 1), "seconds": round(time.time() - t)}
        print(json.dumps(row), flush=True)
        with open(os.path.join(args.run, "ladder.jsonl"), "a") as f:
            f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
