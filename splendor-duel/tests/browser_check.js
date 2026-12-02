// Plays the built page in headless Chromium by clicking like a person would.
//   node tests/browser_check.js <path to standalone html> <screenshot dir> [games]
const { chromium } = require("playwright");

(async () => {
  const [page_path, out_dir, games = "2"] = process.argv.slice(2);
  const browser = await chromium.launch();
  const errors = [];
  for (const [name, width, height, scheme] of [["desk", 1280, 900, "light"], ["phone", 400, 850, "dark"]]) {
    const p = await browser.newPage({ viewport: { width, height }, colorScheme: scheme, deviceScaleFactor: 1 });
    p.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    p.on("pageerror", (e) => errors.push(String(e)));
    await p.addInitScript(() => { window.SD_FAST = true; });
    await p.goto("file://" + page_path);
    await p.selectOption("#level", "2x60");
    await p.screenshot({ path: `${out_dir}/${name}-start.png`, fullPage: true });
    for (let g = 0; g < +games; g++) {
      await p.selectOption("#first", g % 2 ? "model" : "you");
      await p.click("#new-game");
      const phases = new Set();
      let clicks = 0, shot = false;
      for (; clicks < 1500; clicks++) {
        await p.waitForFunction(() => { const s = SD_PAGE.state(); return s.winner >= 0 || (s.turn === SD_PAGE.human() && !SD_PAGE.busy()); }, null, { timeout: 120000 });
        const st = await p.evaluate(() => ({ w: SD_PAGE.state().winner, ph: SD_PAGE.state().phase, n: SD_PAGE.state().nturn }));
        if (st.w >= 0) break;
        phases.add(st.ph);
        if (!shot && st.n > 30) { shot = true; await p.screenshot({ path: `${out_dir}/${name}-mid.png`, fullPage: true }); }
        // everything a person could click right now; prefer finishing what is started
        const primary = await p.$$("#actions .btn.primary:not([disabled])");
        let opts = await p.$$(".cell.can, .card.can, .deck.can, .royal.target, #actions .btn:not([disabled])");
        const buy = await p.$$(".card.buyable");
        if (primary.length && Math.random() < 0.7) opts = primary;
        else if (buy.length && Math.random() < 0.5) opts = buy;
        if (!opts.length) { errors.push("nothing to click: " + (await p.textContent("#status"))); break; }
        await opts[Math.floor(Math.random() * opts.length)].click();
      }
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth);
      console.log(name, "| game", g, "|", await p.textContent("#status"), "| clicks", clicks, "| phases", [...phases].join(""), "| log", (await p.$$("#log li")).length, "| overflow", overflow);
      if (g === 0) await p.screenshot({ path: `${out_dir}/${name}-end.png`, fullPage: true });
    }
    await p.close();
  }
  console.log("errors:", JSON.stringify(errors));
  await browser.close();
  process.exit(errors.length ? 1 : 0);
})();
