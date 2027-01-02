// Browser build: one hand of 101 Okey, driven from JavaScript (template.html).  Built by build.py.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>
#define thread_local                     // one thread here
#include "../native.cpp"

static Pool* T = nullptr;
static int ib[2048];
static float fx[NX], val[16];
static int8_t sel[NK];
#define EXPORT extern "C" __attribute__((visibility("default")))

EXPORT int* w_ints() { return ib; }
EXPORT float* w_x() { return fx; }
EXPORT float* w_val() { return val; }
EXPORT int8_t* w_sel() { return sel; }
EXPORT void w_new(uint32_t seed, int rules) { if (!T) T = (Pool*)ok_new(1); T->g[0].deal(seed, rules); T->rng[0] = seed | 1; }
EXPORT int w_step(int a) { Game& g = T->g[0]; if (!g.legal(a)) return 0; g.step(a); return 1; }
EXPORT int w_only() { return T->g[0].only_action(); }
EXPORT void w_features() { features(T->g[0], fx); }
// ib[0..C): candidate actions; adds n worlds' results to val
EXPORT void w_clear() { for (float& v : val) v = 0; }
EXPORT void w_search(int C, int n, uint32_t seed) { int id = 0; ok_search(T, &id, ib, 1, C, n, seed, 2, val, nullptr); }

// Lay exactly the tiles counted in sel.  Returns points (or minus the number of pairs) if that is allowed, else 0.
// With look = 1 the opening threshold is ignored and nothing is played.
EXPORT int w_custom(int play, int look) {
    Game& g = T->g[0]; int p = g.cur, n = 0;
    if (g.over || g.phase != 1) return 0;
    for (int t = 0; t < NK; t++) { n += sel[t]; if (sel[t] > g.hand[p][t]) return 0; }
    if (n < 2 || n >= g.hn[p] || (g.must >= 0 && !sel[g.must])) return 0;
    Arr a;
    if (g.open[p] != 2 && n > 2) {
        int w[NT]; for (int t = 0; t < NT; t++) w[t] = 100000 + 16 * tnum(t);      // use every tile first, then put jokers high
        Game::solver().solve(sel, w, 100000, 16, sel[WILD], &a);
        if (a.tiles == n && (g.open[p] || look || a.points >= g.need_points(p))) {
            if (play) { if (g.open[p]) { g.a_lay = a; g.h_lay = true; g.step(A_LAY); } else { g.a_open = a; g.h_open = true; g.step(A_OPEN); } }
            return a.points;
        }
    }
    if (g.open[p] == 1) return 0;
    Game c = g; memcpy(c.hand[p], sel, NK); c.hn[p] = 99;
    int k = c.pair_up(p, g.must, a);
    if (a.tiles != n || (!g.open[p] && !look && k < g.need_pairs(p))) return 0;
    if (play) { if (g.open[p]) { g.a_lay = a; g.h_lay = true; g.step(A_LAY); } else { g.a_pairs = a; g.h_pairs = true; g.step(A_PAIRS); } }
    return -k;
}

static int put(int k, const Arr& a) {
    ib[k++] = (int)a.m.size();
    for (auto& m : a.m) { int v[] = {m.kind, m.c, m.lo, m.hi, m.mask, m.n, m.wild, (int)m.wpos}; for (int x : v) ib[k++] = x; }
    return k;
}
// Everything the page shows; `me` is the seat whose best arrangement is wanted.
EXPORT void w_state(int me) {
    Game& g = T->g[0]; g.refresh(me);
    int h[] = {g.cur, g.phase, g.must, g.okey, g.ind, g.stock_left(), g.over, g.winner, g.mult, g.need_points(me), g.need_pairs(me), g.bestpts[me],
               g.h_open ? g.a_open.points : 0, g.h_openk ? g.a_openk.points : 0, g.h_pairs ? (int)g.a_pairs.m.size() : 0, g.h_lay ? g.a_lay.tiles : 0, g.h_layk ? g.a_layk.tiles : 0, g.h_take};
    int k = 0; for (int x : h) ib[k++] = x;
    for (int p = 0; p < 4; p++) { int v[] = {g.hn[p], g.open[p], g.openval[p], g.score[p], g.pen[p]}; for (int x : v) ib[k++] = x; }
    for (int p = 0; p < 4; p++) for (int t = 0; t < NK; t++) ib[k++] = g.hand[p][t];
    for (int a = 0; a < NA; a++) ib[k++] = g.legal(a);
    for (int t = 0; t < NK; t++) ib[k++] = t == WILD || g.playable(t);
    k = put(k, g.best[me]);
    ib[k++] = (int)g.disc.size(); for (auto& d : g.disc) ib[k++] = d.t, ib[k++] = d.seat, ib[k++] = d.taken;
    Arr m; m.m = g.melds; put(k, m);
}
EXPORT void w_legal() { for (int a = 0; a < NA; a++) ib[a] = T->g[0].legal(a); }
