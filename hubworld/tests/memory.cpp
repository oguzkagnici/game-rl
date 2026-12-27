// g++ -std=c++17 tests/memory.cpp -o /tmp/hub-memory && /tmp/hub-memory
#include "../hub/search.h"
#include <cassert>

static float feature(const State& s, int id) {
    u16 idx[XK];
    float val[XK], total = 0;
    features(s, idx, val);
    for (int i = 0; i < XK; ++i) if (idx[i] == id) total += val[i];
    return total;
}

int main() {
    for (int me = 0; me < 2; ++me) {
        State s{};
        for (Player& p : s.pl) for (Slot& slot : p.grid) slot.inst = -1;
        s.dplayer = me;
        Player& r = s.pl[1 - me];
        r.deck[0] = 12; r.deck[1] = 13; r.deck[2] = 14;
        r.arch[0] = 0; r.narch = 1;
        r.net[0] = 1; r.net[1] = 2; r.nnet = 2;
        assert(!feature(s, X_KARCH + 12));
        assert(!feature(s, X_KNET + 13));
        assert(!feature(s, X_KTOP + 14));
        r.vis[0] = r.vis[1] = 1;
        assert(feature(s, X_KARCH + 12) == 1);
        assert(feature(s, X_KNET + 13) == 1);
        assert(!feature(s, X_KTOP + 13));
        assert(!feature(s, X_KTOP + 14));
        r.vis[2] = 1;
        assert(feature(s, X_KTOP + 14) == 1);
        r.net[1] = 0; r.arch[0] = 2;
        assert(!feature(s, X_KARCH + 12));
        assert(feature(s, X_KTOP + 12) == 1);
        assert(feature(s, X_KARCH + 14) == 1);
        g_forget_arch = 1;
        assert(!feature(s, X_KARCH + 14));
        assert(!feature(s, X_KTOP + 12));
        g_forget_arch = 0;
    }
}
