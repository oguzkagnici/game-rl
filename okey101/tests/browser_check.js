// Plays the built page through its own buttons.  node tests/browser_check.js <out dir> [team 0|1] [width] [en|tr]
const { chromium } = require('playwright'), { execFileSync } = require('child_process'), path = require('path');
(async () => {
  const [out, team = '0', width = '760', lang = 'en'] = process.argv.slice(2), root = path.join(__dirname, '..');
  const L = lang === 'tr' ? { file: 'okey101-tr', hint: 'Botun tercihi', again: 'Yeni oyun', these: 'Seçilenlerle aç', open: /^\d+ ile aç$/, add: /işle$/, thr: /( at|ceza\)|bitir)$/, joker: 'okey', fake: 'sahte okey', col: ['kırmızı', 'sarı', 'mavi', 'siyah'] }
    : { file: 'index', hint: 'The bot would', again: 'New game', these: 'Open with these', open: /^Open with \d+$/, add: /^Add/, thr: /^Throw/, joker: 'joker', fake: 'false joker', col: ['red', 'yellow', 'blue', 'black'] };
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: +width, height: 900 }, deviceScaleFactor: 1 }), errs = [];
  p.on('pageerror', e => errs.push(e.message)); p.on('console', m => m.type() === 'error' && !/ERR_|Failed to load/.test(m.text()) && errs.push(m.text()));
  await p.route(/googleapis|gstatic/, r => r.abort());
  await p.goto('file://' + root + '/web/dist/' + L.file + '.html');
  await p.waitForSelector('#setup[open]', { timeout: 15000 });
  await p.screenshot({ path: `${out}/setup${width}_${lang}.png` });
  // the network in the page against the one in Python, on the same positions
  const js = await p.evaluate(() => { const { X, policy } = okeyDebug, r = []; for (let s = 1; s < 6; s++) { X.w_new(s, s & 3); X.w_features(); r.push([...policy(new Float32Array(X.memory.buffer, X.w_x(), 52 * OKEY.P + OKEY.G).slice())]); } return r; });
  const py = JSON.parse(execFileSync('python3', ['-c', `
import sys, json; sys.path.insert(0, '.')
import torch, numpy as np, engine as E, model as M
n = M.load('runs/expert/iter00810.pt')[0]; p = E.Pool(1); r = []
for s in range(1, 6):
    p.deal(0, s, s & 3); x, l = p.obs([0])
    r.append(n.policy(torch.from_numpy(x), torch.ones(1, E.NA, dtype=torch.bool))[0].tolist())
print(json.dumps(r))`], { cwd: root }).toString());
  let worst = 0; js.forEach((r, i) => r.forEach((v, k) => worst = Math.max(worst, Math.abs(v - py[i][k]))));
  console.log('largest difference from the Python network:', worst.toFixed(4));
  await p.click(`label:has(#t${team})`); await p.click('label:has(#h3)'); await p.click('label:has(#l1)'); await p.click('#deal'); await p.click('#fast');
  const words = new Set();
  let shots = 0, custom = 0, off = 0, hands = 0, tried = false; const t0 = Date.now();
  while (Date.now() - t0 < 75000) {
    if (await p.$('#end[open]')) { hands++; await p.screenshot({ path: `${out}/end${width}_${team}_${lang}.png` }); if (await p.textContent('#next') === L.again) break; await p.click('#next'); }
    const q = await p.evaluate(() => { const s = okeyDebug.S; return { my: s.cur === 0 && !s.over && !okeyDebug.busy, phase: s.phase, open: s.p[0].open, n: s.melds.length, arr: s.arr.length, canOpen: s.open, sum: s.p.map(p => p.hand.reduce((a, b) => a + b, 0) === p.n).every(Boolean) }; });
    for (const w of (await p.evaluate(() => document.body.innerText)).match(/[\p{L}’]+/gu) || []) words.add(w);
    if (!q.sum) errs.push('hand size');
    if (!q.my) { await p.waitForTimeout(40); continue; }
    if (q.n > 3 && shots < 1) { shots++; await p.screenshot({ path: `${out}/mid${width}_${team}_${lang}.png`, fullPage: false }); }
    if (q.phase === 1 && !tried && !q.open) {                              // the hint, then sorting by dragging
      tried = true; await p.click('#hint'); await p.waitForFunction(h => document.getElementById('say').textContent.includes(h), L.hint);
      console.log(await p.textContent('#say')); await p.click('#runs');
      const from = p.locator('#rack button').first(), lab = await from.getAttribute('aria-label'), A = await from.boundingBox(), B = await p.locator('.slot').nth(29).boundingBox();
      await p.mouse.move(A.x + 9, A.y + 9); await p.mouse.down(); await p.mouse.move(A.x + 40, A.y + 30); await p.mouse.move(B.x + 9, B.y + 9); await p.mouse.up();
      if (await p.locator('.slot').nth(29).locator('button').getAttribute('aria-label') !== lab) errs.push('drag to sort');
      const n = await p.evaluate(() => okeyDebug.M.moves.length), i = await p.evaluate(col => { const s = okeyDebug.S; return [...document.querySelectorAll('#rack button')].findIndex(b => { const m = b.getAttribute('aria-label').match(/^(\S+) (\d+)/); return m && !s.fits[col.indexOf(m[1]) * 13 + +m[2] - 1]; }); }, L.col);
      const C = await p.locator('#rack button').nth(i).boundingBox(), D = await p.locator('#me .disc').boundingBox();
      await p.mouse.move(C.x + 9, C.y + 9); await p.mouse.down(); await p.mouse.move(C.x + 30, C.y - 30); await p.mouse.move(D.x + 60, D.y + 12); await p.mouse.up(); await p.waitForTimeout(20);
      if (await p.evaluate(() => okeyDebug.M.moves.length) <= n) errs.push('drag to throw');
      continue;
    }
    const a = await p.evaluate(() => okeyDebug.think(0, () => true));
    if (a === 0) await p.click('#draw'); else if (a === 1) await p.click('#take');
    else if (a === 2) {                                                   // open by hand: select the arranged melds
      const k = await p.evaluate(() => { document.getElementById('runs').click(); const s = okeyDebug.S; return s.arr.reduce((x, m) => x + m.n, 0); });
      const bs = await p.$$('#rack button'); if (k < bs.length) { for (let i = 0; i < k; i++) await p.click(`#rack button >> nth=${i}`); const l = p.locator('#acts button', { hasText: L.these }); if (await l.count()) { await l.click(); custom++; continue; } errs.push('no custom open'); }
      await p.locator('#acts button', { hasText: L.open }).click();
    } else if (a < 7) await p.evaluate(a => okeyDebug.mine(a), a);
    else { const t = a < 60 ? a - 7 : a - 60, lab = t === 52 ? L.joker : L.col[t / 13 | 0] + ' ' + (t % 13 + 1);
      await p.evaluate(() => document.querySelectorAll('#rack .sel').forEach(b => b.click()));
      await p.locator(`#rack button[aria-label="${lab}"], #rack button[aria-label="${lab}, ${L.fake}"]`).first().click();
      await p.locator('#acts button', { hasText: a < 60 ? L.add : L.thr }).first().click(); if (a < 60) off++; }
  }
  const before = await p.evaluate(() => JSON.stringify([okeyDebug.M, okeyDebug.S.p]));
  await p.reload(); await p.waitForFunction(() => window.okeyDebug); await p.waitForTimeout(100);
  const same = await p.evaluate(b => { const [m, s] = JSON.parse(b); return okeyDebug.M.seeds[0] === m.seeds[0] && okeyDebug.M.moves.length >= m.moves.length && okeyDebug.M.results.length === m.results.length; }, before);
  const wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  console.log({ hands, custom, off, resumes: same, sideways: wide, seconds: (Date.now() - t0) / 1000, errs });
  if (lang === 'tr') console.log([...words].sort().join(' '));
  await b.close();
})();
