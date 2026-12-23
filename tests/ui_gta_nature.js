// UI test of the GTA nature page. Run through: python tests/test_ui_gta_nature.py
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
    p.on('console', m => { if (m.type() === 'error') fails.push('console: ' + m.text()); });
    return p;
  };
  const shot = (p, name) => SHOTS && p.screenshot({ path: path.join(SHOTS, name + '.png'), fullPage: true });
  const p = await open({ width: 1200, height: 900 }, 'nl');
  const text = sel => p.textContent(sel);
  const said = [];
  let answer = false;
  p.on('dialog', d => { said.push(d.message()); answer ? d.accept() : d.dismiss(); });

  await p.goto(BASE + '/gta.html');
  check('card on the GTA page', (await text('a.card[href="/gta-nature.html"]')).includes('Gras, bladeren en water'));
  await p.goto(BASE + '/gta-nature.html');
  await p.waitForSelector('#btnInstall:enabled');
  check('not in the game yet', (await text('#stat')) === 'Nog niet in de game.' && !(await p.isVisible('#btnRemove')));
  check('most grass is the default', (await p.inputValue('#density')) === 'full');
  await shot(p, 'gta-nature');

  await p.click('#btnInstall');
  await p.waitForSelector('#btnInstall:enabled');
  check('answering no changes nothing', said.length === 1 && said[0].includes('San Andreas') && (await text('#stat')) === 'Nog niet in de game.', said.join(' | '));
  answer = true;
  await p.selectOption('#density', 'light');
  const sent = p.waitForRequest(r => r.url().endsWith('/install') && r.postData().includes('"dry_run":false'));
  await p.click('#btnInstall');
  await p.waitForSelector('#msg.ok', { timeout: 120000 });
  check('the chosen amount of grass is used', JSON.parse((await sent).postData()).density === 'light');
  check('installs after a question', (await text('#stat')) === 'Staat in de game.' && (await text('#msg')).includes('back-up') && (await text('#btnInstall')) === 'Opnieuw maken');
  await p.click('#btnRemove');
  await p.waitForFunction(() => document.querySelector('#msg').textContent.includes('originele planten'));
  check('the original plants and water come back', (await text('#stat')) === 'Nog niet in de game.' && !(await p.isVisible('#btnRemove')));

  await p.click('#games button[data-game="vc"]');
  await p.waitForSelector('#btnInstall:enabled');
  check('every game has its own state', (await text('#stat')) === 'Nog niet in de game.' && p.url().endsWith('?game=vc') && (await text('#msg')) === '');
  await p.click('#btnInstall');
  await p.waitForSelector('#msg.ok', { timeout: 120000 });
  check('installs in Vice City', said.at(-1).includes('Vice City') && (await text('#stat')) === 'Staat in de game.');
  await p.goto(BASE + '/gta-nature.html?game=gta3');
  await p.waitForSelector('#btnInstall:enabled');
  check('a link opens the right game', (await text('#games button[aria-pressed="true"]')) === 'GTA III' && (await text('#stat')) === 'Nog niet in de game.');

  const m = await open({ width: 390, height: 800 }, 'en');
  await m.goto(BASE + '/gta-nature.html');
  await m.waitForSelector('#btnInstall:enabled');
  check('English on a phone', (await m.textContent('#stat')) === 'Not in the game yet.' && (await m.textContent('h1')).includes('Grass, leaves and water'));
  check('no sideways scrolling', await m.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await shot(m, 'gta-nature-phone');
  await browser.close();
  if (fails.length) { console.log('\nFAILED: ' + fails.join('; ')); process.exit(1); }
})();
