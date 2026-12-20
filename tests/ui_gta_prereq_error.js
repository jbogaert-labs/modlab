// UI test: a game whose folder cannot be read must not break the GTA pages. Run via: python tests/test_ui_gta_prereq_error.py
const { chromium } = require('playwright');
const BASE = process.env.MODLAB_URL;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

const ITEM = { name: 'X', url: 'https://example.org/x.zip', file: 'x.zip', size: 1e6, license: 'MIT', downloaded: false, sha256: null };
const PREREQ = {
  items: { reshade: ITEM, asi: ITEM, cleo: ITEM }, error: null,
  games: {
    sa: { name: 'GTA San Andreas', reshade: 'full', asi_loader: ['version.dll'], cleo: true },
    vc: { name: 'GTA Vice City', error: 'SMBException: Request requires 1 credits but only 0 credits are available' },
  },
};
const MENU = {
  config: { key: 'F9', modkey: 'F2', lang: 'nl' }, keys: ['F1', 'F2', 'F9'], addon: true, version: '1', error: null,
  games: { sa: { name: 'GTA San Andreas', reshade: true, installed: false, enabled: false, asi_loader: true, cleo: { asi: true, dylib: true, bridge: true }, running: false } },
  ide: { sa: { cars: 0, error: null } },
};

(async () => {
  const browser = await chromium.launch();
  for (const [page_, extra] of [['/gta-menu.html', true], ['/gta-trainer.html', false]]) {
    const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
    await ctx.route('**/api/gta/prereq/status', r => json(r, PREREQ));
    if (extra) {
      await ctx.route('**/api/gta/menu/status', r => json(r, MENU));
      await ctx.route('**/api/gta/menu/cars/**', r => json(r, { cars: [] }));
    }
    await page.goto(BASE + page_); await sleep(1500);
    check(`${page_}: no uncaught error with an unreadable game`, errors.length === 0, errors.join(' | '));
    const txt = await page.evaluate(() => document.getElementById('pq' + (location.pathname.includes('menu') ? 'Asi' : '')).innerText);
    check(`${page_}: the unreadable game is listed with its error`, txt.includes('GTA Vice City') && txt.includes('credits'), txt);
    check(`${page_}: the readable game is still shown`, txt.includes('GTA San Andreas'), txt);

    // status call itself fails (e.g. 503): message in the box, no uncaught error
    errors.length = 0;
    await ctx.unroute('**/api/gta/prereq/status');
    await ctx.route('**/api/gta/prereq/status', r => json(r, { detail: 'Verbinding met de game-pc was verbroken en is vernieuwd. Probeer opnieuw' }, 503));
    await page.reload(); await sleep(1500);
    const box = await page.evaluate(() => document.getElementById('pq').innerText);
    check(`${page_}: failing status call shows its message`, /Probeer opnieuw|Try again/.test(box), box);
    check(`${page_}: failing status call throws nothing uncaught`, errors.length === 0, errors.join(' | '));
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FOUT(EN)` : '\nALLE UI-TESTS GESLAAGD');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
