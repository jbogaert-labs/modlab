// UI test of the GTA night page. Run through: python tests/test_ui_gta_night.py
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
  check('card on the GTA page', (await p.textContent('a.card[href="/gta-night.html"]')).includes('Nacht'));
  await p.goto(BASE + '/gta-night.html');
  await shows(p, '#state', 'staat niet in de game');
  check('nothing to restore yet', await p.isHidden('#btnRestore') && await p.isHidden('#btnToggle') && await p.isEnabled('#btnInstall'));
  answer = false;
  await p.click('#btnInstall');
  await p.waitForFunction(() => !document.querySelector('#btnInstall').disabled);
  check('install asks first, and stops on no', asked.at(-1).includes('back-up') && (await p.textContent('#state')).includes('staat niet in de game'));
  answer = true;
  await p.click('#btnInstall');
  await shows(p, '#msg', 'Klaar (back-up');
  await shows(p, '#state', 'staat aan');
  await p.selectOption('#mode', 'beams');
  await shows(p, '#msg', 'Opgeslagen');
  await p.reload();
  await shows(p, '#state', 'staat aan');
  check('the mode is kept', await p.inputValue('#mode') === 'beams');
  await shot(p, 'night-desktop-nl');
  await p.click('#btnToggle');
  await shows(p, '#state', 'staat uit');
  await p.click('#btnToggle');
  await shows(p, '#state', 'staat aan');

  await p.click('#games button[data-game="vc"]');
  await shows(p, '#state', 'staat niet in de game');
  check('another game has its own state and mode', p.url().endsWith('?game=vc') && await p.inputValue('#mode') === 'glow' && await p.isHidden('#btnRestore'));
  answer = false;
  await p.click('#btnInstall');
  await p.waitForFunction(() => !document.querySelector('#btnInstall').disabled);
  check('the question names the game', asked.at(-1).includes('Vice City'));
  answer = true;
  await p.click('#games button[data-game="sa"]');
  await shows(p, '#state', 'staat aan');
  check('back in San Andreas', await p.inputValue('#mode') === 'beams');

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-night.html');
  await shows(m, '#state', 'is on in the game');
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  const body = await m.evaluate(() => document.body.innerText);
  check('phone: English', /Restore everything/.test(body) && !/Terugzetten|terugzetten|undefined/.test(body));
  await shot(m, 'night-phone-en');
  await m.click('#btnRestore');
  await shows(m, '#msg', 'Restored');
  check('restored', (await m.textContent('#state')).includes('is not in the game') && await m.isHidden('#btnRestore'));

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
