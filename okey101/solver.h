// Best way to arrange a hand into runs and sets (jokers included): an exact dynamic programme over the
// numbers 1..13.  State: for each colour the lengths (capped at 3) of up to two open runs, and jokers left.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <vector>

constexpr int NT = 52, WILD = 52, NK = 53;            // 4 colours x 13 numbers, then the joker (real okey)
inline int tcol(int t) { return t / 13; }
inline int tnum(int t) { return t % 13 + 1; }

struct Meld {
    uint8_t kind;        // 0 run, 1 set, 2 pair
    uint8_t c, lo, hi;   // run: colour and ends; set: lo = hi = number; pair: colour and number (c = 4: two jokers)
    uint8_t mask;        // set: colours really there
    uint8_t n, wild;     // tiles, jokers among them
    uint32_t wpos;       // run: bit k set when number k is a joker
    int points() const { return kind == 0 ? (lo + hi) * n / 2 : kind == 1 ? lo * n : 0; }
};

struct Arr {             // an arrangement
    std::vector<Meld> m;
    int8_t used[NK];
    int points = 0, tiles = 0;
    void clear() { m.clear(); memset(used, 0, sizeof used); points = tiles = 0; }
    void add(const Meld& x) { m.push_back(x); count(x, 1); }
    void count(const Meld& x, int s) {
        points += s * x.points(); tiles += s * x.n; used[WILD] += s * x.wild;
        if (x.kind == 0) { for (int k = x.lo; k <= x.hi; k++) if (!(x.wpos >> k & 1)) used[x.c * 13 + k - 1] += s; }
        else if (x.kind == 1) { for (int c = 0; c < 4; c++) if (x.mask >> c & 1) used[c * 13 + x.lo - 1] += s; }
        else if (x.c < 4) used[x.c * 13 + x.lo - 1] += s * (2 - x.wild);
    }
};

struct Solver {
    struct Node { int val, parent; uint16_t lens, choice; uint8_t J, s1, s2; };   // s = mask | jokers << 4, 0 = none
    std::vector<Node> nodes;
    std::vector<uint32_t> stamp; std::vector<int> slot; uint32_t now = 0;
    int id4[16];                                     // (a, b) with a >= b -> 0..9
    Solver() : stamp(30000, 0), slot(30000, 0) {
        int k = 0;
        for (int a = 0; a < 4; a++) for (int b = 0; b <= a; b++) id4[a * 4 + b] = k++;
    }
    int key(uint16_t lens, int J) const {
        return (((id4[lens & 15] * 10 + id4[lens >> 4 & 15]) * 10 + id4[lens >> 8 & 15]) * 10 + id4[lens >> 12 & 15]) * 3 + J;
    }
    // weights: value of using a natural tile; a joker standing for number n is worth jw + jn * n
    int solve(const int8_t* hand, const int* w, int jw, int jn, int jokers, Arr* out) {
        nodes.clear();
        nodes.push_back({0, -1, 0, 0, (uint8_t)jokers, 0, 0});
        int from = 0, to = 1;
        for (int n = 1; n <= 13; n++) {
            now++;
            int cn[4], cw[4];
            for (int c = 0; c < 4; c++) cn[c] = hand[c * 13 + n - 1], cw[c] = w[c * 13 + n - 1];
            int end = (int)nodes.size();
            for (int i = from; i < to; i++) { Node s = nodes[i]; colour(hand, n, 0, cn, cw, s, i, 0, 0, s.val, s.J, jw + jn * n); }
            from = end; to = (int)nodes.size();
        }
        int best = -1, bv = -1;
        for (int i = from; i < to; i++) {
            bool ok = true;
            for (int c = 0; c < 4; c++) { int l = nodes[i].lens >> (4 * c) & 15; ok &= ((l >> 2) == 0 || (l >> 2) == 3) && ((l & 3) == 0 || (l & 3) == 3); }
            if (ok && nodes[i].val > bv) bv = nodes[i].val, best = i;
        }
        if (out) rebuild(best, out);
        return bv;
    }

private:
    bool viable(const int8_t* hand, int c, int n, int len, int J) const {     // can a short run still reach 3 tiles?
        int need = 3 - len;
        if (need <= 0) return true;
        if (n + need > 13) return false;
        for (int k = 1; k <= need; k++) if (!hand[c * 13 + n + k - 1]) J--;
        return J >= 0;
    }
    void colour(const int8_t* hand, int n, int c, int* cn, const int* cw, const Node& s, int parent, uint16_t lens, uint16_t ch, int val, int J, int jv) {
        if (c == 4) { sets(cn, cw, n, parent, lens, ch, val, J, jv); return; }
        int a = s.lens >> (4 * c + 2) & 3, b = s.lens >> (4 * c) & 3;
        for (int x = 0; x < 3; x++) {
            if (x == 0 && (a == 1 || a == 2)) continue;
            if (x == 1 && !cn[c]) continue;
            if (x == 2 && !J) continue;
            int a2 = x ? std::min(3, a + 1) : 0, J1 = J - (x == 2), v1 = val + (x == 1 ? cw[c] : x == 2 ? jv : 0);
            if (x && !viable(hand, c, n, a2, J1)) continue;
            cn[c] -= x == 1;
            for (int y = 0; y < 3; y++) {
                if (y == 0 && (b == 1 || b == 2)) continue;
                if (y == 1 && !cn[c]) continue;
                if (y == 2 && !J1) continue;
                if (a == b && y > x) continue;                                       // same by symmetry
                int b2 = y ? std::min(3, b + 1) : 0, J2 = J1 - (y == 2), v2 = v1 + (y == 1 ? cw[c] : y == 2 ? jv : 0);
                if (y && !viable(hand, c, n, b2, J2)) continue;
                cn[c] -= y == 1;
                int hi = std::max(a2, b2), lo = std::min(a2, b2);
                colour(hand, n, c + 1, cn, cw, s, parent, lens | (uint16_t)((hi << 2 | lo) << (4 * c)), ch | (uint16_t)((x << 2 | y) << (4 * c)), v2, J2, jv);
                cn[c] += y == 1;
            }
            cn[c] += x == 1;
        }
    }
    void put(int parent, uint16_t lens, uint16_t ch, int val, int J, int s1, int s2) {
        int k = key(lens, J);
        Node nd{val, parent, lens, ch, (uint8_t)J, (uint8_t)s1, (uint8_t)s2};
        if (stamp[k] != now) { stamp[k] = now; slot[k] = (int)nodes.size(); nodes.push_back(nd); }
        else if (nodes[slot[k]].val < val) nodes[slot[k]] = nd;
    }
    void sets(const int* cn, const int* cw, int, int parent, uint16_t lens, uint16_t ch, int val, int J, int jv) {
        put(parent, lens, ch, val, J, 0, 0);
        int have = 0, have2 = 0;
        for (int c = 0; c < 4; c++) have |= (cn[c] > 0) << c, have2 |= (cn[c] > 1) << c;
        if (__builtin_popcount(have) + J < 3) return;
        for (int m = 1; m < 16; m++) {
            if (m & ~have) continue;
            int k = __builtin_popcount(m), v = 0;
            for (int c = 0; c < 4; c++) if (m >> c & 1) v += cw[c];
            for (int j = std::max(0, 3 - k); j <= std::min(J, 4 - k); j++) {
                int v1 = val + v + j * jv;
                put(parent, lens, ch, v1, J - j, m | j << 4, 0);
                int left = (have & ~m) | have2;
                for (int m2 = 1; m2 <= m; m2++) {
                    if (m2 & ~left) continue;
                    int k2 = __builtin_popcount(m2), w2 = 0;
                    for (int c = 0; c < 4; c++) if (m2 >> c & 1) w2 += cw[c];
                    for (int j2 = std::max(0, 3 - k2); j2 <= std::min(J - j, 4 - k2); j2++)
                        put(parent, lens, ch, v1 + w2 + j2 * jv, J - j - j2, m | j << 4, m2 | j2 << 4);
                }
            }
        }
    }
    void rebuild(int i, Arr* out) {
        out->clear();
        int path[14], k = 13;
        for (int p = i; p >= 0; p = nodes[p].parent) path[k--] = p;
        Meld run[4][2]; int len[4][2] = {};
        for (int n = 1; n <= 13; n++) {
            const Node& s = nodes[path[n]];
            for (int c = 0; c < 4; c++) {
                int o = s.choice >> (4 * c) & 15, x[2] = {o >> 2, o & 3};
                for (int q = 0; q < 2; q++) {
                    if (!x[q]) { if (len[c][q]) out->add(run[c][q]); len[c][q] = 0; continue; }
                    if (!len[c][q]) run[c][q] = Meld{0, (uint8_t)c, (uint8_t)n, (uint8_t)n, 0, 0, 0, 0};
                    len[c][q]++; run[c][q].hi = (uint8_t)n; run[c][q].n++;
                    if (x[q] == 2) run[c][q].wild++, run[c][q].wpos |= 1u << n;
                }
                if (std::min(3, len[c][0]) < std::min(3, len[c][1])) std::swap(run[c][0], run[c][1]), std::swap(len[c][0], len[c][1]);
            }
            for (int q : {(int)s.s1, (int)s.s2}) if (q) {
                int m = q & 15, j = q >> 4;
                out->add(Meld{1, 0, (uint8_t)n, (uint8_t)n, (uint8_t)m, (uint8_t)(__builtin_popcount(m) + j), (uint8_t)j, 0});
            }
        }
        for (int c = 0; c < 4; c++) for (int q = 0; q < 2; q++) if (len[c][q]) out->add(run[c][q]);
    }
};
