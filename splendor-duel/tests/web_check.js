// Replays positions recorded from the C++ engine and PyTorch through web/duel.js.
//   node tests/web_check.js cases.json
const SD = require("../web/duel.js");
const data = JSON.parse(require("fs").readFileSync(process.argv[2]));
SD.setCards(data.cards, data.royals);
const evaluate = SD.loadNet(data.net);
let bad = 0, featErr = 0, logitErr = 0, valueErr = 0;
for (const c of data.cases) {
  const s = SD.fromDump(c.dump);
  if (JSON.stringify(SD.toDump(s)) !== JSON.stringify(c.dump)) { bad++; if (bad < 4) console.log("dump round trip differs"); }
  const legal = SD.legalActions(s).slice().sort((a, b) => a - b);
  if (JSON.stringify(legal) !== JSON.stringify(c.legal)) { bad++; if (bad < 4) console.log("legal differs", legal, c.legal); }
  const f = SD.features(s);
  for (let i = 0; i < f.length; i++) featErr = Math.max(featErr, Math.abs(f[i] - c.feat[i]));
  if (c.logits) {
    const { logits, value } = evaluate(f);
    for (const a of c.legal) logitErr = Math.max(logitErr, Math.abs(logits[a] - c.logits[a]));
    valueErr = Math.max(valueErr, Math.abs(value - c.value));
  }
  SD.applyAction(s, c.action);
  const next = SD.toDump(s);
  if (JSON.stringify(next) !== JSON.stringify(c.next)) { bad++; if (bad < 4) console.log("next state differs after action", c.action, "\n", JSON.stringify(next), "\n", JSON.stringify(c.next)); }
}
// the search against random play
let seed = 12345;
const rand32 = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed; };
let wins = 0, ms = 0, evals = 0;
const games = 6;
for (let g = 0; g < games; g++) {
  const s = SD.newGame(g & 1, rand32()), net = (g >> 1) & 1;
  while (s.winner < 0) {
    const acts = SD.legalActions(s);
    let a = acts[rand32() % acts.length];
    if (s.turn === net && acts.length > 1) {
      const t0 = Date.now(), search = SD.makeSearch(s, evaluate, 20, 2, rand32);
      search.step(1e9); a = search.best(); ms += Date.now() - t0; evals += search.evals;
    }
    SD.applyAction(s, a);
  }
  if (s.winner === net) wins++;
}
console.log(`${data.cases.length} positions: ${bad} mismatches, featErr ${featErr.toExponential(1)}, logitErr ${logitErr.toFixed(4)}, valueErr ${valueErr.toFixed(4)}`);
console.log(`search vs random: ${wins}/${games} wins, ${(ms / Math.max(evals, 1)).toFixed(2)} ms per evaluation`);
process.exit(bad || featErr > 1e-5 || logitErr > 0.05 || valueErr > 0.02 ? 1 : 0);
