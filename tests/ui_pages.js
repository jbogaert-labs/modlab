// UI test over every page in ui/. Run via: python tests/test_ui_pages.py (expects MODLAB_URL, no game source).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.MODLAB_URL;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const browser = await chromium.launch();
  const queue = fs.readdirSync(path.join(__dirname, '..', 'ui')).filter(f => f.endsWith('.html'));

  const testPage = async file => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await ctx.addInitScript(() => localStorage.setItem('modlab-lang', 'nl'));
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && /(Reference|Type|Range|Syntax)Error/.test(m.text())) errors.push(m.text().split('\n')[0]); });
    page.on('dialog', d => d.dismiss());
    await page.goto(BASE + '/' + file);
    await sleep(800);
    for (const lang of ['en', 'nl']) { await page.evaluate(l => I18N.set(l), lang); await sleep(300); }
    check(`${file}: loads and switches language without JavaScript errors`, !errors.length, [...new Set(errors)].join(' | '));
    await ctx.close();
  };

  const worker = async () => { for (let f = queue.shift(); f; f = queue.shift()) await testPage(f); };
  await Promise.all([worker(), worker(), worker(), worker()]);
  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
