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

  // ---- handling page: a warning when the game PC's name has no address, in both languages, names as text
  const tele = { port: 5685, listening: true, error: null, packets: 0, bad_packets: 0, last_age_s: null, ignored: 0, recording: null };
  let filter = null;
  await page.route('**/api/handling/telemetry/live', r => r.fulfill({ json: { car: null, status: { ...tele, filter } } }));
  for (const lang of ['nl', 'en']) {
    const texts = [];
    for (filter of [{ filter: 'gamepc', addresses: 1, unresolved: [] }, { filter: 'gamepc', addresses: 0, unresolved: [MARKUP] },
                    { filter: 'gamepc', addresses: 1, unresolved: ['pc.example'] }, { filter: 'env', addresses: 0, unresolved: [] }]) {
      await page.goto(BASE + '/fh6-handling.html');
      await page.evaluate(l => localStorage.setItem('modlab-lang', l), lang);
      await page.reload(); await page.waitForFunction(() => document.getElementById('telStatus').textContent.includes('5685')); await sleep(200);
      texts.push(await page.evaluate(() => (document.getElementById('telFilter') || {}).innerText || ''));
    }
    const [none, known] = lang === 'nl' ? ['geen telemetrie van een ander toestel', 'adressen die ModLab al kent']
                                        : ['No telemetry from another device', 'addresses ModLab already knows'];
    check(`handling (${lang}): no warning when the address is known`, texts[0] === '', texts[0]);
    check(`handling (${lang}): warning at 0 addresses, name as text`, texts[1].includes(none) && texts[1].includes(MARKUP), texts[1]);
    check(`handling (${lang}): warning with the last known address`, texts[2].includes(known) && texts[2].includes('pc.example'), texts[2]);
    check(`handling (${lang}): warning at 0 addresses without a name`, texts[3].includes(none), texts[3]);
  }
  check('handling: no injected script ran', (await hits()) === 0, String(await hits()));

  // ---- login page: ?next= is always a full address on this site ('' = the start page)
  const ORIGIN = new URL(BASE).origin, HOST = new URL(BASE).host;
  for (const [q, want] of [['/\t/example.org/x', ''], ['/\n/example.org/x', ''], ['/\r/example.org/x', ''],
                           ['//example.org/x', ''], ['///example.org/x', ''], ['/\\example.org', ''], ['\\\\example.org', ''],
                           ['https://example.org/', ''], ['javascript:alert(1)', ''], ['data:text/html,x', ''],
                           [`blob:${ORIGIN}/x`, ''], [`http://user:pw@${HOST}/x`, ''], ['http://[', ''],
                           ['/.//example.org/x', '//example.org/x'], ['/x/..//example.org/x', '//example.org/x'],
                           ['/%2e//example.org/x', '//example.org/x'], ['.//example.org/x', '//example.org/x'],
                           [`${ORIGIN}//example.org/x`, '//example.org/x'],
                           ['/fh6.html?x=1#y', '/fh6.html?x=1#y'], ['fh6.html', '/fh6.html'], ['', '']]) {
    await page.goto(BASE + '/login.html?next=' + encodeURIComponent(q)); await sleep(100);
    const nx = await page.evaluate(() => next);
    // where the browser really goes when it opens the value from the login page
    const target = new URL(nx, BASE + '/login.html');
    check(`login: next=${JSON.stringify(q)} stays on this site (${nx})`,
      target.origin === ORIGIN && nx === ORIGIN + (want || '/'), nx);
  }
  // and for real: signed in (status answered here), the page moves on by itself
  await page.route('**/api/auth/status', r => r.fulfill({ json: { enabled: true, setup_needed: false, user: 'x' } }));
  await page.goto(BASE + '/login.html?next=' + encodeURIComponent('/.//example.org/x')); await sleep(500);
  check('login: opening the address stays on this site', new URL(page.url()).origin === ORIGIN, page.url());

  await browser.close();
  console.log(fails.length ? `\n${fails.length} FOUT(EN)` : '\nALLES OK');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
