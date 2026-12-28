// Native build: many games side by side for Python (ctypes).
#include "search.h"
#include "view.h"
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>

struct Search {
    Tree t{};
    Rng rng{1};
    std::mt19937 gen;
    int deals = 0;
    bool waiting = false, reported = true;
    float eps = 0, alpha = 0.3f;
    float visits[NA], qsum[NA], vsum = 0;
    int vn = 0;
};
struct PoolN { int n; State* g; Search* sr; std::vector<int> pending; float cpuct = 1.5f, fpu = 0.25f; };

static void start_deal(PoolN& P, int i) {
    Search& x = P.sr[i];
    State root = P.g[i];
    determinize(root, root.dplayer, x.rng);
    tree_start(x.t, root, x.t.target);
}
static void bank_deal(Search& x) {
    const Node& r = x.t.nodes[0];
    for (int k = 0; k < r.ne; k++) { const Edge& e = x.t.edges[r.e0 + k]; x.visits[e.a] += e.n; x.qsum[e.a] += e.w; }
    x.vsum += r.w; x.vn += r.n;
}

// every instance of both players is in exactly one place
static int check(const State& s) {
    for (int p = 0; p < 2; p++) {
        const Player& P = s.pl[p];
        int cnt[ND] = {0};
        auto add = [&](const i8* a, int n) { for (int i = 0; i < n; i++) { if (a[i] < 0 || a[i] >= ND) return false; cnt[a[i]]++; } return true; };
        if (!add(P.net, P.nnet) || !add(P.hand, P.nhand) || !add(P.arch, P.narch) || !add(P.scrap, P.nscrap) || !add(P.aside, P.naside)) return 1;
        for (int i = 0; i < 9; i++) if (P.grid[i].inst >= 0) cnt[P.grid[i].inst]++;
        const Player& R = s.pl[1 - p];
        for (int i = 0; i < R.nscore && i < 4; i++) cnt[R.score[i]]++;
        for (int k = 0; k < s.nf; k++) if (s.st[k].type == F_MOMENT && s.st[k].p == p && s.st[k].step == 1) cnt[s.st[k].x]++;   // a moment being played
        for (int i = 0; i < ND; i++) if (cnt[i] != 1) return 2 + i;
        for (int i = 0; i < 9; i++) if (P.grid[i].inst >= 0 && ctype(P.deck[P.grid[i].inst]) == T_MOMENT) return 100;
        if (P.shards > 200 || P.heat > 60) return 101;
    }
    return 0;
}

extern "C" {
void hw_sizes(int* o) { o[0] = NA; o[1] = NC; o[2] = sizeof(State); o[3] = ND_KINDS; }
void* hw_new(int n, unsigned seed) {
    PoolN* p = new PoolN{n, (State*)calloc(n, sizeof(State)), new Search[n]};
    for (int i = 0; i < n; i++) { p->sr[i].rng.x = (seed * 2654435761u + i * 40503u) | 1; p->sr[i].gen.seed(seed * 1000003u + i); }
    return p;
}
void hw_free(void* h) {
    PoolN* p = (PoolN*)h;
    for (int i = 0; i < p->n; i++) { free(p->sr[i].t.nodes); free(p->sr[i].t.edges); }
    free(p->g); delete[] p->sr; delete p;
}
void hw_forget_arch(int on) { g_forget_arch = on; }
void hw_set_params(void* h, float cpuct, float fpu) { ((PoolN*)h)->cpuct = cpuct; ((PoolN*)h)->fpu = fpu; }
void hw_search_sizes(int* o) {
    int v[] = {NX, XK, X_KIND, X_GLOB, X_ENGWHERE, X_PLAYER, XP_SIZE, XP_GRID, XG, NC, ND_KINDS, NXP, NZ, X_SLOT, 18 * XS};
    for (int i = 0; i < 15; i++) o[i] = v[i];
}
void hw_features(void* h, int i, u16* idx, float* val) { features(((PoolN*)h)->g[i], idx, val); }
// Re-deal, in place, what the player who is asked cannot see (tests).
void hw_determinize(void* h, int i) { PoolN& P = *(PoolN*)h; determinize(P.g[i], P.g[i].dplayer, P.sr[i].rng); }

// `sims` simulations in each of `deals` re-deals of the hidden cards.
void hw_begin(void* h, int i, int sims, int deals, float eps, float alpha) {
    PoolN& P = *(PoolN*)h;
    Search& x = P.sr[i];
    if (x.t.capn < sims + 2) {
        free(x.t.nodes); free(x.t.edges);
        x.t.capn = sims + 2; x.t.cape = (sims + 2) * 24;
        x.t.nodes = (Node*)malloc(sizeof(Node) * x.t.capn); x.t.edges = (Edge*)malloc(sizeof(Edge) * x.t.cape);
    }
    x.t.target = sims; x.t.cpuct = P.cpuct; x.t.fpu = P.fpu;
    x.deals = deals; x.waiting = false; x.reported = false; x.eps = eps; x.alpha = alpha;
    memset(x.visits, 0, sizeof(x.visits)); memset(x.qsum, 0, sizeof(x.qsum)); x.vsum = 0; x.vn = 0;
    start_deal(P, i);
}
int hw_collect(void* h, u16* idx, float* val, float* heur) {
    PoolN& P = *(PoolN*)h;
    #pragma omp parallel for schedule(dynamic, 8)
    for (int i = 0; i < P.n; i++) {
        Search& x = P.sr[i];
        while (x.deals > 0 && !x.waiting) {
            x.waiting = descend(x.t);
            if (x.waiting) break;
            bank_deal(x);
            if (--x.deals > 0) start_deal(P, i);
        }
    }
    P.pending.clear();
    for (int i = 0; i < P.n; i++) if (P.sr[i].waiting) P.pending.push_back(i);
    int m = (int)P.pending.size();
    #pragma omp parallel for schedule(dynamic, 8)
    for (int k = 0; k < m; k++) {
        Tree& t = P.sr[P.pending[k]].t;
        features(t.nodes[t.leaf].s, idx + (size_t)k * XK, val + (size_t)k * XK);
        heur[k] = heuristic(t.nodes[t.leaf].s);
    }
    return m;
}
void hw_apply(void* h, const float* logits, const float* values) {
    PoolN& P = *(PoolN*)h;
    int m = (int)P.pending.size();
    #pragma omp parallel for schedule(dynamic, 8)
    for (int k = 0; k < m; k++) {
        Search& x = P.sr[P.pending[k]];
        float noise[NA]; bool use = x.t.leaf == 0 && x.eps > 0;
        if (use) {
            std::gamma_distribution<float> gd(x.alpha, 1.0f);
            int n = 0; float sum = 0;
            for (int a = 0; a < NA; a++) if (is_legal(x.t.nodes[0].s, a)) { noise[n] = gd(x.gen) + 1e-10f; sum += noise[n++]; }
            for (int j = 0; j < n; j++) noise[j] /= sum;
        }
        expand(x.t, logits + (size_t)k * NA, values[k], use ? noise : nullptr, x.eps);
        x.waiting = false;
    }
    P.pending.clear();
}
int hw_finished(void* h, int* out) {
    PoolN& P = *(PoolN*)h;
    int m = 0;
    for (int i = 0; i < P.n; i++) { Search& x = P.sr[i]; if (!x.reported && x.deals == 0 && !x.waiting) { x.reported = true; out[m++] = i; } }
    return m;
}
float hw_result(void* h, int i, float* visits, float* q) {
    const Search& x = ((PoolN*)h)->sr[i];
    memcpy(visits, x.visits, sizeof(x.visits));
    if (q) for (int a = 0; a < NA; a++) q[a] = x.visits[a] > 0 ? x.qsum[a] / x.visits[a] : 0.0f;
    return x.vn > 0 ? x.vsum / x.vn : 0.0f;
}
// Copy the complete game (including its RNG), leaving search trees independent.
void hw_copy_game(void* dst, int j, void* src, int i) {
    ((PoolN*)dst)->g[j] = ((PoolN*)src)->g[i];
}
void hw_reset(void* h, int i, const u8* d0, const u8* d1, int first, unsigned seed) { new_game(((PoolN*)h)->g[i], d0, d1, first, seed); }
int hw_step(void* h, int i, int a) { State& s = ((PoolN*)h)->g[i]; apply(s, a); return s.winner; }
int hw_legal(void* h, int i, u8* mask) {
    const State& s = ((PoolN*)h)->g[i];
    int n = 0;
    for (int a = 0; a < NA; a++) { mask[a] = s.winner < 0 && s.waiting && is_legal(s, a); n += mask[a]; }
    return n;
}
// winner, player to choose, kind of choice, card it is about, round, bug flag
void hw_info(void* h, int i, int* o) {
    const State& s = ((PoolN*)h)->g[i];
    o[0] = s.winner; o[1] = s.dplayer; o[2] = s.dkind; o[3] = s.dcard; o[4] = s.round; o[5] = s.dkind == 255; o[6] = check(s); o[7] = s.nf;
}
void hw_get(void* h, int i, void* out) { memcpy(out, &((PoolN*)h)->g[i], sizeof(State)); }
void hw_set(void* h, int i, const void* in) { memcpy(&((PoolN*)h)->g[i], in, sizeof(State)); }

void hw_view(void* h, int i, int* o) { view(((PoolN*)h)->g[i], o); }      // layout: view.h
// Test helpers: move one copy of `card` of player p to a zone (0 Council, 1 Archives, 2 Scrap, 3 top of the Network,
// 4 grid, 5 secured by rival, 6 known top, 7 known Archives). Counters below are shards, heat, actions,
// seeker exhausted, acted and seed.
int hw_put(void* h, int i, int p, int card, int zone, int slot, int forged) {
    State& s = ((PoolN*)h)->g[i];
    Player& P = s.pl[p];
    int inst = -1;
    for (int k = P.nnet - 1; k >= 0 && inst < 0; k--) if (P.deck[P.net[k]] == card) inst = P.net[k];
    for (int k = 0; k < P.nhand && inst < 0; k++) if (P.deck[P.hand[k]] == card) inst = P.hand[k];
    if (inst < 0) return -1;
    if (zone == 5) {
        // Puzzle setup: this player's agent has already been secured by the rival.
        if (ctype(card) != T_AGENT || s.pl[1 - p].nscore >= 2) return -1;
        to_scrap(s, p, inst);
        s.nev = 0;
        return inst;
    }
    detach(s, p, inst);
    if (zone == 6 || zone == 7) {
        P.vis[inst] = 1;
        if (zone == 6) P.net[P.nnet++] = (i8)inst;
        else P.arch[P.narch++] = (i8)inst;
    }
    else if (zone == 0) P.hand[P.nhand++] = (i8)inst;
    else if (zone == 1) P.arch[P.narch++] = (i8)inst;
    else if (zone == 2) P.scrap[P.nscrap++] = (i8)inst;
    else if (zone == 3) P.net[P.nnet++] = (i8)inst;
    else {
        if (P.grid[slot].inst >= 0) { int old = P.grid[slot].inst; P.grid[slot].inst = -1; P.net[P.nnet++] = (i8)old; }
        P.grid[slot] = Slot{(i8)inst, (u8)forged, 0, (u8)(forged ? CD[card][6] : 0), 0, 0};
    }
    s.nev = 0;
    return inst;
}
void hw_setv(void* h, int i, int p, int what, int v) {
    State& s = ((PoolN*)h)->g[i];
    Player& P = s.pl[p];
    if (what == 0) P.shards = (u8)v; else if (what == 1) P.heat = (u8)v; else if (what == 2) P.actions = (u8)v;
    else if (what == 3) P.seeker_exh = (u8)v; else if (what == 4) P.acted = (u8)v; else if (what == 5) s.rng = (u32)v | 1;
}
// Empties player p's Council back into the Network (tests start from a known hand).
void hw_clear_hand(void* h, int i, int p) {
    Player& P = ((PoolN*)h)->g[i].pl[p];
    while (P.nhand) P.net[P.nnet++] = P.hand[--P.nhand];
}

// Random games for testing.  out: games, wins 0, wins 1, draws, bugs, total decisions, total rounds, max frames,
// then how often each kind of choice came up (ND_KINDS) and how often each action was taken (NA).
void hw_fuzz(const u8* decks, int ndecks, int games, unsigned seed, int redeal, long long* out) {
    State s;
    unsigned r = seed * 747796405u + 1;
    auto rn = [&]() { r ^= r << 13; r ^= r >> 17; r ^= r << 5; return r; };
    for (int g = 0; g < games; g++) {
        int a = rn() % ndecks, b = rn() % ndecks;
        new_game(s, decks + 37 * a, decks + 37 * b, rn() & 1, rn());
        int steps = 0;
        while (s.winner < 0) {
            int opts[NA], n = 0;
            for (int x = 0; x < NA; x++) if (is_legal(s, x)) opts[n++] = x;
            if (!n || !s.waiting) { out[4]++; break; }
            if (redeal && rn() % redeal == 0) {
                Rng rr{rn() | 1};
                u64 before[4] = {s.legal[0], s.legal[1], s.legal[2], s.legal[3]};
                determinize(s, s.dplayer, rr);
                (void)before;
            }
            int x = opts[rn() % n];
            out[8 + s.dkind]++; out[8 + ND_KINDS + x]++;
            apply(s, x);
            steps++;
            if (s.nf > out[7]) out[7] = s.nf;
            int c = check(s);
            if (c) { out[4]++; out[8 + ND_KINDS + NA] = c; out[8 + ND_KINDS + NA + 1] = g; break; }
        }
        if (s.dkind == 255) { out[4]++; out[8 + ND_KINDS + NA + 2] = s.nf ? s.st[s.nf - 1].type * 1000 + s.st[s.nf - 1].c : -1; }
        out[0]++; out[5] += steps; out[6] += s.round;
        if (s.winner == 0) out[1]++; else if (s.winner == 1) out[2]++; else out[3]++;
    }
}
}
