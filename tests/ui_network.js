// UI test: dropped connections, double clicks, phones and the keyboard. Run via: python tests/test_ui_network.py
const { chromium } = require('playwright');
const BASE = process.env.MODLAB_URL;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra !== '' ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const PROXY = { status: 502, contentType: 'text/html', body: '<html><body><h1>502 Bad Gateway</h1></body></html>' };

(async () => {
  const browser = await chromium.launch();
  const open = async (path, lang = 'nl', options = {}) => {
    const ctx = await browser.newContext({ viewport: { width: 1300, height: 900 }, ...options });
    await ctx.addInitScript(l => localStorage.setItem('modlab-lang', l), lang);
    const page = await ctx.newPage();
    if (path) { await page.goto(BASE + path); await sleep(600); }
    return page;
  };
  const get = (page, url, options) => page.evaluate(([u, o]) => fetch(u, o).then(async r => ({ status: r.status, body: await r.json() }), e => ({ error: e.message })), [url, options]);

  // ---- a dropped connection
  for (const lang of ['nl', 'en']) {
    const page = await open('/login.html', lang);
    const text = lang === 'nl' ? 'Geen verbinding met ModLab' : 'No connection to ModLab';
    let n = 0;
    await page.route('**/api/x1', r => (++n === 1 ? r.abort('connectionreset') : r.fulfill({ json: { ok: 1 } })));
    await page.route('**/api/x2', r => { n++; return r.abort('connectionreset'); });
    await page.route('**/api/x3', r => { n++; return r.fulfill(PROXY); });
    let a = await get(page, '/api/x1');
    check(lang + ': reading is tried again', a.status === 200 && n === 2, JSON.stringify([a, n]));
    n = 0; a = await get(page, '/api/x2', { method: 'POST', body: '{}' });
    check(lang + ': writing is not tried again and the message is readable', n === 1 && (a.error || '').startsWith(text), JSON.stringify([a, n]));
    n = 0; a = await get(page, '/api/x3', { method: 'POST' });
    check(lang + ': an error page of the proxy becomes the same message', n === 1 && a.status === 502 && a.body.detail.startsWith(text), JSON.stringify([a, n]));
    a = await page.evaluate(() => { const c = new AbortController(); const p = fetch('/api/x2', { signal: c.signal }).catch(e => e.name); c.abort(); return p; });
    check(lang + ': a request stopped by the page itself stays stopped', a === 'AbortError', a);
    await page.context().close();
  }

  // ---- double click
  let page = await open('/login.html'), n = 0;
  await page.route('**/api/y', async r => { n++; await sleep(200); await r.fulfill({ json: { n } }); });
  const twice = (a, b, wait = 0) => page.evaluate(([x, y, w]) => {
    const go = body => fetch('/api/y', { method: 'POST', body }).then(r => r.json());
    const first = go(x);
    return new Promise(ok => setTimeout(ok, w)).then(() => Promise.all([first, go(y)]));
  }, [a, b, wait]);
  let r = await twice('{"a":1}', '{"a":1}');
  check('the same request twice at once goes out once, both get the answer', n === 1 && r[0].n === 1 && r[1].n === 1, JSON.stringify([n, r]));
  n = 0; await twice('{"a":1}', '{"a":2}');
  check('two different requests both go out', n === 2, n);
  n = 0; await twice('{"a":1}', '{"a":1}', 300);
  check('the same request after the answer goes out again', n === 2, n);
  await page.context().close();

  // ---- ReShade editor
  page = await open('/reshade.html');
  page.on('dialog', d => d.accept('../../outside.txt'));
  await page.evaluate(() => saveINI()); await sleep(300);
  check('reshade: a refused save does not say it was saved', !(await page.textContent('#msg')).includes('opgeslagen'), await page.textContent('#msg'));
  n = 0;
  await page.route('**/api/reshade/generate', async q => { const i = ++n; await sleep(i === 1 ? 500 : 20); await q.fulfill({ json: { ini: 'answer ' + i } }); });
  await page.evaluate(async () => { for (let i = 0; i < 10; i++) regen(); await new Promise(ok => setTimeout(ok, 250)); ACTIVE.push({ file: 'a.fx', techniques: [], params: {}, spec: [] }); regen(); });
  await sleep(900);
  check('reshade: moving a slider asks once, and the newest answer stays', n === 2 && await page.inputValue('#ini') === 'answer 2', n + ' ' + await page.inputValue('#ini'));
  await page.evaluate(() => { regen(); $('ini').value = 'typed'; manual = true; }); await sleep(400);
  check('reshade: typed text is not overwritten by an earlier request', await page.inputValue('#ini') === 'typed');
  await page.context().close();

  // ---- bank review: every waveform is read once
  page = await open('');
  const rows = Array.from({ length: 12 }, (_, i) => ({ group: 'Acc', name: 'a' + i + '.wav', rpm: 1000 + i * 100, kind: 'loop', playable: true, dur: 1, peak: .5, loop_click: .1, dev: 1, db: -3, peak_hz: 1, bands: [0, 1] }));
  const wav = Buffer.alloc(9644);
  wav.write('RIFF', 0); wav.writeUInt32LE(9636, 4); wav.write('WAVEfmt ', 8); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(48000, 24); wav.writeUInt32LE(96000, 28); wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34); wav.write('data', 36); wav.writeUInt32LE(9600, 40);
  for (let i = 44; i < 9644; i += 2) wav.writeInt16LE(i % 4 ? 20000 : -20000, i);
  let now = 0, most = 0; n = 0;
  await page.route('**/api/banks', q => q.fulfill({ json: [{ id: 'b1', name: 'b', wavs: 12 }] }));
  await page.route('**/api/banks/b1/review*', q => q.fulfill({ json: { id: 'b1', name: 'b', cyl: 8, rows } }));
  await page.route('**/api/banks/b1/audio*', async q => { n++; most = Math.max(most, ++now); await sleep(30); now--; await q.fulfill({ contentType: 'audio/wav', body: wav }); });
  await page.goto(BASE + '/review.html'); await sleep(400);
  await page.evaluate(() => load()); await sleep(900);
  await page.evaluate(() => srt('rpm')); await sleep(500);
  check('review: every file is read once, also after sorting', n === 12, n);
  check('review: at most four at a time', most <= 4, most);
  check('review: the waveforms are drawn', await page.evaluate(() => [...document.querySelectorAll('#tb canvas')].every(c => c.getContext('2d').getImageData(80, 12, 1, 1).data[3] > 0)));
  await page.unroute('**/api/banks/b1/review*');
  await page.route('**/api/banks/b1/review*', q => q.fulfill({ status: 404, json: { detail: 'Bank niet gevonden' } }));
  await page.evaluate(() => load()); await sleep(200);
  check('review: a bank that is gone gives a message', (await page.textContent('#msg')).includes('niet gevonden'), await page.textContent('#msg'));
  await page.context().close();

  // ---- names for screen readers and the keyboard
  page = await open('/index.html');
  const cards = await page.evaluate(() => [...document.querySelectorAll('.plugin-card[onclick]')].map(e => e.tabIndex));
  check('start page: the cards are reachable with Tab', cards.length > 0 && cards.every(t => t === 0), cards);
  await page.evaluate(() => { window.__n = 0; document.querySelectorAll('dialog[open]').forEach(d => d.close()); const c = document.querySelector('.plugin-card[onclick]'); c.onclick = () => { window.__n++; }; c.focus(); });
  await page.keyboard.press('Enter'); await page.keyboard.press(' ');
  check('start page: Enter and space open a card', await page.evaluate(() => window.__n) === 2);
  await page.context().close();
  for (const path of ['/reshade.html', '/reshade-ingame.html', '/catalog.html', '/review.html', '/automod.html']) {
    page = await open(path);
    const bare = await page.evaluate(() => [...document.querySelectorAll('select')].filter(e => !(e.labels && e.labels.length) && !e.title && !e.getAttribute('aria-label') && e.options.length).map(e => e.id));
    check(path + ': every list has a name', !bare.length, bare);
    await page.context().close();
  }

  // ---- narrow phone, touch
  const phone = { viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true };
  for (const path of ['/index.html', '/login.html', '/404.html', '/ai.html', '/admin.html', '/automod.html', '/review.html', '/catalog.html', '/reshade.html',
    '/reshade-ingame.html', '/engine-workbench.html', '/audio-library.html', '/unreal.html', '/gamepc.html']) {
    page = await open('', 'nl', phone);
    await page.route('**/api/version', q => q.fulfill({ json: { version: '1.25.0-41-g0123456789ab-dirty-local' } }));
    await page.goto(BASE + path); await sleep(500);
    const w = await page.evaluate(() => document.documentElement.scrollWidth);
    check(path + ': fits on a phone 360 px wide', w <= 360, w);
    if (path === '/reshade.html') {
      const moved = await page.evaluate(() => {
        const s = document.getElementById('split'), b = document.getElementById('cvwrap').getBoundingClientRect();
        const go = (t, type, x) => t.dispatchEvent(new PointerEvent(type, { pointerType: 'touch', clientX: x, bubbles: true, cancelable: true }));
        go(s, 'pointerdown', b.left + b.width / 2); go(document, 'pointermove', b.left + b.width / 4); go(document, 'pointerup', b.left + b.width / 4);
        go(document, 'pointermove', b.left + b.width);
        return s.style.left;
      });
      check('reshade: the before/after line follows a finger', Math.round(parseFloat(moved)) === 25, moved);
    }
    await page.context().close();
  }

  await browser.close();
  console.log(fails.length ? `\n${fails.length} FOUT(EN)` : '\nALLE UI-TESTS GESLAAGD');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
