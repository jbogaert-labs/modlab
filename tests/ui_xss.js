// UI test: file and bank names are text, never HTML/JS. Run via: python tests/test_ui_xss.py
const { chromium } = require('playwright');
const BASE = process.env.MODLAB_URL, BANK = process.env.BANK_ID, PAYLOAD = process.env.PAYLOAD;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  // every payload calls __xss(); count the calls
  await ctx.addInitScript(() => { window.__hits = 0; window.__xss = () => { window.__hits++; }; });
  const page = await ctx.newPage();
  page.on('dialog', d => d.dismiss());
  const hits = () => page.evaluate(() => window.__hits);

  // ---- ReShade editor: file tree
  await page.goto(BASE + '/reshade.html'); await sleep(1200);
  await page.click('#t2'); await sleep(800);
  const tree = await page.evaluate(() => document.getElementById('tree').innerText);
  check('reshade: file names shown as text', tree.includes(PAYLOAD + '.ini') && tree.includes("a');__xss();('.ini"), tree);
  check('reshade: no <img> injected in the tree', await page.evaluate(() => !document.querySelector('#tree img')));
  for (const el of await page.$$('#tree .tree-item[data-open]')) { try { await el.click({ timeout: 1000 }); await sleep(400); } catch (_) {} }
  check('reshade: clicking the files runs no injected script', (await hits()) === 0, String(await hits()));
  await page.click('#t2'); await sleep(600);
  const folder = await page.$('#tree .tree-item[data-nav]');
  if (folder) { await folder.click(); await sleep(600); }
  check('reshade: folder with such a name opens', await page.evaluate(() => document.getElementById('tree').innerText.includes('..')));
  check('reshade: no injected script ran', (await hits()) === 0, String(await hits()));

  // ---- bank review: table and "compare neighbours"
  await page.goto(BASE + '/review.html'); await sleep(1200);
  await page.selectOption('#bank', BANK); await page.evaluate(() => load()); await sleep(1500);
  const opt = await page.evaluate(() => document.querySelector('#bank option').textContent);
  check('review: bank name in the list as text', opt.includes(PAYLOAD), opt);
  const tb = await page.evaluate(() => document.getElementById('tb').innerText);
  check('review: file and group names as text', tb.includes(PAYLOAD), tb.slice(0, 200));
  await page.click('#t2'); await sleep(1200);
  const cmp = await page.evaluate(() => document.getElementById('cmp').innerText);
  check('review: compare tab shows the group as text', cmp.includes(PAYLOAD), cmp.slice(0, 200));
  check('review: spectra drawn (canvas ids without the name)', await page.evaluate(() => !!document.querySelector('#cmp canvas[id^="sp_0_"]')));
  check('review: no <img> injected', await page.evaluate(() => !document.querySelector('#tb img, #cmp img, #bank img')));
  check('review: no injected script ran', (await hits()) === 0, String(await hits()));

  await browser.close();
  console.log(fails.length ? `\n${fails.length} FOUT(EN)` : '\nALLE UI-TESTS GESLAAGD');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
