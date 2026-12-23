// UI test over every page in ui/. Run via: python tests/test_ui_pages.py (expects MODLAB_URL, no game source).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.MODLAB_URL;
const TEXTS = process.env.MODLAB_SCREEN_TEXTS || '';
if (TEXTS) fs.mkdirSync(TEXTS, { recursive: true });
const fails = [];
let menus = 0, bars = 0, fields = 0, unnamed = 0;
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name + (extra ? `  (${extra})` : "")); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const browser = await chromium.launch();
  const queue = fs.readdirSync(path.join(__dirname, '..', 'ui')).filter(f => f.endsWith('.html'));

  const testPage = async file => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await ctx.addInitScript(() => localStorage.setItem('modlab-lang', 'nl'));
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && /(Reference|Type|Range|Syntax)Error/.test(m.text())) errors.push(m.text().split('\n')[0]); });
    page.on('dialog', d => d.dismiss());
    const failed = [];
    page.on('response', r => { if (r.status() >= 400 && r.url().includes('/api/')) failed.push(r.status() + ' ' + new URL(r.url()).pathname); });
    await page.goto(BASE + '/' + file);
    await sleep(800);
    const told = await page.evaluate(() => ({ bar: !!document.getElementById('i18nNoSrc'), again: (document.body.innerText.match(/Nog geen game-bron ingesteld/g) || []).length }));
    check(`${file}: no failing requests without a game PC`, !failed.length, [...new Set(failed)].slice(0, 4).join(', '));
    if (told.bar) { bars++; check(`${file}: one explanation without a game PC`, !told.again, String(told.again)); }
    const phone = await page.evaluate(() => {
      const W = document.documentElement.clientWidth, scrolls = e => { for (let x = e.parentElement; x; x = x.parentElement) if (x !== document.documentElement && getComputedStyle(x).overflowX !== 'visible') return true; return false; };
      const name = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + ' ' + Math.round(e.getBoundingClientRect().right) + 'px';
      const shown = [...document.body.querySelectorAll('*')].filter(e => e.offsetParent !== null);
      const inputs = [...document.querySelectorAll('input:not([type=hidden]),select,textarea')];
      return {
        fields: inputs.length, unnamed: inputs.filter(e => !(e.labels && e.labels.length) && !e.getAttribute('aria-label') && !e.placeholder && !e.title).length,
        wide: shown.filter(e => e.getBoundingClientRect().right > W + 1 && !scrolls(e)).slice(0, 3).map(name),
        zoom: shown.filter(e => e.matches('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]),select,textarea') && parseFloat(getComputedStyle(e).fontSize) < 16).slice(0, 3).map(name),
      };
    });
    fields += phone.fields; unnamed += phone.unnamed;
    check(`${file}: fits a 390 px phone screen`, !phone.wide.length, phone.wide.join(', '));
    check(`${file}: fields are 16 px or larger, so iOS does not zoom in`, !phone.zoom.length, phone.zoom.join(', '));
    if (await page.$('#fh6AudioMenu')) {
      const menu = async () => page.evaluate(() => ({ h: document.getElementById('fh6AudioMenu').offsetHeight, links: [...document.querySelectorAll('#fh6AudioMenu a.am-link')].filter(a => a.checkVisibility()).length }));
      const shut = await menu();
      await page.click('#fh6AudioMenu summary');
      const open = await menu();
      check(`${file}: audio menu is one line on a phone; More opens on a tap`, shut.h <= 60 && shut.links === 2 && open.links >= 9 && open.h === shut.h, JSON.stringify([shut, open]));
      menus++;
    }
    for (const lang of ['en', 'nl']) { await page.evaluate(l => I18N.set(l), lang); await sleep(300); }
    check(`${file}: loads and switches language without JavaScript errors`, !errors.length, [...new Set(errors)].join(' | '));
    if (TEXTS) {   // the text of the page as an English visitor sees it: CI searches it for Dutch
      await page.addInitScript(() => localStorage.setItem('modlab-lang', 'en'));
      await page.reload(); await sleep(1200);
      fs.writeFileSync(path.join(TEXTS, file.replace('.html', '.txt')), await page.evaluate(() => document.body.innerText));
    }
    await ctx.close();
  };

  // Tables with the class "cards" become one card per row on a phone. The API is answered here, because without a game
  // source these lists are empty.
  const testCards = async () => {
    const slots = v => Object.fromEntries(['Engine', 'Exhaust', 'Intake'].flatMap(c => ['Stock', 'Street', 'Sport', 'Race'].map(l => [`${c}_${l}`, `${v}_${c}_${l}_with_a_long_bank_name`])));
    const cars = Array.from({ length: 60 }, (_, i) => ({ code: `TST_Car_With_A_Long_Name_${i}`, type: 'V8', source: 'media', locked: i === 1, current: slots('Old'), target: { ...slots('Old'), ...(i ? {} : { Intake_Race: 'New_Intake' }) }, changed: i ? [] : ['Intake_Race'] }));
    const answers = {
      '/api/sounds/state': { cars, types: { V8: 60 }, pools: { V8: {} }, levels: ['Stock'], seed: 1, all_synth: false, changed_cars: 1, modded_cars: 0, extra_xmls: 0, source: 'test' },
      '/api/backupall/list': { items: [{ id: '20260101-120000', label: 'Before a mod', kind: 'full', sections: ['EngineSynth', 'ModularCars'], files: 1068, size: 95e6, complete: true }] },
    };
    const open = async (file, width) => {
      const ctx = await browser.newContext({ viewport: { width, height: 844 } });
      await ctx.addInitScript(() => localStorage.setItem('modlab-lang', 'en'));
      const page = await ctx.newPage();
      await page.route(u => u.pathname in answers, r => r.fulfill({ json: answers[new URL(r.request().url()).pathname] }));
      await page.route('**/' + file, async r => { const h = await r.fetch(); await r.fulfill({ response: h, body: (await h.text()).replace(' data-no-source', '') }); });   // as if a game PC is set up
      await page.goto(BASE + '/' + file); await sleep(1500);
      return page;
    };
    const row = (page, sel) => page.evaluate(s => {
      const tr = document.querySelector(s), t = tr.closest('table');
      return { over: Math.max(t.scrollWidth - t.clientWidth, t.parentElement.scrollWidth - t.parentElement.clientWidth), h: tr.offsetHeight, right: Math.round(tr.getBoundingClientRect().right),
        cells: [...tr.cells].filter(c => c.offsetParent).map(c => (c.dataset.th || '') + '=' + c.innerText.trim().split('\n')[0]) };
    }, sel);

    let page = await open('fh6-sounds.html', 390);
    let r = await row(page, '#rows tr');
    check('Sound per car: no sideways scrolling on a phone', r.over <= 0 && r.right <= 390, JSON.stringify(r));
    check('Sound per car: card shows car, type, stock sounds and what changed', r.cells.length === 6 && r.cells[1] === 'type=V8' && r.cells.includes('Intake Race=New_Intake'), JSON.stringify(r.cells));
    await page.click('#rows tr'); await sleep(1500);
    const top = await page.evaluate(() => Math.round(document.getElementById('edit').getBoundingClientRect().top));
    check('Sound per car: a tap scrolls to the editor', Math.abs(top) < 200, top + 'px');
    await page.context().close();

    page = await open('fh6-backup.html', 390);
    r = await row(page, '#list tr');
    check('Backup all: size, status and restore button on the card', r.over <= 0 && r.cells.some(c => /^size=/.test(c)) && r.cells.some(c => /^status=/.test(c)) && r.cells.some(c => /Restore/.test(c)), JSON.stringify(r));
    await page.context().close();

    page = await open('fh6-sounds.html', 1300);
    r = await row(page, '#rows tr');
    check('Sound per car: still a full table on a wide screen', r.cells.length === 14 && r.h < 60, JSON.stringify(r));
    await page.context().close();
  };

  // Start page: recent work in plain words, and the car list is read right after the FH6 folder is saved.
  const testStart = async () => {
    const jobs = Array.from({ length: 23 }, (_, i) => ({ id: 'abc' + i, title: i ? 'Mod_' + i : 'My<b>Mod', plugin: 'audio_workbench', op: 'workbench-build', status: 'done', exit_code: 0, created: Date.now() / 1000 }));
    const health = { configured: true, ok: true, desc: 'smb', server: 'pc', share: 'Games', username: 'u', has_password: true, fh6: { ok: true, path: 'FH6' }, gta: { ok: false, path: '' } };
    const calls = [];
    let scans = 0, scanError = false;
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await ctx.addInitScript(() => localStorage.setItem('modlab-lang', 'en'));
    const page = await ctx.newPage();
    await page.route('**/api/**', r => {
      const q = r.request(), p = new URL(q.url()).pathname, post = q.method() === 'POST';
      if (p === '/api/jobs') return r.fulfill({ json: jobs });
      if (p === '/api/source/health') return r.fulfill({ json: health });
      if (p === '/api/source/detect') return r.fulfill({ json: { fh6: ['FH6'], gta: [], complete: true } });
      if (post) calls.push(p);
      if (p === '/api/source' || p === '/api/source/test') return r.fulfill({ json: {} });
      if (p === '/api/cars/scan' && post) return r.fulfill({ json: { started: true } });
      if (p === '/api/cars/scan') return r.fulfill({ json: scanError ? { state: 'error', error: 'share weg' } : ++scans < 2 ? { state: 'running', done: 5, total: 691 } : { state: 'done' } });
      return r.continue();
    });
    await page.goto(BASE + '/'); await sleep(1200);
    const rows = () => page.$$eval('#jobs tr', t => t.map(x => x.innerText));
    let r = await rows();
    check('start page: 10 rows with the name of the mod, no codes', r.length === 10 && /My<b>Mod/.test(r[0]) && /Audio mod built/.test(r[0]) && !/abc0|workbench/.test(r.join()), r[0]);
    await page.click('#moreJobs'); await sleep(300);
    r = await rows();
    check('start page: "Show more" adds 10 rows', r.length === 20 && /\(3\)/.test(await page.textContent('#moreJobs')), String(r.length));

    check('start page: says to use mods offline and to make a backup first', /offline only.*backup/s.test(await page.textContent('#safety')));
    await page.setViewportSize({ width: 1300, height: 900 }); await page.click('#ssOpen');
    const box = await page.evaluate(() => { const b = id => document.getElementById(id).getBoundingClientRect(), d = document.querySelector('dialog'); return { gap: Math.min(b('ssShare').left - b('ssServer').right, b('ssPass').left - b('ssUser').right), over: d.scrollWidth - d.clientWidth }; });
    check('shared folder: the fields do not overlap or stick out of the window', box.gap >= 0 && box.over <= 0, JSON.stringify(box));
    await page.click('#ssClose'); await page.setViewportSize({ width: 390, height: 844 });
    await page.click('#ssOpen'); await page.click('#ssGo'); await page.waitForSelector('#ssSave'); await page.click('#ssSave'); await sleep(300);
    check('shared folder: saving starts reading the car list and shows progress', calls.includes('/api/cars/scan') && /5\/691/.test(await page.textContent('#ssMsg')), await page.textContent('#ssMsg'));
    await sleep(2000);
    check('shared folder: the window closes when the list is read', !(await page.evaluate(() => document.querySelector('dialog').open)));
    scanError = true;
    await page.click('#ssOpen'); await page.click('#ssGo'); await page.waitForSelector('#ssSave'); await page.click('#ssSave'); await sleep(1000);
    check('shared folder: a failed scan says so and keeps the window open', /could not be read/.test(await page.textContent('#ssMsg')) && await page.evaluate(() => document.querySelector('dialog').open), await page.textContent('#ssMsg'));
    await ctx.close();
  };

  // Language: the first visit follows the browser; texts that used to stay Dutch in English.
  const testLanguage = async () => {
    for (const [locale, want] of [['nl-BE', 'nl'], ['en-GB', 'en'], ['de-DE', 'en']]) {
      const ctx = await browser.newContext({ locale });
      const page = await ctx.newPage();
      await page.goto(BASE + '/login.html'); await sleep(700);
      const got = [await page.evaluate(() => I18N.lang), await page.title()];
      check(`first visit with a ${locale} browser starts in ${want}`, got[0] === want && got[1] === (want === 'nl' ? 'ModLab · Aanmelden' : 'ModLab · Sign in'), got.join(' / '));
      await ctx.close();
    }
    const ctx = await browser.newContext({ locale: 'en-GB' });
    const page = await ctx.newPage();
    await page.goto(BASE + '/engine-workbench.html'); await sleep(1000);
    const pre = await page.$$eval('pre', p => p.map(x => x.textContent));
    check('workbench: result boxes start in English', pre.includes('No analysis yet.') && pre.includes('No build started yet.'), pre.join(' | '));
    let mode = 'source';
    await page.route('**/api/update/status*', r => r.fulfill({ json: { current: '1', latest: '1', releases: [], error: 'GitHub is nu niet bereikbaar, probeer het later opnieuw', install: { mode, commands: ['git pull', '(herstart ModLab)'] } } }));
    await page.goto(BASE + '/admin.html'); await sleep(1000);
    const adm = await page.innerText('#about');
    check('admin: short GitHub error and commands in English, no ClusterForge note', /cannot be reached right now/.test(adm) && /\(restart ModLab\)/.test(adm) && !/ClusterForge/.test(adm), adm.slice(0, 300));
    mode = 'clusterforge'; await page.reload(); await sleep(1000);
    check('admin: ClusterForge note on a ClusterForge install', await page.isVisible('#cfNote'));
    await ctx.close();
  };

  const worker = async () => { for (let f = queue.shift(); f; f = queue.shift()) await testPage(f); };
  await Promise.all([worker(), worker(), worker(), worker(), testCards(), testStart(), testLanguage()]);
  check('the audio menu was found on the audio pages', menus >= 9, String(menus));
  check('the pages that need the game PC say so', bars >= 21, String(bars));
  check('at least 9 in 10 form fields have a name for screen readers', fields > 500 && unnamed < fields / 10, `${unnamed} of ${fields} without a name`);
  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED\n${fails.join("\n")}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
