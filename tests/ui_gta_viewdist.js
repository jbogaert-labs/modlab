// UI test of the view distance on the HD textures page. Run through: python tests/test_ui_gta_viewdist.py
const { chromium } = require('playwright');
const path = require('path');
const BASE = process.env.MODLAB_URL, SHOTS = process.env.MODLAB_SHOTS;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };

(async () => {
  const browser = await chromium.launch();
  const open = async (viewport, lang) => {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor: SHOTS ? 2 : 1 });
    await ctx.addInitScript(l => localStorage.getItem('modlab-lang') || localStorage.setItem('modlab-lang', l), lang);
    const p = await ctx.newPage();
    p.on('pageerror', e => fails.push('page error: ' + e));
    await p.goto(BASE + '/gta-hdtex.html');
    return p;
  };
  const shows = (p, sel, words) => p.waitForFunction(([s, w]) => document.querySelector(s).textContent.includes(w), [sel, words], { timeout: 30000 });
  const shot = (p, name) => SHOTS && p.locator('#dist').screenshot({ path: path.join(SHOTS, name + '.png') });

  const p = await open({ width: 1100, height: 900 }, 'nl');
  await shows(p, '#dList', 'normale kijkafstand');
  check('a game without its file says what to do', (await p.textContent('#dList')).includes('start deze game eerst'));
  await p.click('#dAll');
  await shows(p, '#dMsg', 'GTA San Andreas: aangepast');
  await shows(p, '#dAll', 'Overal terugzetten');
  check('skipped game is reported', (await p.textContent('#dMsg')).includes('GTA Vice City: overgeslagen'));
  await shot(p, 'viewdist-desktop-nl');

  const m = await open({ width: 390, height: 844 }, 'en');
  await shows(m, '#dList', '3× view distance');
  const wide = await m.evaluate(() => { const d = document.querySelector('#dist'); return d.scrollWidth - d.clientWidth; });
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  await shot(m, 'viewdist-phone-en');
  await m.click('[data-dist="sa"]');
  await shows(m, '#dMsg', 'GTA San Andreas: changed');
  await shows(m, '#dAll', '3× view distance in all games');
  check('undone for one game', (await m.textContent('#dList')).includes('normal view distance'));

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
