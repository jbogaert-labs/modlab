// UI test of the GTA rain and thunder page. Run through: python tests/test_ui_gta_rain.py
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
  check('card on the GTA page', (await p.textContent('a.card[href="/gta-rain.html"]')).includes('Regen en donder'));
  await p.goto(BASE + '/gta-rain.html');
  await shows(p, '#state', 'staan niet in de game');
  check('nothing to restore yet', await p.isHidden('#btnRestore') && await p.isHidden('#btnToggle') && await p.isEnabled('#btnInstall'));
  answer = false;
  await p.click('#btnInstall');
  await p.waitForFunction(() => !document.querySelector('#btnInstall').disabled);
  check('install asks first, and stops on no', asked.at(-1).includes('back-up') && (await p.textContent('#state')).includes('staan niet in de game'));
  answer = true;
  await p.click('#btnInstall');
  await shows(p, '#msg', 'Klaar (back-up');
  await shows(p, '#state', 'staan aan');
  await p.fill('#vol', '80');
  await shows(p, '#msg', 'Opgeslagen');
  await p.reload();
  await shows(p, '#state', 'staan aan');
  check('the volume is kept', await p.inputValue('#vol') === '80' && await p.textContent('#volOut') === '80%');
  await shot(p, 'rain-desktop-nl');
  await p.click('[data-game="vc"]');
  await shows(p, '#state', 'staan niet in de game');
  check('each game has its own state', p.url().endsWith('?game=vc') && await p.isHidden('#btnToggle') && (await p.textContent('[data-game][aria-pressed="true"]')) === 'Vice City');
  await p.click('[data-game="sa"]');
  await shows(p, '#state', 'staan aan');
  await p.click('#btnToggle');
  await shows(p, '#state', 'staan uit');
  await p.click('#btnToggle');
  await shows(p, '#state', 'staan aan');

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-rain.html');
  await shows(m, '#state', 'are on in the game');
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  const body = await m.evaluate(() => document.body.innerText);
  check('phone: English', /Restore everything/.test(body) && !/Terugzetten|terugzetten|undefined/.test(body));
  await shot(m, 'rain-phone-en');
  await m.click('#btnRestore');
  await shows(m, '#msg', 'Restored');
  check('restored', (await m.textContent('#state')).includes('are not in the game') && await m.isHidden('#btnRestore'));

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
