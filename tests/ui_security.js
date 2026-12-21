// UI test: data from the game PC, mods and project zips stays text. Run via: python tests/test_security_ui.py
const { chromium } = require('playwright');
const BASE = process.env.MODLAB_URL, QUOTE = process.env.QUOTE, MARKUP = process.env.MARKUP;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  await ctx.addInitScript(() => { window.__hits = 0; window.__xss = () => { window.__hits++; }; });
  const page = await ctx.newPage();
  page.on('dialog', d => d.dismiss());
  const hits = () => page.evaluate(() => window.__hits);

  // ---- sounds page: a car code with quotes in the row, the editor and its handlers
  await page.goto(BASE + '/fh6-sounds.html'); await sleep(1500);
  const row = await page.$('#rows tr');
  if (row) { await row.click(); await sleep(500); }
  check('sounds: clicking the row opens the editor for that exact code', await page.evaluate(q => cur === q, QUOTE));
  for (const sel of ['#edit input[type=checkbox]', '#edit select']) {
    const el = await page.$(sel);
    if (el) { try { if (sel.includes('checkbox')) { await el.click(); } else { await el.selectOption({ index: 0 }); } await sleep(300); } catch (_) {} }
  }
  check('sounds: no injected script ran', (await hits()) === 0, String(await hits()));

  // ---- backups page: manifest fields with markup
  await page.goto(BASE + '/fh6-backup.html'); await sleep(1500);
  const list = await page.evaluate(() => document.getElementById('list').innerText);
  check('backups: label shown as text', list.includes(MARKUP), list.slice(0, 200));
  check('backups: no <img> injected', await page.evaluate(() => !document.querySelector('#list img')));
  check('backups: no injected script ran', (await hits()) === 0, String(await hits()));

  // ---- start page: job file names
  await page.goto(BASE + '/'); await sleep(1000);
  await page.evaluate(() => loadDetail('job1')); await sleep(800);
  const files = await page.evaluate(() => document.getElementById('dfiles').innerText);
  check('jobs: file name shown as text', files.includes(MARKUP), files);
  check('jobs: no <img> injected and no script ran', await page.evaluate(() => !document.querySelector('#dfiles img')) && (await hits()) === 0);

  // ---- login page: ?next= never leaves the site (tabs and line breaks are removed by the browser)
  for (const [q, want] of [['/%09/example.org/x', '/'], ['/%0a/example.org/x', '/'],
                           ['/%0d/example.org/x', '/'], ['//example.org/x', '/'], ['/%5Cexample.org', null],
                           ['https://example.org/', '/'], ['/fh6.html?x=1#y', '/fh6.html?x=1#y']]) {
    await page.goto(BASE + '/login.html?next=' + encodeURIComponent(decodeURIComponent(q)).replace(/%2F/g, '/')); await sleep(300);
    const nx = await page.evaluate(() => next);
    const local = nx.startsWith('/') && !nx.startsWith('//') && !nx.startsWith('/\\') && new URL(nx, BASE).origin === new URL(BASE).origin;
    check(`login: next=${q} stays on this site (${nx})`, local && (want === null || nx === want), nx);
  }

  await browser.close();
  console.log(fails.length ? `\n${fails.length} FOUT(EN)` : '\nALLES OK');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
