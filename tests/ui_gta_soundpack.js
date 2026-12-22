// UI test of the GTA sound pack page. Run through: python tests/test_ui_gta_soundpack.py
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
  const p = await open({ width: 1300, height: 900 }, 'nl');
  const text = sel => p.textContent(sel);

  await p.goto(BASE + '/gta.html');
  check('card on the GTA page', (await text('a.card[href="/gta-soundpack.html"]')).includes('Leest alleen'));
  await p.goto(BASE + '/gta-soundpack.html');
  await p.waitForSelector('details.grp');
  check('all groups are listed', await p.locator('details.grp').count() === 13);
  check('voices and radio stay original', (await text('[data-g=voices] summary')).includes('blijft origineel') && (await text('[data-g=radio] summary')).includes('blijft origineel'));
  check('status before the inventory', /28 geluiden in de game, 0 gelezen. Daarnaast 3 cues en 3 lijsten/.test(await text('#stat')), await text('#stat'));

  const read = async (group, name) => {
    await p.click(`[data-g=${group}] summary`);
    await p.click(`[data-g=${group}] [data-read]`);
    await p.waitForFunction(n => document.querySelector('#stat').textContent.includes(n + ': klaar'), name, { timeout: 60000 });
  };
  // a small group can be finished before the first answer arrives: the page must still load the new inventory
  await p.route('**/api/gta/soundpack/sa/scan', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    await route.fetch();
    let job;
    do { job = (await (await p.request.get(BASE + '/api/gta/soundpack/sa/scan')).json()).job; } while (job.state === 'running');
    await route.fulfill({ json: job });
  });
  await read('engines', 'Motoren');
  await p.unroute('**/api/gta/soundpack/sa/scan');
  check('only the chosen group is read', (await text('[data-g=engines]')).includes('Alles gelezen') && (await text('#stat')).includes(' 9 geluiden gelezen'), await text('#stat'));
  await read('weapons', 'Wapens');
  check('unreadable sound is reported', (await text('#stat')).includes('1 onleesbaar') && (await text('[data-g=weapons] summary')).includes('1 onleesbaar'), await text('#stat'));

  const merc = p.locator('[data-g=engines] tbody tr', { hasText: 'GENRL/MERC_P' }).first();
  check('engine bank: rates, length, loops and cars', /18 kHz, 44,1 kHz[\s\S]*0,30 s – 1,00 s[\s\S]*Admiral/.test(await merc.textContent()), await merc.textContent());
  await merc.locator('[data-bank]').click();
  await p.waitForSelector('tr.sub');
  check('sounds of a bank', (await text('tr.sub')).includes('S_001_Loop') && (await text('tr.sub')).includes('cue: speelt start en loop'));
  await p.locator('tr.sub [data-play]').first().click();
  await p.waitForFunction(() => { const a = document.querySelector('tr.sub audio'); return a && a.readyState > 0 && a.duration > 0.5; }, null, { timeout: 15000 });
  check('original can be played', true);
  await p.click('[data-g=weapons] [data-bank]');
  await p.waitForSelector('[data-g=weapons] tr.sub td.bad');
  await shot(p, 'desktop-nl');

  await p.click('.i18n-sw [data-lang=en]');
  // the dictionary is loaded on the first switch to English; errors that are already shown are translated after that
  await p.waitForFunction(() => !/onbekende|geen Ogg/.test((document.querySelector('[data-g=weapons] tr.sub td.bad') || { textContent: 'onbekende' }).textContent), null, { timeout: 15000 }).catch(() => {});
  check('English: page and server error', (await text('h1')).includes('San Andreas sound pack') && !/onbekende|geen Ogg/.test(await text('[data-g=weapons] tr.sub td.bad')), await text('[data-g=weapons] tr.sub td.bad'));
  check('report links follow the language', (await p.getAttribute('#repMd', 'href')).endsWith('lang=en'));

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-soundpack.html');
  await m.waitForSelector('details.grp');
  await m.click('[data-g=engines] summary');
  await m.locator('[data-g=engines] [data-bank="GENRL/MERC_P"]').click();
  await m.waitForSelector('tr.sub');
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  await shot(m, 'phone-en');
  await browser.close();
  console.log(fails.length ? 'FAILED: ' + fails.join(' | ') : 'ALL OK');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
