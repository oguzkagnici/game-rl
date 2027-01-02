// C interface: many hands at once, features for the network, scripted bots, rule checks.
#include "game.h"
#ifdef _OPENMP
#include <omp.h>
#endif

constexpr int P = 23, Q = 7, G = 64, H = 24, NX = 52 * P + G + 52 * Q + H;

static void features(Game& g, float* x) {
    memset(x, 0, NX * sizeof(float));
    int p = g.cur;
    float* gl = x + 52 * P; float* q = gl + G; float* cg = q + 52 * Q;
    auto pl = [&](int t, int k) -> float& { return x[t * P + k]; };
    g.refresh(p);
    const Arr& b = g.best[p];
    int8_t seen[NK]; g.seen(seen);
    int8_t onmeld[NK]; memcpy(onmeld, seen, NK); onmeld[g.ind]--; for (auto& d : g.disc) if (!d.taken) onmeld[d.t]--;
    for (int t = 0; t < NT; t++) {
        int h = g.hand[p][t];
        pl(t, 0) = h >= 1; pl(t, 1) = h == 2; pl(t, 2) = b.used[t] * .5f;
        pl(t, 3) = g.playable(t); pl(t, 4) = (2 - h - seen[t]) * .5f; pl(t, 5) = onmeld[t] * .5f;
        pl(t, 13) = t == g.okey; pl(t, 14) = t == g.ind; pl(t, 15) = g.must == t;
    }
    int nd = (int)g.disc.size(), lastof[4] = {-1, -1, -1, -1};
    for (int i = 0; i < nd; i++) if (g.disc[i].t < NT) {
        int r = (g.disc[i].seat - p) & 3, t = g.disc[i].t;
        pl(t, 6 + r) += .5f; pl(t, 10) = std::max(pl(t, 10), 1.f / (nd - i));
        lastof[r] = t;
    }
    for (int r = 1; r < 4; r++) if (lastof[r] >= 0) pl(lastof[r], 15 + r) = 1;             // 16..18
    if (g.phase == 0 && nd && !g.disc.back().taken && g.disc.back().t < NT) pl(g.disc.back().t, 11) = 1;
    if (g.phase == 1 && !g.open[p]) {                                                   // what throwing each tile costs the melds
        int8_t h[NK]; memcpy(h, g.hand[p], NK);
        for (int t = 0; t < NT; t++) if (h[t] && b.used[t] == h[t]) { h[t]--; pl(t, 12) = (g.bestpts[p] - Game::best_points(h, h[WILD], nullptr)) / 30.f; h[t]++; }
    }
    {   // 19: what drawing each tile adds to the melds; 20, 21: after throwing each tile, the mean gain and the chance to reach the threshold with the next draw
        int8_t h[NK]; memcpy(h, g.hand[p], NK);
        int left[NT], all = 0, need = g.open[p] ? 1 << 20 : g.need_points(p), got[NT];
        for (int t = 0; t < NT; t++) all += left[t] = std::max(0, 2 - h[t] - seen[t]);
        static thread_local int8_t use[NT][NK]; Arr ar;
        for (int t = 0; t < NT; t++) { got[t] = 0; if (!left[t]) continue;
            h[t]++; got[t] = Game::best_points(h, h[WILD], &ar); h[t]--; memcpy(use[t], ar.used, NK);
            pl(t, 19) = (got[t] - g.bestpts[p]) / 30.f; }
        if (g.phase == 1 && g.open[p] != 2 && g.stock_left() && all) for (int t = 0; t < NT; t++) if (h[t]) {
            h[t]--; int base = b.used[t] <= h[t] ? g.bestpts[p] : Game::best_points(h, h[WILD], nullptr); float m = 0, r = 0;
            if (base < g.bestpts[p]) m = all * (base - g.bestpts[p]), r = all * (base >= need);               // breaking a meld: no look ahead
            else for (int d = 0; d < NT; d++) if (left[d] && d != t) {
                int v = got[d];                                                                              // the same unless that arrangement needs the tile thrown
                if (use[d][t] > h[t]) { h[d]++; v = Game::best_points(h, h[WILD], nullptr); h[d]--; }
                m += left[d] * (v - g.bestpts[p]); r += left[d] * (v >= need); }
            h[t]++; pl(t, 20) = m / all / 10.f; pl(t, 21) = r / all;
        }
        for (int t = 0; t < NT; t++) if (h[t]) pl(t, 22) = g.open[(p + 1) & 3] && g.playable(t);
    }
    int k = 0;
    auto put = [&](float v) { gl[k++] = v; };
    put(g.phase == 0); put(g.phase == 1); put(g.team()); put((g.rules & R_FIXED) != 0);
    put(g.stock_left() / 20.f); put(g.stock_left() < 4); put(g.stock_left() == 0);
    int J = g.hand[p][WILD]; put(J >= 1); put(J >= 2); put(seen[WILD] >= 1); put(seen[WILD] >= 2);
    put(g.hn[p] / 22.f);
    for (int r = 0; r < 4; r++) { int o = (p + r) & 3; put(g.open[o] == 1); put(g.open[o] == 2); put(g.openval[o] / 150.f * (g.open[o] == 2 ? 15 : 1)); if (r) { put(g.hn[o] / 22.f); put(g.open[o] ? 1.f / g.hn[o] : 0); } }
    int np = g.need_points(p), nq = g.need_pairs(p), pairs = J;
    for (int t = 0; t < NT; t++) pairs += g.hand[p][t] == 2;
    put(np / 150.f); put(nq / 10.f); put(g.bestpts[p] / 150.f); put((np - g.bestpts[p]) / 50.f); put(g.bestpts[p] >= np);
    put(b.tiles / 22.f); put(pairs / 10.f); put((nq - pairs) / 5.f); put(pairs >= nq);
    put(g.left_points(p) / 150.f); put((g.hn[p] - b.tiles) / 10.f);
    put(g.h_take); put(g.must >= 0); put(g.opened_now); put(g.fresh_table);
    put(p == 0); put(g.turns / 20.f);
    put(g.playable(WILD)); put(nd && g.disc.back().t == WILD); put((int)g.melds.size() / 10.f);
    put(g.h_open); put(g.h_openk); put(g.h_pairs); put(g.h_lay); put(g.h_layk);
    if (k > G) abort();
    // what only the value sees while training: the other hands and the coming tiles
    for (int r = 1; r < 4; r++) { int o = (p + r) & 3; g.refresh(o);
        for (int t = 0; t < NT; t++) q[t * Q + r - 1] = g.hand[o][t] * .5f;
        int po = g.hand[o][WILD]; for (int t = 0; t < NT; t++) po += g.hand[o][t] == 2;
        float* c = cg + (r - 1) * 6;
        c[0] = g.hand[o][WILD] * .5f; c[1] = g.bestpts[o] / 150.f; c[2] = (g.need_points(o) - g.bestpts[o]) / 50.f; c[3] = po / 10.f;
        c[4] = g.left_points(o) / 150.f; c[5] = (g.hn[o] - g.best[o].tiles) / 10.f; }
    for (int i = 0; i < 4 && g.sp + i < g.nstock; i++) { int t = g.stock[g.sp + i]; if (t < NT) q[t * Q + 3 + i] = 1; else cg[18 + i] = 1; }
}

// Scripted bots.  kind 0: random legal; 1: careless (arranges well, throws its highest loose tile without looking
// at the table); 2: careful (counts tiles, keeps what can still grow, never throws a playable tile if it can help it).
static int bot(Game& g, int kind, uint32_t& rng) {
    auto rnd = [&] { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; };
    int p = g.cur;
    if (kind == 0) { int l[NA], n = 0; for (int a = 0; a < NA; a++) if (g.legal(a)) l[n++] = a; return l[rnd() % n]; }
    if (g.phase == 0) return g.h_take ? A_TAKE : A_DRAW;
    if (g.h_open) return A_OPEN;
    if (g.h_pairs) return A_PAIRS;
    if (g.h_lay) return A_LAY;
    if (g.open[p]) for (int t = 0; t < NK; t++) if (g.legal(A_OFF + t) && !(t == WILD && g.hn[p] == 2)) return A_OFF + t;
    g.refresh(p);
    const Arr& b = g.best[p]; const int8_t* h = g.hand[p];
    int8_t seen[NK]; g.seen(seen);
    auto unseen = [&](int t) { return std::max(0, 2 - h[t] - seen[t]); };
    int pairs = h[WILD]; for (int t = 0; t < NT; t++) pairs += h[t] == 2;
    bool go_pairs = kind == 2 && !g.open[p] && pairs + 1 >= g.need_pairs(p) && g.bestpts[p] < 75;
    int ba = -1; double bs = -1e9;
    bool lazy = kind == 2 && !g.open[p] && !go_pairs;        // tiles inside melds score -10 at best: looked at only if no loose tile beats that
    for (int pass = 0; pass < (lazy ? 2 : 1); pass++) for (int t = 0; t < NT; t++) if (h[t]) {
        if (lazy && ((b.used[t] >= h[t]) != (pass == 1) || (pass && bs > -10))) continue;
        int n = tnum(t), c = tcol(t); double s;
        if (kind == 1) s = (b.used[t] >= h[t] && g.hn[p] > 1 ? -100 : 0) + n + (rnd() % 8) * .1;
        else if (g.open[p]) s = n * (g.open[p] == 2 ? 2 : 1) + (g.open[p] == 2 && h[t] == 2 ? -30 : 0);
        else {
            double keep = 0;
            if (go_pairs) keep = h[t] == 2 ? 60 : unseen(t) * 3;
            else {
                if (b.used[t] >= h[t]) { int8_t hh[NK]; memcpy(hh, h, NK); hh[t]--; keep += 20 + (g.bestpts[p] - Game::best_points(hh, hh[WILD], nullptr)); }
                auto at = [&](int k) { return k >= 1 && k <= 13 ? c * 13 + k - 1 : -1; };
                for (int lo = n - 2; lo <= n; lo++) { int miss = 0; double u = 1; bool bad = false;
                    for (int k = lo; k < lo + 3; k++) { int t2 = at(k); if (t2 < 0) { bad = true; break; } if (k != n && !h[t2]) miss++, u *= unseen(t2) * .5; }
                    if (!bad && miss == 1) keep += 6 * u * (lo * 3 + 3) / 21.; else if (!bad && miss == 2) keep += .7 * u; }
                int mates = 0; double u = 0;
                for (int c2 = 0; c2 < 4; c2++) if (c2 != c) { int t2 = c2 * 13 + n - 1; if (h[t2]) mates++; else u += unseen(t2) * .5; }
                if (mates == 1) keep += 5 * u / 2 * n / 7.; else if (mates == 0) keep += .4 * u;
                if (h[t] == 2) keep *= .5;
                keep += .25 * n;                                 // high tiles help reach 101
            }
            s = -keep;
            if (g.open[(p + 1) & 3] && !(g.team() && 0)) s += 0;
        }
        if (kind == 2 && g.hn[p] > 1 && g.playable(t)) s -= 101;
        if (s > bs) bs = s, ba = A_DISC + t;
    }
    if (h[WILD] && (ba < 0 || g.hn[p] == 1)) ba = A_DISC + WILD;
    return ba;
}

struct Pool { int n; std::vector<Game> g; std::vector<uint32_t> rng; };

// Look-ahead: reshuffle what the player to move cannot see, try each candidate action in the same n worlds and play
// them out with the scripted bot.  val[c] = mean points better than the table (or the other team); sd of the mean differences is left to the caller.
static void redeal(Game& g, std::mt19937& r, const float* bel) {
    int p = g.cur; std::vector<int8_t> pool;
    for (int q = 0; q < 4; q++) if (q != p) for (int t = 0; t < NK; t++) for (int k = 0; k < g.hand[q][t]; k++) pool.push_back((int8_t)t);
    for (int i = g.sp; i < g.nstock; i++) pool.push_back(g.stock[i]);
    for (int i = (int)pool.size() - 1; i > 0; i--) std::swap(pool[i], pool[r() % (i + 1)]);
    int k = 0;
    if (bel) {                                         // bel[t][0..2]: how likely the next seats hold tile t, [3]: the stock, beyond the room they have
        int room[4]; for (int s = 0; s < 3; s++) { int q = (p + 1 + s) & 3; room[s] = g.hn[q]; memset(g.hand[q], 0, NK); g.dirty[q] = true; }
        room[3] = g.nstock - g.sp; int8_t rest[20]; int nr = 0;
        for (int t : pool) {
            float w[4], sum = 0; for (int s = 0; s < 4; s++) sum += w[s] = room[s] * bel[t * 4 + s];
            float u = (r() >> 8) * (1.f / 16777216) * sum; int s = 0; while (s < 3 && (u >= w[s] || !room[s])) u -= w[s], s++;
            while (!room[s]) s = (s + 1) & 3;
            room[s]--; if (s < 3) g.hand[(p + 1 + s) & 3][t]++; else rest[nr++] = (int8_t)t;
        }
        for (int i = nr - 1; i > 0; i--) std::swap(rest[i], rest[r() % (i + 1)]);
        memcpy(g.stock + g.sp, rest, nr); return;
    }
    for (int q = 0; q < 4; q++) if (q != p) { memset(g.hand[q], 0, NK); for (int i = 0; i < g.hn[q]; i++) g.hand[q][pool[k++]]++; g.dirty[q] = true; }
    for (int i = g.sp; i < g.nstock; i++) g.stock[i] = pool[k++];
}
static float worth(const Game& g, int p) {
    const int* s = g.score;
    if (g.team()) return (s[(p + 1) & 3] + s[(p + 3) & 3] - s[p] - s[p ^ 2]) * .5f;
    return (s[0] + s[1] + s[2] + s[3] - s[p]) / 3.f - s[p];
}
extern "C" void ok_search(void* v, const int* ids, const int* cand, int k, int C, int n, uint32_t seed, int kind, float* val, const float* bel) {
    auto* p = (Pool*)v;
    #pragma omp parallel for schedule(dynamic, 1) collapse(2)
    for (int j = 0; j < k; j++) for (int w = 0; w < n; w++) {
        const Game& g0 = p->g[ids[j]]; int me = g0.cur;
        std::mt19937 r(seed * 1000003u + j * 7919u + w);
        Game g1 = g0; redeal(g1, r, bel ? bel + (size_t)j * NK * 4 : nullptr); uint32_t s0 = r() | 1;
        for (int c = 0; c < C; c++) { int a = cand[j * C + c]; if (a < 0) continue;
            Game g = g1; uint32_t rng = s0; g.step(a);
            while (!g.over) g.step(bot(g, kind, rng));
            float x = worth(g, me) / n;
            #pragma omp atomic
            val[j * C + c] += x; }
    }
}

static const char* check(const Game& g) {                // tiles are conserved and every meld is valid
    int cnt[NK] = {}; cnt[g.ind]++;
    for (int p = 0; p < 4; p++) { int n = 0; for (int t = 0; t < NK; t++) { if (g.hand[p][t] < 0) return "negative"; cnt[t] += g.hand[p][t]; n += g.hand[p][t]; } if (n != g.hn[p]) return "hand size"; }
    for (int i = g.sp; i < g.nstock; i++) cnt[g.stock[i]]++;
    int8_t s[NK]; g.seen(s); s[g.ind]--; for (int t = 0; t < NK; t++) cnt[t] += s[t];
    for (int t = 0; t < NK; t++) if (cnt[t] != 2) return "tile count";
    for (auto& m : g.melds) {
        if (m.kind == 0 && (m.hi - m.lo + 1 != m.n || m.n < 3 || m.lo < 1 || m.hi > 13 || __builtin_popcount(m.wpos) != m.wild)) return "run";
        if (m.kind == 1 && (__builtin_popcount(m.mask) + m.wild != m.n || m.n < 3 || m.n > 4)) return "set";
    }
    return nullptr;
}

extern "C" {
void ok_sizes(int* s) { int v[] = {NX, P, Q, G, H, NA, NK}; memcpy(s, v, sizeof v); }
void* ok_new(int n) { auto* p = new Pool; p->n = n; p->g.resize(n); p->rng.assign(n, 1); return p; }
void ok_free(void* p) { delete (Pool*)p; }
void ok_deal(void* v, int i, uint32_t seed, int rules) { auto* p = (Pool*)v; p->g[i].deal(seed, rules); p->rng[i] = seed * 2654435761u | 1; }
// Step games ids[0..k) with actions (negative: no step), then play forced moves.  out: cur, over, winner, mult, turns | score[4] | pen[4] | open[4]
void ok_step(void* v, const int* ids, const int* act, int k, int* out) {
    auto* p = (Pool*)v;
    #pragma omp parallel for schedule(dynamic, 16)
    for (int j = 0; j < k; j++) {
        Game& g = p->g[ids[j]];
        if (act[j] >= 0) { if (!g.legal(act[j])) { fprintf(stderr, "illegal %d\n", act[j]); abort(); } g.step(act[j]); }
        while (!g.over) { int a = g.only_action(); if (a < 0) break; g.step(a); }
        int* o = out + 17 * j;
        o[0] = g.cur; o[1] = g.over; o[2] = g.winner; o[3] = g.mult; o[4] = g.turns;
        for (int s = 0; s < 4; s++) o[5 + s] = g.score[s], o[9 + s] = g.pen[s], o[13 + s] = g.open[s];
    }
}
void ok_obs(void* v, const int* ids, int k, float* x, uint8_t* legal) {
    auto* p = (Pool*)v;
    #pragma omp parallel for schedule(dynamic, 16)
    for (int j = 0; j < k; j++) { Game& g = p->g[ids[j]]; features(g, x + (size_t)NX * j); for (int a = 0; a < NA; a++) legal[(size_t)NA * j + a] = g.legal(a); }
}
void ok_bot(void* v, const int* ids, int k, int kind, int* act) {
    auto* p = (Pool*)v;
    #pragma omp parallel for schedule(dynamic, 16)
    for (int j = 0; j < k; j++) act[j] = bot(p->g[ids[j]], kind, p->rng[ids[j]]);
}
int ok_fuzz(int games, uint32_t seed, int kind, char* msg) {
    uint32_t r = seed * 7919 + 1; static float x[NX];
    for (int i = 0; i < games; i++) {
        Game g; g.deal(seed + i, i % 8);
        for (int n = 0; !g.over; n++) {
            const char* e = check(g); if (!e && n > 600) e = "endless";
            if (!e) { bool any = false; for (int a = 0; a < NA; a++) any |= g.legal(a); if (!any) e = "no move"; }
            if (e) { snprintf(msg, 200, "seed %u: %s", seed + i, e); return 1; }
            if (n % 7 == 0) features(g, x);
            int k = kind == 3 ? ((r >> 7) % 3) : kind; int a = bot(g, k, r);
            if (!g.legal(a)) { snprintf(msg, 200, "seed %u: bot %d plays illegal %d", seed + i, k, a); return 1; }
            g.step(a);
        }
        const char* e = check(g); if (e) { snprintf(msg, 200, "seed %u end: %s", seed + i, e); return 1; }
    }
    return 0;
}
int ok_solve(const int8_t* hand, int jokers, int8_t* used, int* melds) {     // for tests: points, and the melds as 8 numbers each
    Arr a; int p = Game::best_points(hand, jokers, &a); memcpy(used, a.used, NK); int k = 0;
    for (auto& m : a.m) { int v[] = {m.kind, m.c, m.lo, m.hi, m.mask, m.n, m.wild, (int)m.wpos}; memcpy(melds + 8 * k++, v, sizeof v); }
    melds[8 * k] = -1; return p;
}
void ok_view(void* v, int i, int8_t* hand, int* info) {   // for tests and the page
    Game& g = ((Pool*)v)->g[i]; memcpy(hand, g.hand, sizeof g.hand);
    int q[] = {g.cur, g.phase, g.must, g.okey, g.ind, g.stock_left(), g.h_take, g.need_points(g.cur), g.need_pairs(g.cur), (int)g.melds.size(), g.disc.empty() ? -1 : g.disc.back().t}; memcpy(info, q, sizeof q);
}
// Put a position together for tests.
void ok_set(void* v, int i, const int8_t* hand, const int* open, int cur, int phase) {
    Game& g = ((Pool*)v)->g[i]; memcpy(g.hand, hand, sizeof g.hand);
    for (int p = 0; p < 4; p++) { g.hn[p] = 0; for (int t = 0; t < NK; t++) g.hn[p] += hand[NK * p + t]; g.open[p] = open[p]; g.openval[p] = open[4 + p]; g.dirty[p] = true; }
    g.cur = cur; g.phase = phase; g.must = -1; g.fresh_table = !(open[0] || open[1] || open[2] || open[3]); g.prepare();
}
int ok_play(void* v, int i, int a) { Game& g = ((Pool*)v)->g[i]; if (!g.legal(a)) return 0; g.step(a); return 1; }
void ok_scores(void* v, int i, int* s) { Game& g = ((Pool*)v)->g[i]; for (int p = 0; p < 4; p++) s[p] = g.score[p]; s[4] = g.over; s[5] = g.winner; s[6] = g.mult; }
}
