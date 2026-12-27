"""Fit defensive move preferences from matched, full-game continuations."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from hub.engine import (Pool, sample_deck, KINDS, _xg, _xk, A_PASS, A_FORGE,
                        A_COLLECT, A_USE, A_CARD, NA)
from hub.model import greedy_player, load

WINDOW = _xk + KINDS.index("instant window")


def defense(idx):
    return (idx[:, 0] == WINDOW) & (idx == _xg + 4).any(axis=1)


def decisions(pool, live, evaluate):
    idx, val = map(np.stack, zip(*(pool.features(i) for i in live)))
    legal = np.stack([pool.legal(i) for i in live]).astype(bool)
    scores, _ = evaluate(idx, val)
    return idx, np.where(legal, scores, -np.inf)


def collect(evaluate, games, windows, rng):
    """Reservoir sample up to windows defensive positions per source game."""
    pool, roots = Pool(games), Pool(games * windows)
    counts = np.zeros(games, int)
    for i in range(games):
        pool.reset(i, sample_deck(rng)[0], sample_deck(rng)[0],
                   rng.integers(2), rng.integers(1, 2**31))
    live = list(range(games))
    while live:
        idx, logits = decisions(pool, live, evaluate)
        for k in np.flatnonzero(defense(idx)):
            i = live[k]
            counts[i] += 1
            j = counts[i] - 1 if counts[i] <= windows else rng.integers(counts[i])
            if j < windows:
                roots.copy_game(i * windows + j, pool, i)
        # Mix greedy lines with sampled moves to diversify reached positions.
        explore = rng.random(len(live)) < 0.25
        logits[explore] += rng.gumbel(size=logits[explore].shape)
        live = [i for i, a in zip(live, logits.argmax(1)) if pool.step(i, a) < 0]
    return roots, [i * windows + j for i, n in enumerate(counts) for j in range(min(n, windows))]


def rollout(roots, ids, evaluate):
    """Force each legal response once. Both seats then play greedily to terminal."""
    idx, logits = decisions(roots, ids, evaluate)
    assert defense(idx).all() and np.isfinite(logits[:, A_PASS]).all()
    rows, actions = np.where(np.isfinite(logits))
    forks = Pool(len(rows))
    winners = np.empty(len(rows), int)
    defenders = np.array([roots.info(i)["player"] for i in ids])
    for j, (r, a) in enumerate(zip(rows, actions)):
        forks.copy_game(j, roots, ids[r])
        winners[j] = forks.step(j, a)
    while (live := np.flatnonzero(winners < 0).tolist()):
        _, scores = decisions(forks, live, evaluate)
        for j, a in zip(live, scores.argmax(1)):
            winners[j] = forks.step(j, a)
    outcomes = np.full_like(logits, np.nan)
    outcomes[rows, actions] = np.where(winners == 2, .5, winners == defenders[rows])
    return idx, logits, outcomes


def generate(net, args):
    rng = np.random.default_rng(args.seed)
    evaluate = greedy_player(net)["evaluator"]
    roots, ids = collect(evaluate, args.games, args.windows, rng)
    print(f"{len(ids)} windows from {args.games} games", flush=True)
    parts = []
    for start in range(0, len(ids), 256):
        parts.append(rollout(roots, ids[start:start+256], evaluate))
        print(f"evaluated {start + len(parts[-1][0])} windows", flush=True)
    idx, logits, outcomes = map(np.concatenate, zip(*parts))
    return idx, logits, outcomes, np.array(ids) // args.windows


# Group equivalent responses across cards. The threatened slot is observable.
FAMILIES = ("pass", "forge_here", "forge_elsewhere", "collect_here",
            "collect_elsewhere", "collect_seeker", "ability", "card")


def families(idx):
    row = np.argmax([(idx == _xg + 6 + r).any(1) for r in range(4)], axis=0)
    path = np.argmax([(idx == _xg + 10 + p).any(1) for p in range(3)], axis=0)
    slot = row * 3 + path
    result = np.zeros((len(idx), NA), dtype=int)
    result[:, A_FORGE:A_COLLECT] = 2
    result[:, A_COLLECT:A_COLLECT + 9] = 4
    result[:, A_COLLECT + 9] = 5
    result[:, A_USE:A_USE + 10] = 6
    result[:, A_CARD:] = 7
    grid = np.flatnonzero(row < 3)
    result[grid, A_FORGE + slot[grid]] = 1
    result[grid, A_COLLECT + slot[grid]] = 3
    return result


def fit(idx, outcomes):
    """Smoothed log odds of improving vs worsening the result of passing."""
    diff = outcomes - outcomes[:, A_PASS, None]
    tags = families(idx)
    bias = {}
    for j, name in enumerate(FAMILIES):
        d = diff[(tags == j) & np.isfinite(diff)]
        plus, minus = d[d > 0].sum(), np.abs(d[d < 0]).sum()
        bias[name] = float(np.log((plus + 5.) / (minus + 5.)))
        print(f"{name}: {len(d)} responses, +{plus:g} -{minus:g}, bias {bias[name]:.3f}")
    return bias


def adjust(idx, logits, bias):
    active = defense(idx)
    if active.any():
        offsets = np.array([bias[name] for name in FAMILIES])
        logits[active] += offsets[families(idx[active])]
    return logits


def adapted_player(net, bias):
    base = greedy_player(net)["evaluator"]

    def evaluate(idx, val):
        logits, _ = base(idx, val)
        return adjust(idx, logits, bias), None
    return dict(kind="policy", evaluator=evaluate)


def train(data, path):
    idx, logits, scores, groups = (data[k] for k in ("idx", "logits", "outcomes", "groups"))
    test = groups % 4 == 0
    bias = fit(idx[~test], scores[~test])
    old = logits[test].argmax(1)
    new = adjust(idx[test], logits[test].copy(), bias).argmax(1)
    rows = np.arange(len(old))
    delta = scores[test][rows, new] - scores[test][rows, old]
    print(f"{np.isfinite(scores).sum()} continuations, {len(old)} held-out windows, "
          f"{sum(old != new)} changes, {sum(delta > 0)} better, {sum(delta < 0)} worse, "
          f"score difference {delta.mean():+.2%}")
    better = np.nanmax(scores[test], axis=1) > scores[test][rows, old]
    passed = old == A_PASS
    print(f"Better realized alternatives in {sum(better)} windows, "
          f"including {sum(better & passed)} of {sum(passed)} passes.")
    path.write_text(json.dumps(bias, indent=2) + "\n")


if __name__ == "__main__":
    torch.set_num_threads(2)
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint")
    ap.add_argument("output", type=Path)
    ap.add_argument("--games", type=int, default=384)
    ap.add_argument("--windows", type=int, default=4)
    ap.add_argument("--seed", type=int, default=3027)
    args = ap.parse_args()
    if args.games < 4 or args.windows < 1 or args.output.suffix != ".npz":
        ap.error("use at least four games, at least one window and an .npz output path")
    net, _ = load(args.checkpoint)
    idx, logits, outcomes, groups = generate(net, args)
    np.savez_compressed(args.output, idx=idx, logits=logits, outcomes=outcomes, groups=groups)
    train(dict(idx=idx, logits=logits, outcomes=outcomes, groups=groups), args.output.with_suffix(".json"))
