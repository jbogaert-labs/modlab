// UI test of the GTA DLSS page. Run through: python tests/test_ui_gta_dlss.py
const { chromium } = require('playwright');
const path = require('path');
const BASE = process.env.MODLAB_URL, SHOTS = process.env.MODLAB_SHOTS, FILES = process.env.FILES;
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
  const shows = (p, sel, words) => p.waitForFunction(([s, w]) => document.querySelector(s).textContent.includes(w), [sel, words], { timeout: 30000 });

  const p = await open({ width: 1100, height: 900 }, 'nl');
  await p.goto(BASE + '/gta.html');
  check('card on the GTA page', (await p.textContent('a.card[href="/gta-dlss.html"]')).includes('DLAA'));
  await p.goto(BASE + '/gta-dlss.html');
  await shows(p, '#state', 'staat niet in de game');
  check('nothing to restore yet', await p.isHidden('#btnRestore') && await p.isHidden('#btnDllBack') && await p.isEnabled('#btnInstall') && await p.isDisabled('#btnDll'));
  check('starts with Quality', await p.inputValue('#mode') === 'quality');
  check('other games are named as not supported', (await p.textContent('main')).includes('Vice City en GTA III worden niet ondersteund'));
  answer = false;
  await p.click('#btnInstall');
  await p.waitForFunction(() => !document.querySelector('#btnInstall').disabled);
  check('install asks first, and stops on no', asked.at(-1).includes('back-up') && (await p.textContent('#state')).includes('staat niet in de game'));
  answer = true;
  await p.click('#btnInstall');
  await shows(p, '#msg', 'Klaar (back-up');
  await shows(p, '#state', 'add-on staat in de game');
  await p.selectOption('#mode', 'dlaa');
  await shows(p, '#msg', 'Opgeslagen');
  await p.reload();
  await shows(p, '#state', 'add-on staat in de game');
  check('the mode is kept', await p.inputValue('#mode') === 'dlaa');

  await shows(p, '#dllState', '2.3.4');
  await p.setInputFiles('#dllFile', path.join(FILES, 'wrong', 'nvngx_dlss.dll'));
  await shows(p, '#dllMsg', 'geldige handtekening');
  check('a wrong file cannot be put in the game', await p.isDisabled('#btnDll'));
  fails.splice(0, fails.length, ...fails.filter(x => !x.includes('400')));      // the browser reports the refusal above
  await p.setInputFiles('#dllFile', path.join(FILES, 'new', 'nvngx_dlss.dll'));
  await shows(p, '#dllNew', 'versie 310.9.16');
  check('version and SHA-256 before anything changes', /SHA-256 [0-9a-f]{64}/.test(await p.textContent('#dllNew')) && (await p.textContent('#dllState')).includes('2.3.4'));
  await p.click('#btnDll');
  await shows(p, '#dllMsg', 'staat in de game (back-up');
  check('replacing asks first', asked.at(-1).includes('2.3.4') && asked.at(-1).includes('310.9.16'));
  await shows(p, '#dllState', '310.9.16');
  await shot(p, 'dlss-desktop-nl');
  await p.click('#btnDllBack');
  await shows(p, '#dllMsg', 'is teruggezet');
  check('the old file is back', (await p.textContent('#dllState')).includes('2.3.4') && await p.isHidden('#btnDllBack'));

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-dlss.html');
  await shows(m, '#state', 'add-on is in the game');
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  const body = await m.evaluate(() => document.body.innerText);
  check('phone: English', /Remove the add-on/.test(body) && !/Terugzetten|terugzetten|Kies|undefined/.test(body));
  await shot(m, 'dlss-phone-en');
  await m.click('#btnRestore');
  await shows(m, '#msg', 'Removed');
  check('removed', (await m.textContent('#state')).includes('is not in the game') && await m.isHidden('#btnRestore'));

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
