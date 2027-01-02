// 101 Okey: one hand (deal) for four seats, alone (tekli) or in two teams (eşli, seats 0+2 against 1+3).
#pragma once
#include <random>
#include "solver.h"

enum { A_DRAW, A_TAKE, A_OPEN, A_OPEN_KEEP, A_PAIRS, A_LAY, A_LAY_KEEP, A_OFF, A_DISC = A_OFF + NK, NA = A_DISC + NK };
enum { R_TEAM = 1, R_FIXED = 2, R_DEAD0 = 4 };   // rules: teams; threshold does not rise; a dead hand scores nothing

struct Game {
    int8_t hand[4][NK]; int hn[4];
    int open[4], openval[4];             // 0 no, 1 points, 2 pairs; value opened with (points or number of pairs)
    int8_t stock[20]; int sp, nstock;
    struct Disc { int8_t t, seat, taken; };
    std::vector<Disc> disc;
    std::vector<Meld> melds;
    int ind, okey, cur, phase, must, rules, winner, mult, turns;     // phase 0 draw or take, 1 play; must = taken tile still to be used
    bool opened_now, fresh_table, over;
    int score[4], pen[4];                // score of the hand so far (penalties included); penalties alone
    Arr a_open, a_openk, a_pairs, a_lay, a_layk; bool h_open, h_openk, h_pairs, h_lay, h_layk, h_take;
    Arr best[4]; int bestpts[4]; bool dirty[4];

    void deal(uint32_t seed, int rules_) {
        std::mt19937 g(seed);
        rules = rules_;
        ind = g() % NT;
        okey = tcol(ind) * 13 + tnum(ind) % 13;
        std::vector<int8_t> d;
        for (int t = 0; t < NT; t++) for (int k = 0; k < (t == ind ? 1 : 2); k++) d.push_back((int8_t)t);   // the okey's own two are the false jokers
        d.push_back(WILD); d.push_back(WILD);
        for (int i = (int)d.size() - 1; i > 0; i--) std::swap(d[i], d[g() % (i + 1)]);
        memset(hand, 0, sizeof hand);
        int k = 0;
        for (int p = 0; p < 4; p++) { hn[p] = p ? 21 : 22; for (int i = 0; i < hn[p]; i++) hand[p][d[k++]]++; }
        nstock = 0; while (k < (int)d.size()) stock[nstock++] = d[k++];
        sp = 0; disc.clear(); melds.clear();
        for (int p = 0; p < 4; p++) open[p] = openval[p] = score[p] = pen[p] = 0, dirty[p] = true;
        cur = 0; phase = 1; must = -1; winner = -1; mult = 1; turns = 0; opened_now = false; fresh_table = true; over = false;
        prepare();
    }
    int stock_left() const { return nstock - sp; }
    bool team() const { return rules & R_TEAM; }
    int need_points(int p) const {
        if (rules & R_FIXED) return 101;
        if (team() && open[p ^ 2] == 1) return 101;
        int m = 100;
        for (int q = 0; q < 4; q++) if (open[q] == 1 && q != p) m = std::max(m, openval[q]);
        return m + 1;
    }
    int need_pairs(int p) const {
        if (rules & R_FIXED) return 5;
        if (team() && open[p ^ 2] == 2) return 5;
        int m = 4;
        for (int q = 0; q < 4; q++) if (open[q] == 2 && q != p) m = std::max(m, openval[q]);
        return m + 1;
    }
    static bool fits(const Meld& m, int t) {
        if (m.kind == 2) return false;
        if (t == WILD) return m.kind == 1 ? m.n < 4 : m.n < 13;
        if (m.kind == 1) return m.n < 4 && tnum(t) == m.lo && !(m.mask >> tcol(t) & 1);
        return tcol(t) == m.c && (tnum(t) == m.lo - 1 || tnum(t) == m.hi + 1);
    }
    bool playable(int t) const { for (auto& m : melds) if (fits(m, t)) return true; return false; }

    static Solver& solver() { static thread_local Solver s; return s; }
    static const int* plain_w() { static int w[NT]; static bool ok = [] { for (int t = 0; t < NT; t++) w[t] = tnum(t) * 16 + 1; return true; }(); (void)ok; return w; }
    static int best_points(const int8_t* h, int jokers, Arr* a) { Arr tmp; Arr* o = a ? a : &tmp; solver().solve(h, plain_w(), 1600, 16, jokers, o); return o->points; }
    void refresh(int p) { if (dirty[p]) bestpts[p] = best_points(hand[p], hand[p][WILD], &best[p]), dirty[p] = false; }

    // Keep at least one tile back for the discard.
    bool trim(Arr& a, int n) {
        if (a.tiles < n) return !a.m.empty();
        int bi = -1, bv = 99, bt = 0;
        for (int i = 0; i < (int)a.m.size(); i++) {
            Meld& m = a.m[i];
            if (m.kind == 2 || m.n < 4) continue;
            if (m.kind == 0) for (int e = 0; e < 2; e++) { int k = e ? m.hi : m.lo; if (k < bv) bv = k, bi = i, bt = e; }
            else if (m.lo < bv) bv = m.lo, bi = i;
        }
        if (bi >= 0) {
            Meld m = a.m[bi]; a.count(m, -1);
            if (m.kind == 0) { int k = bt ? m.hi-- : m.lo++; if (m.wpos >> k & 1) m.wpos &= ~(1u << k), m.wild--; }
            else if (m.wild) m.wild--;
            else m.mask &= m.mask - 1;
            m.n--; a.m[bi] = m; a.count(m, 1);
        } else {
            for (int i = 0; i < (int)a.m.size(); i++) { int v = a.m[i].kind == 2 ? a.m[i].lo * 2 : a.m[i].points(); if (bi < 0 || v < bv) bv = v, bi = i; }
            if (bi < 0) return false;
            a.count(a.m[bi], -1); a.m.erase(a.m.begin() + bi);
        }
        return !a.m.empty();
    }
    // Arrangement for opening (table = false) or for laying more melds (tiles the table takes anyway count little).
    bool arrange(int p, int keep, bool table, int must_, Arr& a, int need = 0) {
        int w[NT]; memcpy(w, plain_w(), sizeof w);
        if (table) for (int t = 0; t < NT; t++) if (hand[p][t] && playable(t)) w[t] = 1;
        for (int pass = 0; pass < 2; pass++) {
            if (pass) { if (must_ < 0) return false; w[must_] += 100000; }
            solver().solve(hand[p], w, 1600, 16, hand[p][WILD] - keep, &a);
            if (a.points < need || a.m.empty() || !trim(a, hn[p])) return false;
            if (must_ < 0 || a.used[must_]) return true;
        }
        return false;
    }
    int pair_up(int p, int must_, Arr& a) {          // all pairs; jokers pair with the highest single tiles
        a.clear();
        int J = hand[p][WILD];
        for (int t = 0; t < NT; t++) if (hand[p][t] == 2) a.add(Meld{2, (uint8_t)tcol(t), (uint8_t)tnum(t), (uint8_t)tnum(t), 0, 2, 0, 0});
        if (J && must_ >= 0 && hand[p][must_] == 1) J--, a.add(Meld{2, (uint8_t)tcol(must_), (uint8_t)tnum(must_), (uint8_t)tnum(must_), 0, 2, 1, 0});
        for (int n = 13; n >= 1 && J; n--) for (int c = 0; c < 4 && J; c++) {
            int t = c * 13 + n - 1;
            if (hand[p][t] == 1 && !a.used[t]) J--, a.add(Meld{2, (uint8_t)c, (uint8_t)n, (uint8_t)n, 0, 2, 1, 0});
        }
        if (J == 2) a.add(Meld{2, 4, 0, 0, 0, 2, 2, 0});
        if (a.tiles >= hn[p]) {                      // keep a tile back; not the one that must be used
            int b = -1;
            for (int i = 0; i < (int)a.m.size(); i++) if (!(must_ >= 0 && a.m[i].c * 13 + a.m[i].lo - 1 == must_) && (b < 0 || a.m[i].lo < a.m[b].lo)) b = i;
            if (b < 0) return 0;
            a.count(a.m[b], -1); a.m.erase(a.m.begin() + b);
        }
        return (int)a.m.size();
    }

    bool can_take(int t) {
        int p = cur; bool ok = false;
        if (open[p] && playable(t)) return hn[p] >= 1;
        hand[p][t]++; hn[p]++;
        Arr a;
        if (open[p] == 0) ok = (arrange(p, 0, false, t, a, need_points(p)) && a.points >= need_points(p)) || (pair_up(p, t, a) >= need_pairs(p) && a.used[t]);
        else if (open[p] == 1) ok = arrange(p, 0, true, t, a);
        else ok = pair_up(p, t, a) > 0 && a.used[t];
        hand[p][t]--; hn[p]--;
        return ok;
    }
    void prepare() {                                   // what the player to move may do
        h_open = h_openk = h_pairs = h_lay = h_layk = h_take = false;
        if (over) return;
        int p = cur;
        if (phase == 0) { h_take = !disc.empty() && !disc.back().taken && disc.back().t != WILD && can_take(disc.back().t); return; }
        bool J = hand[p][WILD] > 0;
        if (open[p] == 0) {
            int np = need_points(p);
            refresh(p);                                       // cached; too few points means no opening
            if (bestpts[p] >= np) h_open = arrange(p, 0, false, must, a_open) && a_open.points >= np;
            if (J && bestpts[p] >= np) h_openk = arrange(p, 1, false, must, a_openk) && a_openk.points >= np;
            h_pairs = pair_up(p, must, a_pairs) >= need_pairs(p) && (must < 0 || a_pairs.used[must]);
        } else if (open[p] == 1) {
            h_lay = arrange(p, 0, true, must, a_lay);
            if (J) h_layk = arrange(p, 1, true, must, a_layk);
        } else h_lay = pair_up(p, must, a_lay) > 0 && (must < 0 || a_lay.used[must]);
    }
    bool legal(int a) const {
        if (over) return false;
        int p = cur;
        if (phase == 0) return a == A_DRAW || (a == A_TAKE && h_take);
        if (a == A_OPEN) return h_open;
        if (a == A_OPEN_KEEP) return h_openk;
        if (a == A_PAIRS) return h_pairs;
        if (a == A_LAY) return h_lay;
        if (a == A_LAY_KEEP) return h_layk;
        if (a >= A_DISC) return a < NA && must < 0 && hand[p][a - A_DISC] > 0;
        if (a >= A_OFF) { int t = a - A_OFF; return open[p] && hn[p] > 1 && hand[p][t] > 0 && (must < 0 || must == t) && playable(t); }
        return false;
    }
    void lay(const Arr& a) {
        int p = cur;
        for (auto& m : a.m) melds.push_back(m);
        for (int t = 0; t < NK; t++) hand[p][t] -= a.used[t];
        hn[p] -= a.tiles; dirty[p] = true;
        if (must >= 0 && a.used[must]) must = -1;
    }
    void lay_off(int t) {
        int p = cur, bi = -1, bs = -1;
        for (int i = 0; i < (int)melds.size(); i++) if (fits(melds[i], t)) {
            const Meld& m = melds[i]; int s;
            if (t == WILD) s = m.kind == 1 ? 50 : 20 - m.n;
            else if (m.kind == 1) s = 50;
            else {                                                       // a run is better when the next tile is in hand too
                int nx = tnum(t) == m.hi + 1 ? tnum(t) + 1 : tnum(t) - 1;
                s = nx >= 1 && nx <= 13 && hand[p][m.c * 13 + nx - 1] ? 80 : 20;
            }
            if (s > bs) bs = s, bi = i;
        }
        Meld& m = melds[bi];
        if (m.kind == 1) { if (t == WILD) m.wild++; else m.mask |= 1 << tcol(t); }
        else {
            int k = t == WILD ? (m.hi < 13 ? m.hi + 1 : m.lo - 1) : tnum(t);
            if (k > m.hi) m.hi = (uint8_t)k; else m.lo = (uint8_t)k;
            if (t == WILD) m.wild++, m.wpos |= 1u << k;
        }
        m.n++; hand[p][t]--; hn[p]--; dirty[p] = true;
        if (must == t) must = -1;
    }
    int left_points(int p) const { int s = 0; for (int t = 0; t < NT; t++) s += hand[p][t] * tnum(t); return s; }
    void finish(int w, int m) {                        // w < 0: the stock ran out
        over = true; winner = w; mult = m;
        bool any = open[0] || open[1] || open[2] || open[3];
        for (int p = 0; p < 4; p++) {
            if (p == w) { score[p] -= 101 * m; continue; }
            if (w < 0 && (!any || (rules & R_DEAD0))) { if (rules & R_DEAD0) score[p] += 101 * hand[p][WILD]; continue; }
            if (w >= 0 && team() && p == (w ^ 2)) continue;
            if (!open[p]) score[p] += 202 * m;
            else score[p] += left_points(p) * m * (open[p] == 2 ? 2 : 1) + 101 * hand[p][WILD];
        }
    }
    void step(int a) {
        int p = cur;
        if (phase == 0) {
            if (a == A_TAKE) { disc.back().taken = 1; must = disc.back().t; hand[p][must]++; }
            else {
                if (sp == nstock) { finish(-1, 1); prepare(); return; }
                hand[p][stock[sp++]]++;
            }
            hn[p]++; dirty[p] = true; phase = 1; prepare(); return;
        }
        if (a == A_OPEN || a == A_OPEN_KEEP) {
            const Arr& x = a == A_OPEN ? a_open : a_openk;
            open[p] = 1; openval[p] = x.points; opened_now = true; lay(x);
        } else if (a == A_PAIRS) {
            open[p] = 2; openval[p] = (int)a_pairs.m.size(); opened_now = true; lay(a_pairs);
            if (open[0] == 2 && open[1] == 2 && open[2] == 2 && open[3] == 2) { over = true; prepare(); return; }   // all on pairs: void
        } else if (a == A_LAY) lay(a_lay);
        else if (a == A_LAY_KEEP) lay(a_layk);
        else if (a < A_DISC) lay_off(a - A_OFF);
        else {
            int t = a - A_DISC;
            bool pl = t == WILD || playable(t);
            hand[p][t]--; hn[p]--; dirty[p] = true;
            disc.push_back({(int8_t)t, (int8_t)p, 0});
            turns++;
            if (hn[p] == 0) {
                bool blitz = opened_now && fresh_table;
                finish(p, (blitz || open[p] == 2 ? 2 : 1) * (t == WILD ? 2 : 1)); prepare(); return;
            }
            if (pl) score[p] += 101, pen[p] += 101;
            fresh_table = !(open[0] || open[1] || open[2] || open[3]);
            opened_now = false; cur = (p + 1) & 3; phase = 0;
        }
        prepare();
    }
    void seen(int8_t* s) const {                       // copies of each tile on the table or thrown away, indicator included
        memset(s, 0, NK);
        s[ind]++;
        for (auto& d : disc) if (!d.taken) s[d.t]++;
        for (auto& m : melds) {
            s[WILD] += m.wild;
            if (m.kind == 0) { for (int k = m.lo; k <= m.hi; k++) if (!(m.wpos >> k & 1)) s[m.c * 13 + k - 1]++; }
            else if (m.kind == 1) { for (int c = 0; c < 4; c++) if (m.mask >> c & 1) s[c * 13 + m.lo - 1]++; }
            else if (m.c < 4) s[m.c * 13 + m.lo - 1] += 2 - m.wild;
        }
    }
    int only_action() const {                          // the single legal action, or -1
        int k = -1;
        for (int a = 0; a < NA; a++) if (legal(a)) { if (k >= 0) return -1; k = a; }
        return k;
    }
};
