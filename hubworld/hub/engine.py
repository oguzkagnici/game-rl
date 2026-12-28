"""ctypes wrapper around the C++ Hubworld: Aidalon engine (core.h, effects.h, native.cpp)."""
import ctypes
import json
import os
import subprocess

import numpy as np

_dir = os.path.dirname(os.path.abspath(__file__))
_so = os.path.join(_dir, "libhub.so")
_srcs = [os.path.join(_dir, f) for f in ("native.cpp", "core.h", "effects.h", "cards_gen.h", "search.h", "view.h")]


def build(force=False):
    if force or not os.path.exists(_so) or os.path.getmtime(_so) < max(os.path.getmtime(f) for f in _srcs):
        tmp = _so + f".{os.getpid()}.tmp"                   # a new file, so a running job keeps the library it loaded
        subprocess.check_call(["g++", "-O3", "-march=native", "-fopenmp", "-shared", "-fPIC", "-o", tmp, _srcs[0]])
        os.replace(tmp, _so)


build()
_lib = ctypes.CDLL(_so)
_i32 = np.ctypeslib.ndpointer(np.int32, flags="C_CONTIGUOUS")
_u8 = np.ctypeslib.ndpointer(np.uint8, flags="C_CONTIGUOUS")
_i64 = np.ctypeslib.ndpointer(np.int64, flags="C_CONTIGUOUS")
_u16 = np.ctypeslib.ndpointer(np.uint16, flags="C_CONTIGUOUS")
_f32 = np.ctypeslib.ndpointer(np.float32, flags="C_CONTIGUOUS")
_vp, _i, _f = ctypes.c_void_p, ctypes.c_int, ctypes.c_float
for name, res, args in [
    ("hw_sizes", None, [_i32]), ("hw_new", _vp, [_i, ctypes.c_uint]), ("hw_free", None, [_vp]),
    ("hw_copy_game", None, [_vp, _i, _vp, _i]),
    ("hw_reset", None, [_vp, _i, _u8, _u8, _i, ctypes.c_uint]), ("hw_step", _i, [_vp, _i, _i]),
    ("hw_legal", _i, [_vp, _i, _u8]), ("hw_info", None, [_vp, _i, _i32]),
    ("hw_view", None, [_vp, _i, _i32]), ("hw_put", _i, [_vp, _i, _i, _i, _i, _i, _i]), ("hw_setv", None, [_vp, _i, _i, _i, _i]),
    ("hw_clear_hand", None, [_vp, _i, _i]),
    ("hw_fuzz", None, [_u8, _i, _i, ctypes.c_uint, _i, _i64]),
    ("hw_forget_arch", None, [_i]), ("hw_set_params", None, [_vp, _f, _f]), ("hw_search_sizes", None, [_i32]), ("hw_features", None, [_vp, _i, _u16, _f32]),
    ("hw_determinize", None, [_vp, _i]), ("hw_begin", None, [_vp, _i, _i, _i, _f, _f]),
    ("hw_collect", _i, [_vp, _u16, _f32, _f32]), ("hw_apply", None, [_vp, _f32, _f32]), ("hw_finished", _i, [_vp, _i32]),
    ("hw_result", _f, [_vp, _i, _f32, ctypes.c_void_p]),
]:
    fn = getattr(_lib, name)
    fn.restype, fn.argtypes = res, args
_sz = np.zeros(16, np.int32)
_lib.hw_sizes(_sz)
NA, NC, STATE_BYTES, NKINDS = (int(x) for x in _sz[:4])
_lib.hw_search_sizes(_sz)
NX, XK = int(_sz[0]), int(_sz[1])          # size of the input table, (index, value) pairs per position
_xk, _xg, _xw, _xp, _xps, _xpg, _xgs = (int(x) for x in _sz[2:9])
NXP, NZ = int(_sz[11]), int(_sz[12])
X_SLOT, NSLOT = int(_sz[13]), int(_sz[14])   # value only: per grid slot, the kind of card really there and its barrier and costs
#     # inputs below NXP are what the player sees; from there, NZ zones of true card positions
# Inputs that say nothing about which cards are where: what is asked, the delve, each player's counters and,
# per grid slot, forged / exhausted / cache / known / barrier / scrap cost / cost.
PLAIN = (list(range(_xk, _xk + NKINDS)) + list(range(_xg, _xg + 24)) + list(range(_xw, _xw + 4))
         + [_xp + k * _xps + j for k in range(2) for j in range(12)]
         + [_xp + k * _xps + _xpg + i * _xgs + NC + j for k in range(2) for i in range(9) for j in range(8)])

A_PASS, A_YES, A_SHARD, A_DRAW, A_DELVE, A_ME, A_RIVAL, A_FORGE, A_COLLECT, A_USE, A_SHIFT, A_SLOT, A_OSLOT, A_POS, A_CARD = \
    0, 1, 2, 3, 4, 7, 8, 9, 18, 28, 38, 47, 56, 65, 77
KINDS = ["none", "mulligan", "action", "instant window", "reaction", "stage: which card", "stage: which slot", "shift: which card",
         "shift: where to", "encounter", "continue the delve", "generate heat", "pay the barrier", "pay the scrap cost",
         "use the ability", "over the Council limit", "choose a player", "choose from your Council", "choose from your Archives",
         "choose from your Scrap", "choose from your Network", "choose one of your grid slots", "choose a rival grid slot",
         "redirect the delve", "cipher", "option"]
PATHS = ["Archives", "Council", "Network"]
ROWS = ["front", "middle", "back", "district"]

CARDS = {int(c["num"]): c for c in json.load(open(os.path.join(_dir, "..", "data", "cards.json")))["cards"]}
STARTERS = json.load(open(os.path.join(_dir, "..", "data", "starters.json")))


def deck_array(deck):
    """37 card numbers, the seeker first."""
    num = lambda cid: int(cid.split("-")[1])
    out = [num(deck["seeker_id"])] + [num(a) for a in deck["agent_ids"]]
    for cid, n in deck["main_cards"].items():
        out += [num(cid)] * n
    assert len(out) == 37, len(out)
    return np.array(out, np.uint8)


DECKS = [deck_array(d) for d in STARTERS]
# Decks published on Aidalon Online (tournament lists and popular community decks), fetched 2026-12-07.
COMMUNITY = json.load(open(os.path.join(_dir, "..", "data", "community.json")))
COMMUNITY_DECKS = [deck_array(d) for d in COMMUNITY]
ALL_DECKS = DECKS + COMMUNITY_DECKS


def random_deck(rng):
    """A legal constructed deck: a seeker, six different agents, 30 other cards (at most two of each); a card
    with k affiliation pips needs k agents of its affiliation."""
    by = lambda t: [n for n, c in CARDS.items() if c["type"] == t]
    # mostly one or two affiliations, as people build
    affs = sorted({c["affiliation"] for c in CARDS.values()})
    main, second = rng.choice(affs, 2, replace=False)
    k = int(rng.choice([6, 5, 4, 3]))
    pick = lambda aff, n: [int(x) for x in rng.choice([a for a in by("Agent") if CARDS[a]["affiliation"] == aff], n, replace=False)]
    agents = pick(main, k) + (pick(second, 6 - k) if k < 6 else [])
    count = {}
    for a in agents:
        count[CARDS[a]["affiliation"]] = count.get(CARDS[a]["affiliation"], 0) + 1
    ok = lambda n: count.get(CARDS[n]["affiliation"], 0) >= int(CARDS[n]["access_icons"])
    seeker = int(rng.choice([n for n in by("Seeker") if ok(n)]))
    pool = [n for t in ("Obstacle", "Source", "Moment") for n in by(t) if ok(n)] * 2
    return np.array([seeker] + agents + [int(x) for x in rng.choice(pool, 30, replace=False)], np.uint8)


def sample_deck(rng):
    """For self-play: (deck, group) with group 0 starter, 1 community, 2 random."""
    r = rng.random()
    if r < 0.15:
        return DECKS[int(rng.integers(len(DECKS)))], 0
    if r < 0.75:
        return COMMUNITY_DECKS[int(rng.integers(len(COMMUNITY_DECKS)))], 1
    return random_deck(rng), 2


def action_str(a):
    slot = lambda i: f"{ROWS[i // 3]} {PATHS[i % 3]}"
    if a == A_PASS: return "pass"
    if a == A_YES: return "yes"
    if a == A_SHARD: return "gain a shard"
    if a == A_DRAW: return "draw a card"
    if a < A_ME: return f"delve {PATHS[a - A_DELVE]}"
    if a == A_ME: return "me"
    if a == A_RIVAL: return "rival"
    src = lambda i: "seeker" if i == 9 else slot(i)
    if a < A_COLLECT: return f"forge {slot(a - A_FORGE)}"
    if a < A_USE: return f"collect with {src(a - A_COLLECT)}"
    if a < A_SHIFT: return f"use {src(a - A_USE)}"
    if a < A_SLOT: return f"shift {slot(a - A_SHIFT)}"
    if a < A_OSLOT: return f"my {slot(a - A_SLOT)}"
    if a < A_POS: return f"their {slot(a - A_OSLOT)}"
    if a < A_CARD: return f"position {ROWS[(a - A_POS) // 3]} {PATHS[(a - A_POS) % 3]}"
    return CARDS[a - A_CARD + 1]["name"]


class Pool:
    """`n` independent games, each with its own search, advanced in lock-step."""

    def __init__(self, n, seed=0, cpuct=1.5, fpu=0.25):
        self.n = n
        self._p = _lib.hw_new(n, seed)
        _lib.hw_set_params(self._p, cpuct, fpu)
        self.idx = np.zeros((n, XK), np.uint16)
        self.val = np.zeros((n, XK), np.float32)
        self.heur = np.zeros(n, np.float32)
        self._fin = np.zeros(n, np.int32)

    def features(self, i):
        idx, val = np.zeros(XK, np.uint16), np.zeros(XK, np.float32)
        _lib.hw_features(self._p, i, idx, val)
        return idx, val

    def determinize(self, i):
        _lib.hw_determinize(self._p, i)

    def begin(self, i, sims, deals=1, noise_eps=0.0, noise_alpha=0.3):
        _lib.hw_begin(self._p, i, sims, deals, noise_eps, noise_alpha)

    def collect(self):
        return _lib.hw_collect(self._p, self.idx, self.val, self.heur)

    def apply(self, logits, values):
        _lib.hw_apply(self._p, np.ascontiguousarray(logits, np.float32), np.ascontiguousarray(values, np.float32))

    def finished(self):
        m = _lib.hw_finished(self._p, self._fin)
        return self._fin[:m].tolist()

    def result(self, i, with_q=False):
        visits = np.zeros(NA, np.float32)
        q = np.zeros(NA, np.float32) if with_q else None
        v = _lib.hw_result(self._p, i, visits, q.ctypes.data if with_q else None)
        return (visits, v, q) if with_q else (visits, v)

    def run(self, evaluator):
        """evaluator(idx, val, heur) -> logits, values for the positions the searches stopped at."""
        while True:
            m = self.collect()
            if m == 0:
                return
            self.apply(*evaluator(self.idx[:m], self.val[:m], self.heur[:m]))

    def __del__(self):
        if getattr(self, "_p", None):
            _lib.hw_free(self._p)
            self._p = None

    def copy_game(self, j, source, i):
        """Copy a game between inactive search slots, including game randomness."""
        if not (0 <= i < source.n and 0 <= j < self.n):
            raise IndexError("invalid game slot")
        _lib.hw_copy_game(self._p, j, source._p, i)

    def reset(self, i, deck0, deck1, first, seed):
        _lib.hw_reset(self._p, i, np.ascontiguousarray(deck0, np.uint8), np.ascontiguousarray(deck1, np.uint8), int(first), int(seed))

    def step(self, i, a):
        return _lib.hw_step(self._p, i, int(a))

    def legal(self, i):
        m = np.zeros(NA, np.uint8)
        _lib.hw_legal(self._p, i, m)
        return m

    def info(self, i):
        o = np.zeros(8, np.int32)
        _lib.hw_info(self._p, i, o)
        return dict(zip(["winner", "player", "kind", "card", "round", "bug", "check", "frames"], (int(x) for x in o)))


    def view(self, i):
        o = np.zeros(420, np.int32)
        _lib.hw_view(self._p, i, o)
        out = {"players": []}
        for p in (0, 1):
            q = o[200 * p:200 * p + 200]
            out["players"].append({
                "seeker": int(q[0]), "seeker_exhausted": int(q[1]), "shards": int(q[2]), "heat": int(q[3]), "actions": int(q[4]),
                "score": [int(x) for x in q[172:172 + min(int(q[5]), 4)]], "network": int(q[6]), "top": int(q[176]),
                "council": sorted(int(x) for x in q[64:64 + q[7]]), "archives": sorted(int(x) for x in q[100:100 + q[8]]),
                "scrap": sorted(int(x) for x in q[136:136 + q[9]]),
                "grid": [None if q[15 + 6 * k] < 0 else {"card": int(q[10 + 6 * k]), "forged": int(q[11 + 6 * k]), "exhausted": int(q[12 + 6 * k]),
                                                         "cache": int(q[13 + 6 * k]), "known": int(q[14 + 6 * k])} for k in range(9)]})
        out["delve"] = None if not o[400] else {"attacker": int(o[401]), "row": int(o[402]), "path": int(o[403])}
        out["engaged"] = int(o[405]) if o[404] else 0
        out["first"], out["actor"] = int(o[408]), int(o[409])
        return out

    def put(self, i, p, card, zone, slot=0, forged=0):
        """Puzzle setup. Secured moves an agent to the rival score area."""
        zones = ["council", "archives", "scrap", "top", "grid", "secured", "known_top", "known_archives"]
        r = _lib.hw_put(self._p, i, p, card, zones.index(zone), slot, forged)
        assert r >= 0, f"player {p} has no free copy of card {card}"

    def setv(self, i, p, **kw):
        for k, v in kw.items():
            _lib.hw_setv(self._p, i, p, ["shards", "heat", "actions", "seeker_exhausted", "acted", "seed"].index(k), int(v))

    def clear_hand(self, i, p):
        _lib.hw_clear_hand(self._p, i, p)


def heuristic_evaluator(idx, val, heur):
    """No network: every move equally likely, and a rough count of who is ahead."""
    return np.zeros((len(heur), NA), np.float32), heur


def fuzz(games, seed=1, decks=None, redeal=0):
    """Random games.  redeal=k: at one decision in k, what that player cannot see is dealt again."""
    decks = np.ascontiguousarray(np.concatenate(decks or DECKS), np.uint8)
    out = np.zeros(8 + NKINDS + NA + 4, np.int64)
    _lib.hw_fuzz(decks, len(decks) // 37, games, seed, redeal, out)
    return {"games": int(out[0]), "wins": [int(out[1]), int(out[2])], "draws": int(out[3]), "bugs": int(out[4]),
            "decisions_per_game": out[5] / max(out[0], 1), "rounds_per_game": out[6] / max(out[0], 1), "max_frames": int(out[7]),
            "kinds": {KINDS[k]: int(out[8 + k]) for k in range(NKINDS)}, "actions": out[8 + NKINDS:8 + NKINDS + NA].copy(),
            "debug": [int(x) for x in out[8 + NKINDS + NA:]]}
