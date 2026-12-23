// UI test of the GTA effect sounds page. Run through: python tests/test_ui_gta_effects.py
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
  p.on('dialog', d => { said.push(d.message()); d.accept(); });

  await p.goto(BASE + '/gta.html');
  check('card on the GTA page', (await text('a.card[href="/gta-effects.html"]')).includes('Vollere wapens'));
  await p.goto(BASE + '/gta-effects.html');
  await p.waitForSelector('[data-g=weapons]');
  check('groups, all ticked', await p.locator('[data-g]:checked').count() === 4 && (await text('#stat')) === 'Nog niet in de game.');
  check('sources are listed', await p.locator('#sources a').count() > 30);
  await shot(p, 'gta-effects');

  const sources = [];
  p.on('request', r => { if (r.url().includes('.ogg')) sources.push(decodeURIComponent(r.url())); });
  const row = p.locator('.item', { hasText: 'AK-47' });
  await row.locator('[data-play=new]').click();
  await p.waitForFunction(() => document.querySelector('#player').readyState > 1);
  await row.locator('[data-play=orig]').click();
  await p.waitForFunction(() => document.querySelector('#player').src.includes('original.ogg') && document.querySelector('#player').readyState > 1);
  check('plays the new and the original sound', sources.some(u => u.includes('/effects/sa/sound.ogg?sound=GENRL/WEAPONS/S_003')) && sources.some(u => u.includes('/audio/sa/original.ogg?path=Gameface/Content/SanAndreas/Audio/SFX/GENRL/WEAPONS/S_003.uexp')), sources.join(' '));

  await p.uncheck('[data-g=bullets]');
  await p.click('#btnInstall');
  await p.waitForSelector('#msg.ok');
  check('installs the ticked groups after a question', /^\d+ nieuwe geluiden in GTA San Andreas/.test(said[0]) && /Botsingen/.test(await text('#stat')) && !/Kogelinslagen/.test(await text('#stat')), said[0] + ' | ' + await text('#stat'));
  await p.reload();
  await p.waitForSelector('[data-g=weapons]');
  check('the choice is still there after a reload', await p.locator('[data-g]:checked').count() === 3 && !(await p.isChecked('[data-g=bullets]')));
  // a slow answer: the message may only appear when the state on the page is right as well
  await p.route('**/api/gta/effects/sa', async r => { await new Promise(f => setTimeout(f, 400)); await r.continue(); });
  await p.click('#btnRemove');
  await p.waitForSelector('#msg.ok');
  check('the original sounds come back', (await text('#msg')).includes('originele geluiden zijn terug') && (await text('#stat')) === 'Nog niet in de game.' && !(await p.isVisible('#btnRemove')));
  await p.unroute('**/api/gta/effects/sa');
  for (const g of ['weapons', 'explosions', 'collisions', 'bullets']) await p.uncheck(`[data-g=${g}]`);
  check('nothing ticked: no install', await p.isDisabled('#btnInstall'));

  const m = await open({ width: 390, height: 800 }, 'en');
  await m.goto(BASE + '/gta-effects.html');
  await m.waitForSelector('[data-g=weapons]');
  await m.click('[data-game=vc]');
  await m.waitForFunction(() => document.querySelector('#groups').textContent.includes('SPAS-12'));
  check('Vice City in English on a phone', (await m.textContent('#groups')).includes('Ricochets') || (await m.textContent('#groups')).includes('ricochets'));
  check('no sideways scrolling', await m.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await shot(m, 'gta-effects-phone');
  await browser.close();
  if (fails.length) { console.log('\nFAILED: ' + fails.join('; ')); process.exit(1); }
})();
