// UI test, test week 20-12. Run via: python tests/test_ui_testweek.py (expects MODLAB_URL, no game source).
const { chromium } = require('playwright');
const BASE = process.env.MODLAB_URL;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const DUTCH = /\b(niet|wordt|worden|bestanden|blijft|blijven|alleen|eerst|gaat|staat|ingesteld|hebben|geen)\b/;

(async () => {
  const browser = await chromium.launch();
  const errors = [];
  const open = async (lang, p) => {
    const ctx = await browser.newContext({ viewport: { width: 1300, height: 900 } });
    await ctx.addInitScript(l => localStorage.setItem('modlab-lang', l), lang);
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push(p + ': ' + e.message));
    await page.goto(BASE + '/' + p); await sleep(2000);
    return page;
  };

  // ---- 1: no game source
  for (const lang of ['nl', 'en']) {
    for (const p of ['fh6-weergod.html', 'fh6-map.html', 'fh6-backup.html']) {
      const page = await open(lang, p);
      const bar = await page.evaluate(() => { const d = document.getElementById('i18nNoSrc'); return d && { t: d.innerText, href: d.querySelector('a') && d.querySelector('a').getAttribute('href') }; });
      check(`1: ${lang} ${p}: bar with link to set up the source`, bar && bar.href === '/?bron=1' && (lang === 'nl' ? /Stel eerst je game-pc in/.test(bar.t) : /Set up your game PC first/.test(bar.t)), JSON.stringify(bar));
      await page.context().close();
    }
  }
  let page = await open('nl', 'index.html');
  check('1: no bar on the start page (the setup panel is there)', !(await page.$('#i18nNoSrc')));
  await page.context().close();

  // ---- 2: English
  const en = { 'fh6-backup.html': 'p.muted,.tip', 'fh6-sounds.html': 'p.muted,.tip', 'reshade.html': 'small', 'fh6-handling.html': 'p.muted' };
  for (const [p, sel] of Object.entries(en)) {
    page = await open('en', p);
    const txt = await page.evaluate(s => [...document.querySelectorAll(s)].filter(e => !e.closest('#i18nNoSrc')).map(e => e.innerText).join('\n'), sel);
    const bad = txt.split('\n').filter(l => DUTCH.test(l));
    check(`2: ${p} explanations in English`, !bad.length, bad.slice(0, 3).join(' | '));
    await page.context().close();
  }
  page = await open('en', 'fh6-mycopies.html'); await sleep(1500);
  const own = await page.evaluate(() => ({ bar: (document.getElementById('i18nNoSrc') || {}).innerText || '', err: document.getElementById('errors').innerText }));
  check('2: My own copies: one explanation in English', /Set up your game PC first/.test(own.bar) && !DUTCH.test(own.err) && !/No game source/.test(own.err), JSON.stringify(own));
  await page.context().close();

  // ---- 3: chosen preset readable
  for (const p of ['fh6-weergod.html', 'fh6-lucht.html']) {
    page = await open('nl', p);
    const c = await page.evaluate(() => {
      const b = document.createElement('button'); b.className = 'preset on'; b.innerHTML = '<b>X</b>';
      document.body.appendChild(b); const col = getComputedStyle(b).color; b.remove(); return col;
    });
    const lum = (c.match(/\d+/g) || [0, 0, 0]).slice(0, 3).map(Number).reduce((a, v) => a + v, 0) / 3;
    check(`3: ${p}: text of the chosen preset is light`, lum > 150, c);
    await page.context().close();
  }

  // ---- 4: load AI proposal in FH6 Audio
  for (const lang of ['nl', 'en']) {
    page = await open(lang, 'fh6-audio.html?view=all');
    check(`4: ${lang}: AI proposal box visible when there is a plan`, await page.isVisible('#aiPlanBox'));
    await page.evaluate(() => {
      const mk = (p, l) => { const d = document.createElement('div'); d.innerHTML = '<input id="idleGain" value="2">'; return { path: p, label: l, root: d }; };
      recordings.push(mk('/x/a.wav', 'Video A'), mk('/x/b.wav', 'Video B'));
      cuts.push({ id: 'c1', role: 'Acc', recPath: '/x/a.wav', label: 'A acc', path: '/x/a_acc.wav', dur: 5 },
                { id: 'c2', role: 'Idle', recPath: '/x/b.wav', label: 'B idle', path: '/x/b_idle.wav', dur: 3 });
    });
    await page.click('#aiPlanBox button'); await sleep(800);
    const st = await page.evaluate(() => ({ matrix, peak: document.getElementById('peakDb').value, idle: recordings[1].root.querySelector('#idleGain').value,
      acc: (document.getElementById('rbAccDb') || {}).value, out: document.getElementById('aiPlanOut').innerText }));
    check(`4: ${lang}: matrix filled from the plan`, JSON.stringify(st.matrix) === JSON.stringify({ Exh: { Acc: 'c1', Idle: 'c2' } }), JSON.stringify(st.matrix));
    check(`4: ${lang}: peak, idle gain and Acc level for rebuild set`, st.peak === '-1.5' && st.idle === '3.5' && st.acc === '1.5', JSON.stringify(st));
    check(`4: ${lang}: uncut and missing recordings reported`, lang === 'nl' ? /knip eerst de Dec uit Video B/.test(st.out) && /Gone staat niet/.test(st.out)
      : /first cut the Dec from Video B/.test(st.out) && /Gone is no longer in the session/.test(st.out), st.out);
    await page.context().close();
  }

  check('no JavaScript errors', !errors.length, errors.slice(0, 3).join(' | '));
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FOUT: ${JSON.stringify(fails)}` : '\nalle testweek-UI-tests geslaagd');
  process.exit(fails.length ? 1 : 0);
})();
