import itertools
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import engine as E

T = lambda c, n: c * 13 + n - 1
W = E.WILD


def H(*tiles):
    h = np.zeros(E.NK, np.int8)
    for t in tiles:
        h[t] += 1
    return h


def run(c, a, b):
    return [T(c, n) for n in range(a, b + 1)]


def same(n, *cs):
    return [T(c, n) for c in cs]


def brute(hand):
    """Most points from melds of natural tiles plus jokers, by trying every meld."""
    melds = []
    for c in range(4):
        for a in range(1, 12):
            for b in range(a + 2, min(13, a + 4) + 1):          # longer runs split into these
                melds.append([(T(c, n), n) for n in range(a, b + 1)])
    for n in range(1, 14):
        for k in (3, 4):
            for cs in itertools.combinations(range(4), k):
                melds.append([(T(c, n), n) for c in cs])
    memo = {}

    def go(h, i):
        if i == len(melds):
            return 0
        key = (h, i)
        if key in memo:
            return memo[key]
        best = go(h, i + 1)
        m, h2, j = melds[i], list(h), h[W]
        for t, _ in m:
            if h2[t]:
                h2[t] -= 1
            else:
                j -= 1
        if j >= 0:
            h2[W] = j
            best = max(best, sum(v for _, v in m) + go(tuple(h2), i))
        memo[key] = best
        return best
    return go(tuple(int(x) for x in hand), 0)


def test_solver_matches_brute_force():
    r = np.random.default_rng(0)
    for k in range(60):
        h = np.zeros(E.NK, np.int8)
        pool = np.repeat(np.arange(52), 2)
        pool = pool[np.isin(pool % 13, r.choice(13, 7, replace=False))]          # few numbers, so melds are common
        for t in r.choice(pool, 13, replace=False):
            h[t] += 1
        h[W] = k % 3 if k % 3 < 2 or k < 30 else 1
        p, used, melds = E.solve(h, int(h[W]))
        assert (used <= h).all()
        # the solver puts a joker to use before anything else, which for the points is also best
        assert p == brute(h), (h.nonzero(), p, melds)


def test_runs_do_not_wrap():
    assert E.solve(H(T(0, 12), T(0, 13), T(0, 1)))[0] == 0
    assert E.solve(H(T(0, 1), T(0, 2), T(0, 3)))[0] == 6


def test_pagat_example():
    p, _, _ = E.solve(H(*run(0, 5, 8), *same(13, 0, 1, 2), *run(1, 9, 11), *same(2, 0, 1, 2)))
    assert p == 101


@pytest.mark.parametrize("kind", [0, 1, 2, 3])
def test_rules_hold_over_random_hands(kind):
    assert E.fuzz(2000, seed=11, kind=kind) is None


FILL = [T(3, n) for n in (1, 3, 5, 7, 9, 11, 13)] * 2 + [T(2, n) for n in (2, 4, 6, 8, 10, 12, 1)]


def table(hand0, rules=0, open_=(0,) * 8, others=None):
    p = E.Pool(1)
    p.deal(0, 1, rules)
    hs = np.stack([hand0] + (others or [H(*FILL)] * 3))
    p.set(0, hs, open_)
    return p


WIN = [*run(0, 1, 13), *same(12, 1, 2, 3), *same(11, 1, 2, 3)]          # 91 + 36 + 33 = 160 with 19 tiles


def test_opening_needs_101_and_rises():
    low = H(*same(13, 0, 1, 2), *same(12, 0, 1, 2), *run(1, 7, 9), T(3, 1))           # 39 + 36 + 24 = 99
    assert not table(low).play(0, E.A_OPEN)
    ok = H(*same(13, 0, 1, 2), *same(12, 0, 1, 2), *run(1, 8, 10), T(3, 1))           # 102
    assert table(ok).play(0, E.A_OPEN)
    assert not table(ok, open_=(0, 1, 0, 0, 0, 102, 0, 0)).play(0, E.A_OPEN)          # must beat 102
    assert table(ok, open_=(0, 1, 0, 0, 0, 101, 0, 0)).play(0, E.A_OPEN)
    assert table(ok, E.FIXED, (0, 1, 0, 0, 0, 120, 0, 0)).play(0, E.A_OPEN)
    assert table(ok, E.TEAM, (0, 1, 1, 0, 0, 120, 125, 0)).play(0, E.A_OPEN)          # partner is open: 101 is enough
    assert not table(ok, E.TEAM, (0, 1, 0, 0, 0, 120, 0, 0)).play(0, E.A_OPEN)


def test_finish_in_one_turn_doubles():
    p = table(H(*WIN, T(1, 5)))
    assert p.play(0, E.A_OPEN) and p.play(0, E.A_DISC + T(1, 5))
    assert p.scores(0) == ([-202, 404, 404, 404], True, 0, 2)


def test_joker_last_doubles_again():
    p = table(H(*WIN, W))
    assert p.play(0, E.A_OPEN_KEEP) and p.play(0, E.A_DISC + W)
    assert p.scores(0) == ([-404, 808, 808, 808], True, 0, 4)


def test_normal_finish_and_partner_is_safe():
    o = (1, 1, 2, 0, 101, 102, 5, 0)
    hands = [H(T(0, 4), T(0, 5), T(0, 6), T(1, 9)), H(T(1, 4), W), H(T(2, 7), T(2, 9)), H(*FILL)]
    for rules, want in ((0, [-101, 4 + 101, 2 * 16, 202]), (E.TEAM, [-101, 105, 0, 202])):
        p = table(hands[0], rules, o, hands[1:])
        assert p.play(0, E.A_LAY) and p.play(0, E.A_DISC + T(1, 9))
        assert p.scores(0) == (want, True, 0, 1)


def test_pairs_finish_doubles():
    o = (2, 1, 2, 0, 5, 102, 6, 0)
    p = table(H(T(0, 4), T(0, 4), T(1, 9)), 0, o, [H(T(1, 4)), H(T(2, 7)), H(*FILL)])
    assert p.play(0, E.A_LAY) and p.play(0, E.A_DISC + T(1, 9))
    assert p.scores(0) == ([-202, 8, 28, 404], True, 0, 2)


def test_playable_discard_and_joker_cost_101():
    o = (1, 1, 1, 1, 101, 102, 103, 104)
    p = table(H(T(0, 4), T(0, 5), T(0, 6), T(0, 7), T(1, 1), T(1, 5), W), 0, o, [H(*FILL)] * 3)
    assert p.play(0, E.A_LAY)                                     # the joker goes with the run
    h, _ = p.view(0)
    assert h[0][W] == 0
    p = table(H(T(0, 4), T(0, 5), T(0, 6), T(0, 7), T(1, 1)), 0, o, [H(*FILL)] * 3)
    assert p.play(0, E.A_DISC + T(0, 7)) and p.scores(0)[0][0] == 0           # nothing on the table takes it
    p = table(H(W, T(1, 1)), 0, o, [H(*FILL)] * 3)
    assert p.play(0, E.A_DISC + W) and p.scores(0)[0][0] == 101
    assert p.view(0)[1]["take"] == 0                                          # a joker cannot be picked up
    p = table(H(T(0, 4), T(0, 5), T(0, 6), T(0, 7), T(1, 1), T(1, 3), T(0, 8)), 0, o, [H(*FILL)] * 3)
    assert p.play(0, E.A_LAY)
    assert not p.play(0, E.A_OFF + T(1, 1))


def test_taken_tile_must_be_used():
    o = (1, 1, 0, 0, 101, 102, 0, 0)
    p = table(H(T(1, 9), T(2, 3), T(2, 11)), 0, o, [H(T(1, 7), T(1, 8), T(0, 2), T(0, 12)), H(*FILL), H(*FILL)])
    assert p.play(0, E.A_DISC + T(1, 9))
    assert p.view(0)[1]["take"] == 1 and p.play(0, E.A_TAKE)
    assert not p.play(0, E.A_DISC + T(0, 2))
    assert p.play(0, E.A_LAY) and p.play(0, E.A_DISC + T(0, 2))
    p = table(H(T(3, 9), T(2, 3), T(2, 11)), 0, o, [H(T(1, 7), T(1, 8), T(0, 2), T(0, 12)), H(*FILL), H(*FILL)])
    assert p.play(0, E.A_DISC + T(3, 9)) and p.view(0)[1]["take"] == 0


def test_same_seed_same_hand():
    a, b = E.Pool(1), E.Pool(1)
    a.deal(0, 5), b.deal(0, 5)
    assert (a.view(0)[0] == b.view(0)[0]).all()
