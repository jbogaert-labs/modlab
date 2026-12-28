// UI test of the GTA light page. Run through: python tests/test_ui_gta_light.py
const { chromium } = require('playwright');
const path = require('path');
const BASE = process.env.MODLAB_URL, SHOTS = process.env.MODLAB_SHOTS;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };

(async () => {
  const browser = await chromium.launch();
  const asked = [];
  let answer = true;
  const open = async (viewport, lang) => {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor: SHOTS ? 2 : 1 });
    await ctx.addInitScript(l => localStorage.getItem('modlab-lang') || localStorage.setItem('modlab-lang', l), lang);
    const p = await ctx.newPage();
    p.on('pageerror', e => fails.push('page error: ' + e));
    p.on('console', m => { if (m.type() === 'error') fails.push('console: ' + m.text()); });
    p.on('dialog', d => { asked.push(d.message()); return answer ? d.accept() : d.dismiss(); });
    return p;
  };
  const shot = (p, name) => SHOTS && p.screenshot({ path: path.join(SHOTS, name + '.png'), fullPage: true });
  const shows = (p, sel, words) => p.waitForFunction(([s, w]) => document.querySelector(s).textContent.includes(w), [sel, words], { timeout: 30000 });

  const p = await open({ width: 1100, height: 900 }, 'nl');
  await p.goto(BASE + '/gta.html');
  await p.waitForSelector('#lightCard', { state: 'visible' });
  check('card while it is in the game', (await p.textContent('#lightCard')).includes('flikkeren'));
  await p.goto(BASE + '/gta-light.html');
  await shows(p, '#state', 'staat nog in de game');
  answer = false;
  await p.click('#btnRestore');
  check('asks first', asked.length === 1 && await p.isVisible('#btnRestore'));
  answer = true;

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-light.html');
  await shows(m, '#state', 'still in the game');
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  await shot(m, 'light-phone-en');
  await m.click('#btnRestore');
  await shows(m, '#msg', 'Removed');
  check('removed', (await m.textContent('#state')).includes('is not in the game') && await m.isHidden('#btnRestore'));

  const asked2 = p.waitForResponse(r => r.url().endsWith('/api/gta/light/sa'));
  await p.goto(BASE + '/gta.html');
  await asked2;
  await p.waitForTimeout(200);
  check('no card once it is gone', await p.isHidden('#lightCard'));

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
