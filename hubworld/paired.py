"""Compare two policies on identical deals, with the models exchanged."""
import argparse
import numpy as np
import torch

from hub.arena import play_match
from hub.engine import COMMUNITY_DECKS, DECKS
from hub.model import NetEvaluator, greedy_player, load


def compare(candidate, baseline, decks, pairs, seed, *, game_scores=None):
    # A second pool with the same seed repeats deck allocation, initial shuffle,
    # starter and search RNG streams. Only which model controls each seat changes.
    a, b = np.empty(pairs), np.empty(pairs)
    play_match(candidate, baseline, pairs, seed, decks, scores=a)
    play_match(baseline, candidate, pairs, seed, decks, scores=b)
    if game_scores is not None:
        game_scores[:, 0], game_scores[:, 1] = a, 1 - b
    return (a + 1 - b) / 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate")
    ap.add_argument("baseline")
    ap.add_argument("--pairs", type=int, default=256, help="deals per deck group")
    ap.add_argument("--seed", type=int, default=917)
    ap.add_argument("--sims", type=int, default=0, help="0 for greedy policy, otherwise one deal per search")
    ap.add_argument("--defense-bias", help="counterfactual JSON for candidate only (greedy)")
    ap.add_argument("--tactics", help="tactical weights for the candidate only (greedy)")
    args = ap.parse_args()
    if args.tactics and (args.sims or args.defense_bias):
        ap.error("use --tactics alone for greedy play")
    if args.defense_bias and args.sims:
        ap.error("defensive adaptation currently supports greedy matches only")
    if args.pairs < 2:
        ap.error("need at least two pairs")

    def player(path):
        net = load(path)[0]
        if not args.sims:
            return greedy_player(net)
        return dict(kind="mcts", sims=args.sims, evaluator=NetEvaluator(net))

    b = player(args.baseline)
    if args.tactics:
        import json
        from tactics import player as tactical_player
        with open(args.tactics) as f:
            a = tactical_player(load(args.candidate)[0], json.load(f))
    elif args.defense_bias:
        import json
        from counterfactual import adapted_player
        with open(args.defense_bias) as f:
            a = adapted_player(load(args.candidate)[0], json.load(f))
    else:
        a = player(args.candidate)
    for offset, (name, decks) in enumerate([("starter", DECKS), ("community", COMMUNITY_DECKS)]):
        games = np.empty((args.pairs, 2))
        scores = compare(a, b, decks, args.pairs, args.seed + offset, game_scores=games)
        # Community pairings reuse each sampled deck matchup for consecutive
        # deals. These figures describe the fixed schedule, not unseen decks.
        print(f"{name}: {len(scores)*2} games, score {scores.mean():.2%}, "
              f"W/L/D {(games == 1).sum()}/{(games == 0).sum()}/{(games == .5).sum()}, "
              f"pairs ahead/tied/behind {sum(scores > .5)}/{sum(scores == .5)}/{sum(scores < .5)}",
              flush=True)


if __name__ == "__main__":
    torch.set_num_threads(2)
    main()
