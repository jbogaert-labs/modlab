// UI test over every page in ui/. Run via: python tests/test_ui_pages.py (expects MODLAB_URL, no game source).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.MODLAB_URL;
const TEXTS = process.env.MODLAB_SCREEN_TEXTS || '';
if (TEXTS) fs.mkdirSync(TEXTS, { recursive: true });
const fails = [];
let menus = 0;
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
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
    await page.goto(BASE + '/' + file);
    await sleep(800);
    const phone = await page.evaluate(() => {
      const W = document.documentElement.clientWidth, scrolls = e => { for (let x = e.parentElement; x; x = x.parentElement) if (x !== document.documentElement && getComputedStyle(x).overflowX !== 'visible') return true; return false; };
      const name = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + ' ' + Math.round(e.getBoundingClientRect().right) + 'px';
      const shown = [...document.body.querySelectorAll('*')].filter(e => e.offsetParent !== null);
      return {
        wide: shown.filter(e => e.getBoundingClientRect().right > W + 1 && !scrolls(e)).slice(0, 3).map(name),
        zoom: shown.filter(e => e.matches('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]),select,textarea') && parseFloat(getComputedStyle(e).fontSize) < 16).slice(0, 3).map(name),
      };
    });
    check(`${file}: fits a 390 px phone screen`, !phone.wide.length, phone.wide.join(', '));
    check(`${file}: fields are 16 px or larger, so iOS does not zoom in`, !phone.zoom.length, phone.zoom.join(', '));
    if (await page.$('#fh6AudioMenu')) {
      const menu = async () => page.evaluate(() => ({ h: document.getElementById('fh6AudioMenu').offsetHeight, links: [...document.querySelectorAll('#fh6AudioMenu a.am-link')].filter(a => a.offsetParent).length }));
      const shut = await menu();
      await page.click('#fh6AudioMenu .am-toggle');
      const open = await menu();
      check(`${file}: audio menu is one line on a phone and opens on a tap`, shut.h <= 60 && !shut.links && open.links >= 9 && open.h > shut.h, JSON.stringify([shut, open]));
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

  const worker = async () => { for (let f = queue.shift(); f; f = queue.shift()) await testPage(f); };
  await Promise.all([worker(), worker(), worker(), worker(), testCards()]);
  check('the audio menu was found on the audio pages', menus >= 9, String(menus));
  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
