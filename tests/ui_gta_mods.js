// UI test of the page with more mods for San Andreas. Run through: python tests/test_ui_gta_mods.py
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.MODLAB_URL, SHOTS = process.env.MODLAB_SHOTS;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };

(async () => {
  const browser = await chromium.launch();
  const asked = [];
  let answer = true;
  const open = async (viewport, lang) => {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor: SHOTS ? 2 : 1 });
    await ctx.addInitScript(l => localStorage.getItem('modlab-lang') || localStorage.setItem('modlab-lang', l), lang);
    const p = await ctx.newPage();
    p.on('pageerror', e => fails.push('page error: ' + e));
    p.on('console', m => { if (m.type() === 'error') fails.push('console: ' + m.text()); });
    p.on('dialog', d => { asked.push(d.message()); return answer ? d.accept() : d.dismiss(); });
    return p;
  };
  const shot = (p, name) => SHOTS && p.screenshot({ path: path.join(SHOTS, name + '.png'), fullPage: true });
  const shows = (p, sel, words) => p.waitForFunction(([s, w]) => document.querySelector(s)?.textContent.includes(w), [sel, words], { timeout: 30000 });

  const p = await open({ width: 1100, height: 900 }, 'nl');
  await p.goto(BASE + '/gta.html');
  check('card on the GTA page', (await p.textContent('a.card[href="/gta-mods.html"]')).includes('Meer mods'));
  await p.goto(BASE + '/gta-mods.html');
  await shows(p, '#mod-hud', 'niet in de game');
  check('without the menu: build mode waits, the rest does not', await p.isDisabled('#mod-build button') && await p.isEnabled('#mod-hud button') && (await p.textContent('#state')).includes('GTA Menu'));
  fs.copyFileSync(process.env.MENU_FROM, process.env.MENU_TO);
  await p.reload();
  await shows(p, '#state', 'Klaar om te installeren');
  check('twenty-three mods', await p.locator('.mod').count() === 23 && await p.isHidden('#btnNone'));
  answer = false;
  await p.click('#btnAll');
  await p.waitForFunction(() => !document.querySelector('#btnAll').disabled);
  check('asks first, and stops on no', asked.at(-1).includes('back-up') && asked.at(-1).includes('Vechtstijlen') && (await p.textContent('#mod-hud small')) === 'niet in de game');
  answer = true;
  await p.click('#btnAll');
  await shows(p, '#msg', 'Klaar (back-up');
  check('everything is on', await p.locator('.mod small.ok').count() === 23 && await p.isDisabled('#btnAll') && (await p.textContent('#btnAll')).includes('Alles staat in de game'));
  const slide = (sel, v) => p.locator(sel).evaluate((i, x) => { i.value = x; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); }, v);
  await slide('#mod-handling input[data-knob="grip"]', -3);
  await shows(p, '#msg', 'Bewaard');
  await p.reload();
  await shows(p, '#mod-handling', 'veel grip');
  check('slider is kept', await p.locator('#mod-handling input').count() === 6 && await p.inputValue('#mod-handling input[data-knob="grip"]') === '-3' && (await p.textContent('#mod-handling .knob b')) === '-3');
  await shot(p, 'mods-desktop-nl');
  await p.click('#mod-handling button[data-act="reset"]');
  await shows(p, '#msg', 'Bewaard');
  check('sliders back to the middle', await p.inputValue('#mod-handling input[data-knob="grip"]') === '0' && await p.isDisabled('#mod-handling button[data-act="reset"]'));
  await p.click('#mod-blood button[data-act="off"]');
  await shows(p, '#mod-blood small', 'uit');
  await p.click('#mod-blood button[data-act="on"]');
  await shows(p, '#mod-blood small', 'aan');
  await p.click('#mod-fight button[data-act="remove"]');
  await shows(p, '#msg', 'Verwijderd');
  check('fighting styles: says to save in a house first', asked.at(-1).includes('huis'));

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-mods.html');
  await shows(m, '#mod-fight', 'not in the game');
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  const body = await m.evaluate(() => document.body.innerText);
  check('phone: English', /Remove everything/.test(body) && !/Verwijderen|Uitzetten|undefined|n_|d_/.test(body));
  await shot(m, 'mods-phone-en');
  await m.click('#btnNone');
  await shows(m, '#msg', 'Removed');
  check('all removed', await m.locator('.mod small.ok').count() === 0 && await m.isHidden('#btnNone'));

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
