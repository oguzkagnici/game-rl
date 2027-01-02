"""ctypes wrapper around the C++ 101 Okey engine (solver.h, game.h, native.cpp)."""
import ctypes
import os
import subprocess

import numpy as np

_dir = os.path.dirname(os.path.abspath(__file__))
_so = os.path.join(_dir, "libokey.so")
_srcs = [os.path.join(_dir, f) for f in ("native.cpp", "game.h", "solver.h")]


def build(force=False):
    if force or not os.path.exists(_so) or os.path.getmtime(_so) < max(os.path.getmtime(f) for f in _srcs):
        tmp = _so + f".{os.getpid()}.tmp"
        subprocess.check_call(["g++", "-O3", "-march=native", "-fopenmp", "-shared", "-fPIC", "-o", tmp, _srcs[0]])
        os.replace(tmp, _so)


build()
_lib = ctypes.CDLL(_so)
_a = lambda t: np.ctypeslib.ndpointer(t, flags="C_CONTIGUOUS")
_i32, _u8, _i8, _f32 = _a(np.int32), _a(np.uint8), _a(np.int8), _a(np.float32)
_vp, _i, _u = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint
for name, res, args in [
    ("ok_sizes", None, [_i32]), ("ok_new", _vp, [_i]), ("ok_free", None, [_vp]), ("ok_deal", None, [_vp, _i, _u, _i]),
    ("ok_step", None, [_vp, _i32, _i32, _i, _i32]), ("ok_obs", None, [_vp, _i32, _i, _f32, _u8]),
    ("ok_bot", None, [_vp, _i32, _i, _i, _i32]), ("ok_fuzz", _i, [_i, _u, _i, ctypes.c_char_p]),
    ("ok_solve", _i, [_i8, _i, _i8, _i32]), ("ok_view", None, [_vp, _i, _i8, _i32]),
    ("ok_set", None, [_vp, _i, _i8, _i32, _i, _i]), ("ok_play", _i, [_vp, _i, _i]),
    ("ok_search", None, [_vp, _i32, _i32, _i, _i, _i, _u, _i, _f32, _vp]), ("ok_scores", None, [_vp, _i, _i32]),
]:
    fn = getattr(_lib, name)
    fn.restype, fn.argtypes = res, args
_s = np.zeros(8, np.int32)
_lib.ok_sizes(_s)
NX, P, Q, G, H, NA, NK = (int(x) for x in _s[:7])
WILD = 52
A_DRAW, A_TAKE, A_OPEN, A_OPEN_KEEP, A_PAIRS, A_LAY, A_LAY_KEEP, A_OFF = range(8)
A_DISC = A_OFF + NK
TEAM, FIXED, DEAD0 = 1, 2, 4
RANDOM, CARELESS, CAREFUL = 0, 1, 2


def utility(score, team):
    """Points better than the table, per seat: lower scores are better; partners share theirs.  Sums to zero."""
    s = score.astype(np.float32)
    solo = (s.sum(1, keepdims=True) - s) / 3 - s
    pair = s[:, [0, 1]] + s[:, [2, 3]]
    duo = np.stack([pair[:, 1] - pair[:, 0], pair[:, 0] - pair[:, 1]] * 2, 1) / 2
    return np.where(np.asarray(team)[:, None], duo, solo)


class Pool:
    """`n` independent hands."""

    def __init__(self, n):
        self.n, self._p = n, _lib.ok_new(n)

    def __del__(self):
        _lib.ok_free(self._p)

    def deal(self, i, seed, rules=0):
        _lib.ok_deal(self._p, i, int(seed) & 0xFFFFFFFF, rules)

    def step(self, ids, act):
        """Play, then play on while there is only one legal action.  Rows: cur, over, winner, mult, turns, score*4, pen*4, open*4."""
        out = np.zeros((len(ids), 17), np.int32)
        _lib.ok_step(self._p, np.ascontiguousarray(ids, np.int32), np.ascontiguousarray(act, np.int32), len(ids), out)
        return out

    def obs(self, ids):
        x, l = np.empty((len(ids), NX), np.float32), np.empty((len(ids), NA), np.uint8)
        _lib.ok_obs(self._p, np.ascontiguousarray(ids, np.int32), len(ids), x, l)
        return x, l

    def bot(self, ids, kind):
        a = np.zeros(len(ids), np.int32)
        _lib.ok_bot(self._p, np.ascontiguousarray(ids, np.int32), len(ids), kind, a)
        return a

    def search(self, ids, cand, n, seed=0, kind=2, belief=None):
        """Mean result of each candidate action (-1: none) over n reshuffles of the unseen tiles, played out by a scripted bot."""
        val = np.zeros(cand.shape, np.float32)
        b = None if belief is None else np.ascontiguousarray(belief, np.float32)     # [k, NK, 4]: where unseen tiles are
        _lib.ok_search(self._p, np.ascontiguousarray(ids, np.int32), np.ascontiguousarray(cand, np.int32), len(ids), cand.shape[1], n, seed, kind, val, None if b is None else b.ctypes.data)
        val[cand < 0] = -1e9
        return val

    def view(self, i):
        h, v = np.zeros((4, NK), np.int8), np.zeros(11, np.int32)
        _lib.ok_view(self._p, i, h, v)
        return h, dict(zip("cur phase must okey ind stock take need_points need_pairs melds top".split(), v.tolist()))

    def set(self, i, hands, open_=(0,) * 8, cur=0, phase=1):
        _lib.ok_set(self._p, i, np.ascontiguousarray(hands, np.int8), np.array(open_, np.int32), cur, phase)

    def play(self, i, a):
        return bool(_lib.ok_play(self._p, i, a))

    def scores(self, i):
        s = np.zeros(8, np.int32)
        _lib.ok_scores(self._p, i, s)
        return s[:4].tolist(), bool(s[4]), int(s[5]), int(s[6])


def solve(hand, jokers=0):
    used, m = np.zeros(NK, np.int8), np.zeros(8 * 30, np.int32)
    p = _lib.ok_solve(np.ascontiguousarray(hand, np.int8), jokers, used, m)
    out = []
    for r in m.reshape(-1, 8):
        if r[0] < 0:
            break
        out.append(r.tolist())
    return p, used, out


def fuzz(games, seed=1, kind=3):
    msg = ctypes.create_string_buffer(256)
    return None if not _lib.ok_fuzz(games, seed, kind, msg) else msg.value.decode()
