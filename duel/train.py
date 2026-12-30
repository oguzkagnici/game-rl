"""Two-seat PPO for Python game modules. Only the acting player's observation enters the net."""

import argparse
import copy
import importlib
import json
import os
import random
from pathlib import Path

import torch
from torch import nn
import torch.nn.functional as F


class Agent(nn.Module):
    def __init__(self, env):
        super().__init__()
        self.body = nn.Sequential(
            nn.Linear(env.FEATURES, 64), nn.Tanh(), nn.Linear(64, 64), nn.Tanh()
        )
        self.actor = nn.Linear(64, env.ACTIONS)
        self.value = nn.Linear(64, 1)

    def forward(self, obs, mask):
        x = self.body(obs)
        return self.actor(x).masked_fill(~mask, -1e9), self.value(x).squeeze(-1).tanh()


def inputs(game, env):
    obs = torch.tensor(game.observation(), dtype=torch.float32)
    legal = game.legal()
    if (
        obs.shape != (env.FEATURES,)
        or not legal
        or not (0 <= min(legal) <= max(legal) < env.ACTIONS)
    ):
        raise ValueError("Invalid observation or action set")
    mask = torch.zeros(env.ACTIONS, dtype=torch.bool)
    mask[legal] = True
    return obs, mask


def outcome(winner, seat):
    if winner not in (0, 1, 2):
        raise ValueError(winner)
    return 0.0 if winner == 2 else (1.0 if winner == seat else -1.0)


@torch.no_grad()
def match(env, players, seed, first, expanded, sample=False, frozen=None):
    game = env.Game(seed, first, expanded)
    history = [[], []]
    for _ in range(4096):
        p = game.player
        obs, mask = inputs(game, env)
        logits, v = players[p](obs, mask)
        if sample:
            lp = logits.log_softmax(-1)
            action = int(torch.multinomial(lp.exp(), 1).item())
            if p != frozen:
                history[p].append((obs, mask, action, float(lp[action]), float(v)))
        else:
            action = int(logits.argmax())
        winner = game.step(action)
        if winner is not None:
            return winner, history
    raise RuntimeError("Engine did not terminate within 4096 decisions")


def advantages(trajectory, result, lam=0.95):
    # Values and outcomes stay in this seat's perspective, even on extra turns.
    next_v, adv = result, 0.0
    for obs, mask, act, lp, value in reversed(trajectory):
        adv = next_v - value + lam * adv
        yield obs, mask, act, lp, adv, value + adv
        next_v = value


def update(net, opt, examples):
    obs, mask, act, lp, adv, ret = zip(*examples)
    obs, mask = torch.stack(obs), torch.stack(mask)
    act, lp, adv, ret = map(torch.tensor, (act, lp, adv, ret))
    adv = (adv - adv.mean()) / (adv.std(unbiased=False) + 1e-6)
    for _ in range(2):
        for j in torch.randperm(len(act)).split(128):
            logits, v = net(obs[j], mask[j])
            logp = logits.log_softmax(-1)
            ratio = (logp.gather(1, act[j, None]).squeeze(1) - lp[j]).exp()
            policy = -torch.minimum(ratio * adv[j], ratio.clamp(0.85, 1.15) * adv[j]).mean()
            entropy = -(logp.exp() * logp).sum(1).mean()
            loss = policy + 0.5 * F.mse_loss(v, ret[j]) - 0.005 * entropy
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0, error_if_nonfinite=True)
            opt.step()


def evaluate(env, net, base, pairs, expanded):
    counts = [0, 0, 0]
    for i in range(pairs):
        for seat in (0, 1):
            players = [base, base]
            players[seat] = net
            winner, _ = match(env, players, 900000 + i, i % 2, expanded)
            counts[2 if winner == 2 else int(winner != seat)] += 1
    return {"win_loss_draw": counts, "score": (counts[0] + 0.5 * counts[2]) / (2 * pairs)}


def train(env, path, updates, games, seed, pairs):
    rng = random.Random(seed)
    torch.manual_seed(seed)
    net = Agent(env)
    base = copy.deepcopy(net)
    opt = torch.optim.Adam(net.parameters(), lr=0.001)
    league, start = [], 0
    schema = (env.SCHEMA, env.FEATURES, env.ACTIONS, games, seed)
    if path.exists():
        ck = torch.load(path, map_location="cpu", weights_only=True)
        if ck["schema"] != schema:
            raise ValueError("Checkpoint and training configuration differ")
        net.load_state_dict(ck["state"])
        base.load_state_dict(ck["base"])
        opt.load_state_dict(ck["opt"])
        for state in ck["league"]:
            model = Agent(env)
            model.load_state_dict(state)
            league.append(model)
        start = ck["iteration"]
        rng.setstate(ck["random"])
        torch.set_rng_state(ck["torch"])
    path.parent.mkdir(parents=True, exist_ok=True)
    for it in range(start + 1, start + updates + 1):
        examples = []
        for n in range(games):
            players, frozen = [net, net], None
            if league and rng.random() < 0.3:
                frozen = rng.randrange(2)
                players[frozen] = rng.choice(league)
            winner, history = match(
                env, players, rng.randrange(2**31), rng.randrange(2), bool(n % 2), True, frozen
            )
            for p, traj in enumerate(history):
                examples.extend(advantages(traj, outcome(winner, p)))
        update(net, opt, examples)
        if it % 5 == 0:
            league = league[-3:] + [copy.deepcopy(net)]
        tmp = path.with_suffix(".tmp")
        torch.save(
            dict(
                state=net.state_dict(),
                opt=opt.state_dict(),
                base=base.state_dict(),
                league=[m.state_dict() for m in league],
                schema=schema,
                iteration=it,
                random=rng.getstate(),
                torch=torch.get_rng_state(),
            ),
            tmp,
        )
        os.replace(tmp, path)
    return {
        "schema": env.SCHEMA,
        "games": (start + updates) * games,
        "base": evaluate(env, net, base, pairs, False),
        "expanded": evaluate(env, net, base, pairs, True),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("module")
    ap.add_argument("checkpoint", type=Path)
    ap.add_argument("--updates", type=int, default=30)
    ap.add_argument("--games", type=int, default=64)
    ap.add_argument("--pairs", type=int, default=128)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    if min(args.games, args.updates, args.pairs) < 1 or args.games % 2:
        ap.error("positive settings and an even game count are required")
    torch.set_num_threads(1)
    print(
        json.dumps(
            train(
                importlib.import_module(args.module),
                args.checkpoint,
                args.updates,
                args.games,
                args.seed,
                args.pairs,
            )
        )
    )
