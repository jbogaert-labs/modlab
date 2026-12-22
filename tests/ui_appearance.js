// The block House style and the theme switch. Run via: python tests/test_ui_theme.py (expects MODLAB_URL).
const { chromium } = require('playwright');
const path = require('path');
const BASE = process.env.MODLAB_URL, PIC = path.join(__dirname, '..', 'docs', 'assets', 'screenshots', 'backup.png');
let bad = 0;
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  (' + extra + ')')); if (!ok) bad++; };

(async () => {
  const browser = await chromium.launch();
  const open = async (opt = {}) => {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, ...opt });
    const page = await ctx.newPage();
    page.on('pageerror', e => check('no JavaScript errors', false, e.message));
    return page;
  };
  const p = await open({ locale: 'nl-BE' });
  const css = (sel, prop) => p.evaluate(([s, k]) => getComputedStyle(document.querySelector(s))[k], [sel, prop]);
  const theme = () => p.evaluate(() => document.documentElement.dataset.theme);

  // dark, light, system
  await p.emulateMedia({ colorScheme: 'light' });
  await p.goto(BASE + '/admin.html');
  check('no choice: dark, also on a light system', await theme() === 'dark' && await css('body', 'backgroundColor') === 'rgb(17, 16, 24)');
  await p.click('.theme-btn');
  check('button: light', await theme() === 'light' && await css('body', 'color') === 'rgb(29, 26, 38)');
  check('the radio buttons on Admin follow', await p.isChecked('#hsModes input[value=light]'));
  await p.click('.theme-btn');
  const becomes = t => p.waitForFunction(w => document.documentElement.dataset.theme === w, t, { timeout: 5000 }).then(() => true, () => false);
  await p.emulateMedia({ colorScheme: 'dark' });
  const night = await becomes('dark');
  await p.emulateMedia({ colorScheme: 'light' });
  check('system: follows the system without a reload', night && await becomes('light'));
  await p.click('#hsModes input[value=dark]');
  await p.reload();
  check('the choice is remembered', await theme() === 'dark');

  // accent
  await p.waitForFunction(() => document.getElementById('hsHex').value === '#ff7a3c');
  const pri = () => p.evaluate(() => { const s = getComputedStyle(document.getElementById('hsDemo')); return s.backgroundColor + ' ' + s.color; });
  check('default accent', await pri() === 'rgb(255, 122, 60) rgb(26, 16, 16)', await pri());
  const seen = async want => p.waitForFunction(w => getComputedStyle(document.getElementById('hsDemo')).backgroundColor === w, want, { timeout: 5000 }).then(() => true, () => false);
  await p.fill('#hsHex', '#1e3a8a');
  check('hex: preview right away, white text', await seen('rgb(30, 58, 138)') && (await pri()).endsWith('rgb(255, 255, 255)') && (await p.inputValue('#hsG')) === '58');
  check('the note says that links are adjusted in dark', /#[0-9a-f]{6}/.test(await p.textContent('#hsNote')));
  await p.fill('#hsR', '255');
  check('RGB: preview and hex follow', await seen('rgb(255, 58, 138)') && await p.inputValue('#hsHex') === '#ff3a8a');
  const other = await open();
  await other.goto(BASE + '/fh6-mods.html');
  const ac = () => other.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--ac'));
  check('a preview is only for the person choosing', await ac() === '#ff7a3c');
  await p.click('#hsSave');
  await p.waitForFunction(() => document.getElementById('hsMsg').textContent === 'Bewaard.');
  await other.reload();
  check('saved: for everyone', await ac() === '#ff3a8a');

  // logo and background
  const pick = async (button, file) => { const [c] = await Promise.all([p.waitForEvent('filechooser'), p.click(button)]); await c.setFiles(file); };
  await pick('#hsLogoUp', { name: 'logo.png', mimeType: 'image/png', buffer: Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"/>') });
  await p.waitForFunction(() => document.getElementById('hsMsg').className === 'bad');
  check('an SVG called .png is refused with a readable message', (await p.textContent('#hsMsg')) === 'Alleen PNG, JPEG of WebP');
  await pick('#hsLogoUp', PIC);
  await p.waitForSelector('.i18n-float .theme-logo');
  check('logo in the bar, without a reload', true);
  await pick('#hsBgUp', PIC);
  await p.waitForSelector('#hsOn:checked');
  const photo = () => other.evaluate(() => getComputedStyle(document.documentElement, '::before').backgroundImage);
  await other.reload();
  check('picture behind the page, content on a blurred panel', /\/appearance\/background/.test(await photo())
    && /blur\(12px\)/.test(await other.evaluate(() => getComputedStyle(document.querySelector('main'), '::before').backdropFilter)));
  for (const [w, page] of [[1280, 'fh6-mods'], [390, 'fh6-mods'], [390, 'index'], [390, 'login']]) {
    await other.setViewportSize({ width: w, height: 800 });
    await other.goto(`${BASE}/${page}.html`);
    await other.waitForSelector(page === 'login' ? '.login-logo' : '.theme-logo');
    const b = await other.evaluate(() => ({ over: document.documentElement.scrollWidth - innerWidth, top: document.querySelector('.i18n-float').getBoundingClientRect().top,
      out: [...document.querySelectorAll('.i18n-float *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.left < 0 || r.right > innerWidth); }).length }));
    check(`${page} at ${w} px: the bar fits`, b.over <= 0 && b.top === 0 && !b.out, JSON.stringify(b));
  }
  await p.click('#hsOn');
  await p.waitForFunction(() => document.getElementById('hsMsg').textContent === 'Bewaard.' && !document.getElementById('hsOn').checked);
  await other.reload();
  check('background off', await photo() === 'none' && await p.isVisible('#hsBgImg'));
  for (const b of ['#hsAcReset', '#hsBgReset', '#hsLogoReset']) { await p.click(b); await p.waitForSelector(b + ':disabled'); }
  await other.goto(BASE + '/fh6-mods.html');
  check('all reset: like before', await ac() === '#ff7a3c' && await photo() === 'none' && await other.evaluate(() => getComputedStyle(document.body).marginTop) === '0px');
  await browser.close();
  process.exit(bad ? 1 : 0);
})();
