/* FH6 Audio, pagina per auto: Opname, Knippen, Bouwen, Luisteren, In de game. Eén stap tegelijk in beeld.
   Werkt boven op fh6-audio.html: die houdt al het gereedschap, hier staat alleen wat er zichtbaar is.
     ?car=CODE      deze auto (zonder ?step: Luisteren als er een build is, anders Opname)
     ?step=NAAM     source | cut | build | listen | game, of link (koppeling met de game-pc)
     ?new=1         eerst een auto kiezen
     ?view=all      alle stappen onder elkaar, alle auto's samen */
const STEPS = ['source', 'cut', 'build', 'listen', 'game'];
const PAGE = new URLSearchParams(location.search), ALL_STEPS = PAGE.get('view') === 'all';
let CAR = PAGE.get('car') || '', CARINFO = null, STEP = '', stepsBusy = true, freshBuild = '';
const sameCar = (a, b) => String(a || '').toLowerCase() === String(b || '').toLowerCase();
const byId = id => document.getElementById(id);   // $ zoekt eerst in de open opname-editor
const S = (k, v) => I18N.t('st_' + k, v);
const dayTime = t => I18N.date(t);

I18N.add({
  st_source: { nl: 'Opname', en: 'Recording' }, st_cut: { nl: 'Knippen', en: 'Cut' }, st_build: { nl: 'Bouwen', en: 'Build' },
  st_listen: { nl: 'Luisteren', en: 'Listen' }, st_game: { nl: 'In de game', en: 'In the game' },
  st_n_source: { nl: 'geladen: {n}', en: 'loaded: {n}' }, st_n_cut: { nl: 'stukken: {n}', en: 'parts: {n}' }, st_n_build: { nl: 'builds: {n}', en: 'builds: {n}' },
  st_n_none: { nl: 'nog leeg', en: 'still empty' }, st_n_in: { nl: 'geplaatst', en: 'installed' }, st_n_out: { nl: 'nog niet', en: 'not yet' }, st_n_newer: { nl: 'nieuwere klaar', en: 'newer one ready' },
  st_back: { nl: 'Terug', en: 'Back' }, st_next: { nl: 'Verder: {s}', en: 'Next: {s}' },
  st_mine: { nl: "Mijn auto's", en: 'My cars' }, st_new: { nl: 'Nieuwe mod', en: 'New mod' }, st_link: { nl: 'Instellen', en: 'Setup' }, st_all: { nl: 'Alle stappen', en: 'All steps' },
  st_noCar: { nl: 'Mod zonder auto', en: 'Mod without a car' }, st_allSub: { nl: "Alle auto's en al het gereedschap onder elkaar.", en: 'All cars and all tools on one page.' },
  st_cyl: { nl: '{n} cilinders', en: '{n} cylinders' }, st_hear: { nl: 'hoorbaar bij {l}', en: 'audible with {l}' }, st_allUp: { nl: 'alle upgrades', en: 'all upgrades' },
  st_undo: { nl: 'Terugzetten', en: 'Restore' },
  st_checks: { nl: 'Controles', en: 'Checks' }, st_checksOf: { nl: 'Build van {d}', en: 'Build of {d}' }, st_inGame: { nl: 'in de game', en: 'in the game' },
  st_unchecked: { nl: 'Deze build is nog niet gecontroleerd op muziek, haperingen en knallen.', en: 'This build has not been checked yet for music, stutter and pops.' },
  st_ok: { nl: 'In orde', en: 'OK' }, st_warn: { nl: 'Let op', en: 'Note' }, st_bad: { nl: 'Niet goed', en: 'Not good' },
  st_now: { nl: 'In de game staat nu de build van {d}.', en: 'The build of {d} is in the game now.' }, st_nowNone: { nl: 'Deze auto heeft in de game nog het originele geluid.', en: 'This car still has its original sound in the game.' },
  st_nowOther: { nl: 'In de game staat een eigen geluid waarvan de build niet meer bewaard is.', en: 'The game has a custom sound whose build is no longer stored.' },
  st_fix: { nl: 'Sprongen bij traag optrekken weghalen', en: 'Remove jumps when accelerating slowly' },
  st_baks: { nl: 'Terugzetten', en: 'Restore' }, st_baksSub: { nl: 'Elke regel draait één wijziging terug. Begin bij de bovenste.', en: 'Each line undoes one change. Start with the top one.' },
  st_when: { nl: 'Moment', en: 'Time' }, st_what: { nl: 'Wijziging', en: 'Change' }, st_inst: { nl: 'build geplaatst', en: 'build installed' },
  st_more: { nl: 'samen met {n} andere auto(\'s)', en: 'together with {n} other car(s)' }, st_undone: { nl: 'teruggezet', en: 'restored' }, st_failed: { nl: 'niet afgemaakt', en: 'not finished' },
});

function checkBuild() {   // van welke build de controles getoond worden: de gekozen build, anders net gebouwd / in de game
  const list = (CARINFO && CARINFO.build_list) || [], find = id => list.find(b => b.id === id);
  if (STEP === 'game') return find(byId('instJob').value) || null;
  return find(freshBuild) || find(CARINFO && CARINFO.shown_build) || null;
}
function drawChecks() {
  document.querySelectorAll('.checks').forEach(el => {
    const b = CAR ? checkBuild() : null, step = el.dataset.checks;
    if (!b) { el.innerHTML = ''; return; }
    const rows = b.checks.filter(c => step === 'listen' || step === 'game' ? c.level !== 'ok' || c.step === step : c.step === step);
    if (!rows.length && b.checked) { el.innerHTML = ''; return; }
    el.innerHTML = '<h3>' + esc(S('checks')) + '</h3><small>' + esc(S('checksOf', { d: dayTime(b.created) })) + (b.id === CARINFO.installed_build ? ', ' + esc(S('inGame')) : '') + '</small><ul>'
      + rows.map(c => '<li><b class="' + c.level + '">' + esc(S(c.level)) + '</b><span>' + esc(I18N.pick(c.nl, c.en)) + '</span></li>').join('')
      + (b.checked ? '' : '<li><span class="muted">' + esc(S('unchecked')) + '</span></li>') + '</ul>';
  });
}
function drawHead() {
  const c = CARINFO, el = byId('carHead'), step = STEPS.includes(STEP);
  let title = S('noCar'), sub = '';
  if (ALL_STEPS) { title = S('all'); sub = S('allSub'); } else if (STEP === 'new') title = S('new'); else if (STEP === 'link') title = S('link');
  else if (CAR) {
    title = c ? c.name : CAR;
    if (c) sub = [c.engine.layout || (c.engine.cyl ? S('cyl', { n: c.engine.cyl }) : ''), c.in_game && c.levels.length ? S('hear', { l: c.levels.length === 4 ? S('allUp') : c.levels.join(', ') }) : ''].filter(Boolean).join(', ');
  }
  el.innerHTML = '<div>' + (ALL_STEPS || STEP === 'new' || STEP === 'link' ? '' : '<a href="/fh6-mycars.html">← ' + esc(S('mine')) + '</a>') + '<h1>' + esc(title) + '</h1><p>' + esc(sub) + '</p></div>'
    + (c && c.restore && step && !ALL_STEPS ? '<button type="button" id="headUndo">' + esc(S('undo')) + '</button>' : '');
  document.title = 'ModLab · ' + title;
}
function stepInfo(s) {
  const n = { source: recordings.filter(r => !r.unused).length, cut: cuts.length, build: CARINFO ? CARINFO.builds : 0 }[s];
  if (n != null) return n ? S('n_' + s, { n }) : S('n_none');
  if (s === 'game' && CARINFO) return CARINFO.newer ? S('n_newer') : CARINFO.in_game ? S('n_in') : S('n_out');
  return '';
}
function drawBar() {
  const bar = byId('stepBar'), nav = byId('stepNav'), i = STEPS.indexOf(STEP);
  if (ALL_STEPS || i < 0) { bar.innerHTML = nav.innerHTML = ''; return; }
  const html = STEPS.map(s => '<button type="button" data-go="' + s + '"' + (s === STEP ? ' aria-current="step"' : '') + '>' + esc(S(s)) + '<small>' + esc(stepInfo(s)) + '</small></button>').join('');
  if (bar.dataset.html !== html) { bar.innerHTML = html; bar.dataset.html = html; }   // niet onder een klik of focus vandaan hertekenen
  nav.innerHTML = (i ? '<button type="button" data-go="' + STEPS[i - 1] + '">' + esc(S('back')) + '</button>' : '')
    + (i < 4 ? '<button type="button" class="next" data-go="' + STEPS[i + 1] + '">' + esc(S('next', { s: S(STEPS[i + 1]) })) + '</button>' : '');
}
function drawGame() {
  const c = CARINFO, el = byId('gameNow');
  if (!CAR || !c) { el.textContent = byId('gameFix').textContent = ''; return; }
  const b = c.build_list.find(x => x.id === c.installed_build);
  byId('gameFix').innerHTML = c.in_game ? '<a href="/fh6-mycars.html?fix=' + encodeURIComponent(CAR) + '">' + esc(S('fix')) + '</a>' : '';
  el.textContent = b ? S('now', { d: dayTime(b.created) }) : S(c.in_game ? 'nowOther' : 'nowNone');
  byId('backupList').innerHTML = !c.backups.length ? '' : '<div class="panel"><b>' + esc(S('baks')) + '</b><br><small>' + esc(S('baksSub')) + '</small><table><tr><th>' + esc(S('when')) + '</th><th>' + esc(S('what')) + '</th><th></th></tr>'
    + c.backups.map(k => '<tr><td>' + esc(dayTime(k.created)) + '</td><td>' + esc(k.label ? I18N.err(k.label) : S('inst')) + (k.cars > 1 ? '<br><small>' + esc(S('more', { n: k.cars - 1 })) + '</small>' : '') + '</td><td>'
      + (k.restored ? '<span class="muted">' + esc(S('undone')) + '</span>' : '<button data-restore="' + esc(k.id) + '" data-cars="' + k.cars + '">' + esc(S('undo')) + '</button>' + (k.error ? ' <span class="warn">' + esc(S('failed')) + '</span>' : '')) + '</td></tr>').join('') + '</table></div>';
}
function drawSteps() { byId('savedTools').hidden = !!CAR; drawHead(); drawBar(); drawChecks(); drawGame(); }

async function loadCar() {
  const code = CAR;
  if (!code) { CARINFO = null; drawSteps(); return; }
  try { const c = await api('/api/fh6audio/cars/' + encodeURIComponent(code)); if (sameCar(code, CAR)) { CARINFO = c; CAR = c.code; renderSaved(); } } catch (_) { CARINFO = null; }
  drawSteps();
}
function carChanged(build) { if (build) freshBuild = build; if (CAR) loadCar(); }   // nieuwe build of installatie
// hoort deze build bij de auto van deze pagina? Een build zonder bekende auto blijft overal te vinden
function forCar(id) { const b = SAVED.find(x => x.id === id); return !CAR || !b || !b.vehicle || sameCar(b.vehicle, CAR); }

function setUrl() {
  if (ALL_STEPS) return;
  const q = new URLSearchParams();
  if (STEP === 'new') q.set('new', '1'); else { if (CAR && STEP !== 'link') q.set('car', CAR); q.set('step', STEP); }
  history.replaceState(null, '', location.pathname + '?' + q);
  if (window.FH6AudioMenu) FH6AudioMenu.refresh();
}
function goStep(step, top) {
  if (ALL_STEPS) return;
  STEP = step; document.body.dataset.step = step; setUrl(); drawSteps();
  if (step === 'cut') { try { refreshSegUI(); drawWave(); } catch (_) { /* nog geen opname */ } }
  if (step === 'build') { try { renderReady(); } catch (_) { /* nog niet geladen */ } }
  if (step === 'listen') loadSaved();
  if (top) scrollTo(0, 0);
}
function showEl(what, opts) {   // toont de stap waar dit in staat, klapt open wat dicht is en scrolt ernaartoe
  const el = typeof what === 'string' ? byId(what) : what, sec = el && el.closest('.section');
  if (!sec) return;
  if (!ALL_STEPS && sec.dataset.step !== STEP) goStep(sec.dataset.step);
  for (let d = el.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;
  el.querySelectorAll(':scope>details.more:first-child').forEach(d => { if (el === sec) d.open = true; });
  setTimeout(() => el.scrollIntoView(opts || { block: 'start' }), 30);
}
function sayCar(t, cls) { say('pickState', t, cls); say('baseCardState', t, cls); }   // voortgang bij het ophalen van het basisgeluid
function bankReady(b) {   // een bank is actief: de pagina volgt de auto van die bank
  byId('baseCard').hidden = true;
  if (stepsBusy || ALL_STEPS || !b.vehicle) return;
  if (!sameCar(b.vehicle, CAR)) { CAR = b.vehicle; CARINFO = null; freshBuild = ''; loadCar(); loadSaved(); }
  autoLink(); if (STEP === 'new') goStep('source', true); else setUrl();
}
function autoLink() { byId('autoLink').href = '/fh6-autoaudio.html' + (CAR ? '?code=' + encodeURIComponent(CAR) : ''); }

const HASH = location.hash.slice(1);   // onthouden: setUrl herschrijft het adres
function startSteps() {   // vóór het laden: meteen de juiste stap tonen
  if (ALL_STEPS) { document.body.dataset.view = 'all'; document.querySelectorAll('details.more').forEach(d => { d.open = true; }); byId('editorTpl').content.querySelectorAll('details.more').forEach(d => { d.open = true; }); }
  const want = PAGE.get('step');
  goStep(want === 'link' || (STEPS.includes(want) && !PAGE.get('new')) ? want : PAGE.get('new') ? 'new' : 'source');
  if (CAR) loadCar().then(() => { if (!STEPS.includes(want) && !HASH && CARINFO && CARINFO.builds) goStep('listen'); });
  autoLink();
}
function stepsReady() {   // banken geladen
  stepsBusy = false;
  const b = activeBank();
  // zonder ?car verder met de auto van de vorige keer; is er nog niets, dan eerst een auto kiezen
  if (!ALL_STEPS && !CAR && STEPS.includes(STEP)) { if (b && b.vehicle) bankReady(b); else if (!b && !HASH) goStep('new'); }
  byId('baseCard').hidden = ALL_STEPS || !CAR || !!b;
  if (HASH) showEl(HASH);
}
addEventListener('hashchange', () => { if (location.hash) showEl(location.hash.slice(1)); });
document.addEventListener('click', e => {
  const g = e.target.closest('[data-go]');
  if (g) { goStep(g.dataset.go, true); const cur = document.querySelector('#stepBar [aria-current]'); if (cur) cur.focus({ preventScroll: true }); }
  if (e.target.closest('#headUndo')) showEl('backupList');
  const a = e.target.closest('a[href^="#"]');
  if (a && a.getAttribute('href').length > 1 && a.getAttribute('href') === location.hash) showEl(location.hash.slice(1));   // zelfde link nog eens
  if (e.target.id === 'baseGet') { const btn = e.target; btn.disabled = true; importFullCar(CAR, 'Stock', '').catch(err => sayCar(err.message, 'bad')).finally(() => { btn.disabled = false; }); }
});
document.addEventListener('change', e => { if (e.target.id === 'instJob') drawChecks(); });
I18N.onchange(drawSteps);
