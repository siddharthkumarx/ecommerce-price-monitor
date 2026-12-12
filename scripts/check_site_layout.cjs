// Dashboard layout check (D-084): node scripts/check_site_layout.cjs <absolute site dir>
// Checks, at 1280 and 390 px and in every range, that no visible step label, value label,
// series label or x label overlaps another or the axis of its chart.
const { chromium } = require('playwright');
(async () => {
  const [dir] = process.argv.slice(2);
  const b = await chromium.launch();
  let bad = 0;
  for (const w of [1280, 390]) {
    const ctx = await b.newContext({ viewport: { width: w, height: 900 }, reducedMotion: 'reduce' });
    const p = await ctx.newPage();
    await p.goto('file://' + dir + '/index.html');
    for (const r of ['7d', '1m', 'all']) {
      await p.click('label[for=r-' + r + ']');
      const res = await p.$$eval('figure.chart', figs => figs.map(f => {
        const vis = e => { const s = getComputedStyle(e); const b = e.getBoundingClientRect(); return s.display !== 'none' && b.width > 0 && b.height > 0 && e.offsetParent !== null; };
        const box = e => { const b = e.getBoundingClientRect(); return {x: b.left, y: b.top, r: b.right, b: b.bottom, t: e.textContent.trim().slice(0, 30)}; };
        const pick = sel => [...f.querySelectorAll(sel)].filter(vis).map(box);
        const steps = pick('.steps li'), vals = pick('.val'), series = pick('.series'), xl = pick('.xlabels span');
        const axis = pick('.axis');
        const hit = (a, b) => a.x < b.r - 0.5 && b.x < a.r - 0.5 && a.y < b.b - 0.5 && b.y < a.b - 0.5;
        const labels = [...steps, ...vals, ...series, ...xl];
        const out = [];
        for (let i = 0; i < labels.length; i++) {
          for (let j = i + 1; j < labels.length; j++) if (hit(labels[i], labels[j])) out.push(labels[i].t + ' x ' + labels[j].t);
          for (const a of axis) if (hit(labels[i], a)) out.push(labels[i].t + ' x axis');
        }
        return {title: f.querySelector('h3').textContent, steps: steps.map(s => s.t), out};
      }));
      for (const c of res) {
        if (c.out.length) { bad += c.out.length; console.log(w, r, c.title, 'OVERLAP', c.out); }
      }
      console.log(w, r, 'steps:', JSON.stringify(res[0].steps));
    }
    await ctx.close();
  }
  await b.close();
  console.log(bad ? `FAIL ${bad} overlaps` : 'OK no overlaps');
  process.exit(bad ? 1 : 0);
})();
