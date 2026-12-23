// UI test of the GTA relief page. Run through: python tests/test_ui_gta_relief.py
const { chromium } = require('playwright');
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
  const shows = (p, sel, words) => p.waitForFunction(([s, w]) => document.querySelector(s).textContent.includes(w), [sel, words], { timeout: 30000 });

  const p = await open({ width: 1100, height: 900 }, 'nl');
  await p.goto(BASE + '/gta.html');
  check('card on the GTA page', (await p.textContent('a.card[href="/gta-relief.html"]')).includes('Reliëf en glans'));
  await p.goto(BASE + '/gta-relief.html');
  await shows(p, '#state', 'staat niet in de game');
  check('nothing made, so nothing to install', await p.isDisabled('#btnInstall') && await p.isHidden('#btnRestore') && await p.isHidden('#btnClear') && await p.isEnabled('#btnMake'));
  await p.click('#btnPreview');
  await p.waitForFunction(() => ['imgBefore', 'imgAfter'].every(i => document.getElementById(i).naturalWidth === 720), null, { timeout: 30000 });
  const first = await p.getAttribute('#imgAfter', 'src');
  await p.focus('#relief');
  await p.keyboard.press('ArrowRight');
  check('strength shown', (await p.textContent('#vRelief')) === 'Reliëf: 125%');
  await p.waitForFunction(old => document.getElementById('imgAfter').src !== old, first, { timeout: 30000 });
  check('the preview follows the slider', true);
  await p.keyboard.press('ArrowLeft');
  await p.click('#btnMake');
  await shows(p, '#made', '3 van 3 textures klaar');
  await shows(p, '#msg', 'Alles is gemaakt');
  answer = false;
  await p.click('#btnInstall');
  await p.waitForFunction(() => !document.querySelector('#btnInstall').disabled);
  check('install asks first, and stops on no', asked.at(-1).includes('back-up') && (await p.textContent('#state')).includes('staat niet in de game'));
  answer = true;
  await p.click('#btnInstall');
  await shows(p, '#msg', 'Klaar (back-up');
  await shows(p, '#state', '6 textures en 3 materialen');
  await shot(p, 'relief-desktop-nl');
  await p.click('#btnToggle');
  await shows(p, '#state', 'staat uit');
  await p.click('#btnToggle');
  await shows(p, '#state', 'staat aan');

  await p.click('#games [data-game="vc"]');
  await shows(p, '#state', 'staat niet in de game');
  check('another game: its own status', p.url().endsWith('?game=vc') && await p.isEnabled('#btnMake') && await p.isHidden('#btnToggle') && await p.isHidden('#pair'));
  await p.click('#games [data-game="sa"]');
  await shows(p, '#state', 'staat aan');

  const m = await open({ width: 390, height: 844 }, 'en');
  await m.goto(BASE + '/gta-relief.html');
  await shows(m, '#state', 'is on in the game');
  await m.focus('#shine');
  await m.keyboard.press('ArrowLeft');
  await shows(m, '#made', 'The sliders differ');
  await m.click('#btnPreview');
  await m.waitForFunction(() => document.getElementById('imgAfter').naturalWidth === 720, null, { timeout: 30000 });
  const wide = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('phone: no sideways scrolling', wide <= 0, wide + ' px');
  const body = await m.evaluate(() => document.body.innerText);
  check('phone: English', /Take out of the game/.test(body) && !/reliëf|Glans|undefined/i.test(body));
  await shot(m, 'relief-phone-en');
  await m.click('#btnRestore');
  await shows(m, '#msg', 'Taken out of the game');
  check('removed', (await m.textContent('#state')).includes('is not in the game') && await m.isHidden('#btnRestore'));
  await m.click('#btnClear');
  await shows(m, '#made', 'Nothing made yet');

  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED: ${fails.join(' | ')}` : 'all passed');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
