"""Compare two policies on identical deals, with the models exchanged."""
import argparse
import numpy as np
import torch

from hub.arena import play_match
from hub.engine import COMMUNITY_DECKS, DECKS
from hub.model import NetEvaluator, load


def compare(candidate, baseline, decks, pairs, seed):
    # A second pool with the same seed repeats deck allocation, initial shuffle,
    # starter and search RNG streams. Only which model controls each seat changes.
    a, b = np.empty(pairs), np.empty(pairs)
    play_match(candidate, baseline, pairs, seed, decks, scores=a)
    play_match(baseline, candidate, pairs, seed, decks, scores=b)
    return (a + 1 - b) / 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate")
    ap.add_argument("baseline")
    ap.add_argument("--pairs", type=int, default=256, help="deals per deck group")
    ap.add_argument("--seed", type=int, default=917)
    ap.add_argument("--sims", type=int, default=0, help="0 for greedy policy, otherwise one deal per search")
    args = ap.parse_args()
    if args.pairs < 2:
        ap.error("need at least two pairs")

    def player(path):
        return dict(kind="mcts" if args.sims else "policy", sims=args.sims,
                    evaluator=NetEvaluator(load(path)[0]))

    a, b = player(args.candidate), player(args.baseline)
    for offset, (name, decks) in enumerate([("starter", DECKS), ("community", COMMUNITY_DECKS)]):
        scores = compare(a, b, decks, args.pairs, args.seed + offset)
        # Community pairings reuse each sampled deck matchup for consecutive
        # deals. These figures describe the fixed schedule, not unseen decks.
        print(f"{name}: {len(scores)*2} games, score {scores.mean():.2%}, "
              f"pairs ahead/tied/behind {sum(scores > .5)}/{sum(scores == .5)}/{sum(scores < .5)}",
              flush=True)


if __name__ == "__main__":
    torch.set_num_threads(4)
    main()
