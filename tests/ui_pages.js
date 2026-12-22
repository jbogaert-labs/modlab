// UI test over every page in ui/. Run via: python tests/test_ui_pages.py (expects MODLAB_URL, no game source).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.MODLAB_URL;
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
    await ctx.close();
  };

  const worker = async () => { for (let f = queue.shift(); f; f = queue.shift()) await testPage(f); };
  await Promise.all([worker(), worker(), worker(), worker()]);
  check('the audio menu was found on the audio pages', menus >= 9, String(menus));
  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
