// Splendor Duel in JavaScript: the same rules, features, network and search as duel/engine.cpp and
// duel/model.py, checked against them by tests/test_web.py.
(function (root) {
"use strict";
const NC = 67, NR = 4, NCELL = 25, NTOK = 7, PEARL = 5, GOLD = 6, MAXTURN = 200, WILD_COL = 5, NO_COL = 6;
const AB_AGAIN = 1, AB_TOKEN = 2, AB_PRIV = 4, AB_STEAL = 8, NLINE = 145;
const A_LINE = 0, A_PRIV = 145, A_REPL = 170, A_GOLD = 171, A_RES = 196, A_RESDECK = 263, A_BUY = 266,
      A_WILD = 333, A_TAKE = 338, A_STEAL = 363, A_DISC = 369, A_ROYAL = 376, NA = 380;
const F_BOARD = 175, F_PLAYER = 24, F_GLOBAL = 40, F_CARD = 9, FEAT = F_BOARD + 2 * F_PLAYER + F_GLOBAL + NC * F_CARD;
const MAIN = 0, RESERVE = 1, WILD = 2, TAKE = 3, STEAL = 4, ROYAL = 5, DISCARD = 6;
const L_DECK = 0, L_PYR = 1, L_RES0 = 2, L_OWN0 = 4;
const PYR = [5, 4, 3];
let CARD = [], ROYALS = [];
const LINE = [], SPIRAL = [];

function setCards(cards, royals) {       // rows of duel/cards.py
  CARD = cards.map((c) => ({ level: c[0], colour: c[1], bonus: c[2], points: c[3], crowns: c[4], ability: c[5], cost: c.slice(6, 12) }));
  ROYALS = royals.map((r) => ({ points: r[0], ability: r[1] }));
  LINE.length = 0; SPIRAL.length = 0;
  for (let c = 0; c < NCELL; c++) LINE.push([c]);
  const dr = [0, 1, 1, 1], dc = [1, 0, 1, -1];
  for (let len = 2; len <= 3; len++)
    for (let d = 0; d < 4; d++)
      for (let r = 0; r < 5; r++)
        for (let c = 0; c < 5; c++) {
          const r2 = r + dr[d] * (len - 1), c2 = c + dc[d] * (len - 1);
          if (r2 < 0 || r2 > 4 || c2 < 0 || c2 > 4) continue;
          const l = [];
          for (let k = 0; k < len; k++) l.push((r + dr[d] * k) * 5 + c + dc[d] * k);
          LINE.push(l);
        }
  let r = 2, c = 2, step = 1, dir = 0;
  const sr = [0, 1, 0, -1], sc = [1, 0, -1, 0];
  SPIRAL.push(12);
  while (SPIRAL.length < NCELL) {
    for (let rep = 0; rep < 2 && SPIRAL.length < NCELL; rep++) {
      for (let i = 0; i < step && SPIRAL.length < NCELL; i++) {
        r += sr[dir]; c += sc[dir];
        if (r >= 0 && r < 5 && c >= 0 && c < 5) SPIRAL.push(r * 5 + c);
      }
      dir = (dir + 1) & 3;
    }
    step++;
  }
}

function newState() {
  return { turn: 0, phase: MAIN, winner: -1, nturn: 0, board: new Uint8Array(NCELL), bag: new Uint8Array(NTOK),
           tok: new Uint8Array(14), bonus: new Uint8Array(10), colpts: new Uint8Array(10),
           pts: [0, 0], crowns: [0, 0], priv: [0, 0], nres: [0, 0], nroyal: [0, 0], tablePriv: 3, royals: 15,
           loc: new Uint8Array(NC), hid: new Uint8Array(NC), deck: [new Uint8Array(30), new Uint8Array(30), new Uint8Array(30)], nd: [0, 0, 0],
           repl: 0, again: 0, pcard: 0, takeCol: 0, prevcr: 0, rng: 1 };
}
function clone(s) {
  return { turn: s.turn, phase: s.phase, winner: s.winner, nturn: s.nturn, board: s.board.slice(), bag: s.bag.slice(),
           tok: s.tok.slice(), bonus: s.bonus.slice(), colpts: s.colpts.slice(),
           pts: [s.pts[0], s.pts[1]], crowns: [s.crowns[0], s.crowns[1]], priv: [s.priv[0], s.priv[1]], nres: [s.nres[0], s.nres[1]],
           nroyal: [s.nroyal[0], s.nroyal[1]], tablePriv: s.tablePriv, royals: s.royals,
           loc: s.loc.slice(), hid: s.hid.slice(), deck: [s.deck[0].slice(), s.deck[1].slice(), s.deck[2].slice()], nd: [s.nd[0], s.nd[1], s.nd[2]],
           repl: s.repl, again: s.again, pcard: s.pcard, takeCol: s.takeCol, prevcr: s.prevcr, rng: s.rng };
}
function rnd(s) { let x = s.rng; x ^= x << 13; x ^= x >>> 17; x ^= x << 5; s.rng = x >>> 0; return s.rng; }
function sum(a, from, n) { let t = 0; for (let i = 0; i < n; i++) t += a[from + i]; return t; }
function takePriv(s, p) {
  if (s.tablePriv) { s.tablePriv--; s.priv[p]++; }
  else if (s.priv[1 - p]) { s.priv[1 - p]--; s.priv[p]++; }
}
function shortfall(s, p, c) {            // gold needed by p to buy c
  let g = 0;
  for (let t = 0; t < 6; t++) {
    const need = CARD[c].cost[t] - (t < 5 ? s.bonus[p * 5 + t] : 0);
    if (need > s.tok[p * 7 + t]) g += need - s.tok[p * 7 + t];
  }
  return g;
}
function canBuy(s, p, c) {
  if (CARD[c].colour === WILD_COL && sum(s.bonus, p * 5, 5) === 0) return false;
  return shortfall(s, p, c) <= s.tok[p * 7 + GOLD];
}
function refill(s, l) { if (s.nd[l]) s.loc[s.deck[l][--s.nd[l]]] = L_PYR; }
function hasEmpty(s) { for (let c = 0; c < NCELL; c++) if (!s.board[c]) return true; return false; }
function canReplenish(s) { return !s.repl && sum(s.bag, 0, NTOK) > 0 && hasEmpty(s); }

function finishTurn(s) {
  const me = s.turn;
  if (s.pts[me] >= 20 || s.crowns[me] >= 10) s.winner = me;
  for (let k = 0; k < 5; k++) if (s.colpts[me * 5 + k] >= 10) s.winner = me;
  if (s.winner >= 0) return;
  if (++s.nturn >= MAXTURN) { s.winner = 2; return; }
  if (!s.again) s.turn = 1 - me;
  s.again = 0; s.repl = 0; s.phase = MAIN;
}
function endTurn(s) {
  if (sum(s.tok, s.turn * 7, NTOK) > 10) { s.phase = DISCARD; return; }
  finishTurn(s);
}
function afterAbility(s) {
  const cr = s.crowns[s.turn];
  if (s.royals && ((s.prevcr < 3 && cr >= 3) || (s.prevcr < 6 && cr >= 6))) { s.prevcr = cr; s.phase = ROYAL; return; }
  endTurn(s);
}
function ability(s, ab, col) {
  const me = s.turn, op = 1 - me;
  if (ab & AB_AGAIN) s.again = 1;
  if (ab & AB_PRIV) takePriv(s, me);
  if (ab & AB_TOKEN) for (let c = 0; c < NCELL; c++) if (s.board[c] === col + 1) { s.phase = TAKE; s.takeCol = col; return; }
  if ((ab & AB_STEAL) && sum(s.tok, op * 7, 6) > 0) { s.phase = STEAL; return; }
  afterAbility(s);
}
function gain(s, c, col) {
  const me = s.turn, k = CARD[c];
  if (col < 5) { s.bonus[me * 5 + col] += k.bonus; s.colpts[me * 5 + col] += k.points; }
  s.pts[me] += k.points; s.crowns[me] += k.crowns;
  ability(s, k.ability, col);
}

function legalActions(s) {
  const out = [], me = s.turn, op = 1 - me;
  if (s.winner >= 0) return out;
  switch (s.phase) {
    case MAIN: {
      for (let l = 0; l < NLINE; l++) {
        let ok = true;
        for (const c of LINE[l]) { const v = s.board[c]; if (!v || v === GOLD + 1) { ok = false; break; } }
        if (ok) out.push(A_LINE + l);
      }
      const gems = out.length > 0;
      let reservable = s.nd[0] || s.nd[1] || s.nd[2];
      for (let c = 0; c < NC && !reservable; c++) reservable = s.loc[c] === L_PYR;
      if (s.nres[me] < 3 && reservable) for (let c = 0; c < NCELL; c++) if (s.board[c] === GOLD + 1) out.push(A_GOLD + c);
      for (let c = 0; c < NC; c++) if ((s.loc[c] === L_PYR || s.loc[c] === L_RES0 + me) && canBuy(s, me, c)) out.push(A_BUY + c);
      if (!out.length) { out.push(A_REPL); return out; }
      if (s.priv[me] && !s.repl && gems) for (let c = 0; c < NCELL; c++) if (s.board[c] && s.board[c] !== GOLD + 1) out.push(A_PRIV + c);
      if (canReplenish(s)) out.push(A_REPL);
      break;
    }
    case RESERVE:
      for (let c = 0; c < NC; c++) if (s.loc[c] === L_PYR) out.push(A_RES + c);
      for (let l = 0; l < 3; l++) if (s.nd[l]) out.push(A_RESDECK + l);
      break;
    case WILD: for (let k = 0; k < 5; k++) if (s.bonus[me * 5 + k]) out.push(A_WILD + k); break;
    case TAKE: for (let c = 0; c < NCELL; c++) if (s.board[c] === s.takeCol + 1) out.push(A_TAKE + c); break;
    case STEAL: for (let t = 0; t < 6; t++) if (s.tok[op * 7 + t]) out.push(A_STEAL + t); break;
    case ROYAL: for (let r = 0; r < NR; r++) if ((s.royals >> r) & 1) out.push(A_ROYAL + r); break;
    case DISCARD: for (let t = 0; t < NTOK; t++) if (s.tok[me * 7 + t]) out.push(A_DISC + t); break;
  }
  return out;
}

function applyAction(s, a) {
  const me = s.turn, op = 1 - me;
  if (s.phase === MAIN) s.prevcr = s.crowns[me];
  if (a < A_PRIV) {
    const cnt = new Uint8Array(NTOK);
    for (const c of LINE[a - A_LINE]) { const t = s.board[c] - 1; s.board[c] = 0; s.tok[me * 7 + t]++; cnt[t]++; }
    let gift = cnt[PEARL] >= 2;
    for (let t = 0; t < 5; t++) if (cnt[t] === 3) gift = true;
    if (gift) takePriv(s, op);
    endTurn(s);
  } else if (a < A_REPL) {
    const c = a - A_PRIV;
    s.tok[me * 7 + s.board[c] - 1]++; s.board[c] = 0; s.priv[me]--; s.tablePriv++;
  } else if (a === A_REPL) {
    if (canReplenish(s)) {
      for (let k = 0; k < NCELL; k++) {
        const c = SPIRAL[k], left = sum(s.bag, 0, NTOK);
        if (s.board[c] || !left) continue;
        let r = rnd(s) % left, t = 0;
        while (r >= s.bag[t]) r -= s.bag[t++];
        s.bag[t]--; s.board[c] = t + 1;
      }
      s.repl = 1;
      takePriv(s, op);
    } else finishTurn(s);
  } else if (a < A_RES) {
    s.board[a - A_GOLD] = 0; s.tok[me * 7 + GOLD]++; s.phase = RESERVE;
  } else if (a < A_BUY) {
    let c;
    if (a < A_RESDECK) { c = a - A_RES; s.hid[c] = 0; refill(s, CARD[c].level - 1); }
    else { const l = a - A_RESDECK; c = s.deck[l][--s.nd[l]]; s.hid[c] = 1; }
    s.loc[c] = L_RES0 + me; s.nres[me]++;
    endTurn(s);
  } else if (a < A_WILD) {
    const c = a - A_BUY; let gold = 0;
    for (let t = 0; t < 6; t++) {
      const need = Math.max(0, CARD[c].cost[t] - (t < 5 ? s.bonus[me * 5 + t] : 0)), use = Math.min(need, s.tok[me * 7 + t]);
      s.tok[me * 7 + t] -= use; s.bag[t] += use; gold += need - use;
    }
    s.tok[me * 7 + GOLD] -= gold; s.bag[GOLD] += gold;
    if (s.loc[c] === L_PYR) refill(s, CARD[c].level - 1); else s.nres[me]--;
    s.loc[c] = L_OWN0 + me; s.hid[c] = 0; s.pcard = c;
    if (CARD[c].colour === WILD_COL) s.phase = WILD; else gain(s, c, CARD[c].colour);
  } else if (a < A_TAKE) {
    gain(s, s.pcard, a - A_WILD);
  } else if (a < A_STEAL) {
    const c = a - A_TAKE;
    s.tok[me * 7 + s.board[c] - 1]++; s.board[c] = 0;
    afterAbility(s);
  } else if (a < A_DISC) {
    const t = a - A_STEAL;
    s.tok[op * 7 + t]--; s.tok[me * 7 + t]++;
    afterAbility(s);
  } else if (a < A_ROYAL) {
    const t = a - A_DISC;
    s.tok[me * 7 + t]--; s.bag[t]++;
    endTurn(s);
  } else {
    const r = a - A_ROYAL;
    s.royals &= ~(1 << r); s.nroyal[me]++; s.pts[me] += ROYALS[r].points;
    ability(s, ROYALS[r].ability, NO_COL);
  }
  return s;
}

function shuffle(s, a, n) { for (let i = n - 1; i > 0; i--) { const j = rnd(s) % (i + 1), x = a[i]; a[i] = a[j]; a[j] = x; } }
function newGame(first, seed) {
  const s = newState();
  s.rng = (seed | 1) >>> 0;
  for (let k = 0; k < 8; k++) rnd(s);
  for (let c = 0; c < NC; c++) { const l = CARD[c].level - 1; s.deck[l][s.nd[l]++] = c; }
  for (let l = 0; l < 3; l++) { shuffle(s, s.deck[l], s.nd[l]); for (let k = 0; k < PYR[l]; k++) refill(s, l); }
  const tk = [];
  for (let t = 0; t < 5; t++) for (let k = 0; k < 4; k++) tk.push(t + 1);
  tk.push(PEARL + 1, PEARL + 1, GOLD + 1, GOLD + 1, GOLD + 1);
  shuffle(s, tk, NCELL);
  s.board.set(tk);
  s.turn = first;
  takePriv(s, 1 - first);
  return s;
}
// Re-deal everything `pov` cannot see: the deck orders and the opponent's cards reserved from a deck top.
function determinize(s, pov, rand32) {
  const op = 1 - pov;
  s.rng = (rand32() | 1) >>> 0;
  for (let l = 0; l < 3; l++) {
    const all = []; let nh = 0;
    for (let k = 0; k < s.nd[l]; k++) all.push(s.deck[l][k]);
    for (let c = 0; c < NC; c++) if (s.loc[c] === L_RES0 + op && s.hid[c] && CARD[c].level === l + 1) { all.push(c); nh++; }
    shuffle(s, all, all.length);
    for (let k = 0; k < nh; k++) { s.loc[all[k]] = L_RES0 + op; s.hid[all[k]] = 1; }
    for (let k = nh; k < all.length; k++) { s.deck[l][k - nh] = all[k]; s.loc[all[k]] = L_DECK; s.hid[all[k]] = 0; }
  }
}

function features(s) {
  const f = new Float32Array(FEAT), me = s.turn, op = 1 - me, onboard = new Uint8Array(NTOK);
  for (let c = 0; c < NCELL; c++) if (s.board[c]) { f[c * 7 + s.board[c] - 1] = 1; onboard[s.board[c] - 1]++; }
  let o = F_BOARD;
  for (let k = 0; k < 2; k++, o += F_PLAYER) {
    const p = k ? op : me; let nh = 0;
    for (let c = 0; c < NC; c++) if (s.loc[c] === L_RES0 + p && s.hid[c]) nh++;
    for (let t = 0; t < NTOK; t++) f[o + t] = s.tok[p * 7 + t] / 4;
    for (let t = 0; t < 5; t++) { f[o + 7 + t] = s.bonus[p * 5 + t] / 5; f[o + 14 + t] = s.colpts[p * 5 + t] / 10; }
    f[o + 12] = s.pts[p] / 20; f[o + 13] = s.crowns[p] / 10;
    f[o + 19] = s.priv[p] / 3; f[o + 20] = s.nres[p] / 3; f[o + 21] = sum(s.tok, p * 7, NTOK) / 10;
    f[o + 22] = s.nroyal[p] / 2; f[o + 23] = nh / 3;
  }
  for (let t = 0; t < NTOK; t++) { f[o + t] = s.bag[t] / 4; f[o + 33 + t] = onboard[t] / 4; }
  f[o + 7] = s.tablePriv / 3;
  for (let r = 0; r < NR; r++) f[o + 8 + r] = (s.royals >> r) & 1;
  f[o + 12] = s.nd[0] / 25; f[o + 13] = s.nd[1] / 20; f[o + 14] = s.nd[2] / 10;
  f[o + 15 + s.phase] = 1;
  f[o + 22] = s.repl; f[o + 23] = s.again;
  if (s.phase === TAKE) f[o + 24 + s.takeCol] = 1;
  if (s.phase === WILD) { f[o + 29] = CARD[s.pcard].points / 5; f[o + 30] = CARD[s.pcard].crowns / 3; }
  f[o + 31] = s.nturn / MAXTURN; f[o + 32] = canReplenish(s) ? 1 : 0;
  o += F_GLOBAL;
  for (let c = 0; c < NC; c++, o += F_CARD) {
    const l = s.loc[c], oppSeen = l === L_RES0 + op && !s.hid[c];
    f[o] = l === L_PYR ? 1 : 0; f[o + 1] = l === L_RES0 + me ? 1 : 0; f[o + 2] = oppSeen ? 1 : 0;
    f[o + 3] = l === L_OWN0 + me ? 1 : 0; f[o + 4] = l === L_OWN0 + op ? 1 : 0;
    if (l === L_PYR || l === L_RES0 + me || oppSeen) {
      f[o + 5] = Math.min(shortfall(s, me, c), 8) / 8; f[o + 6] = l !== L_RES0 + op && canBuy(s, me, c) ? 1 : 0;
      f[o + 7] = Math.min(shortfall(s, op, c), 8) / 8; f[o + 8] = l !== L_RES0 + me && canBuy(s, op, c) ? 1 : 0;
    }
  }
  return f;
}

// The int32 dump of the C++ engine (sd_get / sd_set).
function fromDump(o) {
  const s = newState();
  s.turn = o[0]; s.phase = o[1]; s.winner = o[2]; s.nturn = o[3]; s.pts = [o[4], o[5]]; s.crowns = [o[6], o[7]];
  s.priv = [o[8], o[9]]; s.nres = [o[10], o[11]]; s.nroyal = [o[12], o[13]]; s.tablePriv = o[14]; s.royals = o[15];
  s.repl = o[16] & 1; s.again = (o[16] >> 1) & 1; s.pcard = o[17]; s.takeCol = o[18] & 15; s.prevcr = o[18] >> 4; s.rng = o[19] >>> 0 || 1;
  let k = 20;
  for (let c = 0; c < NCELL; c++) s.board[c] = o[k++];
  for (let t = 0; t < NTOK; t++) s.bag[t] = o[k++];
  for (let i = 0; i < 14; i++) s.tok[i] = o[k++];
  for (let i = 0; i < 10; i++) s.bonus[i] = o[k++];
  for (let i = 0; i < 10; i++) s.colpts[i] = o[k++];
  for (let c = 0; c < NC; c++) s.loc[c] = o[k++];
  for (let c = 0; c < NC; c++) s.hid[c] = o[k++];
  for (let l = 0; l < 3; l++) s.nd[l] = o[k++];
  for (let l = 0; l < 3; l++) for (let i = 0; i < 30; i++) s.deck[l][i] = o[k++];
  return s;
}
function toDump(s) {
  const o = [s.turn, s.phase, s.winner, s.nturn, s.pts[0], s.pts[1], s.crowns[0], s.crowns[1], s.priv[0], s.priv[1], s.nres[0], s.nres[1],
             s.nroyal[0], s.nroyal[1], s.tablePriv, s.royals, s.repl | (s.again << 1), s.pcard, s.takeCol | (s.prevcr << 4), s.rng | 0];
  o.push(...s.board, ...s.bag, ...s.tok, ...s.bonus, ...s.colpts, ...s.loc, ...s.hid, ...s.nd);
  for (let l = 0; l < 3; l++) for (let i = 0; i < 30; i++) o.push(i < s.nd[l] ? s.deck[l][i] : 0);
  return o;
}

// ------------------------------------------------------------------ network --
function f16to32(u16) {
  const out = new Float32Array(u16.length);
  for (let i = 0; i < u16.length; i++) {
    const h = u16[i], sgn = h & 0x8000 ? -1 : 1, e = (h >> 10) & 31, m = h & 1023;
    out[i] = sgn * (e === 0 ? m * 2 ** -24 : e === 31 ? (m ? NaN : Infinity) : (1 + m / 1024) * 2 ** (e - 15));
  }
  return out;
}
function erf(x) {                        // Abramowitz-Stegun 7.1.26, error below 1.5e-7
  const s = x < 0 ? -1 : 1, a = Math.abs(x), t = 1 / (1 + 0.3275911 * a);
  return s * (1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-a * a));
}
function gelu(x) { return 0.5 * x * (1 + erf(x * Math.SQRT1_2)); }

function loadNet(spec) {
  const bin = typeof atob === "function" ? Uint8Array.from(atob(spec.data), (c) => c.charCodeAt(0)) : new Uint8Array(Buffer.from(spec.data, "base64"));
  const all = f16to32(new Uint16Array(bin.buffer, bin.byteOffset, bin.length >> 1));
  const d = spec.dim, B = spec.blocks;
  let off = 0;
  const take = (n) => { const a = all.subarray(off, off + n); off += n; return a; };
  const lin = (nin, nout) => ({ w: take(nin * nout), b: take(nout), nin, nout });
  const norm = () => ({ w: take(d), b: take(d) });
  const W = { inp: lin(FEAT, d), blocks: [] };
  for (let b = 0; b < B; b++) W.blocks.push({ n: norm(), f1: lin(d, d), f2: lin(d, d) });
  W.norm = norm(); W.policy = lin(d, NA); W.v1 = lin(d, 128); W.v2 = lin(128, 1);
  if (off !== all.length) throw new Error("weight size mismatch");
  function linear(l, x, y) {
    const { w, b, nin, nout } = l;
    for (let o = 0; o < nout; o++) {
      let acc = b[o]; const wo = o * nin;
      for (let i = 0; i < nin; i++) acc += w[wo + i] * x[i];
      y[o] = acc;
    }
    return y;
  }
  function sparseLinear(l, x, y) {       // the input is mostly zeros
    const { w, b, nin, nout } = l, nz = [];
    for (let i = 0; i < nin; i++) if (x[i] !== 0) nz.push(i);
    for (let o = 0; o < nout; o++) {
      let acc = b[o]; const wo = o * nin;
      for (const i of nz) acc += w[wo + i] * x[i];
      y[o] = acc;
    }
    return y;
  }
  function layerNorm(nm, x, y) {
    let mean = 0, v = 0;
    for (let i = 0; i < d; i++) mean += x[i];
    mean /= d;
    for (let i = 0; i < d; i++) { const c = x[i] - mean; v += c * c; }
    const inv = 1 / Math.sqrt(v / d + 1e-5);
    for (let i = 0; i < d; i++) y[i] = (x[i] - mean) * inv * nm.w[i] + nm.b[i];
    return y;
  }
  const x = new Float32Array(d), y = new Float32Array(d), h = new Float32Array(d), v1 = new Float32Array(128), v2 = new Float32Array(1);
  return function evaluate(feat) {       // Float32Array(FEAT) -> {logits: Float32Array(NA), value}
    sparseLinear(W.inp, feat, x);
    for (const b of W.blocks) {
      linear(b.f1, layerNorm(b.n, x, y), h);
      for (let i = 0; i < d; i++) h[i] = gelu(h[i]);
      linear(b.f2, h, y);
      for (let i = 0; i < d; i++) x[i] += y[i];
    }
    layerNorm(W.norm, x, y);
    const logits = linear(W.policy, y, new Float32Array(NA));
    linear(W.v1, y, v1);
    for (let i = 0; i < 128; i++) v1[i] = gelu(v1[i]);
    return { logits, value: Math.tanh(linear(W.v2, v1, v2)[0]) };
  };
}

// ------------------------------------------------------------------- search --
// `sims` simulations in each of `deals` re-deals of the cards the player to move cannot see.
// step(budget) runs up to `budget` network evaluations and returns true when the search is finished.
function makeSearch(game, evaluate, sims, deals, rand32, cpuct = 1.5, fpu = 0.25) {
  const S = { visits: new Float64Array(NA), qsum: new Float64Array(NA), vsum: 0, vn: 0, dealsLeft: deals, evals: 0, total: sims * deals, simsDone: 0 };
  let nodes, done, path, leaf;
  const startDeal = () => {
    const root = { s: clone(game), n: 0, w: 0, edges: null };
    determinize(root.s, game.turn, rand32);
    nodes = root; done = 0;
  };
  const backup = (v) => {
    const tl = leaf.s.turn;
    leaf.n++; leaf.w += v;
    for (let i = path.length - 1; i >= 0; i--) {
      const [par, e] = path[i], pv = par.s.turn === tl ? v : -v;
      e.n++; e.w += pv; par.n++; par.w += pv;
    }
    done++; S.simsDone++;
  };
  const descend = () => {                 // true when a leaf waits for the network
    while (done < sims) {
      path = [];
      let nd = nodes;
      for (;;) {
        if (nd.s.winner >= 0) { leaf = nd; backup(nd.s.winner === 2 ? 0 : nd.s.winner === nd.s.turn ? 1 : -1); break; }
        if (!nd.edges) { leaf = nd; return true; }
        const sq = Math.sqrt(Math.max(nd.n, 1)), fq = (nd.n > 0 ? nd.w / nd.n : 0) - fpu;
        let best = null, bs = -1e30;
        for (const e of nd.edges) {
          const sc = (e.n > 0 ? e.w / e.n : fq) + cpuct * e.p * sq / (1 + e.n);
          if (sc > bs) { bs = sc; best = e; }
        }
        path.push([nd, best]);
        if (!best.child) { const cs = clone(nd.s); applyAction(cs, best.a); best.child = { s: cs, n: 0, w: 0, edges: null }; }
        nd = best.child;
      }
    }
    return false;
  };
  const expand = () => {
    const acts = legalActions(leaf.s), { logits, value } = evaluate(features(leaf.s));
    let mx = -1e30, tot = 0;
    for (const a of acts) if (logits[a] > mx) mx = logits[a];
    const pr = acts.map((a) => { const p = Math.exp(logits[a] - mx); tot += p; return p; });
    leaf.edges = acts.map((a, i) => ({ a, p: pr[i] / tot, n: 0, w: 0, child: null }));
    backup(value);
  };
  startDeal();
  S.step = (budget) => {
    while (S.dealsLeft > 0) {
      if (descend()) {
        if (budget-- <= 0) return false;
        expand(); S.evals++;
        continue;
      }
      for (const e of nodes.edges || []) { S.visits[e.a] += e.n; S.qsum[e.a] += e.w; }
      S.vsum += nodes.w; S.vn += nodes.n;
      if (--S.dealsLeft > 0) startDeal();
    }
    return true;
  };
  S.best = () => { let b = -1, bv = -1; for (let a = 0; a < NA; a++) if (S.visits[a] > bv) { bv = S.visits[a]; b = a; } return b; };
  S.value = () => (S.vn > 0 ? S.vsum / S.vn : 0);        // for the player to move, in [-1, 1]
  return S;
}

const SD = { NC, NR, NCELL, NTOK, PEARL, GOLD, NA, FEAT, MAXTURN, WILD_COL, NO_COL, AB_AGAIN, AB_TOKEN, AB_PRIV, AB_STEAL,
             A_LINE, A_PRIV, A_REPL, A_GOLD, A_RES, A_RESDECK, A_BUY, A_WILD, A_TAKE, A_STEAL, A_DISC, A_ROYAL,
             MAIN, RESERVE, WILD, TAKE, STEAL, ROYAL, DISCARD, L_DECK, L_PYR, L_RES0, L_OWN0, LINE,
             cards: () => CARD, royals: () => ROYALS,
             setCards, newState, clone, newGame, legalActions, applyAction, features, determinize, shortfall, canBuy, canReplenish,
             fromDump, toDump, loadNet, makeSearch };
if (typeof module !== "undefined" && module.exports) module.exports = SD; else root.SD = SD;
})(typeof window !== "undefined" ? window : globalThis);
