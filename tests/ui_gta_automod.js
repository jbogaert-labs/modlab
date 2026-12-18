// UI-test GTA V-automod. Draai via: python tests/test_ui_gta_automod.py (verwacht MODLAB_URL van een draaiende ModLab
// met de nep-share en MODLAB_FILES met de nagemaakte bestanden).
const { chromium } = require('playwright');
const path = require('path');
const BASE = process.env.MODLAB_URL, FILES = process.env.MODLAB_FILES, SHOTS = process.env.MODLAB_SHOTS;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };

(async () => {
  const browser = await chromium.launch(process.env.MODLAB_CHROME ? { executablePath: process.env.MODLAB_CHROME } : {});
  const ctx = await browser.newContext({ viewport: { width: 1300, height: 1000 }, locale: 'nl-BE' });
  await ctx.addInitScript(() => { if (!sessionStorage.getItem('am')) { sessionStorage.setItem('am', '1'); localStorage.setItem('modlab-lang', 'nl'); } });
  const errors = [];
  const p = await ctx.newPage();
  p.on('pageerror', e => errors.push('pagina: ' + e));
  p.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errors.push('console: ' + m.text()); });
  p.on('dialog', d => d.accept());
  const text = sel => p.evaluate(s => (document.querySelector(s) || {}).textContent || '', sel);
  const upload = async (file, expect) => {
    await p.setInputFiles('#file', path.join(FILES, file));
    await p.click('#btnUp');
    await p.waitForFunction(e => document.querySelector('#upmsg').textContent.includes(e), expect, { timeout: 30000 });
  };
  const shot = async name => { if (SHOTS) await p.screenshot({ path: path.join(SHOTS, name + '.png'), fullPage: true }); };

  // ------------------------------------------------------------ overzicht en kaart op de GTA-pagina
  await p.goto(BASE + '/gta.html');
  check('GTA-pagina: kaart naar de automod', await p.evaluate(() => !!document.querySelector('a.card[href="/gta-automod.html"] h3')
    && document.querySelector('a.card[href="/gta-automod.html"] p').textContent.includes('dlc.rpf')));
  await p.goto(BASE + '/gta-automod.html');
  await p.waitForFunction(() => document.querySelector('#pkgs').textContent.includes('Nog geen pakketten'), null, { timeout: 15000 });
  check('leeg: uitleg en geen pakketten', (await text('.note')).includes('zonder OpenIV') && (await text('h1')).includes('GTA V-automod'));

  // ------------------------------------------------------------ fout bij uploaden
  await upload('kapot.rpf', 'geen RPF7-archief');
  check('upload: kapot bestand geeft een duidelijke melding', (await text('#upmsg')).includes('het bestand is te kort'), await text('#upmsg'));

  // ------------------------------------------------------------ mod zonder eigen geluid
  await upload('stil/dlc.rpf', 'Ingelezen: testcar.rpf');
  await p.waitForSelector('#secApply:not(.hidden)');
  await p.waitForFunction(() => document.querySelector('#target').options.length > 1);
  check('auto: kaart met naam, merk en labels', await p.evaluate(() => { const c = document.querySelector('.car.sel'); return !!c
    && c.textContent.includes('Test Car GT') && c.textContent.includes('ModLab Motors') && c.textContent.includes('198 km/h')
    && c.textContent.includes('geluid van GTA V: testsnd'); }), await text('#pkgs'));
  check('auto: titel en gegevens uit de mod', (await text('#carTitle')) === 'ModLab Motors Test Car GT (testcar)'
    && (await text('#carInfo')).includes('achterwielen') && (await text('#carInfo')).includes('1500 kg'), await text('#carInfo'));
  await p.waitForFunction(() => { const i = document.querySelector('#carImg'); return i.complete && i.naturalWidth > 100; }, null, { timeout: 30000 });
  check('auto: voorbeeldplaatje geladen', true);
  check('geluid: zonder eigen geluid en zonder andere bron staat het onderdeel uit, met uitleg', await p.evaluate(() =>
    document.querySelector('#pAudio').disabled && !document.querySelector('#pAudio').checked
    && document.querySelector('#audioNo').textContent.includes('testsnd') && document.querySelector('#audioYes').classList.contains('hidden')));
  check('formulier: naam, lijkt op en beschrijving vooringevuld', await p.evaluate(() => document.querySelector('#iLabel').value === 'Test Car GT'
    && document.querySelector('#iReal').value === 'ModLab Motors Test Car GT'
    && document.querySelector('#iDesc').value === '198 km/u, 1500 kg, achterwielaandrijving, 6 versnellingen'));
  check('handling: topsnelheid en massa aangevinkt, schattingen niet', await p.evaluate(() => {
    const c = k => document.querySelector(`[data-hc="${k}"]`).checked, v = k => document.querySelector(`[data-hv="${k}"]`).value;
    return c('real_kmh') && c('mass') && !c('accel') && !c('brake') && !c('steer') && v('real_kmh') === '198' && v('mass') === '1500'; }));

  // ------------------------------------------------------------ los .awc erbij: te kiezen als bron
  await upload('motor.awc', 'Ingelezen: motor.rpf');
  await p.waitForFunction(() => document.querySelector('#asrc').options.length === 1);
  check('geluid: het losse motorgeluid is nu te kiezen, niet vanzelf aangevinkt', await p.evaluate(() => {
    const o = [...document.querySelector('#asrc').options].map(x => x.textContent);
    return o.length === 1 && o[0].includes('motor') && o[0].includes('motor.rpf') && !document.querySelector('#pAudio').disabled
      && !document.querySelector('#pAudio').checked && document.querySelector('#audioHint').textContent.includes('testsnd')
      && document.querySelector('#iLabel').value === 'Test Car GT'; }), await text('#audioHint'));
  check('pakket zonder auto toont zijn motorgeluid', (await text('#pkgs')).includes('Geen auto\'s in dit pakket') && (await text('#pkgs')).includes('🔊 motor'));

  // ------------------------------------------------------------ mod met eigen geluid: plan en toepassen
  await upload('dlc.rpf', 'Ingelezen: testcar-2.rpf');
  await p.waitForFunction(() => document.querySelector('.car.sel') && document.querySelector('.car.sel').dataset.pkg === 'testcar-2.rpf');
  await p.waitForFunction(() => document.querySelector('#asrc').options.length === 2 && document.querySelector('#target').options.length > 1);
  check('geluid: eigen motorgeluid staat aan en is de bron', await p.evaluate(() => document.querySelector('#pAudio').checked
    && document.querySelector('#asrc').value === 'testcar-2.rpf|x64/audio/sfx/dlc_testsnd/testsnd.awc'
    && document.querySelector('#asrc').selectedOptions[0].textContent.includes('deze mod') && document.querySelector('#audioHint').textContent === ''));
  await p.waitForFunction(() => document.querySelector('#carAudio table'), null, { timeout: 15000 });
  check('auto: kanalen van het motorgeluid met toerentalbereik', await p.evaluate(() => {
    const t = document.querySelector('#carAudio').textContent; return t.includes('engine_accel') && t.includes('exhaust_idle') && /\d{3,4}–\d{4}/.test(t); }));
  check('doelauto\'s en motorbanken van de game', await p.evaluate(() => {
    const t = [...document.querySelector('#target').options].map(o => o.value), b = [...document.querySelector('#bank').options].map(o => o.textContent);
    return t.join() === ',admiral,infernus,infernuslong' && b.includes('GENRL/PORSCHE_P (4 geluiden)'); }));
  await p.click('#btnPlan');
  await p.waitForFunction(() => document.querySelector('#msg').textContent.length > 3 && !document.querySelector('#msg').textContent.includes('Bezig'));
  check('plan: zonder doelauto een vraag, geen fout', (await text('#msg')).includes('Kies eerst de auto'));
  await p.selectOption('#target', 'infernus');
  await p.click('#btnApply');
  await p.waitForFunction(() => document.querySelector('#msg').textContent.includes('motorbank'), null, { timeout: 30000 });
  check('toepassen zonder motorbank: de server zegt wat ontbreekt, er verandert niets', (await text('#msg')).includes('kies de motorbank')
    && await p.evaluate(async () => !(await (await fetch('/api/gta/carlist/sa')).json()).cars.find(c => c.model === 'infernus').real), await text('#msg'));
  await p.selectOption('#bank', 'GENRL/PORSCHE_P');
  await p.click('#btnPlan');
  await p.waitForFunction(() => document.querySelector('#msg').textContent.includes('Plan klopt'), null, { timeout: 60000 });
  const rows = await p.evaluate(() => [...document.querySelectorAll('#fit tbody tr')].map(r => r.children[2].textContent));
  check('plan: motorbank doorgemeten (3 nagebouwd, ruis blijft origineel)', rows.length === 4 && rows.filter(r => /vaste toon|helling/.test(r)).length === 3
    && /blijft origineel: geen duidelijke toonhoogte/.test(rows[3]) && (await text('#fit')).includes('3 van 4 samples'), JSON.stringify(rows));
  check('plan: bestanden van de doelauto in de game', (await text('#assets')).includes('SKR_infernus_skel.uasset') && !(await text('#assets')).includes('infernuslong'));
  await shot('automod-nl-plan');
  await p.click('#btnApply');
  await p.waitForFunction(() => /Geluid-pak: (niet )?geïnstalleerd/.test(document.querySelector('#msg').textContent), null, { timeout: 90000 });
  const done = await text('#msg');
  check('toepassen: gegevens, handling, geluid, model en beide paks', done.includes('Naam en beschrijving staan in de autolijst')
    && done.includes('Handling klaargezet') && done.includes('Motorbank GENRL/PORSCHE_P: 3 samples vervangen, 1 gebleven') && done.includes('Model geëxporteerd')
    && done.includes('Handling-pak: geïnstalleerd in ~mods') && done.includes('Geluid-pak: geïnstalleerd in ~mods'), done);
  const after = await p.evaluate(async () => {
    const cl = (await (await fetch('/api/gta/carlist/sa')).json()).cars.find(c => c.model === 'infernus');
    const hd = (await (await fetch('/api/gta/handling/sa')).json()).edits.cars.INFERNUS;
    const zip = await fetch(document.querySelector('#msg a[href*="/export/sa/infernus.zip"]').getAttribute('href'));
    return { cl, hd, zip: zip.status, link: document.querySelector('#msg a[href^="/gta-audio.html"]').getAttribute('href') };
  });
  check('toepassen: autolijst, handling (alleen topsnelheid en massa) en export staan er echt', after.cl.real === 'ModLab Motors Test Car GT'
    && after.cl.audio_bank === 'GENRL/PORSCHE_P' && after.cl.description.startsWith('198 km/u') && Object.keys(after.hd).sort().join() === 'mass,maxvel'
    && after.zip === 200 && after.link === '/gta-audio.html?game=sa&q=PORSCHE_P', JSON.stringify(after));
  check('toepassen: nieuw geluid te beluisteren, doelauto toont de koppeling', await p.evaluate(() =>
    document.querySelectorAll('#fit button[data-fn]').length === 3 && document.querySelector('#target').value === 'infernus'
    && document.querySelector('#targetInfo').textContent.includes('ModLab Motors Test Car GT')), await text('#targetInfo'));
  await p.click('#fit button[data-fn="0"]');
  await p.waitForFunction(() => { const a = document.querySelector('#fit audio'); return a && a.readyState >= 1; }, null, { timeout: 15000 });
  const secs = await p.evaluate(async () => {     // de lengte uit de audio zelf: een ogg-stream meldt zijn duur niet altijd
    const buf = await (await fetch(document.querySelector('#fit audio').src)).arrayBuffer();
    return (await new OfflineAudioContext(1, 1, 44100).decodeAudioData(buf)).duration; });
  check('toepassen: het nieuwe sample is af te spelen en even lang als het origineel (1,6 s)', Math.abs(secs - 1.6) < 0.05, String(secs));

  // ------------------------------------------------------------ andere aanzichten en bestanden bekijken
  await p.click('#views button[data-v="rear"]');
  await p.waitForFunction(() => { const i = document.querySelector('#carImg'); return i.src.includes('view=rear') && i.complete && i.naturalWidth > 100; }, null, { timeout: 30000 });
  check('auto: ander aanzicht', true);
  await p.click('#pkgs button[data-browse="testcar-2.rpf"]');
  await p.waitForFunction(() => document.querySelectorAll('#files tr').length > 5);
  check('bestanden: lijst met geneste archieven', (await text('#files')).includes('x64/vehicles.rpf/testcar.yft') && (await text('#fcount')).startsWith('12 van 12'), await text('#fcount'));
  await p.fill('#fq', '.ytd');
  check('bestanden: filter', (await text('#fcount')).startsWith('1 van 12') && await p.evaluate(() => document.querySelectorAll('#files tr').length === 1));
  await p.click('#files button[data-tex]');
  await p.waitForFunction(() => document.querySelector('#viewer').children.length > 0, null, { timeout: 20000 });
  check('bestanden: texturenlijst zonder fout', await p.evaluate(() => !document.querySelector('#viewer .bad') && document.querySelectorAll('#viewer .tex img').length === 3), await text('#viewer'));
  await p.evaluate(() => document.querySelector('#viewer').scrollIntoView());     // miniaturen laden pas als ze in beeld komen
  await p.waitForFunction(() => { const i = [...document.querySelectorAll('#viewer .tex img')]; return i.length === 3 && i.every(x => x.complete && x.naturalWidth > 0); }, null, { timeout: 20000 });
  check('bestanden: texturen met miniaturen en downloads', (await text('#viewer')).includes('body_d') && (await text('#viewer')).includes('DXT1')
    && await p.evaluate(() => document.querySelectorAll('#viewer a[href*="fmt=dds"]').length === 3));
  await p.fill('#fq', 'vehicles.meta');
  await p.click('#files button[data-text]');
  await p.waitForFunction(() => (document.querySelector('#viewer pre') || {}).textContent);
  check('bestanden: tekst bekijken', (await text('#viewer pre')).includes('<modelName>TestCar</modelName>'));
  await p.fill('#fq', '.awc');
  await p.click('#files button[data-awc]');
  await p.waitForFunction(() => document.querySelectorAll('#viewer audio').length === 7);
  check('bestanden: geluid per kanaal met WAV-download', (await text('#viewer')).includes('engine_decel') && await p.evaluate(() => document.querySelectorAll('#viewer a[download$=".wav"]').length === 7));
  const dl = await p.evaluate(async () => { const r = await fetch(document.querySelector('#files a').getAttribute('href')); return [r.status, (await r.arrayBuffer()).byteLength, r.headers.get('content-disposition')]; });
  check('bestanden: uitpakken geeft het bestand zelf', dl[0] === 200 && dl[1] > 1000 && /testsnd\.awc/.test(dl[2]), JSON.stringify(dl));

  // ------------------------------------------------------------ Engels
  await p.click('.i18n-sw button[data-lang="en"]');
  await p.waitForFunction(() => document.querySelector('#btnApply').textContent === 'Apply');
  await p.waitForFunction(() => [...document.querySelector('#bank').options].some(o => o.textContent.includes('4 sounds')));
  check('EN: titels, kaarten, knoppen en formulier in het Engels', (await text('h1')).includes('GTA V automod') && (await text('.note')).includes('without OpenIV')
    && (await text('#pkgs')).includes('own engine sound') && (await text('#pkgs')).includes('No cars in this package') && (await text('#carInfo')).includes('rear wheels')
    && (await text('#secApply')).includes('Replace in the game') && (await text('#asrc')).includes('this mod'), await text('#pkgs'));
  check('EN: gekozen doelauto, bank en ingevulde tekst blijven staan', await p.evaluate(() => document.querySelector('#target').value === 'infernus'
    && document.querySelector('#bank').value === 'GENRL/PORSCHE_P' && document.querySelector('#iLabel').value === 'Test Car GT'));
  await p.click('#btnMeasure');
  await p.waitForFunction(() => /steady tone|ramp/.test(document.querySelector('#fit').textContent), null, { timeout: 60000 });
  check('EN: doormeten, met de reden van de server vertaald', (await text('#fit')).includes('stays original: no clear pitch: no engine sound, or too noisy')
    && (await text('#fit')).includes('3 of 4 samples'), await text('#fit'));
  await upload('kapot.rpf', 'not an RPF7 archive');
  check('EN: serverfout bij uploaden vertaald', (await text('#upmsg')).includes('not an RPF7 archive: the file is too short'), await text('#upmsg'));
  await shot('automod-en');

  // ------------------------------------------------------------ pakket wissen
  await p.click('#pkgs button[data-del="testcar-2.rpf"]');
  await p.waitForFunction(() => !document.querySelector('.car[data-pkg="testcar-2.rpf"]'));
  check('wissen: pakket weg, de panelen van die auto ook', await p.evaluate(() => document.querySelector('#secCar').classList.contains('hidden')
    && document.querySelector('#secApply').classList.contains('hidden') && document.querySelectorAll('.car').length === 2));
  check('geen fouten in de pagina', errors.length === 0, errors.join(' | '));

  await browser.close();
  console.log('\n' + (fails.length ? fails.length + ' FOUT(EN): ' + fails.join(', ') : 'ALLES OK'));
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
