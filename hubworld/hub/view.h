// The state as plain integers, for Python, tests and the browser page.
#pragma once
#include "core.h"

// Everything about a game as integers, for Python and tests.  Per player (offset 200 * p): seeker, seeker exhausted,
// shards, heat, actions, agents secured, then counts of Network, Council, Archives, Scrap; from 10: the 9 grid
// slots x 6 (card or 0, forged, exhausted, cache, known to the rival, instance); from 64: Council cards (36);
// from 100: Archives (36); from 136: Scrap (36); from 172: secured agents (4); 176: top card of the Network.
// From 400: delve on, attacker, row, path; engagement depth, engaged card, its slot, where; first player, actor.
static void view(const State& s, int* o) {
    for (int i = 0; i < 420; i++) o[i] = 0;
    for (int p = 0; p < 2; p++) {
        const Player& P = s.pl[p];
        int* q = o + 200 * p;
        q[0] = P.seeker; q[1] = P.seeker_exh; q[2] = P.shards; q[3] = P.heat; q[4] = P.actions; q[5] = P.nscore;
        q[6] = P.nnet; q[7] = P.nhand; q[8] = P.narch; q[9] = P.nscrap;
        for (int k = 0; k < 9; k++) {
            const Slot& g = P.grid[k];
            if (g.inst < 0) { q[10 + 6 * k + 5] = -1; continue; }
            q[10 + 6 * k] = P.deck[g.inst]; q[11 + 6 * k] = g.forged; q[12 + 6 * k] = g.exh; q[13 + 6 * k] = g.cache;
            q[14 + 6 * k] = P.vis[g.inst]; q[15 + 6 * k] = g.inst;
        }
        for (int k = 0; k < P.nhand; k++) q[64 + k] = P.deck[P.hand[k]];
        for (int k = 0; k < P.narch; k++) q[100 + k] = P.deck[P.arch[k]];
        for (int k = 0; k < P.nscrap; k++) q[136 + k] = P.deck[P.scrap[k]];
        for (int k = 0; k < P.nscore && k < 4; k++) q[172 + k] = s.pl[1 - p].deck[P.score[k]];
        q[176] = P.nnet ? P.deck[P.net[P.nnet - 1]] : 0;
    }
    o[400] = s.dv.on; o[401] = s.dv.att; o[402] = s.dv.row; o[403] = s.dv.path;
    const Eng* e = eng(s);
    o[404] = s.nen; o[405] = e ? e->cid : 0; o[406] = e ? e->slot : 0; o[407] = e ? e->where : 0;
    o[408] = s.first; o[409] = s.actor;
}
