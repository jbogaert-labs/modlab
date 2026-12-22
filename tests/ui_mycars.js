// UI-test Mijn auto's en de pagina per auto. Draai via: python tests/test_fh6_mycars.py (verwacht MODLAB_URL met die testdata).
const { chromium } = require('playwright');
const BASE = process.env.MODLAB_URL;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };

(async () => {
  const browser = await chromium.launch();
  const errors = [];
  const open = async (path, lang = 'nl', width = 1280) => {
    const ctx = await browser.newContext({ viewport: { width, height: 844 } });
    await ctx.addInitScript(l => { if (!sessionStorage.getItem('mc')) { sessionStorage.setItem('mc', '1'); localStorage.setItem('modlab-lang', l); } }, lang);
    const page = await ctx.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror', e => errors.push(path + ': ' + e.message));
    await page.goto(BASE + path);
    return page;
  };
  const shown = page => page.$$eval('.section', l => l.filter(e => e.offsetParent).map(e => e.id).join());
  const wide = page => page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);

  // ------------------------------------------------------------ de lijst
  let p = await open('/fh6-mycars.html');
  await p.waitForSelector('.car');
  check('lijst: vier auto\'s', await p.locator('.car').count() === 4);
  check('lijst: tellers per status', (await p.textContent('#filters')).replace(/\s+/g, ' ').includes('Alles 4In orde 1Aanpassen 1Opnieuw bouwen 1Niet gecontroleerd 1'), await p.textContent('#filters'));
  await p.click('[data-f="rebuild"]');
  check('lijst: filter Opnieuw bouwen', await p.locator('.car').count() === 1 && /RS5/.test(await p.textContent('#list')));
  await p.click('[data-f=""]'); await p.fill('#q', 'lexus');
  check('lijst: zoeken', await p.locator('.car').count() === 1 && /nieuwere versie klaar/.test(await p.textContent('#list')));
  await p.fill('#q', 'r8');
  check('lijst: zonder begrenzer alleen het toerental', /Klinkt tot 2050 toeren/.test(await p.textContent('#list')) && await p.locator('.bar').count() === 0);
  await p.fill('#q', '');
  check('lijst: zonder back-up niet aan te vinken', await p.locator('.car input:disabled').count() === 1);
  // meerdere terugzetten: één verzoek per auto, een gedeelde back-up niet
  const restored = [];
  await p.route('**/api/game/restore', r => { restored.push(r.request().postDataJSON().id); r.fulfill({ json: { restored: true, actions: [], summary: '' } }); });
  p.on('dialog', d => d.accept());
  for (const c of ['LEX_LC500_21', 'AUD_RS5_11', 'FOR_MustangGT_24']) await p.check(`[data-pick="${c}"]`);
  await p.click('#undo');
  await p.waitForFunction(() => document.querySelectorAll('#msg .ok').length === 2);
  check('lijst: twee auto\'s teruggezet, de gedeelde back-up overgeslagen', restored.sort().join() === '20261222_100000,20261222_101000' && /overgeslagen/.test(await p.textContent('#msg')), restored.join());
  // bestaande mods aanpassen: eerst een proefrun per auto, dan pas schrijven
  const calls = [];
  await p.route('**/api/game/slow-climb-fix', r => {
    const b = r.request().postDataJSON(); calls.push(b);
    const action = b.vehicle === 'AUD_RS5_11' ? 'rebuild' : 'patch';
    r.fulfill({ json: { series: b.series, dry_run: b.dry_run, cars: [{ vehicle: b.vehicle, banks: [{ bank: 'x', action, reason: action === 'rebuild' ? 'geen Acc-lussen: opnieuw bouwen in plaats van aanpassen' : '' }, { bank: 'g', action: 'skip', reason: 'x' }],
      ...(b.dry_run || action !== 'patch' ? {} : { backup: 'b1', written: ['x.xml'] }) }] } });
  });
  await p.click('#clear').catch(() => {});
  for (const c of ['LEX_LC500_21', 'AUD_RS5_11']) await p.check(`[data-pick="${c}"]`);
  await p.click('#adjust');
  await p.waitForSelector('#fixGo:not([disabled])');
  check('aanpassen: proefrun per auto met de begrenzer, nog niets geschreven', calls.length === 2 && calls.every(b => b.dry_run === true && b.limiter_rpm === 7500), JSON.stringify(calls));
  check('aanpassen: te korte mod vraagt een nieuwe build', /Opnieuw bouwen/.test(await p.textContent('#fix')) && /Pas 1 auto/.test(await p.textContent('#fixGo')));
  await p.click('#fixGo');
  await p.waitForFunction(() => /Aangepast/.test(document.getElementById('fix').textContent));
  const wrote = calls.filter(b => b.dry_run === false);
  check('aanpassen: alleen de geschikte auto geschreven, reeks en back-up getoond', wrote.length === 1 && wrote[0].vehicle === 'LEX_LC500_21' && (await p.textContent('#fix')).includes(wrote[0].series) && await p.isVisible('#fix a[href="/fh6-backup.html"]'), JSON.stringify(wrote));
  await p.click('#fixClose'); await p.click('#clear');
  // menu
  check('menu: twee vaste keuzes en Meer', (await p.$$eval('#fh6AudioMenu>a', l => l.map(a => a.textContent).join())) === "Mijn auto's,Nieuwe mod" && await p.locator('.am-list').isHidden());
  await p.click('#fh6AudioMenu summary');
  check('menu: Meer toont het andere gereedschap', await p.locator('.am-list a:visible').count() === 11);
  await p.keyboard.press('Escape');
  check('menu: Escape sluit', await p.locator('.am-list').isHidden());
  await p.click('.car:has-text("Lexus") .open');

  // ------------------------------------------------------------ pagina per auto
  await p.waitForFunction(() => typeof STEP !== 'undefined' && STEP === 'listen' && document.querySelectorAll('#savedList .savedCard').length === 2);
  check('auto met builds opent op Luisteren, alleen die stap zichtbaar', await shown(p) === 'saved', await shown(p));
  check('alleen de builds van deze auto', await p.locator('#instJob option').count() === 2 && await p.locator('#abA option').count() === 2);
  check('pagina: link naar aanpassen', await p.getAttribute('#gameFix a', 'href') === '/fh6-mycars.html?fix=LEX_LC500_21');
  const want = { source: 'source,base', cut: 'analysis', build: 'build,review', listen: 'saved', game: 'install' };
  for (const [s, ids] of Object.entries(want)) {
    await p.click(`#stepBar [data-go="${s}"]`);
    check(`stap ${s}: alleen ${ids}`, await shown(p) === ids && new URL(p.url()).searchParams.get('step') === s, await shown(p) + ' ' + p.url());
  }
  check('In de game: huidige build en back-ups', /In de game staat nu de build van/.test(await p.textContent('#gameNow')) && await p.locator('#backupList [data-restore]').count() === 1
    && /teruggezet/.test(await p.textContent('#backupList')));
  await p.selectOption('#instJob', 'b'.repeat(12));
  check('In de game: controles van de gekozen build', /nl loop_pops/.test(await p.textContent('#install .checks')), await p.textContent('#install .checks'));
  await p.click('.stepnav [data-go="listen"]');
  check('Terug gaat een stap terug', await shown(p) === 'saved');
  await p.click('[data-sv^="rebuild:"] >> nth=0');
  await p.waitForFunction(() => document.activeElement.id === 'rbIdleScale');
  check('Herbouwen klapt de instellingen open', await p.isVisible('#rbIdleScale'));
  await p.click('[data-sv^="install:"] >> nth=0');
  check('Installeren gaat naar In de game', await shown(p) === 'install');
  await p.reload(); await p.waitForFunction(() => typeof STEP !== 'undefined' && !stepsBusy);
  check('herladen blijft op dezelfde stap en auto', await shown(p) === 'install' && /Lexus/.test(await p.textContent('#carHead h1')));

  // ------------------------------------------------------------ nieuwe mod, koppeling, alles onder elkaar
  p = await open('/fh6-audio.html?new=1'); await p.waitForSelector('#carsList .result');
  check('nieuwe mod: eerst een auto kiezen', await shown(p) === 'pick' && await p.locator('#carsList [data-full]').count() === 2);
  p = await open('/fh6-audio.html?car=BMW_M3_08'); await p.waitForFunction(() => !stepsBusy);
  check('auto zonder build opent op Opname en vraagt het basisgeluid', await shown(p) === 'source,base' && await p.isVisible('#baseGet'), await shown(p));
  p = await open('/fh6-audio.html?step=link');
  check('koppeling met de game-pc apart', await shown(p) === 'files');
  p = await open('/fh6-audio.html#install'); await p.waitForFunction(() => !stepsBusy); await p.waitForTimeout(200);
  check('oude link naar een onderdeel opent die stap', await shown(p) === 'install', await shown(p));
  p = await open('/fh6-audio.html?view=all'); await p.waitForFunction(() => !stepsBusy);
  check('alles onder elkaar', (await shown(p)).split(',').length === 9 && await p.isVisible('#rbIdleScale') && await p.isVisible('#buildName'), await shown(p));

  // ------------------------------------------------------------ Engels en gsm
  p = await open('/fh6-audio.html?car=LEX_LC500_21&step=source', 'en', 390); await p.waitForFunction(() => !stepsBusy);
  for (const s of Object.keys(want)) {
    await p.click(`#stepBar [data-go="${s}"]`); await p.waitForTimeout(150);
    const nl = await p.$$eval('main h2,main .intro,main summary,.stepbar button,.stepnav button,.checks,#gameNow', l => l.filter(e => e.offsetParent && /\b(de|het|een|niet|voor|naar|kies|opname|bouwen|meer|terug)\b/i.test(e.textContent)).map(e => e.textContent.slice(0, 80)));
    check(`gsm EN, stap ${s}: Engels en past`, !nl.length && !await wide(p), nl.join(' | '));
  }
  p = await open('/fh6-mycars.html', 'en', 390); await p.waitForSelector('.car');
  check('gsm EN: lijst Engels en past', /Rebuild/.test(await p.textContent('#list')) && !/toeren|Hoorbaar/.test(await p.textContent('#list')) && !await wide(p));
  p = await open('/fh6-mycars.html?fix=FOR_MustangGT_24', 'en', 390); await p.waitForSelector('#fix li');
  await p.fill('[data-lim="0"]', ''); await p.press('[data-lim="0"]', 'Tab');
  await p.waitForFunction(() => document.getElementById('fix').textContent.includes('Checking') === false);
  check('gsm EN: aanpassen past op het scherm', /Adjust existing mods/.test(await p.textContent('#fix')) && !await wide(p));
  check('geen JavaScript-fouten', !errors.length, errors.join(' | '));
  await browser.close();
  console.log(fails.length ? fails.length + ' FOUT' : 'ALLES OK');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
