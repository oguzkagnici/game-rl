// Splendor Duel: rules, features and a batched tree search.
//
// Token types: 0 white, 1 blue, 2 green, 3 black, 4 red, 5 pearl, 6 gold.  Board: 5 x 5, cell = row * 5 + col.
// A turn is a sequence of single actions (phases), so every choice a player has is one action:
//   MAIN     optional: use a privilege on a cell (as often as you have privileges), replenish the board;
//            then one of: take a line of 1-3 tokens, take a gold (-> RESERVE), buy a card
//   RESERVE  which card to reserve: a face-up one, or the top of a deck (unseen)
//   WILD     which colour a wild card joins
//   TAKE     card ability: which token of the card's colour to take from the board
//   STEAL    card ability: which kind of token to take from the opponent
//   ROYAL    which royal card to take (3rd and 6th crown)
//   DISCARD  one token back to the bag, until 10 are left
// Payment is automatic: own tokens first, gold only for what is missing.
//
// Hidden from a player: the order of the three decks and the opponent's cards reserved from a deck top.
// Before a search these are re-dealt (determinize); the search result is the sum over several deals.
// Inside one deal all chance (deck order, bag draws) is fixed by the state's random state.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <random>
#include <vector>

namespace {

const int NC = 67, NR = 4, NCELL = 25, NTOK = 7, PEARL = 5, GOLD = 6, MAXTURN = 200;
const int WILD_COL = 5, NO_COL = 6;
const int AB_AGAIN = 1, AB_TOKEN = 2, AB_PRIV = 4, AB_STEAL = 8;
const int NLINE = 145;
const int A_LINE = 0, A_PRIV = 145, A_REPL = 170, A_GOLD = 171, A_RES = 196, A_RESDECK = 263, A_BUY = 266,
          A_WILD = 333, A_TAKE = 338, A_STEAL = 363, A_DISC = 369, A_ROYAL = 376, NA = 380;
const int F_BOARD = NCELL * 7, F_PLAYER = 24, F_GLOBAL = 40, F_CARD = 9;
const int FEAT = F_BOARD + 2 * F_PLAYER + F_GLOBAL + NC * F_CARD;
enum { MAIN, RESERVE, WILD, TAKE, STEAL, ROYAL, DISCARD };
enum { L_DECK, L_PYR, L_RES0, L_RES1, L_OWN0, L_OWN1 };

struct Card { uint8_t level, colour, bonus, points, crowns, ability, cost[6]; };
Card CARD[NC];
uint8_t ROYAL_PTS[NR], ROYAL_AB[NR];
uint8_t LINE[NLINE][3], LINE_N[NLINE];
uint8_t SPIRAL[NCELL];
const int PYR[3] = {5, 4, 3};

void init_tables() {
    int n = 0;
    for (int c = 0; c < NCELL; c++) { LINE[n][0] = c; LINE_N[n++] = 1; }
    const int dr[4] = {0, 1, 1, 1}, dc[4] = {1, 0, 1, -1};
    for (int len = 2; len <= 3; len++)
        for (int d = 0; d < 4; d++)
            for (int r = 0; r < 5; r++)
                for (int c = 0; c < 5; c++) {
                    int r2 = r + dr[d] * (len - 1), c2 = c + dc[d] * (len - 1);
                    if (r2 < 0 || r2 > 4 || c2 < 0 || c2 > 4) continue;
                    for (int k = 0; k < len; k++) LINE[n][k] = (r + dr[d] * k) * 5 + c + dc[d] * k;
                    LINE_N[n++] = len;
                }
    // from the centre outwards
    int r = 2, c = 2, k = 0, step = 1, dir = 0;
    const int sr[4] = {0, 1, 0, -1}, sc[4] = {1, 0, -1, 0};
    SPIRAL[k++] = r * 5 + c;
    while (k < NCELL) {
        for (int rep = 0; rep < 2 && k < NCELL; rep++) {
            for (int i = 0; i < step && k < NCELL; i++) {
                r += sr[dir]; c += sc[dir];
                if (r >= 0 && r < 5 && c >= 0 && c < 5) SPIRAL[k++] = r * 5 + c;
            }
            dir = (dir + 1) & 3;
        }
        step++;
    }
}

struct State {
    uint8_t turn = 0, phase = MAIN;
    int8_t winner = -1;                  // -1 running, 0/1 winner, 2 draw (turn limit)
    uint16_t nturn = 0;
    uint8_t board[NCELL] = {0};          // 0 empty, else token type + 1
    uint8_t bag[NTOK] = {0}, tok[2][NTOK] = {{0}}, bonus[2][5] = {{0}}, colpts[2][5] = {{0}};
    uint8_t pts[2] = {0, 0}, crowns[2] = {0, 0}, priv[2] = {0, 0}, nres[2] = {0, 0}, nroyal[2] = {0, 0};
    uint8_t table_priv = 3, royals = 15;
    uint8_t loc[NC] = {0}, hid[NC] = {0};     // hid: reserved from a deck top, the opponent has not seen it
    uint8_t deck[3][30], nd[3] = {0, 0, 0};   // deck[l][nd[l] - 1] is the top card
    uint8_t repl = 0, again = 0, pcard = 0, take_col = 0, prevcr = 0;
    uint32_t rng = 1;
};

inline uint32_t rnd(State& s) { s.rng ^= s.rng << 13; s.rng ^= s.rng >> 17; s.rng ^= s.rng << 5; return s.rng; }
inline int total(const uint8_t* c, int n) { int t = 0; for (int i = 0; i < n; i++) t += c[i]; return t; }

void take_priv(State& s, int p) {
    if (s.table_priv) { s.table_priv--; s.priv[p]++; }
    else if (s.priv[1 - p]) { s.priv[1 - p]--; s.priv[p]++; }
}
// Gold needed by p to buy c after bonuses and own tokens.
int shortfall(const State& s, int p, int c) {
    int g = 0;
    for (int t = 0; t < 6; t++) {
        int need = CARD[c].cost[t] - (t < 5 ? s.bonus[p][t] : 0);
        if (need > s.tok[p][t]) g += need - s.tok[p][t];
    }
    return g;
}
bool can_buy(const State& s, int p, int c) {
    if (CARD[c].colour == WILD_COL && total(s.bonus[p], 5) == 0) return false;   // a wild card needs a card to join
    return shortfall(s, p, c) <= s.tok[p][GOLD];
}
void refill(State& s, int level) {       // level 0..2
    if (s.nd[level]) s.loc[s.deck[level][--s.nd[level]]] = L_PYR;
}
bool has_empty(const State& s) { for (int c = 0; c < NCELL; c++) if (!s.board[c]) return true; return false; }
bool can_replenish(const State& s) { return !s.repl && total(s.bag, NTOK) > 0 && has_empty(s); }

void finish_turn(State& s) {
    int me = s.turn;
    if (s.pts[me] >= 20 || s.crowns[me] >= 10) s.winner = me;
    for (int k = 0; k < 5; k++) if (s.colpts[me][k] >= 10) s.winner = me;
    if (s.winner >= 0) return;
    if (++s.nturn >= MAXTURN) { s.winner = 2; return; }
    if (!s.again) s.turn = 1 - me;
    s.again = 0; s.repl = 0; s.phase = MAIN;
}
void end_turn(State& s) {
    if (total(s.tok[s.turn], NTOK) > 10) { s.phase = DISCARD; return; }
    finish_turn(s);
}
void after_ability(State& s) {
    int me = s.turn, cr = s.crowns[me];
    if (s.royals && ((s.prevcr < 3 && cr >= 3) || (s.prevcr < 6 && cr >= 6))) { s.prevcr = cr; s.phase = ROYAL; return; }
    end_turn(s);
}
void ability(State& s, int ab, int col) {
    int me = s.turn, op = 1 - me;
    if (ab & AB_AGAIN) s.again = 1;
    if (ab & AB_PRIV) take_priv(s, me);
    if (ab & AB_TOKEN) {
        for (int c = 0; c < NCELL; c++) if (s.board[c] == col + 1) { s.phase = TAKE; s.take_col = col; return; }
    }
    if ((ab & AB_STEAL) && total(s.tok[op], 6) > 0) { s.phase = STEAL; return; }
    after_ability(s);
}
void gain(State& s, int c, int col) {    // the bought card joins colour col (NO_COL: none)
    int me = s.turn;
    if (col < 5) { s.bonus[me][col] += CARD[c].bonus; s.colpts[me][col] += CARD[c].points; }
    s.pts[me] += CARD[c].points; s.crowns[me] += CARD[c].crowns;
    ability(s, CARD[c].ability, col);
}

int legal_actions(const State& s, int* out) {
    int n = 0, me = s.turn, op = 1 - me;
    if (s.winner >= 0) return 0;
    switch (s.phase) {
    case MAIN: {
        for (int l = 0; l < NLINE; l++) {
            bool ok = true;
            for (int k = 0; k < LINE_N[l] && ok; k++) { int v = s.board[LINE[l][k]]; ok = v && v != GOLD + 1; }
            if (ok) out[n++] = A_LINE + l;
        }
        bool gems = n > 0, reservable = s.nd[0] || s.nd[1] || s.nd[2];
        for (int c = 0; c < NC && !reservable; c++) reservable = s.loc[c] == L_PYR;
        if (s.nres[me] < 3 && reservable)
            for (int c = 0; c < NCELL; c++) if (s.board[c] == GOLD + 1) out[n++] = A_GOLD + c;
        for (int c = 0; c < NC; c++)
            if ((s.loc[c] == L_PYR || s.loc[c] == L_RES0 + me) && can_buy(s, me, c)) out[n++] = A_BUY + c;
        if (n == 0) { out[n++] = A_REPL; return n; }          // forced: replenish, or pass if that is impossible too
        if (s.priv[me] && !s.repl && gems)
            for (int c = 0; c < NCELL; c++) if (s.board[c] && s.board[c] != GOLD + 1) out[n++] = A_PRIV + c;
        if (can_replenish(s)) out[n++] = A_REPL;
        break;
    }
    case RESERVE:
        for (int c = 0; c < NC; c++) if (s.loc[c] == L_PYR) out[n++] = A_RES + c;
        for (int l = 0; l < 3; l++) if (s.nd[l]) out[n++] = A_RESDECK + l;
        break;
    case WILD:
        for (int k = 0; k < 5; k++) if (s.bonus[me][k]) out[n++] = A_WILD + k;
        break;
    case TAKE:
        for (int c = 0; c < NCELL; c++) if (s.board[c] == s.take_col + 1) out[n++] = A_TAKE + c;
        break;
    case STEAL:
        for (int t = 0; t < 6; t++) if (s.tok[op][t]) out[n++] = A_STEAL + t;
        break;
    case ROYAL:
        for (int r = 0; r < NR; r++) if ((s.royals >> r) & 1) out[n++] = A_ROYAL + r;
        break;
    case DISCARD:
        for (int t = 0; t < NTOK; t++) if (s.tok[me][t]) out[n++] = A_DISC + t;
        break;
    }
    return n;
}

void apply_action(State& s, int a) {
    int me = s.turn, op = 1 - me;
    s.prevcr = s.phase == MAIN ? s.crowns[me] : s.prevcr;
    if (a < A_PRIV) {                                   // take a line of tokens
        int l = a - A_LINE, cnt[NTOK] = {0};
        for (int k = 0; k < LINE_N[l]; k++) {
            int t = s.board[LINE[l][k]] - 1;
            s.board[LINE[l][k]] = 0; s.tok[me][t]++; cnt[t]++;
        }
        bool gift = cnt[PEARL] >= 2;
        for (int t = 0; t < 5; t++) gift |= cnt[t] == 3;
        if (gift) take_priv(s, op);
        end_turn(s);
    } else if (a < A_REPL) {                            // privilege: one token of your choice
        int c = a - A_PRIV;
        s.tok[me][s.board[c] - 1]++; s.board[c] = 0; s.priv[me]--; s.table_priv++;
    } else if (a == A_REPL) {
        if (can_replenish(s)) {
            for (int k = 0; k < NCELL; k++) {
                int c = SPIRAL[k], left = total(s.bag, NTOK);
                if (s.board[c] || !left) continue;
                int r = rnd(s) % left, t = 0;
                while (r >= s.bag[t]) r -= s.bag[t++];
                s.bag[t]--; s.board[c] = t + 1;
            }
            s.repl = 1;
            take_priv(s, op);
        } else finish_turn(s);                          // nothing at all can be done: pass
    } else if (a < A_RES) {                             // take a gold, then reserve
        s.board[a - A_GOLD] = 0; s.tok[me][GOLD]++; s.phase = RESERVE;
    } else if (a < A_BUY) {
        int c;
        if (a < A_RESDECK) { c = a - A_RES; s.hid[c] = 0; refill(s, CARD[c].level - 1); }
        else { int l = a - A_RESDECK; c = s.deck[l][--s.nd[l]]; s.hid[c] = 1; }
        s.loc[c] = L_RES0 + me; s.nres[me]++;
        end_turn(s);
    } else if (a < A_WILD) {                            // buy
        int c = a - A_BUY, gold = 0;
        for (int t = 0; t < 6; t++) {
            int need = std::max(0, CARD[c].cost[t] - (t < 5 ? s.bonus[me][t] : 0)), use = std::min(need, (int)s.tok[me][t]);
            s.tok[me][t] -= use; s.bag[t] += use; gold += need - use;
        }
        s.tok[me][GOLD] -= gold; s.bag[GOLD] += gold;
        if (s.loc[c] == L_PYR) refill(s, CARD[c].level - 1); else s.nres[me]--;
        s.loc[c] = L_OWN0 + me; s.hid[c] = 0; s.pcard = c;
        if (CARD[c].colour == WILD_COL) s.phase = WILD;
        else gain(s, c, CARD[c].colour);
    } else if (a < A_TAKE) {
        gain(s, s.pcard, a - A_WILD);
    } else if (a < A_STEAL) {
        int c = a - A_TAKE;
        s.tok[me][s.board[c] - 1]++; s.board[c] = 0;
        after_ability(s);
    } else if (a < A_DISC) {
        int t = a - A_STEAL;
        s.tok[op][t]--; s.tok[me][t]++;
        after_ability(s);
    } else if (a < A_ROYAL) {
        int t = a - A_DISC;
        s.tok[me][t]--; s.bag[t]++;
        end_turn(s);
    } else {
        int r = a - A_ROYAL;
        s.royals &= ~(1 << r); s.nroyal[me]++; s.pts[me] += ROYAL_PTS[r];
        ability(s, ROYAL_AB[r], NO_COL);
    }
}

void shuffle(State& s, uint8_t* a, int n) {
    for (int i = n - 1; i > 0; i--) { int j = rnd(s) % (i + 1); std::swap(a[i], a[j]); }
}
void new_game(State& s, int first, uint32_t seed) {
    s = State();
    s.rng = seed | 1;
    for (int k = 0; k < 8; k++) rnd(s);
    for (int c = 0; c < NC; c++) { int l = CARD[c].level - 1; s.deck[l][s.nd[l]++] = c; }
    for (int l = 0; l < 3; l++) {
        shuffle(s, s.deck[l], s.nd[l]);
        for (int k = 0; k < PYR[l]; k++) refill(s, l);
    }
    uint8_t tk[NCELL]; int n = 0;
    for (int t = 0; t < 5; t++) for (int k = 0; k < 4; k++) tk[n++] = t + 1;
    tk[n++] = PEARL + 1; tk[n++] = PEARL + 1;
    for (int k = 0; k < 3; k++) tk[n++] = GOLD + 1;
    shuffle(s, tk, NCELL);
    memcpy(s.board, tk, NCELL);
    s.turn = first;
    take_priv(s, 1 - first);
}

// Re-deal everything `pov` cannot see: the deck orders and the opponent's cards reserved from a deck top.
void determinize(State& s, int pov, std::mt19937& g) {
    int op = 1 - pov;
    s.rng = g() | 1;
    for (int l = 0; l < 3; l++) {
        uint8_t all[40], hidden[3]; int n = 0, nh = 0;
        for (int k = 0; k < s.nd[l]; k++) all[n++] = s.deck[l][k];
        for (int c = 0; c < NC; c++) if (s.loc[c] == L_RES0 + op && s.hid[c] && CARD[c].level == l + 1) { all[n++] = c; hidden[nh++] = c; }
        (void)hidden;
        shuffle(s, all, n);
        for (int k = 0; k < nh; k++) { s.loc[all[k]] = L_RES0 + op; s.hid[all[k]] = 1; }
        for (int k = nh; k < n; k++) { s.deck[l][k - nh] = all[k]; s.loc[all[k]] = L_DECK; s.hid[all[k]] = 0; }
    }
}

void features(const State& s, float* f) {
    memset(f, 0, sizeof(float) * FEAT);
    int me = s.turn, op = 1 - me;
    int onboard[NTOK] = {0};
    for (int c = 0; c < NCELL; c++) if (s.board[c]) { f[c * 7 + s.board[c] - 1] = 1; onboard[s.board[c] - 1]++; }
    float* x = f + F_BOARD;
    for (int k = 0; k < 2; k++, x += F_PLAYER) {
        int p = k ? op : me, nh = 0;
        for (int c = 0; c < NC; c++) nh += s.loc[c] == L_RES0 + p && s.hid[c];
        for (int t = 0; t < NTOK; t++) x[t] = s.tok[p][t] / 4.0f;
        for (int t = 0; t < 5; t++) { x[7 + t] = s.bonus[p][t] / 5.0f; x[14 + t] = s.colpts[p][t] / 10.0f; }
        x[12] = s.pts[p] / 20.0f; x[13] = s.crowns[p] / 10.0f;
        x[19] = s.priv[p] / 3.0f; x[20] = s.nres[p] / 3.0f; x[21] = total(s.tok[p], NTOK) / 10.0f;
        x[22] = s.nroyal[p] / 2.0f; x[23] = nh / 3.0f;
    }
    for (int t = 0; t < NTOK; t++) { x[t] = s.bag[t] / 4.0f; x[33 + t] = onboard[t] / 4.0f; }
    x[7] = s.table_priv / 3.0f;
    for (int r = 0; r < NR; r++) x[8 + r] = (s.royals >> r) & 1;
    x[12] = s.nd[0] / 25.0f; x[13] = s.nd[1] / 20.0f; x[14] = s.nd[2] / 10.0f;
    x[15 + s.phase] = 1;
    x[22] = s.repl; x[23] = s.again;
    if (s.phase == TAKE) x[24 + s.take_col] = 1;
    if (s.phase == WILD) { x[29] = CARD[s.pcard].points / 5.0f; x[30] = CARD[s.pcard].crowns / 3.0f; }
    x[31] = s.nturn / (float)MAXTURN; x[32] = can_replenish(s);
    x += F_GLOBAL;
    for (int c = 0; c < NC; c++, x += F_CARD) {
        int l = s.loc[c];
        bool seen = l == L_PYR || l == L_RES0 + me || (l == L_RES0 + op && !s.hid[c]);
        x[0] = l == L_PYR; x[1] = l == L_RES0 + me; x[2] = l == L_RES0 + op && !s.hid[c];
        x[3] = l == L_OWN0 + me; x[4] = l == L_OWN0 + op;
        if (seen) {
            int a = shortfall(s, me, c), b = shortfall(s, op, c);
            x[5] = std::min(a, 8) / 8.0f; x[6] = l != L_RES0 + op && can_buy(s, me, c);
            x[7] = std::min(b, 8) / 8.0f; x[8] = l != L_RES0 + me && can_buy(s, op, c);
        }
    }
}

inline float terminal_value(const State& s) { return s.winner == 2 ? 0.0f : (s.winner == s.turn ? 1.0f : -1.0f); }

// ---------------------------------------------------------------- search --

struct Edge { int16_t a; float p; int32_t n; float w; int32_t child; };
struct Node { State s; int32_t n = 0; float w = 0; int32_t e0 = -1; int16_t ne = 0; };

struct Slot {
    State game;
    std::vector<Node> nodes;
    std::vector<Edge> edges;
    std::vector<int32_t> path, pnodes;
    int target = 0, done = 0, leaf = -1, deals = 0;
    bool waiting = false, reported = true, oracle = false;
    float noise_eps = 0, noise_alpha = 0.3f;
    float visits[NA], qsum[NA], vsum; int vn;      // summed over the deals of this search
    std::mt19937 rng;
};

struct Pool {
    std::vector<Slot> slots;
    std::vector<int> pending;
    float cpuct = 1.5f, fpu = 0.25f;
};

void backup(Slot& t, float v) {
    int tl = t.nodes[t.leaf].s.turn;
    t.nodes[t.leaf].n++; t.nodes[t.leaf].w += v;
    for (int i = (int)t.path.size() - 1; i >= 0; i--) {
        Node& par = t.nodes[t.pnodes[i]];
        float pv = par.s.turn == tl ? v : -v;
        Edge& e = t.edges[t.path[i]];
        e.n++; e.w += pv;
        par.n++; par.w += pv;
    }
    t.done++;
}

bool descend(const Pool& P, Slot& t) {
    while (t.done < t.target) {
        t.path.clear(); t.pnodes.clear();
        int node = 0;
        while (true) {
            Node& nd = t.nodes[node];
            if (nd.s.winner >= 0) { t.leaf = node; backup(t, terminal_value(nd.s)); break; }
            if (nd.e0 < 0) { t.leaf = node; return true; }
            float sq = std::sqrt((float)std::max(nd.n, 1));
            float fpu_q = (nd.n > 0 ? nd.w / nd.n : 0.0f) - P.fpu;
            int best = -1; float bs = -1e30f;
            for (int i = 0; i < nd.ne; i++) {
                const Edge& e = t.edges[nd.e0 + i];
                float q = e.n > 0 ? e.w / e.n : fpu_q;
                float sc = q + P.cpuct * e.p * sq / (1 + e.n);
                if (sc > bs) { bs = sc; best = nd.e0 + i; }
            }
            t.path.push_back(best); t.pnodes.push_back(node);
            if (t.edges[best].child < 0) {
                Node ch; ch.s = t.nodes[node].s;
                apply_action(ch.s, t.edges[best].a);
                t.edges[best].child = (int32_t)t.nodes.size();
                t.nodes.push_back(ch);
            }
            node = t.edges[best].child;
        }
    }
    return false;
}

void expand(Slot& t, const float* logits, float value) {
    Node& nd = t.nodes[t.leaf];
    int acts[NA];
    int n = legal_actions(nd.s, acts);
    float pr[NA], mx = -1e30f, sum = 0;
    for (int i = 0; i < n; i++) { pr[i] = logits[acts[i]]; mx = std::max(mx, pr[i]); }
    for (int i = 0; i < n; i++) { pr[i] = std::exp(pr[i] - mx); sum += pr[i]; }
    for (int i = 0; i < n; i++) pr[i] /= sum;
    if (t.leaf == 0 && t.noise_eps > 0) {
        std::gamma_distribution<float> g(t.noise_alpha, 1.0f);
        float nz[NA], ns = 0;
        for (int i = 0; i < n; i++) { nz[i] = g(t.rng) + 1e-10f; ns += nz[i]; }
        for (int i = 0; i < n; i++) pr[i] = (1 - t.noise_eps) * pr[i] + t.noise_eps * nz[i] / ns;
    }
    nd.e0 = (int32_t)t.edges.size(); nd.ne = (int16_t)n;
    for (int i = 0; i < n; i++) t.edges.push_back({(int16_t)acts[i], pr[i], 0, 0.0f, -1});
    backup(t, value);
}

void start_deal(Slot& t) {
    t.nodes.clear(); t.edges.clear(); t.path.clear(); t.pnodes.clear();
    Node root; root.s = t.game;
    if (t.oracle) root.s.rng = t.rng() | 1;           // a cheat for measuring: the true decks and reserves
    else determinize(root.s, t.game.turn, t.rng);
    t.nodes.push_back(root);
    t.done = 0;
}
void bank_deal(Slot& t) {
    const Node& r = t.nodes[0];
    for (int k = 0; k < r.ne; k++) {
        const Edge& e = t.edges[r.e0 + k];
        t.visits[e.a] += e.n; t.qsum[e.a] += e.w;
    }
    t.vsum += r.w; t.vn += r.n;
}

// One-move-ahead score of a position for player p (the scripted bot).
float score(const State& s, int p) {
    float v = 0;
    for (int k = 0; k < 2; k++) {
        int q = k ? 1 - p : p; float sgn = k ? -1.0f : 1.0f, best = 0;
        for (int c = 0; c < 5; c++) best = std::max(best, (float)s.colpts[q][c]);
        v += sgn * (10.0f * s.pts[q] + 12.0f * s.crowns[q] + 6.0f * best + 5.0f * total(s.bonus[q], 5)
                    + 1.0f * total(s.tok[q], 5) + 2.0f * s.tok[q][PEARL] + 2.5f * s.tok[q][GOLD] + 1.5f * s.priv[q]);
    }
    return v;
}

}  // namespace

extern "C" {

void sd_sizes(int* o) { o[0] = NA; o[1] = FEAT; o[2] = NC; o[3] = MAXTURN; o[4] = NLINE; }
void sd_set_cards(const int* a) {
    for (int c = 0; c < NC; c++, a += 12) {
        Card& k = CARD[c];
        k.level = a[0]; k.colour = a[1]; k.bonus = a[2]; k.points = a[3]; k.crowns = a[4]; k.ability = a[5];
        for (int t = 0; t < 6; t++) k.cost[t] = a[6 + t];
    }
    for (int r = 0; r < NR; r++, a += 2) { ROYAL_PTS[r] = a[0]; ROYAL_AB[r] = a[1]; }
    init_tables();
}
void sd_lines(int* o) { for (int l = 0; l < NLINE; l++) for (int k = 0; k < 3; k++) *o++ = k < LINE_N[l] ? LINE[l][k] : -1; }

void* sd_new(int n, uint64_t seed) {
    Pool* P = new Pool;
    P->slots.resize(n);
    for (int i = 0; i < n; i++) P->slots[i].rng.seed(seed * 1000003ULL + i);
    return P;
}
void sd_free(void* p) { delete (Pool*)p; }
void sd_set_params(void* p, float cpuct, float fpu) { ((Pool*)p)->cpuct = cpuct; ((Pool*)p)->fpu = fpu; }
void sd_reset(void* p, int i, int first) {
    Slot& t = ((Pool*)p)->slots[i];
    new_game(t.game, first, t.rng());
}
int sd_step(void* p, int i, int a) {
    State& s = ((Pool*)p)->slots[i].game;
    apply_action(s, a);
    return s.winner;
}
int sd_legal(void* p, int i, uint8_t* mask) {
    int acts[NA];
    int n = legal_actions(((Pool*)p)->slots[i].game, acts);
    memset(mask, 0, NA);
    for (int k = 0; k < n; k++) mask[acts[k]] = 1;
    return n;
}
int sd_turn(void* p, int i) { return ((Pool*)p)->slots[i].game.turn; }
void sd_features(void* p, int i, float* f) { features(((Pool*)p)->slots[i].game, f); }

// Whole state as int32, and back (tests, the web export).
const int HEAD = 20;
const int DUMP = HEAD + NCELL + NTOK + 2 * NTOK + 10 + 10 + 2 * NC + 3 + 90;
int sd_dump_size() { return DUMP; }
void sd_get(void* p, int i, int* o) {
    const State& s = ((Pool*)p)->slots[i].game;
    int head[HEAD] = {s.turn, s.phase, s.winner, s.nturn, s.pts[0], s.pts[1], s.crowns[0], s.crowns[1], s.priv[0], s.priv[1],
                      s.nres[0], s.nres[1], s.nroyal[0], s.nroyal[1], s.table_priv, s.royals,
                      s.repl | (s.again << 1), s.pcard, s.take_col | (s.prevcr << 4), (int)s.rng};
    memcpy(o, head, sizeof(head)); o += HEAD;
    for (int c = 0; c < NCELL; c++) *o++ = s.board[c];
    for (int t = 0; t < NTOK; t++) *o++ = s.bag[t];
    for (int q = 0; q < 2; q++) for (int t = 0; t < NTOK; t++) *o++ = s.tok[q][t];
    for (int q = 0; q < 2; q++) for (int t = 0; t < 5; t++) *o++ = s.bonus[q][t];
    for (int q = 0; q < 2; q++) for (int t = 0; t < 5; t++) *o++ = s.colpts[q][t];
    for (int c = 0; c < NC; c++) *o++ = s.loc[c];
    for (int c = 0; c < NC; c++) *o++ = s.hid[c];
    for (int l = 0; l < 3; l++) *o++ = s.nd[l];
    for (int l = 0; l < 3; l++) for (int k = 0; k < 30; k++) *o++ = k < s.nd[l] ? s.deck[l][k] : 0;
}
void sd_set(void* p, int i, const int* o) {
    State& s = ((Pool*)p)->slots[i].game;
    s = State();
    s.turn = o[0]; s.phase = o[1]; s.winner = o[2]; s.nturn = o[3]; s.pts[0] = o[4]; s.pts[1] = o[5];
    s.crowns[0] = o[6]; s.crowns[1] = o[7]; s.priv[0] = o[8]; s.priv[1] = o[9]; s.nres[0] = o[10]; s.nres[1] = o[11];
    s.nroyal[0] = o[12]; s.nroyal[1] = o[13]; s.table_priv = o[14]; s.royals = o[15];
    s.repl = o[16] & 1; s.again = (o[16] >> 1) & 1; s.pcard = o[17]; s.take_col = o[18] & 15; s.prevcr = o[18] >> 4;
    s.rng = (uint32_t)o[19] ? (uint32_t)o[19] : 1; o += HEAD;
    for (int c = 0; c < NCELL; c++) s.board[c] = *o++;
    for (int t = 0; t < NTOK; t++) s.bag[t] = *o++;
    for (int q = 0; q < 2; q++) for (int t = 0; t < NTOK; t++) s.tok[q][t] = *o++;
    for (int q = 0; q < 2; q++) for (int t = 0; t < 5; t++) s.bonus[q][t] = *o++;
    for (int q = 0; q < 2; q++) for (int t = 0; t < 5; t++) s.colpts[q][t] = *o++;
    for (int c = 0; c < NC; c++) s.loc[c] = *o++;
    for (int c = 0; c < NC; c++) s.hid[c] = *o++;
    for (int l = 0; l < 3; l++) s.nd[l] = *o++;
    for (int l = 0; l < 3; l++) for (int k = 0; k < 30; k++) s.deck[l][k] = *o++;
}

// Scripted bot: win if possible, else the action leaving the best one-move-ahead score; ties at random.
// It does not peek at hidden cards (a deck-top reserve is scored without the card).
int sd_greedy(void* p, int i) {
    Slot& t = ((Pool*)p)->slots[i];
    int acts[NA], best[NA], nb = 0;
    int n = legal_actions(t.game, acts), me = t.game.turn;
    float bs = -1e30f;
    for (int k = 0; k < n; k++) {
        State s = t.game;
        s.rng = t.rng() | 1;
        apply_action(s, acts[k]);
        float sc = s.winner == me ? 1e6f : s.winner == 1 - me ? -1e6f : score(s, me);
        if (acts[k] >= A_RES && acts[k] < A_RESDECK) sc += 1.0f + CARD[acts[k] - A_RES].points;
        if (acts[k] == A_REPL) sc -= 3.0f;
        if (sc > bs) { bs = sc; nb = 0; }
        if (sc >= bs) best[nb++] = acts[k];
    }
    return best[t.rng() % nb];
}

// sims simulations in each of `deals` re-deals of the hidden cards.
void sd_begin(void* p, int i, int sims, int deals, float noise_eps, float noise_alpha, int oracle) {
    Slot& t = ((Pool*)p)->slots[i];
    t.target = sims; t.deals = deals; t.waiting = false; t.reported = false; t.oracle = oracle;
    t.noise_eps = noise_eps; t.noise_alpha = noise_alpha;
    memset(t.visits, 0, sizeof(t.visits)); memset(t.qsum, 0, sizeof(t.qsum)); t.vsum = 0; t.vn = 0;
    start_deal(t);
}

int sd_collect(void* p, float* feats) {
    Pool& P = *(Pool*)p;
    int n = (int)P.slots.size();
    #pragma omp parallel for schedule(dynamic, 8)
    for (int i = 0; i < n; i++) {
        Slot& t = P.slots[i];
        while (t.deals > 0 && !t.waiting) {
            t.waiting = descend(P, t);
            if (t.waiting) break;
            bank_deal(t);
            if (--t.deals > 0) start_deal(t);
        }
    }
    P.pending.clear();
    for (int i = 0; i < n; i++) if (P.slots[i].waiting) P.pending.push_back(i);
    int m = (int)P.pending.size();
    #pragma omp parallel for schedule(dynamic, 8)
    for (int k = 0; k < m; k++) {
        Slot& t = P.slots[P.pending[k]];
        features(t.nodes[t.leaf].s, feats + (size_t)k * FEAT);
    }
    return m;
}

void sd_apply(void* p, const float* logits, const float* values) {
    Pool& P = *(Pool*)p;
    int m = (int)P.pending.size();
    #pragma omp parallel for schedule(dynamic, 8)
    for (int k = 0; k < m; k++) {
        Slot& t = P.slots[P.pending[k]];
        expand(t, logits + (size_t)k * NA, values[k]);
        t.waiting = false;
    }
    P.pending.clear();
}

int sd_finished(void* p, int* out) {
    Pool& P = *(Pool*)p;
    int m = 0;
    for (int i = 0; i < (int)P.slots.size(); i++) {
        Slot& t = P.slots[i];
        if (!t.reported && t.deals == 0 && !t.waiting) { t.reported = true; out[m++] = i; }
    }
    return m;
}

float sd_result(void* p, int i, float* visits, float* q) {
    const Slot& t = ((Pool*)p)->slots[i];
    memcpy(visits, t.visits, sizeof(t.visits));
    if (q) for (int a = 0; a < NA; a++) q[a] = t.visits[a] > 0 ? t.qsum[a] / t.visits[a] : 0.0f;
    return t.vn > 0 ? t.vsum / t.vn : 0.0f;
}

}  // extern "C"
