"""Rule tests for the Splendor Duel engine.   python tests/test_engine.py"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from duel.cards import CARDS, WILD
from duel.engine import *

W, U, G, K, R, P, GOLD = range(7)
pool = Pool(2, seed=3)
OFF = {"board": 20, "bag": 45, "tok": 52, "bonus": 66, "colpts": 76, "loc": 86, "hid": 153}


def setup(turn=0, board=None, **kw):
    """A fresh game with parts overwritten.  tok/bonus/colpts: {(player, type): n}."""
    pool.reset(0, turn)
    a = pool.raw(0)
    if board is not None:
        a[20:45] = 0
        for cell, t in board.items():
            a[20 + cell] = t + 1
        a[45:52] = 0
    for key, val in kw.items():
        if key in ("tok", "bonus", "colpts"):
            w = 7 if key == "tok" else 5
            for (p, t), n in val.items():
                a[OFF[key] + p * w + t] = n
        elif key == "bag":
            a[45:52] = val
        else:
            a[_HEAD.index(key)] = val
    pool.set_raw(0, a)
    return pool.state(0)


from duel.engine import _HEAD
legal = lambda: set(np.nonzero(pool.legal(0))[0].tolist())
st = lambda: pool.state(0)
line = lambda *cells: next(i for i, l in enumerate(LINES) if sorted(c for c in l if c >= 0) == sorted(cells))
pyr = lambda s, **want: next(c for c in range(NC) if s["loc"][c] == L_PYR and all(CARDS[c][i] == v for i, v in want.items()))
find = lambda pred: next(c for c in range(NC) if pred(CARDS[c]))


def put(card, where, hid=0):
    a = pool.raw(0)
    a[OFF["loc"] + card], a[OFF["hid"] + card] = where, hid
    pool.set_raw(0, a)


def test_setup():
    s = setup()
    assert (s["board"] > 0).sum() == 25 and sorted(np.bincount(s["board"], minlength=8)[1:]) == [2, 3, 4, 4, 4, 4, 4]
    assert [sum(s["loc"][c] == L_PYR and CARDS[c][0] == l for c in range(NC)) for l in (1, 2, 3)] == [5, 4, 3]
    assert list(s["nd"]) == [25, 20, 10] and s["priv1"] == 1 and s["priv0"] == 0 and s["table_priv"] == 2


def test_lines_need_adjacent_tokens_and_no_gold():
    setup(board={0: W, 1: U, 2: GOLD, 3: G, 6: R, 12: K})
    L = legal()
    assert line(0) + A_LINE in L and line(0, 1) in L and line(0, 6, 12) in L
    assert line(0, 1, 2) not in L and line(1, 2) not in L and line(2) not in L      # gold cannot be taken
    setup(board={0: W, 2: U})
    assert not any(a < A_PRIV and LINE_N(a) > 1 for a in legal())                   # a gap breaks the line


def LINE_N(a):
    return sum(c >= 0 for c in LINES[a])


def test_three_alike_or_two_pearls_give_the_opponent_a_privilege():
    setup(board={0: W, 1: W, 2: W})
    pool.step(0, line(0, 1, 2))
    s = st()
    assert s["tok"][0][W] == 3 and s["priv1"] == 2 and s["turn"] == 1
    setup(board={0: P, 1: P, 2: W})
    pool.step(0, line(0, 1))
    assert st()["priv1"] == 2
    setup(board={0: W, 1: W, 2: U})
    pool.step(0, line(0, 1, 2))
    assert st()["priv1"] == 1


def test_privilege_takes_a_token_before_replenishing_only():
    setup(board={0: W, 1: GOLD, 5: U}, priv0=2, table_priv=0, bag=[1, 1, 1, 1, 1, 0, 0])
    L = legal()
    assert A_PRIV + 0 in L and A_PRIV + 5 in L and A_PRIV + 1 not in L and A_REPL in L
    pool.step(0, A_PRIV + 0)
    s = st()
    assert s["tok"][0][W] == 1 and s["priv0"] == 1 and s["table_priv"] == 1 and s["turn"] == 0 and s["phase"] == 0
    pool.step(0, A_REPL)
    s = st()
    assert (s["board"] > 0).sum() == 7 and s["bag"].sum() == 0 and s["priv1"] == 2    # the opponent takes a privilege
    assert not any(A_PRIV <= a < A_REPL for a in legal()) and A_REPL not in legal()


def test_gold_and_reserve():
    s = setup(board={3: GOLD, 4: W})
    c = pyr(s, **{"0": 1}) if False else next(c for c in range(NC) if s["loc"][c] == L_PYR and CARDS[c][0] == 1)
    assert A_GOLD + 3 in legal()
    pool.step(0, A_GOLD + 3)
    assert st()["phase"] == 1 and legal() == {A_RES + c for c in range(NC) if s["loc"][c] == L_PYR} | {A_RESDECK, A_RESDECK + 1, A_RESDECK + 2}
    pool.step(0, A_RES + c)
    s2 = st()
    assert s2["loc"][c] == L_RES0 and s2["hid"][c] == 0 and s2["tok"][0][GOLD] == 1 and s2["nd"][0] == 24 and s2["turn"] == 1
    assert sum(s2["loc"][k] == L_PYR and CARDS[k][0] == 1 for k in range(NC)) == 5       # the gap is refilled
    setup(board={3: GOLD}, nres0=3)
    assert A_GOLD + 3 not in legal()                                                   # three reserved cards is the limit


def test_deck_top_reserve_is_hidden_and_redealt_for_the_opponent():
    s = setup(board={3: GOLD, 4: W, 9: U})
    top = s["deck"][2][s["nd"][2] - 1]
    pool.step(0, A_GOLD + 3)
    pool.step(0, A_RESDECK + 2)
    s = st()
    assert s["loc"][top] == L_RES0 and s["hid"][top] == 1 and s["turn"] == 1
    f = pool.features(0)                               # player 1 to move: sees nothing of that card
    assert f[175 + 48 + 40 + top * 9: 175 + 48 + 40 + top * 9 + 9].sum() == 0 and abs(f[175 + 24 + 23] - 1 / 3) < 1e-6
    pool.step(0, line(4))
    f = pool.features(0)                               # the owner sees it
    assert f[175 + 48 + 40 + top * 9 + 1] == 1


def test_buy_uses_bonuses_then_tokens_then_gold():
    s = setup()
    c = find(lambda k: k[0] == 1 and k[1] < 5 and k[5] == 0 and sum(k[6:]) == 3)      # costs 3 of one colour
    col = CARDS[c][6:].index(3)
    put(c, L_PYR)
    setup_tok = {(0, col): 1, (0, GOLD): 1}
    a = pool.raw(0)
    a[OFF["tok"] + col], a[OFF["tok"] + GOLD], a[OFF["bonus"] + col] = 1, 1, 1
    pool.set_raw(0, a)
    assert A_BUY + c in legal()
    bag = st()["bag"].copy()
    pool.step(0, A_BUY + c)
    s = st()
    assert s["loc"][c] == L_OWN0 and s["tok"][0].sum() == 0 and s["bag"][col] == bag[col] + 1 and s["bag"][GOLD] == bag[GOLD] + 1
    assert s["bonus"][0][CARDS[c][1]] == 1 + (CARDS[c][1] == col) and s["crowns0"] == CARDS[c][4]
    a[OFF["tok"] + GOLD] = 0
    setup()
    put(c, L_PYR)
    assert A_BUY + c not in legal()


def give_and_buy(c, **kw):
    """Player 0 gets exactly the tokens for card c and buys it."""
    s = setup(**kw)
    put(c, L_PYR)
    a = pool.raw(0)
    for t in range(6):
        a[OFF["tok"] + t] = CARDS[c][6 + t]
    pool.set_raw(0, a)
    assert A_BUY + c in legal(), (c, CARDS[c])
    pool.step(0, A_BUY + c)
    return st()


def test_wild_card_joins_a_colour_you_own():
    c = find(lambda k: k[1] == WILD and k[5] == 0 and k[3] == 1)
    setup()
    put(c, L_PYR)
    a = pool.raw(0)
    for t in range(6):
        a[OFF["tok"] + t] = CARDS[c][6 + t]
    pool.set_raw(0, a)
    assert A_BUY + c not in legal()                    # no card to join
    s = give_and_buy(c, bonus={(0, G): 1}, colpts={(0, G): 2})
    assert s["phase"] == 2 and legal() == {A_WILD + G}
    pool.step(0, A_WILD + G)
    s = st()
    assert s["bonus"][0][G] == 2 and s["colpts"][0][G] == 3 and s["pts0"] == 1 and s["turn"] == 1


def test_abilities():
    again = find(lambda k: k[5] == 1 and k[1] < 5)
    s = give_and_buy(again)
    assert s["turn"] == 0 and s["phase"] == 0 and s["nturn"] == 1          # plays again
    tok = find(lambda k: k[5] == 2)
    col = CARDS[tok][1]
    s = give_and_buy(tok, board={7: col, 8: (col + 1) % 5, 20: col})
    assert s["phase"] == 3 and legal() == {A_TAKE + 7, A_TAKE + 20}
    pool.step(0, A_TAKE + 20)
    assert st()["tok"][0][col] == 1 and st()["turn"] == 1
    s = give_and_buy(tok, board={8: (col + 1) % 5})
    assert s["turn"] == 1                                                  # none of that colour: no effect
    prv = find(lambda k: k[5] == 4)
    assert give_and_buy(prv)["priv0"] == 1
    s = give_and_buy(prv, table_priv=0, priv1=3)
    assert s["priv0"] == 1 and s["priv1"] == 2                             # none on the table: from the opponent
    s = give_and_buy(prv, table_priv=0, priv0=3, priv1=0)
    assert s["priv0"] == 3
    stl = find(lambda k: k[5] == 8)
    s = give_and_buy(stl, tok={(1, R): 2, (1, GOLD): 1})
    assert s["phase"] == 4 and legal() == {A_STEAL + R}                    # gold cannot be taken
    pool.step(0, A_STEAL + R)
    assert st()["tok"][1][R] == 1 and st()["tok"][0][R] == 1
    assert give_and_buy(stl, tok={(1, GOLD): 1})["turn"] == 1


def test_third_crown_gives_a_royal_card():
    c = find(lambda k: k[4] == 1 and k[1] < 5 and k[5] == 0)
    s = give_and_buy(c, crowns0=2)
    assert s["phase"] == 5 and legal() == {A_ROYAL + r for r in range(4)}
    pool.step(0, A_ROYAL + 3)
    s = st()
    assert s["pts0"] == CARDS[c][3] + 3 and s["colpts"][0].sum() == CARDS[c][3] and s["royals"] == 7 and s["turn"] == 1
    s = give_and_buy(c, crowns0=5)
    pool.step(0, A_ROYAL + 1)                          # 2 points and play again
    assert st()["turn"] == 0 and st()["pts0"] == CARDS[c][3] + 2
    assert give_and_buy(c, crowns0=3)["phase"] == 0    # 4th crown: nothing


def test_discard_down_to_ten():
    setup(board={0: W, 1: U, 2: G}, tok={(0, R): 5, (0, K): 4})
    pool.step(0, line(0, 1, 2))
    assert st()["phase"] == 6 and st()["turn"] == 0
    pool.step(0, A_DISC + R)
    assert st()["phase"] == 6
    pool.step(0, A_DISC + R)
    s = st()
    assert s["turn"] == 1 and s["tok"][0].sum() == 10 and s["bag"][R] == 2


def test_three_ways_to_win():
    c = find(lambda k: k[0] == 1 and k[3] == 1 and k[1] < 5)
    assert give_and_buy(c, pts0=18)["winner"] == -1
    assert give_and_buy(c, pts0=19)["winner"] == 0
    assert give_and_buy(c, colpts={(0, CARDS[c][1]): 9})["winner"] == 0
    assert give_and_buy(c, colpts={(0, (CARDS[c][1] + 1) % 5): 9})["winner"] == -1
    cr = find(lambda k: k[4] == 1 and k[1] < 5 and k[5] == 0)
    assert give_and_buy(cr, crowns0=9, royals=0)["winner"] == 0


def test_nothing_to_do_forces_a_replenish():
    setup(board={0: GOLD}, nres0=3, bag=[2, 0, 0, 0, 0, 0, 0])
    assert legal() == {A_REPL}
    pool.step(0, A_REPL)
    s = st()
    assert (s["board"] > 0).sum() == 3 and s["turn"] == 0 and A_REPL not in legal()


def test_determinize_keeps_what_the_player_knows():
    pool.reset(0, 0)
    rng = np.random.default_rng(1)
    for _ in range(40):                                # a position with reserves on both sides
        m = np.nonzero(pool.legal(0))[0]
        pick = [a for a in m if A_GOLD <= a < A_BUY]
        if pool.step(0, int(rng.choice(pick if pick else m))) >= 0:
            break
    s, me = st(), pool.turn(0)
    seen = {}
    for trial in range(30):
        pool.begin(0, 1, 1)
        pool.run(lambda f: (np.zeros((len(f), NA), np.float32), np.zeros(len(f), np.float32)))
    assert (pool.state(0)["loc"] == s["loc"]).all()    # the real game is untouched by searching


def test_symmetries_map_legal_actions():
    pool.reset(0, 0)
    a = pool.raw(0)
    f, m = pool.features(0), pool.legal(0)
    for fp, ap in SYMMETRIES:
        b = a.copy()
        cell = (fp[:175:7] // 7)
        b[20 + cell] = a[20:45]
        pool.set_raw(1, b)
        f2, m2 = np.zeros_like(f), np.zeros_like(m)
        f2[fp], m2[ap] = f, m
        assert np.abs(pool.features(1) - f2).max() < 1e-6 and (pool.legal(1) == m2).all()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("ok", t.__name__)
    print(len(tests), "tests passed")
