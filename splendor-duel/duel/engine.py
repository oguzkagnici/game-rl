"""ctypes wrapper around the C++ Splendor Duel engine (engine.cpp)."""
import ctypes
import os
import subprocess

import numpy as np

from .cards import CARDS, COLOURS, NC, NR, packed

NA, NLINE, NCELL, NTOK = 380, 145, 25, 7
A_LINE, A_PRIV, A_REPL, A_GOLD, A_RES, A_RESDECK, A_BUY, A_WILD, A_TAKE, A_STEAL, A_DISC, A_ROYAL = (
    0, 145, 170, 171, 196, 263, 266, 333, 338, 363, 369, 376)
PHASES = ("main", "reserve", "wild colour", "take token", "steal", "royal", "discard")
L_DECK, L_PYR, L_RES0, L_RES1, L_OWN0, L_OWN1 = range(6)

_dir = os.path.dirname(os.path.abspath(__file__))
_so = os.path.join(_dir, "libduel.so")
_src = os.path.join(_dir, "engine.cpp")


def build(force=False):
    if force or not os.path.exists(_so) or os.path.getmtime(_so) < os.path.getmtime(_src):
        subprocess.check_call(["g++", "-O3", "-march=native", "-fopenmp", "-shared", "-fPIC", "-o", _so, _src])


build()
_lib = ctypes.CDLL(_so)
_f32 = np.ctypeslib.ndpointer(np.float32, flags="C_CONTIGUOUS")
_i32 = np.ctypeslib.ndpointer(np.int32, flags="C_CONTIGUOUS")
_u8 = np.ctypeslib.ndpointer(np.uint8, flags="C_CONTIGUOUS")
_vp, _i, _f = ctypes.c_void_p, ctypes.c_int, ctypes.c_float
for name, res, args in [
    ("sd_sizes", None, [_i32]), ("sd_set_cards", None, [_i32]), ("sd_lines", None, [_i32]), ("sd_dump_size", _i, []),
    ("sd_new", _vp, [_i, ctypes.c_uint64]), ("sd_free", None, [_vp]),
    ("sd_set_params", None, [_vp, _f, _f]), ("sd_reset", None, [_vp, _i, _i]),
    ("sd_step", _i, [_vp, _i, _i]), ("sd_legal", _i, [_vp, _i, _u8]), ("sd_turn", _i, [_vp, _i]),
    ("sd_features", None, [_vp, _i, _f32]), ("sd_get", None, [_vp, _i, _i32]), ("sd_set", None, [_vp, _i, _i32]),
    ("sd_greedy", _i, [_vp, _i]), ("sd_begin", None, [_vp, _i, _i, _i, _f, _f, _i]),
    ("sd_collect", _i, [_vp, _f32]), ("sd_apply", None, [_vp, _f32, _f32]), ("sd_finished", _i, [_vp, _i32]),
    ("sd_result", _f, [_vp, _i, _f32, ctypes.c_void_p]),
]:
    fn = getattr(_lib, name)
    fn.restype, fn.argtypes = res, args

_lib.sd_set_cards(packed())
_sz = np.zeros(8, np.int32)
_lib.sd_sizes(_sz)
assert (_sz[0], _sz[2], _sz[4]) == (NA, NC, NLINE)
FEAT, MAXTURN = int(_sz[1]), int(_sz[3])
DUMP = _lib.sd_dump_size()
LINES = np.zeros((NLINE, 3), np.int32)
_lib.sd_lines(LINES)
_HEAD = ["turn", "phase", "winner", "nturn", "pts0", "pts1", "crowns0", "crowns1", "priv0", "priv1", "nres0", "nres1",
         "nroyal0", "nroyal1", "table_priv", "royals", "flags", "pcard", "take", "rng"]


def decode(a):
    d = {k: int(v) for k, v in zip(_HEAD, a[:20])}
    o = 20
    d["board"] = a[o:o + 25].copy(); o += 25             # 0 empty, else token type + 1
    d["bag"] = a[o:o + 7].copy(); o += 7
    d["tok"] = a[o:o + 14].reshape(2, 7).copy(); o += 14
    d["bonus"] = a[o:o + 10].reshape(2, 5).copy(); o += 10
    d["colpts"] = a[o:o + 10].reshape(2, 5).copy(); o += 10
    d["loc"] = a[o:o + NC].copy(); o += NC
    d["hid"] = a[o:o + NC].copy(); o += NC
    d["nd"] = a[o:o + 3].copy(); o += 3
    d["deck"] = a[o:o + 90].reshape(3, 30).copy()
    return d


class Pool:
    """`n` independent games, each with its own search, advanced in lock-step."""

    def __init__(self, n, seed=0, cpuct=1.5, fpu=0.25):
        self.n = n
        self._p = _lib.sd_new(n, seed)
        _lib.sd_set_params(self._p, cpuct, fpu)
        self.feats = np.zeros((n, FEAT), np.float32)
        self._fin = np.zeros(n, np.int32)

    def __del__(self):
        if getattr(self, "_p", None):
            _lib.sd_free(self._p)
            self._p = None

    def reset(self, i, first):
        _lib.sd_reset(self._p, i, int(first))

    def step(self, i, action):
        """-1 while the game continues, 0/1 for a winner, 2 for a draw (turn limit)."""
        return _lib.sd_step(self._p, i, int(action))

    def legal(self, i):
        mask = np.zeros(NA, np.uint8)
        _lib.sd_legal(self._p, i, mask)
        return mask

    def turn(self, i):
        return _lib.sd_turn(self._p, i)

    def features(self, i):
        f = np.zeros(FEAT, np.float32)
        _lib.sd_features(self._p, i, f)
        return f

    def raw(self, i):
        a = np.zeros(DUMP, np.int32)
        _lib.sd_get(self._p, i, a)
        return a

    def set_raw(self, i, a):
        _lib.sd_set(self._p, i, np.ascontiguousarray(a, np.int32))

    def state(self, i):
        return decode(self.raw(i))

    def greedy(self, i):
        return _lib.sd_greedy(self._p, i)

    def begin(self, i, sims, deals=1, noise_eps=0.0, noise_alpha=0.4, oracle=False):
        _lib.sd_begin(self._p, i, sims, deals, noise_eps, noise_alpha, int(oracle))

    def collect(self):
        return _lib.sd_collect(self._p, self.feats)

    def apply(self, logits, values):
        _lib.sd_apply(self._p, np.ascontiguousarray(logits, np.float32), np.ascontiguousarray(values, np.float32))

    def finished(self):
        m = _lib.sd_finished(self._p, self._fin)
        return self._fin[:m].tolist()

    def result(self, i, with_q=False):
        visits = np.zeros(NA, np.float32)
        q = np.zeros(NA, np.float32) if with_q else None
        v = _lib.sd_result(self._p, i, visits, q.ctypes.data if with_q else None)
        return (visits, v, q) if with_q else (visits, v)

    def run(self, evaluator):
        while True:
            m = self.collect()
            if m == 0:
                return
            self.apply(*evaluator(self.feats[:m]))


F_BOARD, F_PLAYER = 175, 24


def heuristic_evaluator(feats):
    """No learning: uniform priors; value from points, crowns, best colour, bonuses and tokens."""
    me, op = feats[:, F_BOARD:F_BOARD + F_PLAYER], feats[:, F_BOARD + F_PLAYER:F_BOARD + 2 * F_PLAYER]
    sc = lambda x: (3.0 * x[:, 12] + 2.0 * x[:, 13] + 1.5 * x[:, 14:19].max(1) + 0.5 * x[:, 7:12].sum(1)
                    + 0.1 * x[:, :7].sum(1) + 0.1 * x[:, 19])
    return np.zeros((len(feats), NA), np.float32), np.tanh(1.5 * (sc(me) - sc(op))).astype(np.float32)


def _symmetries():
    """The 8 symmetries of the board as permutations of the features and of the actions."""
    out = []
    line_of = {tuple(sorted(c for c in l if c >= 0)): i for i, l in enumerate(LINES)}
    for k in range(8):
        cell = np.zeros(25, np.int64)                 # cell[c] = where cell c goes
        for r in range(5):
            for c in range(5):
                rr, cc = (r, c) if k < 4 else (r, 4 - c)
                for _ in range(k % 4):
                    rr, cc = cc, 4 - rr
                cell[r * 5 + c] = rr * 5 + cc
        fp = np.arange(FEAT)                          # new_feat[fp] = feat
        fp[:175] = (cell[:, None] * 7 + np.arange(7)[None, :]).reshape(-1)
        ap = np.arange(NA)
        for i, l in enumerate(LINES):
            ap[i] = line_of[tuple(sorted(int(cell[c]) for c in l if c >= 0))]
        for base in (A_PRIV, A_GOLD, A_TAKE):
            ap[base:base + 25] = base + cell
        out.append((fp, ap))
    return out


SYMMETRIES = _symmetries()


def action_str(a):
    cell = lambda c: f"{'ABCDE'[c % 5]}{c // 5 + 1}"
    if a < A_PRIV:
        return "take " + " ".join(cell(c) for c in LINES[a] if c >= 0)
    if a < A_REPL:
        return f"privilege: take {cell(a - A_PRIV)}"
    if a == A_REPL:
        return "replenish"
    if a < A_RES:
        return f"gold at {cell(a - A_GOLD)}"
    if a < A_RESDECK:
        return f"reserve card {a - A_RES}"
    if a < A_BUY:
        return f"reserve top of deck {a - A_RESDECK + 1}"
    if a < A_WILD:
        return f"buy card {a - A_BUY}"
    if a < A_TAKE:
        return f"wild joins {COLOURS[a - A_WILD]}"
    if a < A_STEAL:
        return f"ability: take {cell(a - A_TAKE)}"
    if a < A_DISC:
        return f"steal {COLOURS[a - A_STEAL]}"
    if a < A_ROYAL:
        return f"discard {COLOURS[a - A_DISC]}"
    return f"royal {a - A_ROYAL}"
