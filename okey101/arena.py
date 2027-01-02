"""Matches on the same deals: every deal is replayed with the sides in swapped seats, which removes most card luck."""
import numpy as np
import torch

import engine as E


class Bot:
    def __init__(self, kind):
        self.kind = kind

    def act(self, pool, ids):
        return pool.bot(ids, self.kind)


class Search:
    """Look-ahead: the network's `top` best ideas, each played out in the same `worlds` by the careful bot."""

    def __init__(self, net, worlds=64, top=6, belief=None):
        self.belief = belief
        self.net, self.worlds, self.top, self.n = net, worlds, top, 0

    def act(self, pool, ids):
        x, legal = pool.obs(ids)
        with torch.inference_mode():
            l = self.net.policy(torch.from_numpy(x), torch.from_numpy(legal).bool()).numpy()
        c = np.argsort(-l, 1)[:, :self.top].astype(np.int32)
        c[~np.take_along_axis(legal.astype(bool), c.astype(np.int64), 1)] = -1
        self.n += 1
        b = None if self.belief is None else self.belief.weights(x)
        v = pool.search(ids, c, self.worlds, self.n, belief=b)
        return c[np.arange(len(ids)), v.argmax(1)]


def play(seats, seeds, rules, log=None):
    """seats[g] = four player objects' indices into `players`; returns score rows for every game."""
    players, table = seats
    n = len(seeds)
    pool = E.Pool(n)
    for i in range(n):
        pool.deal(i, seeds[i], int(rules[i]))
    ids = np.arange(n)
    rows = pool.step(ids, np.full(n, -1))
    final = np.zeros((n, 17), np.int32)
    while len(ids):
        over = rows[:, 1] > 0
        final[ids[over]] = rows[over]
        ids, rows = ids[~over], rows[~over]
        if not len(ids):
            break
        who = table[ids, rows[:, 0]]
        act = np.zeros(len(ids), np.int32)
        for k, pl in enumerate(players):
            m = who == k
            if m.any():
                act[m] = pl.act(pool, ids[m])
        rows = pool.step(ids, act)
    return final


def duel(a, b, deals=1000, team=False, fixed=False, seed=10 ** 6):
    """a against b.  Solo: one a with three b's, in each of the four seats.  Teams: a's pair against b's, both ways.
    Returns per deal a's mean advantage in points per hand (positive: a better), plus the raw rows."""
    k = 2 if team else 4
    table = np.ones((deals * k, 4), np.int64)
    for s in range(k):
        table[s::k, s] = 0
        if team:
            table[s::k, s + 2] = 0
    seeds = np.repeat(np.arange(deals) + seed, k)
    rules = np.full(deals * k, (E.TEAM if team else 0) | (E.FIXED if fixed else 0))
    f = play(([a, b], table), seeds, rules)
    u = E.utility(f[:, 5:9], rules & E.TEAM)
    mine = (u * (table == 0)).sum(1) / (table == 0).sum(1)
    return mine.reshape(deals, k).mean(1), f, table, mine


def report(name, a, b, **kw):
    adv, f, table, single = duel(a, b, **kw)
    w = f[:, 2]
    won = (w >= 0) & (table[np.arange(len(w)), np.maximum(w, 0)] == 0)
    me = table == 0
    sc, op, pen = f[:, 5:9], f[:, 13:17], f[:, 9:13]
    se = adv.std() / len(adv) ** .5
    print(f"{name:34s} {'team' if kw.get('team') else 'solo'} {adv.mean():+7.1f} ±{1.96 * se:4.1f} points/hand | one hand varies by {single.std():4.0f} | finishes {won.mean():.1%} "
          f"opens {(op[me] > 0).mean():.0%} (pairs {(op[me] == 2).mean():.0%}) penalties {pen[me].mean():.0f} | others open {(op[~me] > 0).mean():.0%} | dead {(w < 0).mean():.0%} | score {sc[me].mean():.0f} vs {sc[~me].mean():.0f}", flush=True)
    return adv.mean(), se, single.std()


if __name__ == "__main__":
    R, C, S = (Bot(k) for k in (E.RANDOM, E.CARELESS, E.CAREFUL))
    for team in (False, True):
        report("careless against random", C, R, team=team)
        report("careful against careless", S, C, team=team)
        report("careful against careful", S, S, team=team)
