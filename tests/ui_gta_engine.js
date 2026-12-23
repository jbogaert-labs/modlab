// UI test of the GTA engine synth page. Run through: python tests/test_ui_gta_engine.py
const { chromium } = require('playwright');
const path = require('path');
const BASE = process.env.MODLAB_URL, SHOTS = process.env.MODLAB_SHOTS;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };

(async () => {
  const browser = await chromium.launch();
  const asked = [];
  let answer = true, refused = false;
  const open = async (viewport, lang) => {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor: SHOTS ? 2 : 1 });
    await ctx.addInitScript(l => localStorage.getItem('modlab-lang') || localStorage.setItem('modlab-lang', l), lang);
    const p = await ctx.newPage();
    p.on('pageerror', e => fails.push('page error: ' + e));
    p.on('console', m => { if (m.type() === 'error' && !(refused && m.text().includes('400'))) fails.push('console: ' + m.text()); });
    p.on('dialog', d => { asked.push(d.message()); return answer ? d.accept() : d.dismiss(); });
    return p;
  };
  const shot = (p, name) => SHOTS && p.screenshot({ path: path.join(SHOTS, name + '.png'), fullPage: true });
  const p = await open({ width: 1200, height: 900 }, 'nl');
  const text = sel => p.textContent(sel);
  const shows = (sel, words) => p.waitForFunction(([s, w]) => document.querySelector(s).textContent.includes(w), [sel, words], { timeout: 90000 });

  await p.goto(BASE + '/gta.html');
  check('card on the GTA page', (await text('a.card[href="/gta-engine.html"]')).includes('Geluidsmotor'));
  await p.goto(BASE + '/gta-engine.html');
  await shows('#state', 'staat niet in de game');
  check('nothing to install yet', await p.isDisabled('#btnInstall') && await p.isHidden('#btnRestore'));
  check('missing CLEO Redux is reported with a link', await p.isVisible('#state a[href="/gta-menu.html"]'));

  await p.selectOption('#car', { label: 'Admiral' });
  await p.selectOption('#src', 'recording');
  await p.fill('#name', 'Test <b>car</b>');
  await p.fill('#cyl', '4');
  await p.click('#btnMake');
  await shows('#makeMsg', 'Kies eerst een opname');
  await p.setInputFiles('#file', process.env.RIDE);
  await p.click('#btnMake');
  await shows('#makeMsg', 'Klaar');
  check('sound is made and listed as not in the game', /Admiral[\s\S]*Test <b>car<\/b>[\s\S]*nog niet in de game/.test(await text('.car')), await text('.car'));

  await p.click('.car [data-play]');
  await p.waitForFunction(() => { const a = document.querySelector('.car audio'); return a && a.duration > 15; }, null, { timeout: 60000 });
  check('preview plays', true);
  await p.click('.car details summary');
  await p.fill('.car [data-k=top_speed]', '181');
  await p.click('.car [data-save]');
  await shows('.car', 'Bewaard');
  check('top speed is kept in km/h', await p.inputValue('.car [data-k=top_speed]') === '181');
  refused = true;                     // the server refuses this value: the browser logs that as an error
  await p.fill('.car [data-k=idle_rpm]', '9000');
  await p.click('.car [data-save]');
  await shows('.car', 'moet tussen');

  refused = false;
  answer = false;
  await p.click('#btnInstall');
  await p.waitForFunction(() => !document.querySelector('#btnInstall').disabled);
  check('install warns first, and stops on no', /motorgeluid van de game gaat uit voor: Admiral[\s\S]*verkeer[\s\S]*back-up/.test(asked.at(-1)) && (await text('#state')).includes('staat niet in de game'), asked.at(-1));
  answer = true;
  await p.click('#btnInstall');
  await shows('#msg', 'Klaar (back-up');
  check('installed', (await text('#state')).includes('staat aan') && /in de game/.test(await text('.car .tag')) && !(await text('.car .tag')).includes('nog niet'));
  await shot(p, 'engine-desktop-nl');
  await p.fill('#traffic', '40');
  await p.press('#traffic', 'Tab');
  await shows('#state', 'wijzigingen die nog niet');
  await p.click('#btnToggle');
  await shows('#state', 'staat uit');
  await p.click('#btnToggle');
  await shows('#state', 'staat aan');
  await p.click('#btnRestore');
  await shows('#msg', 'Teruggezet');
  check('restored, the sound stays in ModLab', (await text('#state')).includes('staat niet in de game') && await p.locator('.car').count() === 1);

  await p.selectOption('#game', 'vc');
  await p.waitForURL(/game=vc/);
  await shows('#state', 'staat niet in de game');
  check('Vice City has its own list and says what is different', await p.locator('.car').count() === 0 && (await text('#warnGame')).includes('Vice City'));
  await p.selectOption('#car', { label: 'Admiral' });
  await p.selectOption('#src', 'copy');
  check('copying a sound asks for nothing else', await p.isVisible('#copy') && await p.isHidden('#name') && await p.isHidden('#cyl'));
  await p.click('#btnMake');
  await shows('#makeMsg', 'Kies eerst een geluid');
  await p.selectOption('#copy', 'sa/445');
  await p.click('#btnMake');
  await shows('#makeMsg', 'Klaar');
  check('the sound of San Andreas is now in Vice City', /Admiral[\s\S]*Test <b>car<\/b>/.test(await text('.car')));
  await p.click('#btnInstall');
  await shows('#msg', 'Klaar (back-up');
  check('installed in Vice City, with its own warning', asked.at(-1).includes('Vice City') && (await text('#state')).includes('staat aan'));
  await shot(p, 'engine-vice-city-nl');

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-engine.html');
  await m.waitForSelector('.car');
  await m.click('.car details summary');
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  const body = await m.evaluate(() => document.body.innerText);
  check('phone: English', /Make a sound[\s\S]*not in the game yet[\s\S]*Restore|Put in the game/.test(body) && !/Geluid maken|Bewaren|undefined/.test(body));
  await shot(m, 'engine-phone-en');
  await m.click('.car [data-del]');
  await m.waitForFunction(() => !document.querySelector('.car'));
  check('sound can be deleted', asked.at(-1).includes('Admiral'));

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
