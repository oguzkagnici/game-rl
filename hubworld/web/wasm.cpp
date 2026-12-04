// Browser build: one game and one search, driven from JavaScript (see page.js).
//   clang++ --target=wasm32 -O2 -nostdlib -fno-exceptions -fno-rtti -Wl,--no-entry -Wl,--export-dynamic -o hub.wasm wasm.cpp
#include "../hub/search.h"
#include "../hub/view.h"

extern "C" {
void* memcpy(void* d, const void* s, unsigned long n) { char* a = (char*)d; const char* b = (const char*)s; while (n--) *a++ = *b++; return d; }
void* memset(void* d, int c, unsigned long n) { char* a = (char*)d; while (n--) *a++ = (char)c; return d; }
void* memmove(void* d, const void* s, unsigned long n) {
    char* a = (char*)d; const char* b = (const char*)s;
    if (a < b) while (n--) *a++ = *b++; else while (n--) a[n] = b[n];
    return d;
}
}

enum { CAPN = 640, CAPE = CAPN * 24 };
static State G;
static Node nodes[CAPN];
static Edge edges[CAPE];
static Tree T;
static Rng R{12345};
static int ibuf[512];
static u16 fidx[XK];
static float fval[XK], logits[NA], visits[NA], qsum[NA];
static float vsum; static int vn;

#define EXPORT extern "C" __attribute__((visibility("default")))
EXPORT int* w_ibuf() { return ibuf; }
EXPORT u16* w_fidx() { return fidx; }
EXPORT float* w_fval() { return fval; }
EXPORT float* w_logits() { return logits; }
EXPORT float* w_visits() { return visits; }
EXPORT float* w_qsum() { return qsum; }
EXPORT void w_sizes() { int v[] = {NA, NC, NX, XK, ND_KINDS, A_CARD}; for (int i = 0; i < 6; i++) ibuf[i] = v[i]; }
// decks: ibuf[0..36] and ibuf[37..73], the seeker first
EXPORT void w_new(int first, unsigned seed) {
    u8 d[74];
    for (int i = 0; i < 74; i++) d[i] = (u8)ibuf[i];
    new_game(G, d, d + 37, first, seed);
    R.x = (seed * 2654435761u) | 1;
}
EXPORT int w_step(int a) { apply(G, a); return G.winner; }
// ibuf: winner, player asked, kind, card, round, then NA flags
EXPORT void w_info() {
    ibuf[0] = G.winner; ibuf[1] = G.dplayer; ibuf[2] = G.dkind; ibuf[3] = G.dcard; ibuf[4] = G.round;
    for (int a = 0; a < NA; a++) ibuf[8 + a] = G.winner < 0 && G.waiting && is_legal(G, a);
}
EXPORT void w_view() { view(G, ibuf); }
EXPORT void w_features() { features(G, fidx, fval); }

// A search: w_begin(), then per deal w_deal(sims) and  while (w_run()) { network on fidx/fval -> logits; w_expand(value) }.
EXPORT void w_begin() { for (int a = 0; a < NA; a++) visits[a] = qsum[a] = 0; vsum = 0; vn = 0; }
EXPORT void w_deal(int sims) {
    if (sims > CAPN - 2) sims = CAPN - 2;
    T.nodes = nodes; T.edges = edges; T.capn = CAPN; T.cape = CAPE; T.cpuct = 1.5f; T.fpu = 0.25f;
    State root = G;
    determinize(root, root.dplayer, R);
    tree_start(T, root, sims);
}
EXPORT int w_run() {
    if (descend(T)) { features(T.nodes[T.leaf].s, fidx, fval); return 1; }
    const Node& r = T.nodes[0];
    for (int k = 0; k < r.ne; k++) { const Edge& e = T.edges[r.e0 + k]; visits[e.a] += e.n; qsum[e.a] += e.w; }
    vsum += r.w; vn += r.n;
    return 0;
}
EXPORT void w_expand(float value) { expand(T, logits, value, nullptr, 0); }
EXPORT float w_value() { return vn ? vsum / vn : 0.0f; }
