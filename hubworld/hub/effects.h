// Card abilities of the four Prime Collective starter decks (88 cards).  Included by core.h.
// K(card number, kind).  For confront / discover abilities the owner p is the defender and 1 - p engages.
#pragma once
#define K(c, k) ((c) * 8 + (k))

static int action_cost(int c) { return c == 147 ? 2 : 1; }           // Calling in Favors costs two actions
static bool has_cipher(int c) {
    switch (c) { case 10: case 13: case 16: case 19: case 21: case 24: case 31: case 32: case 35: case 76: case 80: case 104: return true; }
    return false;
}
// abilities with a cost the defender may not want to pay: ask first
static bool ability_asks(int c, int k) {
    switch (K(c, k)) { case K(20, K_DISC): case K(35, K_CONF): case K(38, K_CONF): case K(38, K_DISC): case K(39, K_DISC):
                       case K(62, K_CONF): case K(65, K_DISC): return true; }
    return false;
}
static bool scrap_has(const State& s, int p, int typemask, int except = -1) {
    const Player& P = s.pl[p];
    for (int i = 0; i < P.nscrap; i++) if (P.scrap[i] != except && ((typemask >> ctype(P.deck[P.scrap[i]])) & 1)) return true;
    return false;
}
static bool forged_cheap(const State& s, int q, int maxcost, int except_p, int except_slot) {
    for (int i = 0; i < 9; i++) if (!(q == except_p && i == except_slot) && slot_is(s, q, i, M_FORGED) && cost_of(s, q, i) <= maxcost) return true;
    return false;
}

static bool can_use(const State& s, int p, int src, int c, int kind, int trig, int ctx) {
    const Player& P = s.pl[p];
    const Player& R = s.pl[1 - p];
    const Delve& d = s.dv;
    const Eng* e = eng(s);
    bool grid = src < 9;
    bool rdy = grid ? (P.grid[src].inst >= 0 && P.grid[src].forged && !P.grid[src].exh) : src == SEEKER ? !P.seeker_exh : true;
    bool mine = d.on && d.att == p && d.appr, theirs = d.on && d.att != p && d.appr;
    bool done = trig == TR_COMPLETE && d.on && d.att == p;             // I completed a breach
    bool eatt = trig == TR_ENGAGE && e && e->att == p, edef = trig == TR_ENGAGE && e && e->def == p;
    switch (K(c, kind)) {
    // seekers
    case K(1, K_REACT): return done && d.path == 0 && rdy && P.nnet > 0;
    case K(3, K_ACT): return rdy && count_slots(s, p, M_READY, 1) > count_slots(s, 1 - p, M_READY, 1);
    case K(5, K_ACT): return rdy && P.heat < R.heat;
    case K(8, K_REACT): return done && rdy;
    // agents
    case K(9, K_REACT): return edef && rdy && P.narch > 0 && ctype(e->cid) != T_MOMENT;
    case K(11, K_INST): return rdy && P.nhand > 0;
    case K(11, K_DISC): return P.nscrap > 0;
    case K(12, K_INST): return theirs && rdy && P.narch > 0;
    case K(13, K_REACT): return done && d.path == 0 && rdy && R.nnet > 0;
    case K(14, K_REACT): return trig == TR_AFTER_DISC && e && e->def == p && rdy && !P.grid[src].used && !e->again;
    case K(14, K_DISC): return P.nnet > 0;
    case K(15, K_REACT): return eatt && e->where == W_GRID && rdy;
    case K(16, K_INST): return rdy && P.seeker_exh;
    case K(17, K_DISC): return grid;
    case K(18, K_REACT): return trig == TR_LEFT && rdy && (P.nnet || R.nnet);
    case K(19, K_ACT): return rdy && has_stageable(s, p);
    case K(20, K_INST): return mine && d.row == 3 && d.path == 2 && rdy;
    case K(20, K_DISC): return count_slots(s, p, M_READY, 1) > 0;
    case K(21, K_INST): return rdy && (P.nnet || R.nnet);
    case K(22, K_ACT): return rdy && P.nhand > R.nhand;
    case K(22, K_DISC): return P.nhand > R.nhand;
    case K(23, K_REACT): return trig == TR_FORGED && ctx == src && (forged_cheap(s, p, 3, p, src) || forged_cheap(s, 1 - p, 3, -1, -1));
    case K(23, K_DISC): return grid && grid_count(s, 1 - p) > 0;
    case K(25, K_REACT): return trig == TR_BEGIN_DISC && d.att == p && d.path == 1 && rdy;
    case K(25, K_DISC): return P.nnet || R.nnet;
    case K(26, K_INST): return rdy && P.nhand > 0;
    case K(27, K_DISC): return grid && grid_count(s, 1 - p) > 0;
    case K(28, K_REACT): return trig == TR_PLAYED && rdy && !P.grid[src].used && find(P.scrap, P.nscrap, ctx) >= 0;
    case K(28, K_DISC): return scrap_has(s, p, 1 << T_MOMENT);
    case K(29, K_INST): return mine && rdy && P.nhand > 0;
    case K(30, K_REACT): return done && rdy;
    case K(30, K_DISC): return true;
    case K(31, K_INST): return mine && d.row == 3 && rdy && has_stageable(s, p);
    case K(32, K_INST): return rdy && P.shards >= 1 && count_slots(s, p, M_ANY, 7, 7, src) >= 2;
    // obstacles
    case K(33, K_CONF): case K(33, K_DISC): return true;
    case K(35, K_CONF): return P.nnet > 0;
    case K(38, K_CONF): return P.shards >= 1 && R.nhand > 0;
    case K(38, K_DISC): return grid && P.shards >= 1 && R.nhand > 0;
    case K(39, K_CONF): return P.narch >= 3;
    case K(39, K_DISC): return P.nnet > 0;
    case K(43, K_CONF): return R.nhand > 0;
    case K(43, K_DISC): return grid && R.nhand > 0;
    case K(47, K_CONF): return grid && P.grid[src].cache > 0;
    case K(54, K_CONF): return src == 4 && has_stageable(s, p);
    case K(54, K_DISC): return grid && P.nnet > 0;
    case K(57, K_REACT): return trig == TR_FORGED && ctx == src;
    case K(61, K_CONF): { for (int i = 0; i < 9; i++) if (adjacent(i, src) && slot_is(s, p, i, M_UNFORGED)) return true; return false; }
    case K(62, K_CONF): return P.heat > 0 && count_slots(s, p, M_UNFORGED | M_READY) > 0;
    case K(65, K_CONF): return true;
    case K(65, K_DISC): return P.nscrap > 0;
    case K(66, K_CONF): return true;
    case K(69, K_CONF): case K(69, K_DISC): return R.nnet > 0;
    case K(71, K_CONF): case K(71, K_DISC): return P.shards < R.shards;
    case K(75, K_CONF): case K(75, K_DISC): return P.heat >= 2 && R.shards > 0;
    case K(76, K_CONF): return grid_count(s, 1 - p) >= 2;
    // sources
    case K(77, K_INST): return rdy && P.narch > 0;
    case K(80, K_INST): return rdy;
    case K(81, K_REACT): return trig == TR_BEGIN_DISC && d.att == p && d.path == 0 && rdy;
    case K(82, K_ACT): return rdy && P.nhand > 0;
    case K(83, K_REACT): return done && rdy && P.nscrap > 0;
    case K(92, K_REACT): return eatt && e->kind == 0 && rdy;
    case K(95, K_INST): return mine && d.row == 3 && rdy && P.grid[src].cache > 0 && R.nnet > 0;
    case K(96, K_INST): return mine && d.row == 3 && d.path == 2 && rdy;
    case K(102, K_REACT): return trig == TR_FORGED && ctx == src && has_stageable(s, p);
    case K(104, K_ACT): return rdy && count_slots(s, p, M_UNFORGED | M_READY) > 0;
    case K(113, K_REACT): return trig == TR_FORGED && ctx == src && grid_count(s, p) >= 2;
    case K(114, K_REACT): return done && d.path == 2 && rdy;
    case K(118, K_REACT): return done && rdy && P.heat >= 2;
    // moments
    case K(122, K_REACT): return trig == TR_STAGED;
    case K(124, K_REACT): return eatt && e->kind == 0 && e->where == W_GRID;
    case K(125, K_ACT): return P.narch > 0;
    case K(128, K_INST): return P.nnet >= 2;
    case K(129, K_REACT): return trig == TR_PASS && d.on && d.att != p;
    case K(132, K_REACT): return eatt && e->where == W_GRID;
    case K(133, K_REACT): return edef && e->kind == 0 && e->where == W_GRID && ctype(e->cid) == T_OBSTACLE;
    case K(135, K_REACT): return done && d.path == 2;
    case K(137, K_ACT): return count_slots(s, p, M_READY, 1) > 0;
    case K(138, K_ACT): return has_stageable(s, p);
    case K(143, K_ACT): return true;
    case K(144, K_INST): return count_slots(s, p, M_FORGED) > 0;
    case K(146, K_INST): return grid_count(s, p) > 0;
    case K(147, K_ACT): return true;
    case K(152, K_REACT): return done && count_slots(s, p, M_UNFORGED | M_READY) > 0 && forged_cheap(s, 1 - p, 4, -1, -1);
    case K(155, K_REACT): return edef && e->where == W_GRID;
    case K(156, K_REACT): return trig == TR_ABILITY && e && e->att == p;
    case K(159, K_ACT): return true;
    case K(161, K_REACT): return trig == TR_DISC_MOMENT && e && e->att == p;
    case K(162, K_INST): return mine && !P.seeker_exh;
    }
    return false;
}

// ------------------------------------------------------------------ ciphers
static bool cipher_ok(const State& s, int att, int c) {
    const Player& A = s.pl[att];
    switch (c) {
    case 10: { int v = 0; for (int i = 0; i < A.nhand; i++) v += CD[A.deck[A.hand[i]]][1]; return v >= 2; }
    case 13: case 35: return count_slots(s, att, M_READY, 7, 1) > 0;
    case 16: return !A.seeker_exh;
    case 19: return count_slots(s, att, M_READY, 1) > 0;
    case 21: return A.actions > 0;
    case 24: return count_slots(s, att, M_READY, 7, 2) > 0;
    case 31: return s.pl[1 - att].heat > 0;
    case 32: return count_slots(s, att, M_ANY, 1) > 0 && count_slots(s, att, M_ANY, 4) > 0;
    case 76: { int v = 0; for (int i = 0; i < 9; i++) if (slot_is(s, att, i, M_FORGED | M_READY)) v += presence_of(s, att, A.grid[i].inst, i); return v >= 4; }
    case 80: return A.narch > 0;
    case 104: return count_slots(s, att, M_UNFORGED | M_READY) > 0;
    }
    return true;
}
static void fr_cipher(State& s, Frame& f) {             // p: engaging player, c: card
    int p = f.p;
    Player& A = s.pl[p];
    switch (f.c) {
    case 10:
        if (f.step == 1) { int inst = chosen_inst(s, p, A.hand, A.nhand); f.e += CD[A.deck[inst]][1]; to_scrap(s, p, inst); }
        if (f.e >= 2 || !A.nhand) break;
        ask(s, p, D_CIPHER, f.c); opt_cards(s, p, A.hand, A.nhand); f.step = 1; return;
    case 13: case 35: case 24: case 19: case 104:
        if (f.step == 1) { A.grid[s.choice - A_SLOT].exh = 1; break; }
        ask(s, p, D_CIPHER, f.c);
        if (f.c == 19) opt_slots(s, p, p, M_READY, 1);
        else if (f.c == 104) opt_slots(s, p, p, M_UNFORGED | M_READY);
        else opt_slots(s, p, p, M_READY, 7, f.c == 24 ? 2 : 1);
        f.step = 1; return;
    case 16: A.seeker_exh = 1; break;
    case 21: if (A.actions) A.actions--; break;
    case 31: if (s.pl[1 - p].heat) { s.pl[1 - p].heat--; A.heat++; } break;
    case 32:
        if (f.step == 0) { ask(s, p, D_CIPHER, f.c); opt_slots(s, p, p, M_ANY, 1); f.step = 1; return; }
        if (f.step == 1) { f.e = (u8)(s.choice - A_SLOT); ask(s, p, D_CIPHER, f.c); opt_slots(s, p, p, M_ANY, 4); f.step = 2; return; }
        swap_slots(s, p, f.e, s.choice - A_SLOT);
        break;
    case 76:
        if (f.step == 1) { int i = s.choice - A_SLOT; f.e += presence_of(s, p, A.grid[i].inst, i); A.grid[i].exh = 1; }
        if (f.e >= 4 || !count_slots(s, p, M_FORGED | M_READY)) break;
        ask(s, p, D_CIPHER, f.c); opt_slots(s, p, p, M_FORGED | M_READY); f.step = 1; return;
    case 80:
        if (f.step == 1) { to_scrap(s, p, chosen_inst(s, p, A.arch, A.narch)); break; }
        ask(s, p, D_CIPHER, f.c); opt_cards(s, p, A.arch, A.narch); f.step = 1; return;
    }
    pop(s);
}

// ------------------------------------------------------------------ abilities
static void ask_redirect(State& s, int p, int c, bool sideways_only) {
    const Delve& d = s.dv;
    ask(s, p, D_REDIRECT, c);
    if (d.path > 0) opt(s, A_POS + d.row * 3 + d.path - 1);
    if (d.path < 2) opt(s, A_POS + d.row * 3 + d.path + 1);
    if (!sideways_only) {
        if (d.row > 0) opt(s, A_POS + (d.row - 1) * 3 + d.path);
        if (d.row < 3) opt(s, A_POS + (d.row + 1) * 3 + d.path);
    }
}
static void do_redirect(State& s) { int pos = s.choice - A_POS; s.dv.row = (u8)(pos / 3); s.dv.path = (u8)(pos % 3); s.dv.redir = 1; }
static void ask_player(State& s, int p, int c, bool me_ok, bool rival_ok) {
    ask(s, p, D_PLAYER, c);
    if (me_ok) opt(s, A_ME);
    if (rival_ok) opt(s, A_RIVAL);
}

static void fr_effect(State& s, Frame& f) {             // p: owner, a: kind, b: source, c: card, d: trigger, x: context, y: instance
    int p = f.p, c = f.c, src = f.b;
    Player& P = s.pl[p];
    Player& R = s.pl[1 - p];
    Eng* e = eng(s);
    Delve& d = s.dv;
#define EXH do { if (src < 9) P.grid[src].exh = 1; else if (src == SEEKER) P.seeker_exh = 1; } while (0)
#define DONE do { pop(s); return; } while (0)
#define NEXT(n) do { f.step = (n); return; } while (0)
    switch (K(c, f.a)) {
    // ---------------- seekers
    case K(1, K_REACT): EXH; archive_top(s, p, 1); archive_random_hand(s, 1 - p, 1); DONE;
    case K(3, K_ACT): EXH; R.heat++; DONE;
    case K(5, K_ACT): EXH; gain(s, p, 2); draw1(s, p); DONE;
    case K(8, K_REACT): EXH; P.heat++; gain(s, p, 2); draw1(s, p); DONE;
    // ---------------- agents
    case K(9, K_REACT):                                   // Coroner Goodman
        if (f.step == 0) { EXH; ask(s, p, D_ARCHIVES, c); opt_cards(s, p, P.arch, P.narch); NEXT(1); }
        to_scrap(s, p, chosen_inst(s, p, P.arch, P.narch));
        if (e) e->mp += 3;
        DONE;
    case K(11, K_INST):                                   // Doctor Twilight
        if (f.step == 0) { EXH; ask(s, p, D_HAND, c); opt_cards(s, p, P.hand, P.nhand); NEXT(1); }
        to_archives(s, p, chosen_inst(s, p, P.hand, P.nhand)); gain(s, p, 2); draw1(s, p); DONE;
    case K(11, K_DISC):
        if (f.step == 0) { ask(s, p, D_SCRAPPILE, c); opt_cards(s, p, P.scrap, P.nscrap); NEXT(1); }
        to_archives(s, p, chosen_inst(s, p, P.scrap, P.nscrap)); DONE;
    case K(12, K_INST):                                   // Nosmara
        if (f.step == 0) { EXH; ask(s, p, D_ARCHIVES, c); opt_cards(s, p, P.arch, P.narch); NEXT(1); }
        if (f.step == 1) { to_scrap(s, p, chosen_inst(s, p, P.arch, P.narch)); ask_redirect(s, p, c, true); NEXT(2); }
        do_redirect(s); DONE;
    case K(13, K_REACT): EXH; archive_bottom(s, 1 - p, 2); DONE;
    case K(14, K_REACT): EXH; P.grid[src].used = 1; if (e) e->again = 1; DONE;
    case K(14, K_DISC): case K(54, K_DISC):               // search your Network
        if (f.step == 0) { ask(s, p, D_NETWORK, c); opt_cards(s, p, P.net, P.nnet); NEXT(1); }
        to_hand(s, p, chosen_inst(s, p, P.net, P.nnet)); shuffle_net(s, p); DONE;
    case K(15, K_REACT): EXH; if (e) e->mp -= 2; DONE;
    case K(16, K_INST): EXH; P.seeker_exh = 0; DONE;
    case K(17, K_DISC): gain(s, p, 4); DONE;
    case K(18, K_REACT):                                  // Renovator Warlan
        if (f.step == 0) { EXH; ask_player(s, p, c, P.nnet > 0, R.nnet > 0); NEXT(1); }
        { int q = s.choice == A_ME ? p : 1 - p; archive_top(s, q, 1); archive_bottom(s, q, 1); }
        DONE;
    case K(19, K_ACT): case K(138, K_ACT):                // stage up to 2 / up to 3
        if (f.step == 0) { EXH; f.e = 0; f.step = 1; }
        if (f.step == 2 && !s.ret) DONE;
        if (f.e >= (c == 19 ? 2 : 3)) DONE;
        f.e++; f.step = 2;
        push(s, F_STAGE, p, 0, 1, 0, -1);
        return;
    case K(20, K_INST): case K(96, K_INST): EXH; R.heat++; DONE;
    case K(20, K_DISC):
        if (f.step == 0) { ask(s, p, D_MYSLOT, c); opt_slots(s, p, p, M_READY, 1); NEXT(1); }
        P.grid[s.choice - A_SLOT].exh = 1; R.heat++; DONE;
    case K(21, K_INST):                                   // Auntie Ruth
        if (f.step == 0) { EXH; ask_player(s, p, c, P.nnet > 0, R.nnet > 0); NEXT(1); }
        draw1(s, s.choice == A_ME ? p : 1 - p); DONE;
    case K(22, K_ACT): EXH; gain(s, p, 3); DONE;
    case K(22, K_DISC): archive_random_hand(s, 1 - p, 1); archive_top(s, 1 - p, 1); DONE;
    case K(23, K_REACT):                                  // Boss Bresloo
        if (f.step == 0) {
            ask(s, p, D_THEIRSLOT, c);
            for (int q = 0; q < 2; q++) for (int i = 0; i < 9; i++)
                if (!(q == p && i == src) && slot_is(s, q, i, M_FORGED) && cost_of(s, q, i) <= 3) opt(s, (q == p ? A_SLOT : A_OSLOT) + i);
            NEXT(1);
        }
        s.pl[s.choice >= A_OSLOT ? 1 - p : p].grid[chosen_slot(s)].forged = 0; DONE;
    case K(23, K_DISC):
        if (f.step == 0) { ask(s, p, D_THEIRSLOT, c); opt_slots(s, p, 1 - p, M_ANY); NEXT(1); }
        { Slot& g = R.grid[chosen_slot(s)]; g.forged = 0; g.exh = 1; }
        DONE;
    case K(25, K_REACT): EXH; d.n += 2; DONE;
    case K(25, K_DISC):
        if (f.step == 0) { ask_player(s, p, c, P.nnet > 0, R.nnet > 0); NEXT(1); }
        draw(s, s.choice == A_ME ? p : 1 - p, 2); DONE;
    case K(26, K_INST):                                   // Rory & Bug
        if (f.step == 0) { EXH; ask(s, p, D_HAND, c); opt_cards(s, p, P.hand, P.nhand); NEXT(1); }
        if (f.step == 1) { to_archives(s, p, chosen_inst(s, p, P.hand, P.nhand)); f.step = 2; push(s, F_SHIFT, p, src + 1); return; }
        DONE;
    case K(27, K_DISC):                                   // "Baz" Illisk
        if (f.step == 0) { ask(s, p, D_THEIRSLOT, c); opt_slots(s, p, 1 - p, M_ANY); NEXT(1); }
        { int inst = R.grid[chosen_slot(s)].inst; to_hand(s, 1 - p, inst); R.vis[inst] = 1; }
        DONE;
    case K(28, K_REACT): EXH; P.grid[src].used = 1; to_net_shuffled(s, p, f.x); DONE;
    case K(28, K_DISC):
        if (f.step == 0) { ask(s, p, D_SCRAPPILE, c); opt_cards(s, p, P.scrap, P.nscrap, 1 << T_MOMENT); NEXT(1); }
        to_net_shuffled(s, p, chosen_inst(s, p, P.scrap, P.nscrap)); DONE;
    case K(29, K_INST):                                   // Kryzar the Rat
        if (f.step == 0) { EXH; ask(s, p, D_HAND, c); opt_cards(s, p, P.hand, P.nhand); NEXT(1); }
        if (f.step == 1) { to_archives(s, p, chosen_inst(s, p, P.hand, P.nhand)); ask_redirect(s, p, c, false); NEXT(2); }
        do_redirect(s); DONE;
    case K(30, K_REACT): case K(114, K_REACT): EXH; steal_shard(s, 1 - p, p); DONE;
    case K(30, K_DISC): case K(75, K_CONF): case K(75, K_DISC): steal_shard(s, 1 - p, p); DONE;
    case K(31, K_INST): case K(102, K_REACT):             // stage a card
        if (f.step == 0) { if (c == 31) EXH; f.step = 1; push(s, F_STAGE, p, 0, 1, 0, -1); return; }
        DONE;
    case K(32, K_INST):                                   // Vapor X
        if (f.step == 0) { EXH; P.shards--; ask(s, p, D_MYSLOT, c); opt_slots(s, p, p, M_ANY, 7, 7, src); NEXT(1); }
        if (f.step == 1) {
            f.e = (u8)(s.choice - A_SLOT);
            ask(s, p, D_MYSLOT, c);
            for (int i = 0; i < 9; i++) if (i != src && i != f.e && slot_is(s, p, i, M_ANY)) opt(s, A_SLOT + i);
            NEXT(2);
        }
        swap_slots(s, p, f.e, s.choice - A_SLOT); DONE;
    // ---------------- obstacles
    case K(33, K_CONF):                                   // Barbican Gate
        if (f.step == 0) { ask(s, 1 - p, D_OPTION, c); opt(s, A_PASS); opt_slots(s, 1 - p, 1 - p, M_FORGED | M_READY); NEXT(1); }
        if (s.choice == A_PASS) gain(s, p, 2); else R.grid[s.choice - A_SLOT].exh = 1;
        DONE;
    case K(33, K_DISC): gain(s, p, 1); DONE;
    case K(35, K_CONF): archive_top(s, p, 1); if (e) e->mb += 3; DONE;
    case K(38, K_CONF): P.shards--; archive_random_hand(s, 1 - p, 1); DONE;
    case K(38, K_DISC): P.shards--; archive_random_hand(s, 1 - p, 2); DONE;
    case K(39, K_CONF): gain(s, p, 2); DONE;
    case K(39, K_DISC): archive_top(s, p, 1); gain(s, p, 3); DONE;
    case K(43, K_CONF): case K(43, K_DISC):               // The Twilight Lounge
        if (f.step == 0) { f.step = 1; push(s, F_DISTDISC, p, W_COUNCIL, f.a == K_CONF ? 1 : 2); return; }
        DONE;
    case K(47, K_CONF): P.grid[src].cache--; archive_top(s, 1 - p, 1); DONE;
    case K(54, K_CONF):
        if (f.step == 0) { f.step = 1; push(s, F_STAGE, p, 1, 1, 0, -1); return; }
        DONE;
    case K(57, K_REACT):
        if (f.step == 0) { f.step = 1; push(s, F_SHIFT, p, src + 1, 1); return; }
        DONE;
    case K(61, K_CONF): gain(s, p, 2); DONE;
    case K(62, K_CONF):
        if (f.step == 0) { ask(s, p, D_MYSLOT, c); opt_slots(s, p, p, M_UNFORGED | M_READY); NEXT(1); }
        P.grid[s.choice - A_SLOT].exh = 1; if (P.heat) P.heat--;
        DONE;
    case K(65, K_CONF):                                   // 508 Dockyard
        if (f.step == 0) {
            if (!scrap_has(s, p, (1 << T_OBSTACLE) | (1 << T_SOURCE))) { draw1(s, p); DONE; }
            ask(s, p, D_SCRAPPILE, c); opt(s, A_PASS); opt_cards(s, p, P.scrap, P.nscrap, (1 << T_OBSTACLE) | (1 << T_SOURCE)); NEXT(1);
        }
        if (s.choice != A_PASS) to_net_shuffled(s, p, chosen_inst(s, p, P.scrap, P.nscrap));
        draw1(s, p); DONE;
    case K(65, K_DISC):
        if (f.step == 0) {
            to_scrap(s, p, f.y);
            if (!scrap_has(s, p, 0x3e, f.y)) DONE;
            ask(s, p, D_SCRAPPILE, c); opt_cards(s, p, P.scrap, P.nscrap, 0x3e, f.y); NEXT(1);
        }
        to_hand(s, p, chosen_inst(s, p, P.scrap, P.nscrap, f.y)); DONE;
    case K(66, K_CONF):                                   // Hired Lookout
        if (f.step == 0) { ask(s, 1 - p, D_OPTION, c); opt(s, A_PASS); opt_slots(s, 1 - p, 1 - p, M_READY, 4); NEXT(1); }
        if (s.choice == A_PASS) R.heat++; else R.grid[s.choice - A_SLOT].exh = 1;
        DONE;
    case K(69, K_CONF): case K(69, K_DISC):               // Improvised Catwalk
        if (f.step == 0) {
            int top = R.net[R.nnet - 1];
            if (ctype(R.deck[top]) != T_MOMENT) DONE;
            ask(s, p, D_OPTION, R.deck[top]); opt(s, A_PASS); opt(s, A_YES); NEXT(1);
        }
        if (s.choice == A_YES && R.nnet) to_archives(s, 1 - p, R.net[R.nnet - 1]);
        DONE;
    case K(71, K_CONF): case K(71, K_DISC): R.heat++; DONE;
    case K(76, K_CONF):                                   // The Honeycomb
        if (f.step == 0) { ask(s, p, D_THEIRSLOT, c); opt_slots(s, p, 1 - p, M_ANY); NEXT(1); }
        if (f.step == 1) { f.e = (u8)chosen_slot(s); ask(s, p, D_THEIRSLOT, c); opt_slots(s, p, 1 - p, M_ANY, 7, 7, f.e); NEXT(2); }
        swap_slots(s, 1 - p, f.e, chosen_slot(s)); DONE;
    // ---------------- sources
    case K(77, K_INST):                                   // Shutterbug
        if (f.step == 0) { EXH; to_scrap(s, p, P.grid[src].inst); ask(s, p, D_ARCHIVES, c); opt_cards(s, p, P.arch, P.narch); NEXT(1); }
        to_net_shuffled(s, p, chosen_inst(s, p, P.arch, P.narch)); DONE;
    case K(80, K_INST):                                   // Presidio Commons
        if (f.step == 0) { EXH; draw(s, p, 2); if (!P.nhand) DONE; ask(s, p, D_HAND, c); opt_cards(s, p, P.hand, P.nhand); NEXT(1); }
        to_archives(s, p, chosen_inst(s, p, P.hand, P.nhand)); DONE;
    case K(81, K_REACT): EXH; d.n++; draw1(s, p); DONE;
    case K(82, K_ACT):
        if (f.step == 0) { EXH; ask(s, p, D_HAND, c); opt_cards(s, p, P.hand, P.nhand); NEXT(1); }
        to_archives(s, p, chosen_inst(s, p, P.hand, P.nhand)); gain(s, p, 3); DONE;
    case K(83, K_REACT):
        if (f.step == 0) { EXH; ask(s, p, D_SCRAPPILE, c); opt_cards(s, p, P.scrap, P.nscrap); NEXT(1); }
        to_archives(s, p, chosen_inst(s, p, P.scrap, P.nscrap)); DONE;
    case K(92, K_REACT): EXH; if (e) e->mb -= 2; DONE;
    case K(95, K_INST): EXH; P.grid[src].cache--; archive_top(s, 1 - p, 1); DONE;
    case K(104, K_ACT):
        if (f.step == 0) { EXH; ask(s, p, D_MYSLOT, c); opt_slots(s, p, p, M_UNFORGED | M_READY); NEXT(1); }
        P.grid[s.choice - A_SLOT].exh = 1; gain(s, p, 3); DONE;
    case K(113, K_REACT):                                 // Silkline Junction
        if (f.step == 0) { ask(s, p, D_MYSLOT, c); opt(s, A_PASS); opt_slots(s, p, p, M_ANY, 7, 7, src); NEXT(1); }
        if (s.choice != A_PASS) swap_slots(s, p, src, s.choice - A_SLOT);
        DONE;
    case K(118, K_REACT): EXH; gain(s, p, 2); DONE;
    // ---------------- moments
    case K(122, K_REACT):                                 // Likely a Trap
        if (f.step == 0) { ask(s, 1 - p, D_OPTION, c); opt(s, A_PASS); opt(s, A_YES); NEXT(1); }
        if (f.step == 1) {
            const Slot& g = P.grid[f.x];
            if (s.choice == A_YES && g.inst >= 0 && !g.forged) { f.step = 2; push(s, F_ENGAGE, 1 - p, 1, W_GRID, f.x, g.inst); return; }
            gain(s, p, 3);
        }
        DONE;
    case K(124, K_REACT):                                 // Eyes in the Sky
        if (f.step == 0) {
            if (R.shards < 3) { if (e) e->avoid = 1; DONE; }
            ask(s, 1 - p, D_OPTION, c); opt(s, A_PASS); opt(s, A_YES); NEXT(1);
        }
        if (s.choice == A_YES) R.shards -= 3; else if (e) e->avoid = 1;
        DONE;
    case K(125, K_ACT):
        if (f.step == 0) { ask(s, p, D_ARCHIVES, c); opt_cards(s, p, P.arch, P.narch); NEXT(1); }
        to_scrap(s, p, chosen_inst(s, p, P.arch, P.narch)); gain(s, p, 4); DONE;
    case K(128, K_INST): archive_top(s, p, 2); gain(s, p, 2); DONE;
    case K(129, K_REACT): d.redir = 1; DONE;
    case K(132, K_REACT): if (e) e->mp -= 2; DONE;
    case K(133, K_REACT): if (e) e->mb += 3; DONE;
    case K(135, K_REACT): gain(s, p, 3); DONE;
    case K(137, K_ACT):
        if (f.step == 0) { ask(s, p, D_MYSLOT, c); opt_slots(s, p, p, M_READY, 1); NEXT(1); }
        P.grid[s.choice - A_SLOT].exh = 1; gain(s, p, 4); DONE;
    case K(143, K_ACT):
        if (f.step == 0) { ask_player(s, p, c, true, true); NEXT(1); }
        { int q = s.choice == A_ME ? p : 1 - p; if (s.pl[q].heat) s.pl[q].heat--; draw1(s, q); }
        DONE;
    case K(144, K_INST):
        if (f.step == 0) { ask(s, p, D_MYSLOT, c); opt_slots(s, p, p, M_FORGED); NEXT(1); }
        P.grid[s.choice - A_SLOT].forged = 0; draw1(s, p); DONE;
    case K(146, K_INST):
        if (f.step == 0) { f.step = 1; push(s, F_SHIFT, p, 0, 0); return; }
        DONE;
    case K(147, K_ACT): gain(s, p, 4); draw1(s, p); DONE;
    case K(152, K_REACT):                                 // Routine Maintenance
        if (f.step == 0) { ask(s, p, D_MYSLOT, c); opt_slots(s, p, p, M_UNFORGED | M_READY); NEXT(1); }
        if (f.step == 1) {
            P.grid[s.choice - A_SLOT].exh = 1;
            ask(s, p, D_THEIRSLOT, c);
            int n = 0;
            for (int i = 0; i < 9; i++) if (slot_is(s, 1 - p, i, M_FORGED) && cost_of(s, 1 - p, i) <= 4) { opt(s, A_OSLOT + i); n++; }
            if (!n) { s.waiting = 0; DONE; }
            NEXT(2);
        }
        R.grid[chosen_slot(s)].forged = 0; DONE;
    case K(155, K_REACT): if (e) e->mp += 3; DONE;
    case K(156, K_REACT): if (e) e->cancel = 1; DONE;
    case K(159, K_ACT): P.heat++; gain(s, p, 4); draw1(s, p); DONE;
    case K(161, K_REACT): if (e) to_archives(s, e->def, e->inst); draw1(s, p); DONE;
    case K(162, K_INST):                                  // Crosswalk
        if (f.step == 0) { P.seeker_exh = 1; ask_redirect(s, p, c, false); NEXT(1); }
        do_redirect(s); DONE;
    }
    pop(s);
#undef EXH
#undef DONE
#undef NEXT
}
