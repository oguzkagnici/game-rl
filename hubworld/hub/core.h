// Hubworld: Aidalon, two players.  Rules engine with no dependencies (no libc), so the same file builds
// natively for training and to WebAssembly for the browser.
//
// The game is a stack of frames (hand-written coroutines).  run() advances the top frame until a player has
// to choose; apply() stores the choice and runs on.  All choices use one fixed set of action ids (below).
//
// Grid slot = row * 3 + path.  Row 0 front, 1 middle, 2 back.  Path 0 Archives, 1 Council, 2 Network
// (left to right, so Council is next to both).  A delve position adds row 3 = the district itself.
#pragma once
#include "cards_gen.h"

typedef unsigned char u8;
typedef signed char i8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;

enum { T_SEEKER = 1, T_AGENT, T_OBSTACLE, T_SOURCE, T_MOMENT };
enum { ND = 36, MAXF = 28, MAXEV = 12, MAXROUND = 40, MAXCHOICE = 2500, SEEKER = 9, SRC_HAND = 10, SRC_DISTRICT = 11 };
// actions
enum { A_PASS = 0, A_YES = 1, A_SHARD = 2, A_DRAW = 3, A_DELVE = 4, A_ME = 7, A_RIVAL = 8, A_FORGE = 9, A_COLLECT = 18,
       A_USE = 28, A_SHIFT = 38, A_SLOT = 47, A_OSLOT = 56, A_POS = 65, A_CARD = 77, NA = A_CARD + NC - 1 };
// what is being asked (told to the network and the page)
enum { D_NONE, D_MULLIGAN, D_ACTION, D_WINDOW, D_REACT, D_STAGE_CARD, D_STAGE_SLOT, D_SHIFT_FROM, D_SHIFT_TO, D_ENCOUNTER,
       D_CONTINUE, D_HEAT, D_BARRIER, D_SCRAP, D_ABILITY, D_LIMIT, D_PLAYER, D_HAND, D_ARCHIVES, D_SCRAPPILE, D_NETWORK,
       D_MYSLOT, D_THEIRSLOT, D_REDIRECT, D_CIPHER, D_OPTION, ND_KINDS };
enum { K_ACT, K_INST, K_REACT, K_CONF, K_DISC };
enum { TR_NONE, TR_ENGAGE, TR_ABILITY, TR_AFTER_DISC, TR_BEGIN_DISC, TR_COMPLETE, TR_PASS, TR_DISC_MOMENT, TR_FORGED,
       TR_LEFT, TR_PLAYED, TR_STAGED };
enum { W_GRID, W_NET, W_COUNCIL, W_ARCH };
enum { F_GAME, F_MULL, F_WINDOW, F_ACTION, F_DELVE, F_BREACH, F_DISTDISC, F_ENGAGE, F_REACT, F_EFFECT, F_MOMENT,
       F_REFRESH, F_CIPHER, F_STAGE, F_SHIFT };

struct Slot { i8 inst; u8 forged, exh, cache, tb, used; };          // tb: barrier bonus until the delve ends
struct Player {
    u8 seeker, seeker_exh, shards, heat, actions, acted, nscore;
    u8 deck[ND], vis[ND];                    // card of each instance; vis: the rival knows this card where it is
    i8 net[ND], hand[ND], arch[ND], scrap[ND], aside[ND], score[4];
    u8 nnet, nhand, narch, nscrap, naside;   // net[nnet-1] is the top
    Slot grid[9];
};
struct Frame { u8 type, step, p, a, b, c, d, e; short x, y; };
struct Eng { u8 kind, where, att, def, slot, cid, avoid, cancel, again, gone; i8 inst, mp, mb; };
struct Delve { u8 on, att, row, path, end, redir, appr, n, avoid, bot; };   // avoid: skip the approached card; bot: discover a Network from the bottom
struct Event { u8 type, p, a; i8 x; };
struct State {
    Player pl[2];
    Delve dv;
    Eng en[4];
    Frame st[MAXF];
    Event ev[MAXEV];
    u64 legal[4];
    u32 rng;
    short choice, ret;
    u16 ndec, nchoice;                       // nchoice: choices made so far (a game is a draw after MAXCHOICE)
    u8 nf, nen, nev, first, actor, round, waiting, fresh, dkind, dplayer, dcard;
    i8 winner;                               // -1 running, 0/1, 2 draw
};

// ------------------------------------------------------------------ small helpers
static inline u32 rnd(State& s) { u32 x = s.rng; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return s.rng = x; }
static inline int rndn(State& s, int n) { return (int)(rnd(s) % (u32)n); }
static inline int ctype(int c) { return CD[c][0]; }
static inline int cid(const State& s, int p, int inst) { return s.pl[p].deck[inst]; }
static inline int row_of(int slot) { return slot / 3; }
static inline int path_of(int slot) { return slot % 3; }
static inline bool adjacent(int a, int b) {
    int d = a > b ? a - b : b - a;
    return (d == 3) || (d == 1 && row_of(a) == row_of(b));
}
static int find(const i8* a, int n, int v) { for (int i = 0; i < n; i++) if (a[i] == v) return i; return -1; }
static void rm(i8* a, u8& n, int idx) { for (int i = idx; i + 1 < n; i++) a[i] = a[i + 1]; n--; }
static void add_event(State& s, int type, int p, int a, int x) {
    if (s.nev < MAXEV) { Event& e = s.ev[s.nev++]; e.type = (u8)type; e.p = (u8)p; e.a = (u8)a; e.x = (i8)x; }
}
static inline void win(State& s, int p) { if (s.winner < 0) s.winner = (i8)p; }

// Take an instance out of wherever it is (hand, Archives, Scrap, Network, set-aside, grid).  Returns the grid
// slot it left, or -1.
static int detach(State& s, int p, int inst) {
    Player& P = s.pl[p];
    int i;
    if ((i = find(P.hand, P.nhand, inst)) >= 0) { rm(P.hand, P.nhand, i); return -1; }
    if ((i = find(P.arch, P.narch, inst)) >= 0) { rm(P.arch, P.narch, i); return -1; }
    if ((i = find(P.scrap, P.nscrap, inst)) >= 0) { rm(P.scrap, P.nscrap, i); return -1; }
    if ((i = find(P.net, P.nnet, inst)) >= 0) { rm(P.net, P.nnet, i); return -1; }
    if ((i = find(P.aside, P.naside, inst)) >= 0) { rm(P.aside, P.naside, i); return -1; }
    for (i = 0; i < 9; i++) if (P.grid[i].inst == inst) {
        P.grid[i] = Slot{-1, 0, 0, 0, 0, 0};
        add_event(s, TR_LEFT, p, i, inst);
        return i;
    }
    return -1;
}
static void mark_gone(State& s, int p, int inst) {            // a card under engagement moved away
    for (int k = 0; k < s.nen; k++) if (s.en[k].def == p && s.en[k].inst == inst) s.en[k].gone = 1;
}
static void to_hand(State& s, int p, int inst) { mark_gone(s, p, inst); detach(s, p, inst); Player& P = s.pl[p]; P.hand[P.nhand++] = (i8)inst; }
static void to_archives(State& s, int p, int inst) {
    // The rival still knows a card that was face-up or already seen when it went to the Archives.
    Player& P = s.pl[p];
    bool known = P.vis[inst];
    for (int i = 0; i < 9; i++) if (P.grid[i].inst == inst && P.grid[i].forged) known = true;
    mark_gone(s, p, inst); detach(s, p, inst);
    P.arch[P.narch++] = (i8)inst; P.vis[inst] = known;
}
// An agent that would enter its owner's Scrap goes to the rival's score area instead.
static void to_scrap(State& s, int p, int inst) {
    mark_gone(s, p, inst); detach(s, p, inst);
    Player& P = s.pl[p];
    P.vis[inst] = 1;
    if (ctype(P.deck[inst]) == T_AGENT) {
        Player& R = s.pl[1 - p];
        if (R.nscore < 4) R.score[R.nscore] = (i8)inst;
        if (++R.nscore >= 3) win(s, 1 - p);
    } else P.scrap[P.nscrap++] = (i8)inst;
}
static void shuffle_net(State& s, int p) {
    Player& P = s.pl[p];
    for (int i = P.nnet - 1; i > 0; i--) { int j = rndn(s, i + 1); i8 t = P.net[i]; P.net[i] = P.net[j]; P.net[j] = t; }
    for (int i = 0; i < P.nnet; i++) P.vis[P.net[i]] = 0;
}
static void to_net_shuffled(State& s, int p, int inst) {
    mark_gone(s, p, inst); detach(s, p, inst);
    Player& P = s.pl[p]; P.net[P.nnet++] = (i8)inst; shuffle_net(s, p);
}
static bool draw1(State& s, int p) {
    Player& P = s.pl[p];
    if (!P.nnet) return false;
    P.hand[P.nhand++] = P.net[--P.nnet];
    return true;
}
static void draw(State& s, int p, int n) { while (n-- > 0 && draw1(s, p)) {} }
static void gain(State& s, int p, int n) { int v = s.pl[p].shards + n; s.pl[p].shards = (u8)(v > 250 ? 250 : v); }
static void archive_top(State& s, int p, int n) { Player& P = s.pl[p]; while (n-- > 0 && P.nnet) to_archives(s, p, P.net[P.nnet - 1]); }
static void archive_bottom(State& s, int p, int n) { Player& P = s.pl[p]; while (n-- > 0 && P.nnet) to_archives(s, p, P.net[0]); }
static void archive_random_hand(State& s, int p, int n) { Player& P = s.pl[p]; while (n-- > 0 && P.nhand) to_archives(s, p, P.hand[rndn(s, P.nhand)]); }
static void steal_shard(State& s, int from, int to) { if (s.pl[from].shards) { s.pl[from].shards--; gain(s, to, 1); } }
static void swap_slots(State& s, int p, int a, int b) {
    Player& P = s.pl[p];
    Slot t = P.grid[a]; P.grid[a] = P.grid[b]; P.grid[b] = t;
    for (int k = 0; k < 2; k++) { Slot& g = P.grid[k ? b : a]; if (g.inst >= 0 && g.forged && P.deck[g.inst] == 106) g.exh = 0; }   // Sweeping Scavenger
}
static int grid_count(const State& s, int p) { int n = 0; for (int i = 0; i < 9; i++) n += s.pl[p].grid[i].inst >= 0; return n; }
static bool has_forged(const State& s, int p, int card, int except = -1) {
    for (int i = 0; i < 9; i++) { const Slot& g = s.pl[p].grid[i]; if (i != except && g.inst >= 0 && g.forged && s.pl[p].deck[g.inst] == card) return true; }
    return false;
}
static int count_forged(const State& s, int p, int card) {
    int n = 0;
    for (int i = 0; i < 9; i++) { const Slot& g = s.pl[p].grid[i]; if (g.inst >= 0 && g.forged && s.pl[p].deck[g.inst] == card) n++; }
    return n;
}
static int adj_forged(const State& s, int p, int slot, int card) {
    int n = 0;
    for (int i = 0; i < 9; i++) { const Slot& g = s.pl[p].grid[i]; if (adjacent(i, slot) && g.inst >= 0 && g.forged && s.pl[p].deck[g.inst] == card) n++; }
    return n;
}
static inline Eng* eng(State& s) { return s.nen ? &s.en[s.nen - 1] : nullptr; }
static inline const Eng* eng(const State& s) { return s.nen ? &s.en[s.nen - 1] : nullptr; }

// ------------------------------------------------------------------ values after constant abilities
static int cost_of(const State& s, int p, int slot) {
    const Slot& g = s.pl[p].grid[slot];
    int c = CD[s.pl[p].deck[g.inst]][1];
    if (has_forged(s, 1 - p, 10)) c++;                          // Counselor Vreenax: the rival's grid costs 1 more
    if (has_forged(s, p, 24, slot)) c--;                        // Guildmaster Yanos: your other cards cost 1 less
    c -= adj_forged(s, p, slot, 107);                           // Job Board: adjacent cards cost 1 less
    return c < 0 ? 0 : c;
}
static int barrier_of(const State& s, int p, int slot) {
    const Slot& g = s.pl[p].grid[slot];
    int c = s.pl[p].deck[g.inst], t = ctype(c);
    if (t != T_AGENT && t != T_OBSTACLE) return 0;              // only printed barriers can be changed
    int b = CD[c][2] + g.tb;
    if (has_forged(s, p, 17, slot)) b++;                        // Prime Treasurer Geel
    b += adj_forged(s, p, slot, 50);                            // Safety Squad Booth
    if (c == 46 && row_of(slot) == 1) b += 2;                   // Transit Station, middle row
    if (row_of(slot) == 0) b -= count_forged(s, 1 - p, 78);     // Capricious Informant: the rival's front row
    const Eng* e = eng(s);
    if (e && e->where == W_GRID && e->def == p && e->slot == slot) b += e->mb;
    return b < 0 ? 0 : b;
}
// slot < 0: the card is in a district
static int presence_of(const State& s, int p, int inst, int slot) {
    int c = s.pl[p].deck[inst], v = CD[c][3];
    if (slot >= 0) {
        if (has_forged(s, p, 27, slot)) v++;                    // "Baz" Illisk
        v += adj_forged(s, p, slot, 111);                       // Dragon's Hoard
        if (c == 46 && row_of(slot) == 0) v += 4;               // Transit Station, front row
        if (c == 89 && path_of(slot) == 2) v += 3;              // Shardwinner, Network path
    }
    if (c == 101 && s.pl[p].heat < s.pl[1 - p].heat) v += 4;    // Canalside Bazaar
    const Eng* e = eng(s);
    if (e && e->def == p && e->inst == inst) v += e->mp;
    return v < 0 ? 0 : v;
}
static int collect_shards(const State& s, int p, int slot) {
    int c = s.pl[p].deck[s.pl[p].grid[slot].inst], v = CD[c][5];
    if (c == 89 && path_of(slot) == 1) v++;                     // Shardwinner, Council path
    if (c == 116 && row_of(slot) == 2) v++;                     // Marauder's Market, back row
    return v;
}

// ------------------------------------------------------------------ asking
static void ask(State& s, int player, int kind, int card = 0) {
    s.legal[0] = s.legal[1] = s.legal[2] = s.legal[3] = 0;
    s.waiting = 1; s.dplayer = (u8)player; s.dkind = (u8)kind; s.dcard = (u8)card;
}
static inline void opt(State& s, int a) { s.legal[a >> 6] |= 1ull << (a & 63); }
static inline bool is_legal(const State& s, int a) { return a >= 0 && a < NA && ((s.legal[a >> 6] >> (a & 63)) & 1); }
static int count_legal(const State& s, int* only) {
    int n = 0;
    for (int a = 0; a < NA; a++) if ((s.legal[a >> 6] >> (a & 63)) & 1) { if (only) *only = a; n++; }
    return n;
}
static int opt_cards(State& s, int p, const i8* list, int n, int typemask = 0x3e, int except = -1) {
    int k = 0;
    for (int i = 0; i < n; i++) if (list[i] != except && ((typemask >> ctype(s.pl[p].deck[list[i]])) & 1)) { opt(s, A_CARD + s.pl[p].deck[list[i]] - 1); k++; }
    return k;
}
// the instance in `list` showing the chosen card
static int chosen_inst(const State& s, int p, const i8* list, int n, int except = -1) {
    int c = s.choice - A_CARD + 1;
    for (int i = 0; i < n; i++) if (list[i] != except && s.pl[p].deck[list[i]] == c) return list[i];
    return -1;
}
static Frame& push(State& s, int type, int p, int a = 0, int b = 0, int c = 0, int x = 0) {
    if (s.nf >= MAXF) { s.winner = 2; return s.st[MAXF - 1]; }            // runaway nesting: call it a draw
    Frame& f = s.st[s.nf++];
    f = Frame{(u8)type, 0, (u8)p, (u8)a, (u8)b, (u8)c, 0, 0, (short)x, 0};
    return f;
}
static inline void pop(State& s) { s.nf--; }

// forged / exhausted masks of a player's grid, used all over the effects
enum { M_ANY = 1, M_FORGED = 2, M_UNFORGED = 4, M_READY = 8 };
static bool slot_is(const State& s, int p, int i, int m) {
    const Slot& g = s.pl[p].grid[i];
    if (g.inst < 0) return false;
    if ((m & M_FORGED) && !g.forged) return false;
    if ((m & M_UNFORGED) && g.forged) return false;
    if ((m & M_READY) && g.exh) return false;
    return true;
}
static int count_slots(const State& s, int p, int m, int rowmask = 7, int pathmask = 7, int except = -1) {
    int n = 0;
    for (int i = 0; i < 9; i++) if (i != except && ((rowmask >> row_of(i)) & 1) && ((pathmask >> path_of(i)) & 1) && slot_is(s, p, i, m)) n++;
    return n;
}
// options: slots of player q's grid, as seen by the asking player `asker`
static int opt_slots(State& s, int asker, int q, int m, int rowmask = 7, int pathmask = 7, int except = -1) {
    int n = 0;
    for (int i = 0; i < 9; i++) if (i != except && ((rowmask >> row_of(i)) & 1) && ((pathmask >> path_of(i)) & 1) && slot_is(s, q, i, m)) {
        opt(s, (asker == q ? A_SLOT : A_OSLOT) + i); n++;
    }
    return n;
}
static inline int chosen_slot(const State& s) { return s.choice >= A_OSLOT ? s.choice - A_OSLOT : s.choice - A_SLOT; }

static void do_forge(State& s, int p, int slot) {
    Slot& g = s.pl[p].grid[slot];
    g.forged = 1; s.pl[p].vis[g.inst] = 1;
    int c = s.pl[p].deck[g.inst];
    if (CD[c][6] && !g.cache) g.cache = CD[c][6];               // Cache X
    add_event(s, TR_FORGED, p, slot, g.inst);
}
static void do_stage(State& s, int p, int inst, int slot, int forged) {
    Player& P = s.pl[p];
    Slot& g = P.grid[slot];
    if (g.inst >= 0) { if (g.forged) to_scrap(s, p, g.inst); else to_archives(s, p, g.inst); }
    detach(s, p, inst);
    P.grid[slot] = Slot{(i8)inst, 0, 0, 0, 0, 0};
    if (forged) do_forge(s, p, slot);
    else add_event(s, TR_STAGED, p, slot, inst);
}
static bool has_stageable(const State& s, int p) {
    for (int i = 0; i < s.pl[p].nhand; i++) if (ctype(s.pl[p].deck[s.pl[p].hand[i]]) != T_MOMENT) return true;
    return false;
}

#include "effects.h"

// ------------------------------------------------------------------ reactions
// Adds q's usable reactions to trigger `t` as options.  ctx: the slot / instance the trigger is about.
// spent: sources (grid slot, 9 = seeker) that already reacted to this trigger
static int react_opts(State& s, int t, int q, int ctx, bool add, int spent = 0) {
    Player& P = s.pl[q];
    int n = 0;
    if (t == TR_FORGED || t == TR_STAGED) {
        // only the card itself (forged) or a moment of the stager (staged)
        if (t == TR_FORGED) {
            if (P.grid[ctx].inst >= 0 && !((spent >> ctx) & 1) && can_use(s, q, ctx, P.deck[P.grid[ctx].inst], K_REACT, t, ctx)) { if (add) opt(s, A_USE + ctx); n++; }
            for (int i = 0; i < 9; i++)                              // Emperor Drejj: after you forge any card
                if (i != ctx && P.grid[i].inst >= 0 && P.grid[i].forged && P.deck[P.grid[i].inst] == 64 && !((spent >> i) & 1)) { if (add) opt(s, A_USE + i); n++; }
            return n;
        }
    } else {
        if (!((spent >> SEEKER) & 1) && can_use(s, q, SEEKER, P.seeker, K_REACT, t, ctx)) { if (add) opt(s, A_USE + SEEKER); n++; }
        for (int i = 0; i < 9; i++) if (P.grid[i].inst >= 0 && P.grid[i].forged && !((spent >> i) & 1) && can_use(s, q, i, P.deck[P.grid[i].inst], K_REACT, t, ctx)) { if (add) opt(s, A_USE + i); n++; }
    }
    for (int i = 0; i < P.nhand; i++) {
        int c = P.deck[P.hand[i]];
        if (ctype(c) == T_MOMENT && P.shards >= CD[c][1] && can_use(s, q, SRC_HAND, c, K_REACT, t, ctx)) { if (add) opt(s, A_CARD + c - 1); n++; }
    }
    return n;
}
static void fr_react(State& s, Frame& f) {              // p: whose turn to react, a: trigger, c: passes, x: ctx, b: only this player (+1) or 0; y, d|e<<8: spent sources of player 0, 1
    if (f.step == 1) {
        f.step = 0;
        if (s.choice == A_PASS) { f.c++; f.p ^= 1; }
        else {
            f.c = 0;
            Player& P = s.pl[f.p];
            if (s.choice >= A_CARD) {
                int inst = chosen_inst(s, f.p, P.hand, P.nhand);
                Frame& m = push(s, F_MOMENT, f.p, K_REACT, f.a, 0, inst); m.y = f.x;
            } else {
                int src = s.choice - A_USE;
                if (f.p == 0) f.y |= (short)(1 << src); else { int m = (f.d | (f.e << 8)) | (1 << src); f.d = (u8)m; f.e = (u8)(m >> 8); }
                int c = src == SEEKER ? P.seeker : P.deck[P.grid[src].inst];
                Frame& e = push(s, F_EFFECT, f.p, K_REACT, src, c, f.x); e.d = f.a;
            }
            return;
        }
    }
    while (true) {
        if (f.c >= 2 || s.winner >= 0) { pop(s); return; }
        if (f.b && f.p != f.b - 1) { f.c++; f.p ^= 1; continue; }
        int spent = f.p == 0 ? f.y : (f.d | (f.e << 8));
        if (react_opts(s, f.a, f.p, f.x, false, spent) == 0) { f.c++; f.p ^= 1; continue; }
        ask(s, f.p, D_REACT, f.a);
        opt(s, A_PASS);
        react_opts(s, f.a, f.p, f.x, true, spent);
        f.step = 1;
        return;
    }
}
static void open_react(State& s, int t, int first, int ctx, int only = -1) {
    if (react_opts(s, t, 0, ctx, false) + react_opts(s, t, 1, ctx, false) == 0) return;
    Frame& f = push(s, F_REACT, first, t, only + 1, 0, ctx);
    (void)f;
}

// ------------------------------------------------------------------ moments, staging, shifting
static void fr_moment(State& s, Frame& f) {             // p, a: kind, b: trigger, x: instance, y: ctx
    Player& P = s.pl[f.p];
    int c = P.deck[f.x];
    if (f.step == 0) {
        P.shards -= CD[c][1];
        detach(s, f.p, f.x);
        P.vis[f.x] = 1;
        f.step = 1;
        Frame& e = push(s, F_EFFECT, f.p, f.a, SRC_HAND, c, f.y); e.d = f.b; e.y = f.x;
        return;
    }
    // the moment may have been moved by its own effect; only scrap it if it is nowhere
    bool somewhere = find(P.arch, P.narch, f.x) >= 0 || find(P.net, P.nnet, f.x) >= 0 || find(P.hand, P.nhand, f.x) >= 0;
    if (!somewhere) { P.scrap[P.nscrap++] = (i8)f.x; add_event(s, TR_PLAYED, f.p, 0, f.x); }
    pop(s);
}
static void fr_stage(State& s, Frame& f) {              // p, a: forged, b: optional, x: instance or -1; ret = 1 if staged
    Player& P = s.pl[f.p];
    if (f.step == 0) {
        s.ret = 0;
        if (f.x >= 0) f.step = 2;
        else {
            if (!has_stageable(s, f.p)) { pop(s); return; }
            ask(s, f.p, D_STAGE_CARD);
            if (f.b) opt(s, A_PASS);
            opt_cards(s, f.p, P.hand, P.nhand, 0x1c);
            f.step = 1; return;
        }
    }
    if (f.step == 1) {
        if (s.choice == A_PASS) { pop(s); return; }
        f.x = (short)chosen_inst(s, f.p, P.hand, P.nhand);
        f.step = 2;
    }
    if (f.step == 2) {
        ask(s, f.p, D_STAGE_SLOT, P.deck[f.x]);
        for (int i = 0; i < 9; i++) opt(s, A_SLOT + i);
        f.step = 3; return;
    }
    do_stage(s, f.p, f.x, s.choice - A_SLOT, f.a);
    s.ret = 1;
    pop(s);
}
static void fr_shift(State& s, Frame& f) {              // p: who chooses, a: slot + 1 or 0 to choose, b: optional, c: 1 = in the rival's grid, d: which cards (mask)
    int q = f.c ? 1 - f.p : f.p, base = f.c ? A_OSLOT : A_SLOT, m = f.d ? f.d : M_ANY;
    if (f.step == 0) {
        if (f.a) f.step = 2;
        else {
            if (!count_slots(s, q, m)) { pop(s); return; }
            ask(s, f.p, D_SHIFT_FROM);
            if (f.b) opt(s, A_PASS);
            opt_slots(s, f.p, q, m);
            f.step = 1; return;
        }
    }
    if (f.step == 1) {
        if (s.choice == A_PASS) { pop(s); return; }
        f.a = (u8)(chosen_slot(s) + 1); f.step = 2;
    }
    if (f.step == 2) {
        const Slot& g = s.pl[q].grid[f.a - 1];
        if (g.inst < 0) { pop(s); return; }
        ask(s, f.p, D_SHIFT_TO, (q == f.p || g.forged || s.pl[q].vis[g.inst]) ? s.pl[q].deck[g.inst] : 0);
        if (f.b) opt(s, A_PASS);
        for (int i = 0; i < 9; i++) if (adjacent(i, f.a - 1)) opt(s, base + i);
        f.step = 3; return;
    }
    if (s.choice != A_PASS) {
        int to = chosen_slot(s);
        swap_slots(s, q, f.a - 1, to);
        for (int k = 0; k < s.nen; k++) if (s.en[k].where == W_GRID && s.en[k].def == q) {        // an engaged card keeps being engaged
            if (s.en[k].slot == f.a - 1) s.en[k].slot = (u8)to; else if (s.en[k].slot == to) s.en[k].slot = (u8)(f.a - 1);
        }
    }
    pop(s);
}

// ------------------------------------------------------------------ instant windows
static int instant_opts(State& s, int q, bool add) {
    Player& P = s.pl[q];
    int n = 0;
    if (!P.seeker_exh && (CD[P.seeker][4] || CD[P.seeker][5])) { if (add) opt(s, A_COLLECT + SEEKER); n++; }
    if (can_use(s, q, SEEKER, P.seeker, K_INST, 0, 0)) { if (add) opt(s, A_USE + SEEKER); n++; }
    for (int i = 0; i < 9; i++) {
        const Slot& g = P.grid[i];
        if (g.inst < 0) continue;
        int c = P.deck[g.inst];
        if (!g.forged) { if (P.shards >= cost_of(s, q, i)) { if (add) opt(s, A_FORGE + i); n++; } continue; }
        if (!g.exh && (ctype(c) == T_AGENT || ctype(c) == T_SOURCE) && (CD[c][4] || collect_shards(s, q, i))) { if (add) opt(s, A_COLLECT + i); n++; }
        if (can_use(s, q, i, c, K_INST, 0, 0)) { if (add) opt(s, A_USE + i); n++; }
    }
    for (int i = 0; i < P.nhand; i++) {
        int c = P.deck[P.hand[i]];
        if (ctype(c) == T_MOMENT) { if (P.shards >= CD[c][1] && can_use(s, q, SRC_HAND, c, K_INST, 0, 0)) { if (add) opt(s, A_CARD + c - 1); n++; } }
        else if (CD[c][8] && P.shards >= CD[c][8]) { if (add) opt(s, A_CARD + c - 1); n++; }            // Rush X
    }
    return n;
}
static void fr_window(State& s, Frame& f) {             // p: whose turn, c: passes, e: instants done, b: only this player (+1) or 0
    if (f.step == 1) {
        f.step = 0;
        Player& P = s.pl[f.p];
        int a = s.choice;
        if (a == A_PASS) { f.c++; f.p ^= 1; }
        else {
            f.c = 0; f.e++;
            if (a >= A_CARD) {
                int inst = chosen_inst(s, f.p, P.hand, P.nhand), c = P.deck[inst];
                if (ctype(c) == T_MOMENT) push(s, F_MOMENT, f.p, K_INST, 0, 0, inst);
                else { P.shards -= CD[c][8]; push(s, F_STAGE, f.p, 1, 0, 0, inst); }
            } else if (a >= A_USE) {
                int src = a - A_USE;
                push(s, F_EFFECT, f.p, K_INST, src, src == SEEKER ? P.seeker : P.deck[P.grid[src].inst], 0);
            } else if (a >= A_COLLECT) {
                int src = a - A_COLLECT;
                if (src == SEEKER) { P.seeker_exh = 1; gain(s, f.p, CD[P.seeker][5]); draw(s, f.p, CD[P.seeker][4]); }
                else { int c = P.deck[P.grid[src].inst]; P.grid[src].exh = 1; gain(s, f.p, collect_shards(s, f.p, src)); draw(s, f.p, CD[c][4]); }
            } else {
                int i = a - A_FORGE;
                P.shards -= cost_of(s, f.p, i);
                do_forge(s, f.p, i);
            }
            return;
        }
    }
    while (true) {
        if (f.c >= (f.b ? 1 : 2) || f.e >= 40 || s.winner >= 0) { pop(s); return; }
        if (instant_opts(s, f.p, false) == 0) { f.c++; f.p ^= 1; continue; }
        ask(s, f.p, D_WINDOW);
        opt(s, A_PASS);
        instant_opts(s, f.p, true);
        f.step = 1;
        return;
    }
}

// ------------------------------------------------------------------ engaging a card
static void end_engage(State& s) { s.nen--; pop(s); }
static void fr_engage(State& s, Frame& f) {             // p: attacker, a: 0 confront / 1 discover, b: where, c: slot, x: instance
    int att = f.p, def = 1 - att;
    Player& A = s.pl[att];
    Player& D = s.pl[def];
    if (f.step == 0) {
        if (s.nen >= 4) { pop(s); return; }
        Eng& e = s.en[s.nen++];
        e = Eng{f.a, f.b, (u8)att, (u8)def, f.c, D.deck[f.x], 0, 0, 0, 0, (i8)f.x, 0, 0};
        if (f.a) D.vis[f.x] = 1;
        f.step = 1;
        if (f.a && ctype(e.cid) == T_MOMENT && (f.b == W_NET || f.b == W_COUNCIL)) { open_react(s, TR_DISC_MOMENT, att, f.x, att); if (s.st[s.nf - 1].type != F_ENGAGE) return; }
    }
    Eng& e = s.en[s.nen - 1];
    int c = e.cid;
    if (f.step == 1) { f.step = 2; if (!e.gone) { open_react(s, TR_ENGAGE, def, f.x); if (s.st[s.nf - 1].type != F_ENGAGE) return; } }
    if (f.step == 2) {
        if (e.gone || e.avoid || s.winner >= 0) { end_engage(s); return; }
        int k = f.a ? K_DISC : K_CONF;
        if (!can_use(s, def, f.b == W_GRID ? f.c : SRC_DISTRICT, c, k, 0, f.x)) f.step = 7;
        else if (ability_asks(c, k)) { ask(s, def, D_ABILITY, c); opt(s, A_PASS); opt(s, A_YES); f.step = 3; return; }
        else f.step = 4;
    }
    if (f.step == 3) f.step = s.choice == A_YES ? 4 : 7;
    if (f.step == 4) { f.step = 5; open_react(s, TR_ABILITY, att, f.x, att); if (s.st[s.nf - 1].type != F_ENGAGE) return; }
    if (f.step == 5) {
        if (e.cancel) f.step = 7;
        else {
            f.step = 6;
            Frame& ef = push(s, F_EFFECT, def, f.a ? K_DISC : K_CONF, f.b == W_GRID ? f.c : SRC_DISTRICT, c, f.x); ef.y = f.x;
            return;
        }
    }
    if (f.step == 6) {
        f.step = 16;
        if (f.a && !e.gone && !e.again) {                        // Vulu-Malu may resolve the discover ability again
            open_react(s, TR_AFTER_DISC, def, f.x, def);
            if (s.st[s.nf - 1].type != F_ENGAGE) return;
        }
    }
    if (f.step == 16) {
        f.step = 7;
        if (e.again == 1 && !e.gone && can_use(s, def, f.b == W_GRID ? f.c : SRC_DISTRICT, c, K_DISC, 0, f.x)) {
            e.again = 2;
            Frame& ef = push(s, F_EFFECT, def, K_DISC, f.b == W_GRID ? f.c : SRC_DISTRICT, c, f.x); ef.y = f.x;
            return;
        }
    }
    if (f.step == 7) {
        if (e.gone || s.winner >= 0) { end_engage(s); return; }
        if (!f.a && f.b == W_GRID && !f.d && ctype(c) == T_OBSTACLE && adj_forged(s, def, e.slot, 97)) {      // Celestial Ball gives adjacent obstacles a confront ability
            f.d = 1;
            push(s, F_EFFECT, def, K_CONF, e.slot, 97, f.x);
            return;
        }
        if (!f.a && f.b == W_GRID && s.dv.on && s.dv.end) { end_engage(s); return; }      // an ability ended the delve
        f.step = 9;
        if (!f.a) {                                              // barrier
            int b = barrier_of(s, def, e.slot);
            if (b > 0) {
                if (A.shards >= b) { ask(s, att, D_BARRIER, c); opt(s, A_PASS); opt(s, A_YES); f.e = (u8)b; f.step = 8; return; }
                f.step = 8; s.choice = A_PASS;
            }
        }
    }
    if (f.step == 8) {
        if (s.choice == A_YES) { A.shards -= f.e; f.step = 9; }
        else {
            s.dv.end = 1;
            if (c == 49) archive_top(s, att, 2);                 // Rookery Muscle
            end_engage(s); return;
        }
    }
    if (f.step == 9) {
        if (e.gone) { end_engage(s); return; }
        bool can = !(ctype(c) == T_MOMENT && f.b != W_ARCH);
        int cost = f.b == W_ARCH ? 0 : presence_of(s, def, f.x, f.b == W_GRID ? e.slot : -1);
        int ink = f.b == W_ARCH ? count_forged(s, def, 79) : 0;  // Inkoid Redactors: 1 shard and the bottom card of your Network on top
        cost += ink;
        if (!can || A.shards < cost || A.nnet < ink || !cipher_ok(s, att, c)) { end_engage(s); return; }
        ask(s, att, D_SCRAP, c); opt(s, A_PASS); opt(s, A_YES);
        f.e = (u8)cost; f.step = 10; return;
    }
    if (f.step == 10) {
        if (s.choice != A_YES) { end_engage(s); return; }
        A.shards -= f.e;
        if (f.b == W_ARCH) archive_bottom(s, att, count_forged(s, def, 79));
        f.step = 11;
        if (has_cipher(c)) { push(s, F_CIPHER, att, 0, 0, c, 0); return; }
    }
    if (f.step == 11) {
        if (!e.gone) {
            if (f.b != W_ARCH && CD[c][7]) gain(s, def, CD[c][7]);                 // Refund X
            to_scrap(s, def, f.x);
        }
        end_engage(s);
    }
}

// Discover n cards from a district, one at a time, setting each aside; then put the rest back.
static void fr_distdisc(State& s, Frame& f) {           // p: discovering player, a: where, b: how many, e: base of the aside pile
    int def = 1 - f.p;
    Player& D = s.pl[def];
    if (f.step == 0) { f.e = D.naside; f.step = 1; }
    if (f.step == 1) {
        u8& n = f.a == W_NET ? D.nnet : f.a == W_COUNCIL ? D.nhand : D.narch;
        i8* z = f.a == W_NET ? D.net : f.a == W_COUNCIL ? D.hand : D.arch;
        if (f.b > 0 && n > 0 && s.winner < 0 && !(s.dv.on && s.dv.end && f.d)) {
            int idx = f.a == W_NET ? (f.c ? 0 : n - 1) : rndn(s, n);
            int inst = z[idx];
            rm(z, n, idx);
            D.aside[D.naside++] = (i8)inst;
            f.b--;
            push(s, F_ENGAGE, f.p, 1, f.a, 0, inst);
            return;
        }
        // back where they came from; the Network keeps its order
        while (D.naside > f.e) {
            int inst = D.aside[--D.naside];
            if (f.a == W_NET && f.c) { for (int i = D.nnet; i > 0; i--) D.net[i] = D.net[i - 1]; D.net[0] = (i8)inst; D.nnet++; }
            else if (f.a == W_NET) D.net[D.nnet++] = (i8)inst;
            else if (f.a == W_COUNCIL) D.hand[D.nhand++] = (i8)inst;
            else D.arch[D.narch++] = (i8)inst;
        }
        pop(s);
    }
}

// ------------------------------------------------------------------ delving
static void fr_breach(State& s, Frame& f) {             // p: attacker
    int att = f.p, def = 1 - att;
    Delve& d = s.dv;
    if (f.step == 0) { d.appr = 1; f.step = 1; push(s, F_WINDOW, def); return; }
    if (f.step == 1) {
        d.appr = 0;
        if (d.end || d.redir) { pop(s); return; }
        int cost = 1 + s.pl[def].heat;
        f.step = 3;
        if (s.pl[att].shards >= cost) { ask(s, att, D_HEAT); opt(s, A_PASS); opt(s, A_YES); f.e = (u8)cost; f.step = 2; return; }
    }
    if (f.step == 2) { if (s.choice == A_YES) { s.pl[att].shards -= f.e; s.pl[def].heat++; } f.step = 3; }
    if (f.step == 3) {
        d.n = s.pl[def].heat;
        f.step = 4;
        open_react(s, TR_BEGIN_DISC, att, 0, att);
        if (s.st[s.nf - 1].type != F_BREACH) return;
    }
    if (f.step == 4) {
        f.step = 5;
        { Frame& dd = push(s, F_DISTDISC, att, d.path == 0 ? W_ARCH : d.path == 1 ? W_COUNCIL : W_NET, d.n); dd.c = d.bot; d.bot = 0; }
        return;
    }
    if (f.step == 5) {
        f.step = 6;
        open_react(s, TR_COMPLETE, def, 0);
        if (s.st[s.nf - 1].type != F_BREACH) return;
    }
    d.end = 1;
    pop(s);
}
static void fr_delve(State& s, Frame& f) {              // p: attacker, a: path
    int att = f.p, def = 1 - att;
    Delve& d = s.dv;
    while (true) {
        switch (f.step) {
        case 0: d = Delve{1, (u8)att, 0, f.a, 0, 0, 0, 0}; f.step = 1; break;
        case 1:
            if (d.end || s.winner >= 0) { f.step = 9; break; }
            d.redir = 0; d.avoid = 0;
            if (++f.e > 30) { f.step = 9; break; }                            // redirect loops
            if (d.row == 3) { f.step = 8; push(s, F_BREACH, att); return; }
            d.appr = 1; f.step = 2;
            if (d.row > 0 && s.pl[def].grid[d.row * 3 + d.path].inst < 0) break;       // an empty slot past the first: no window
            push(s, F_WINDOW, def);
            return;
        case 2: {
            d.appr = 0;
            if (d.end) { f.step = 9; break; }
            if (d.redir) { f.step = 1; break; }
            if (d.avoid) { d.avoid = 0; f.step = 5; break; }
            int slot = d.row * 3 + d.path;
            const Slot& g = s.pl[def].grid[slot];
            if (g.inst < 0) { f.step = 5; break; }
            if (g.forged && !g.exh) { f.step = 5; push(s, F_ENGAGE, att, 0, W_GRID, slot, g.inst); return; }
            ask(s, att, D_ENCOUNTER, g.forged ? s.pl[def].deck[g.inst] : 0);
            opt(s, A_PASS); opt(s, A_YES);
            f.step = 3; f.b = (u8)slot;
            return;
        }
        case 3: {
            f.step = 5;
            const Slot& g = s.pl[def].grid[f.b];
            if (s.choice == A_YES && g.inst >= 0) { push(s, F_ENGAGE, att, g.forged ? 0 : 1, W_GRID, f.b, g.inst); return; }
            break;
        }
        case 5:
            if (d.end || s.winner >= 0) { f.step = 9; break; }
            f.step = 6;
            open_react(s, TR_PASS, def, d.row * 3 + d.path);
            if (s.st[s.nf - 1].type != F_DELVE) return;
            break;
        case 6:
            if (d.end) { f.step = 9; break; }
            if (d.redir) { f.step = 1; break; }
            if (s.pl[def].grid[d.row * 3 + d.path].inst < 0) { d.row++; f.step = 1; break; }   // past an empty slot: on it goes
            ask(s, att, D_CONTINUE); opt(s, A_PASS); opt(s, A_YES);
            f.step = 7;
            return;
        case 7:
            if (s.choice != A_YES) { f.step = 9; break; }
            d.row++; f.step = 1;
            break;
        case 8:
            f.step = (d.redir && !d.end) ? 1 : 9;
            break;
        default:
            for (int p = 0; p < 2; p++) for (int i = 0; i < 9; i++) s.pl[p].grid[i].tb = 0;
            d.on = 0; d.appr = 0;
            pop(s);
            return;
        }
    }
}

// ------------------------------------------------------------------ actions, refresh, the game
static int action_opts(State& s, int p) {
    Player& P = s.pl[p];
    opt(s, A_SHARD); opt(s, A_DRAW);
    if (P.acted) for (int k = 0; k < 3; k++) opt(s, A_DELVE + k);
    if (can_use(s, p, SEEKER, P.seeker, K_ACT, 0, 0)) opt(s, A_USE + SEEKER);
    for (int i = 0; i < 9; i++) if (P.grid[i].inst >= 0) {
        opt(s, A_SHIFT + i);
        if (P.grid[i].forged && can_use(s, p, i, P.deck[P.grid[i].inst], K_ACT, 0, 0)) opt(s, A_USE + i);
    }
    for (int i = 0; i < P.nhand; i++) {
        int c = P.deck[P.hand[i]];
        if (ctype(c) != T_MOMENT) opt(s, A_CARD + c - 1);
        else if (P.shards >= CD[c][1] && P.actions >= action_cost(c) && can_use(s, p, SRC_HAND, c, K_ACT, 0, 0)) opt(s, A_CARD + c - 1);
    }
    return 0;
}
static void fr_action(State& s, Frame& f) {
    Player& P = s.pl[f.p];
    if (f.step == 0) { ask(s, f.p, D_ACTION); action_opts(s, f.p); f.step = 1; return; }
    if (f.step == 1) {
        int a = s.choice;
        f.step = 2;
        P.acted = 1;
        if (a >= A_CARD) {
            int inst = chosen_inst(s, f.p, P.hand, P.nhand), c = P.deck[inst];
            if (ctype(c) == T_MOMENT) { P.actions -= action_cost(c); push(s, F_MOMENT, f.p, K_ACT, 0, 0, inst); }
            else { P.actions--; push(s, F_STAGE, f.p, 0, 0, 0, inst); }
            return;
        }
        P.actions--;
        if (a == A_SHARD) gain(s, f.p, 1);
        else if (a == A_DRAW) draw1(s, f.p);
        else if (a >= A_SHIFT) { push(s, F_SHIFT, f.p, a - A_SHIFT + 1); return; }
        else if (a >= A_USE) { int src = a - A_USE; push(s, F_EFFECT, f.p, K_ACT, src, src == SEEKER ? P.seeker : P.deck[P.grid[src].inst], 0); return; }
        else { push(s, F_DELVE, f.p, a - A_DELVE); return; }
    }
    pop(s);
}
static void fr_refresh(State& s, Frame& f) {
    if (f.step == 0) {
        bool stuck[2];
        for (int p = 0; p < 2; p++) {
            Player& P = s.pl[p];
            P.actions = (u8)(3 + count_forged(s, p, 98));            // Pax Observatory
            gain(s, p, 1);
            if (P.shards > 10) P.shards = 10;
            stuck[p] = !draw1(s, p);
        }
        if (stuck[0] || stuck[1]) { s.winner = (i8)(stuck[0] && stuck[1] ? 2 : stuck[0] ? 1 : 0); return; }
        f.p = s.first; f.step = 1; f.c = 0;
    }
    while (f.step == 1 || f.step == 2) {
        Player& P = s.pl[f.p];
        if (f.step == 2) { to_archives(s, f.p, chosen_inst(s, f.p, P.hand, P.nhand)); f.step = 1; }
        if (P.nhand > 5 + count_forged(s, f.p, 99)) {      // Hoarder's Array
            ask(s, f.p, D_LIMIT); opt_cards(s, f.p, P.hand, P.nhand); f.step = 2; return; }
        if (f.c++) break;
        f.p ^= 1;
    }
    for (int p = 0; p < 2; p++) {
        s.pl[p].seeker_exh = 0;
        for (int i = 0; i < 9; i++) { s.pl[p].grid[i].exh = 0; s.pl[p].grid[i].used = 0; }
    }
    s.first ^= 1;
    if (++s.round > MAXROUND) s.winner = 2;
    pop(s);
}
static void fr_mull(State& s, Frame& f) {
    Player& P = s.pl[f.p];
    if (f.step == 1) {
        if (s.choice != A_PASS) { int inst = chosen_inst(s, f.p, P.hand, P.nhand); detach(s, f.p, inst); P.aside[P.naside++] = (i8)inst; }
        else {
            draw(s, f.p, P.naside);
            while (P.naside) P.net[P.nnet++] = P.aside[--P.naside];
            shuffle_net(s, f.p);
            pop(s); return;
        }
    }
    ask(s, f.p, D_MULLIGAN); opt(s, A_PASS); opt_cards(s, f.p, P.hand, P.nhand);
    f.step = 1;
}
static void fr_game(State& s, Frame& f) {
    switch (f.step) {
    case 0: f.step = 1; push(s, F_MULL, s.first); return;
    case 1: f.step = 2; push(s, F_MULL, 1 - s.first); return;
    case 2:                                                  // a round begins
        for (int p = 0; p < 2; p++) for (int i = 0; i < 9; i++) {
            Slot& g = s.pl[p].grid[i];
            if (g.inst >= 0 && g.forged && s.pl[p].deck[g.inst] == 90 && g.cache) { g.cache--; gain(s, p, 1); }   // Crispy Crawler
        }
        s.actor = s.first; f.step = 3;
        // fall through
    case 3: {                                                // before an action only its player may use instants;
        int a = s.actor;                                     // before the refresh, both
        if (!s.pl[a].actions) a ^= 1;
        f.step = 4;
        if (s.pl[a].actions) push(s, F_WINDOW, a, 0, a + 1); else push(s, F_WINDOW, s.first);
        return;
    }
    default: {
        int a = s.actor;
        if (!s.pl[a].actions) a ^= 1;
        if (!s.pl[a].actions) { f.step = 2; push(s, F_REFRESH, 0); return; }
        s.actor = (u8)(a ^ 1); f.step = 3;
        push(s, F_ACTION, a);
        return;
    }
    }
}

// ------------------------------------------------------------------ driver
static void dispatch(State& s) {
    Frame& f = s.st[s.nf - 1];
    switch (f.type) {
    case F_GAME: fr_game(s, f); break;
    case F_MULL: fr_mull(s, f); break;
    case F_WINDOW: fr_window(s, f); break;
    case F_ACTION: fr_action(s, f); break;
    case F_DELVE: fr_delve(s, f); break;
    case F_BREACH: fr_breach(s, f); break;
    case F_DISTDISC: fr_distdisc(s, f); break;
    case F_ENGAGE: fr_engage(s, f); break;
    case F_REACT: fr_react(s, f); break;
    case F_EFFECT: fr_effect(s, f); break;
    case F_MOMENT: fr_moment(s, f); break;
    case F_REFRESH: fr_refresh(s, f); break;
    case F_CIPHER: fr_cipher(s, f); break;
    case F_STAGE: fr_stage(s, f); break;
    case F_SHIFT: fr_shift(s, f); break;
    }
}
// Events (a card was forged, staged, played, left a grid) open their reaction windows between frame steps.
static bool next_event(State& s) {
    while (s.nev) {
        Event e = s.ev[0];
        for (int i = 1; i < s.nev; i++) s.ev[i - 1] = s.ev[i];
        s.nev--;
        int before = s.nf;
        if (e.type == TR_FORGED) {
            const Slot& g = s.pl[e.p].grid[e.a];
            if (g.inst != e.x || !g.forged) continue;
            int c = s.pl[e.p].deck[g.inst];
            if (c == 55) { if (s.dv.on) s.pl[e.p].grid[e.a].tb += 2; continue; }       // Flooding Thoroughfare
            if (c == 103) { if (s.pl[e.p].heat) s.pl[e.p].heat--; continue; }          // Lost Byway
            open_react(s, TR_FORGED, e.p, e.a, e.p);
        } else if (e.type == TR_STAGED) {
            const Slot& g = s.pl[e.p].grid[e.a];
            if (g.inst != e.x || g.forged) continue;
            open_react(s, TR_STAGED, e.p, e.a, e.p);
        } else if (e.type == TR_LEFT) open_react(s, TR_LEFT, e.p, e.x, e.p);
        else if (e.type == TR_PLAYED) open_react(s, TR_PLAYED, e.p, e.x, e.p);
        if (s.nf != before) return true;
    }
    return false;
}
static void run(State& s) {
    while (s.winner < 0) {
        if (s.waiting) {
            int only = 0, n = count_legal(s, &only);
            if (n == 0) { s.dkind = 255; s.winner = 2; return; }            // a bug: nothing to choose from
            if (n != 1) return;
            s.choice = (short)only; s.waiting = 0; s.fresh = 1;              // a forced choice is made for the player
        }
        if (!s.fresh && next_event(s)) continue;
        s.fresh = 0;
        if (!s.nf) { s.winner = 2; return; }
        dispatch(s);
        if (++s.ndec > 60000) s.winner = 2;
    }
    s.waiting = 0;
}
static void apply(State& s, int a) {
    if (s.winner >= 0 || !s.waiting || !is_legal(s, a)) return;
    s.choice = (short)a; s.waiting = 0; s.fresh = 1;
    s.ndec = 0;
    if (++s.nchoice > MAXCHOICE) { s.winner = 2; return; }
    run(s);
}
// decks: 37 cards each, the seeker first
static void new_game(State& s, const u8* deck0, const u8* deck1, int first, u32 seed) {
    char* z = (char*)&s;
    for (unsigned i = 0; i < sizeof(State); i++) z[i] = 0;
    s.rng = seed * 2654435761u + 977u; if (!s.rng) s.rng = 1;
    for (int k = 0; k < 8; k++) rnd(s);
    s.winner = -1; s.first = (u8)first; s.round = 1;
    for (int p = 0; p < 2; p++) {
        Player& P = s.pl[p];
        const u8* d = p ? deck1 : deck0;
        P.seeker = d[0];
        for (int i = 0; i < ND; i++) { P.deck[i] = d[i + 1]; P.net[i] = (i8)i; }
        P.nnet = ND; P.shards = 5; P.actions = 3;
        for (int i = 0; i < 9; i++) P.grid[i].inst = -1;
        shuffle_net(s, p);
        draw(s, p, 5);
    }
    push(s, F_GAME, 0);
    run(s);
}
