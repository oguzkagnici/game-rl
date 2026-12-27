// What a player can see (network inputs), re-dealing what they cannot (determinize), and a tree search over
// one such deal.  No dependencies, like core.h: memory is handed in by the caller.
#pragma once
#include "core.h"

// ------------------------------------------------------------------ inputs
// A position is a short list of (index, value) pairs: the first layer of the network is a sum of table rows.
// Index 0 is padding.  Everything is from the side of the player `me`, the one who is asked.
enum {
    X_PAD = 0,
    X_KIND = 1,                         // what is asked
    X_DCARD = X_KIND + ND_KINDS,        // the card it is about (or the trigger, for a reaction)
    X_GLOB = X_DCARD + NC,
    X_ENGCARD = X_GLOB + 24, X_ENGSLOT = X_ENGCARD + NC, X_ENGWHERE = X_ENGSLOT + 9,
    X_LEGAL = X_ENGWHERE + 4,
    X_PLAYER = X_LEGAL + NA,            // two blocks: me, rival
    XP_SCAL = 0, XP_SEEKER = 12, XP_GRID = XP_SEEKER + 9, XG = NC + 8, XP_SIZE = XP_GRID + 9 * XG,
    X_BAGS = X_PLAYER + 2 * XP_SIZE,    // counts per card
    B_HAND = 0, B_ARCH, B_SCRAP, B_NET, B_LOST, B_OSCRAP, B_OLOST, B_OKNOWN, B_OHIDDEN, NBAG,
    X_MEMORY = X_BAGS + NBAG * NC,
    X_KARCH = X_MEMORY, X_KNET = X_KARCH + NC, X_KTOP = X_KNET + NC,
    NXP = X_KTOP + NC,           // up to here: what the player asked can see (all the policy gets)
    // After that, every card where it really is, hidden or not.  Only the value may read these: in a search every
    // position is one complete deal, so the judgement of who is winning can use all of it (as in perfect-information
    // distillation); the policy has to play from what the player sees.
    Z_MHAND = 0, Z_MUP, Z_MDOWN, Z_MARCH, Z_MTOP, Z_OHAND, Z_OUP, Z_ODOWN, Z_OARCH, Z_OTOP, NZ,
    // and, per grid slot of both players, what kind of card really lies there and what it costs to pass and to
    // scrap (no card names: the value should judge a guarded agent the same whichever agent it is)
    X_SLOT = NXP + NZ * NC, XS = 8,
    NX = X_SLOT + 18 * XS,
    XK = 448                            // pairs per position
};

static int g_forget_arch = 0;           // for comparison only: treat cards seen in the rival's Archives and Network as unknown (the behaviour before the fix)

struct Feat { u16* idx; float* val; int n; };
static inline void fput(Feat& f, int i, float v = 1.0f) { if (f.n < XK && v != 0.0f) { f.idx[f.n] = (u16)i; f.val[f.n] = v; f.n++; } }

static void features(const State& s, u16* idx, float* val) {
    Feat f{idx, val, 0};
    int me = s.dplayer & 1;
    fput(f, X_KIND + (s.dkind < ND_KINDS ? s.dkind : 0));
    fput(f, X_DCARD + s.dcard);
    int g = X_GLOB;
    fput(f, g + 0, s.round / 20.0f); fput(f, g + 1, s.first == me); fput(f, g + 2, s.actor == me);
    if (s.dv.on) {
        fput(f, g + 3); fput(f, g + 4 + (s.dv.att == me)); fput(f, g + 6 + (s.dv.row < 4 ? s.dv.row : 3)); fput(f, g + 10 + s.dv.path % 3);
        fput(f, g + 13, s.dv.redir);
    }
    fput(f, g + 14, s.nen * 0.5f); fput(f, g + 15, s.nf / 10.0f);
    const Eng* e = eng(s);
    if (e) {
        fput(f, g + 16 + (e->def == me)); fput(f, g + 18 + (e->kind & 1)); fput(f, g + 20, e->avoid); fput(f, g + 21, e->cancel);
        fput(f, X_ENGCARD + e->cid); fput(f, X_ENGWHERE + (e->where & 3));
        if (e->where == W_GRID) fput(f, X_ENGSLOT + e->slot % 9);
    }
    for (int a = 0; a < NA; a++) if (is_legal(s, a)) fput(f, X_LEGAL + a);

    u8 bag[NBAG][NC];
    for (int b = 0; b < NBAG; b++) for (int c = 0; c < NC; c++) bag[b][c] = 0;
    for (int k = 0; k < 2; k++) {
        int p = k ? 1 - me : me;
        const Player& P = s.pl[p];
        int o = X_PLAYER + k * XP_SIZE;
        fput(f, o + 0, P.shards / 10.0f); fput(f, o + 1, P.heat / 4.0f); fput(f, o + 2, P.actions / 3.0f); fput(f, o + 3, P.acted);
        fput(f, o + 4, P.nscore / 3.0f); fput(f, o + 5, P.nnet / 30.0f); fput(f, o + 6, P.nhand / 6.0f); fput(f, o + 7, P.narch / 8.0f);
        fput(f, o + 8, P.nscrap / 12.0f); fput(f, o + 9, P.seeker_exh); fput(f, o + 10, P.shards >= 10); fput(f, o + 11, P.nscore == 2);
        fput(f, o + XP_SEEKER + (P.seeker < 9 ? P.seeker : 0));
        for (int i = 0; i < 9; i++) {
            const Slot& sl = P.grid[i];
            if (sl.inst < 0) continue;
            int q = o + XP_GRID + i * XG;
            bool seen = k == 0 || sl.forged || P.vis[sl.inst];
            fput(f, q + (seen ? P.deck[sl.inst] : 0));
            int z = q + NC;
            fput(f, z + 0, sl.forged); fput(f, z + 1, sl.exh); fput(f, z + 2, sl.cache / 3.0f); fput(f, z + 3, P.vis[sl.inst]); fput(f, z + 4, sl.used);
            if (seen) {
                fput(f, z + 5, barrier_of(s, p, i) / 5.0f); fput(f, z + 6, presence_of(s, p, sl.inst, i) / 6.0f); fput(f, z + 7, cost_of(s, p, i) / 5.0f);
            }
        }
        const Player& R = s.pl[1 - p];
        for (int i = 0; i < R.nscore && i < 4; i++) bag[k ? B_OLOST : B_LOST][P.deck[R.score[i]]]++;
        for (int i = 0; i < P.nscrap; i++) bag[k ? B_OSCRAP : B_SCRAP][P.deck[P.scrap[i]]]++;
        if (k == 0) {
            for (int i = 0; i < P.nhand; i++) bag[B_HAND][P.deck[P.hand[i]]]++;
            for (int i = 0; i < P.narch; i++) bag[B_ARCH][P.deck[P.arch[i]]]++;
            for (int i = 0; i < P.nnet; i++) bag[B_NET][P.deck[P.net[i]]]++;
            for (int i = 0; i < P.naside; i++) bag[B_HAND][P.deck[P.aside[i]]]++;
        } else {
            for (int i = 0; i < P.nhand; i++) bag[P.vis[P.hand[i]] ? B_OKNOWN : B_OHIDDEN][P.deck[P.hand[i]]]++;
            for (int i = 0; i < P.narch; i++) bag[P.vis[P.arch[i]] && !g_forget_arch ? B_OKNOWN : B_OHIDDEN][P.deck[P.arch[i]]]++;
            for (int i = 0; i < P.nnet; i++) bag[P.vis[P.net[i]] && !g_forget_arch ? B_OKNOWN : B_OHIDDEN][P.deck[P.net[i]]]++;
            for (int i = 0; i < P.naside; i++) bag[P.vis[P.aside[i]] ? B_OKNOWN : B_OHIDDEN][P.deck[P.aside[i]]]++;
            for (int i = 0; i < 9; i++) if (P.grid[i].inst >= 0 && !P.grid[i].forged && !P.vis[P.grid[i].inst]) bag[B_OHIDDEN][P.deck[P.grid[i].inst]]++;
        }
    }
    for (int b = 0; b < NBAG; b++) for (int c = 1; c < NC; c++) if (bag[b][c]) fput(f, X_BAGS + b * NC + c, bag[b][c] * 0.5f);
    // Preserve the pooled known cards for old policies. The residual after subtracting
    // Archives and Network is Council/aside. Never use the oracle to fill these rows.
    if (!g_forget_arch) {
        const Player& R = s.pl[1 - me];
        for (int i = 0; i < R.narch; i++) {
            int inst = R.arch[i];
            if (R.vis[inst]) fput(f, X_KARCH + R.deck[inst]);
        }
        for (int i = 0; i < R.nnet; i++) {
            int inst = R.net[i];
            if (!R.vis[inst]) continue;
            fput(f, X_KNET + R.deck[inst]);
            if (i == R.nnet - 1) fput(f, X_KTOP + R.deck[inst]);
        }
    }
    float zone[NZ][NC];
    for (int z = 0; z < NZ; z++) for (int c = 0; c < NC; c++) zone[z][c] = 0;
    for (int k = 0; k < 2; k++) {
        const Player& P = s.pl[k ? 1 - me : me];
        int z0 = k ? Z_OHAND : Z_MHAND;
        for (int i = 0; i < P.nhand; i++) zone[z0][P.deck[P.hand[i]]] += 0.5f;
        for (int i = 0; i < P.naside; i++) zone[z0][P.deck[P.aside[i]]] += 0.5f;
        for (int i = 0; i < 9; i++) if (P.grid[i].inst >= 0) zone[z0 + (P.grid[i].forged ? 1 : 2)][P.deck[P.grid[i].inst]] += 0.5f;
        for (int i = 0; i < P.narch; i++) zone[z0 + 3][P.deck[P.arch[i]]] += 0.5f;
        for (int i = 0; i < 4 && i < P.nnet; i++) zone[z0 + 4][P.deck[P.net[P.nnet - 1 - i]]] += 0.5f - 0.1f * i;      // the next cards to be drawn
    }
    for (int z = 0; z < NZ; z++) for (int c = 1; c < NC; c++) if (zone[z][c] != 0) fput(f, NXP + z * NC + c, zone[z][c]);
    for (int k = 0; k < 2; k++) {
        int p = k ? 1 - me : me;
        const Player& P = s.pl[p];
        for (int i = 0; i < 9; i++) {
            const Slot& sl = P.grid[i];
            if (sl.inst < 0) continue;
            int q = X_SLOT + (k * 9 + i) * XS, t = ctype(P.deck[sl.inst]);
            fput(f, q + 0, t == T_AGENT); fput(f, q + 1, t == T_OBSTACLE); fput(f, q + 2, t == T_SOURCE); fput(f, q + 3, !sl.forged);
            fput(f, q + 4, barrier_of(s, p, i) / 5.0f); fput(f, q + 5, presence_of(s, p, sl.inst, i) / 6.0f); fput(f, q + 6, cost_of(s, p, i) / 5.0f);
            fput(f, q + 7, sl.forged && !sl.exh);
        }
    }
    for (int i = f.n; i < XK; i++) { idx[i] = 0; val[i] = 0.0f; }
}

// A rough guess of who is ahead, for a search without a network.  From the side of the player who is asked.
static float my_exp(float x);
static float heuristic(const State& s) {
    int me = s.dplayer & 1;
    float v = 0;
    for (int k = 0; k < 2; k++) {
        const Player& P = s.pl[k ? 1 - me : me];
        float x = 1.2f * P.nscore + 0.05f * P.shards + 0.02f * P.nhand - 0.08f * P.heat + 0.06f * P.nnet + (P.nnet < 3 ? -0.5f * (3 - P.nnet) : 0.0f);
        for (int i = 0; i < 9; i++) if (P.grid[i].inst >= 0) x += P.grid[i].forged ? 0.12f : 0.04f;
        v += k ? -x : x;
    }
    float e = my_exp(-2.0f * v);
    return (1 - e) / (1 + e);
}

// ------------------------------------------------------------------ re-dealing what the viewer cannot see
struct Rng { u32 x; u32 next() { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; } int below(int n) { return (int)(next() % (u32)n); } };

// The viewer's own Network is shuffled.  The rival's unseen cards (Council, Network and Archives cards not seen there, face-down cards
// in the grid) swap identities at random; a face-down card in the grid is never a moment.
static void determinize(State& s, int viewer, Rng& r) {
    Player& P = s.pl[viewer];
    int pos[ND], np = 0;                         // a card both players saw on the Network (a breach) stays where it is
    for (int i = 0; i < P.nnet; i++) if (!P.vis[P.net[i]] || g_forget_arch) pos[np++] = i;
    for (int i = np - 1; i > 0; i--) { int j = r.below(i + 1); i8 t = P.net[pos[i]]; P.net[pos[i]] = P.net[pos[j]]; P.net[pos[j]] = t; }
    Player& R = s.pl[1 - viewer];
    int inst[ND], n = 0, ngrid = 0;
    for (int i = 0; i < 9; i++) if (R.grid[i].inst >= 0 && !R.grid[i].forged && !R.vis[R.grid[i].inst]) inst[n++] = R.grid[i].inst;
    ngrid = n;
    for (int i = 0; i < R.nhand; i++) if (!R.vis[R.hand[i]]) inst[n++] = R.hand[i];
    for (int i = 0; i < R.naside; i++) if (!R.vis[R.aside[i]]) inst[n++] = R.aside[i];
    for (int i = 0; i < R.narch; i++) if (!R.vis[R.arch[i]] || g_forget_arch) inst[n++] = R.arch[i];
    for (int i = 0; i < R.nnet; i++) if (!R.vis[R.net[i]] || g_forget_arch) inst[n++] = R.net[i];
    u8 card[ND];
    for (int i = 0; i < n; i++) card[i] = R.deck[inst[i]];
    for (int i = 0; i < n; i++) {
        int j = i + r.below(n - i);
        if (i < ngrid) {                         // pick among the cards left that can lie in a grid
            int ok = 0;
            for (int k = i; k < n; k++) ok += ctype(card[k]) != T_MOMENT;
            if (ok) { int pick = r.below(ok); for (j = i; j < n; j++) if (ctype(card[j]) != T_MOMENT && pick-- == 0) break; }
        }
        u8 t = card[i]; card[i] = card[j]; card[j] = t;
        R.deck[inst[i]] = card[i];
    }
    s.rng = r.next() | 1;
}

// ------------------------------------------------------------------ search
struct Edge { short a; float p; int n; float w; int child; };
struct Node { State s; int n; float w; int e0; short ne; };
enum { MAXDEPTH = 200 };
struct Tree {
    Node* nodes; Edge* edges;
    int capn, cape, nn, ne;
    int path[MAXDEPTH], pnodes[MAXDEPTH], depth;
    int target, done, leaf;
    float cpuct, fpu;
};

static float my_exp(float x) {                  // good to about 1e-6 relative, enough for a softmax
    if (x < -40.0f) return 0.0f;
    if (x > 40.0f) x = 40.0f;
    float t = x * 1.44269504f;
    int k = (int)(t < 0 ? t - 1.0f : t);
    float r = (t - k) * 0.693147181f;            // in [0, ln 2)
    float e = 1.0f + r * (1.0f + r * (0.5f + r * (0.16666667f + r * (0.041666667f + r * (0.0083333333f + r * (0.0013888889f + r * 0.00019841270f))))));
    union { float f; u32 u; } sc; sc.u = (u32)(k + 127) << 23;
    return e * sc.f;
}

static void tree_start(Tree& t, const State& root, int sims) {
    t.nn = 1; t.ne = 0; t.done = 0; t.target = sims; t.leaf = -1; t.depth = 0;
    Node& r = t.nodes[0];
    r.s = root; r.n = 0; r.w = 0; r.e0 = -1; r.ne = 0;
}
// value: for the player asked at the leaf
static void backup(Tree& t, float v) {
    int tl = t.nodes[t.leaf].s.dplayer;
    t.nodes[t.leaf].n++; t.nodes[t.leaf].w += v;
    for (int i = t.depth - 1; i >= 0; i--) {
        Node& par = t.nodes[t.pnodes[i]];
        float pv = par.s.dplayer == tl ? v : -v;
        Edge& e = t.edges[t.path[i]];
        e.n++; e.w += pv;
        par.n++; par.w += pv;
    }
    t.done++;
}
static float terminal_value(const State& s) { return s.winner == 2 ? 0.0f : (s.winner == s.dplayer ? 1.0f : -1.0f); }

// Runs simulations until one stops at a position that needs the network (true), or all are done (false).
static bool descend(Tree& t) {
    while (t.done < t.target) {
        t.depth = 0;
        int node = 0;
        while (true) {
            Node& nd = t.nodes[node];
            if (nd.s.winner >= 0) { t.leaf = node; backup(t, terminal_value(nd.s)); break; }
            if (nd.e0 < 0) { t.leaf = node; return true; }
            if (t.depth >= MAXDEPTH || t.nn >= t.capn) { t.leaf = node; backup(t, nd.n ? nd.w / nd.n : 0.0f); break; }
            float sq = __builtin_sqrtf((float)(nd.n > 1 ? nd.n : 1));
            float fpu_q = (nd.n > 0 ? nd.w / nd.n : 0.0f) - t.fpu;
            int best = -1; float bs = -1e30f;
            for (int i = 0; i < nd.ne; i++) {
                const Edge& e = t.edges[nd.e0 + i];
                float q = e.n > 0 ? e.w / e.n : fpu_q;
                float sc = q + t.cpuct * e.p * sq / (1 + e.n);
                if (sc > bs) { bs = sc; best = nd.e0 + i; }
            }
            t.path[t.depth] = best; t.pnodes[t.depth] = node; t.depth++;
            if (t.edges[best].child < 0) {
                Node& ch = t.nodes[t.nn];
                ch.s = nd.s; ch.n = 0; ch.w = 0; ch.e0 = -1; ch.ne = 0;
                apply(ch.s, t.edges[best].a);
                t.edges[best].child = t.nn++;
            }
            node = t.edges[best].child;
        }
    }
    return false;
}
// noise: per legal action in increasing action order, summing to 1 (or null)
static void expand(Tree& t, const float* logits, float value, const float* noise, float eps) {
    Node& nd = t.nodes[t.leaf];
    int acts[NA], n = 0;
    for (int a = 0; a < NA; a++) if (is_legal(nd.s, a)) acts[n++] = a;
    if (n == 0 || t.ne + n > t.cape) { backup(t, value); return; }
    float pr[NA], mx = -1e30f, sum = 0;
    for (int i = 0; i < n; i++) { pr[i] = logits[acts[i]]; if (pr[i] > mx) mx = pr[i]; }
    for (int i = 0; i < n; i++) { pr[i] = my_exp(pr[i] - mx); sum += pr[i]; }
    for (int i = 0; i < n; i++) pr[i] /= sum;
    if (noise) for (int i = 0; i < n; i++) pr[i] = (1 - eps) * pr[i] + eps * noise[i];
    nd.e0 = t.ne; nd.ne = (short)n;
    for (int i = 0; i < n; i++) t.edges[t.ne++] = Edge{(short)acts[i], pr[i], 0, 0.0f, -1};
    backup(t, value);
}
