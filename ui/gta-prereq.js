/* ModLab GTA: benodigdheden (ReShade met add-on-ondersteuning, ASI-loader, CLEO Redux) installeren na een popup.
   Gebruik: GtaPrereq.box(el, 'reshade'|'asi'|'cleo', {onDone}) tekent status + knop in el. */
(function () {
  I18N.add({
    pq_reshade_t: {nl: 'ReShade met add-on-ondersteuning', en: 'ReShade with add-on support'},
    pq_asi_t: {nl: 'ASI-loader', en: 'ASI loader'},
    pq_reshade_need: {nl: 'Het modmenu werkt alleen met "ReShade with full add-on support". In deze games staat de gewone ReShade (die slaat het menu over):', en: 'The mod menu only works with "ReShade with full add-on support". These games have the regular ReShade (which skips the menu):'},
    pq_reshade_ok: {nl: 'ReShade met add-on-ondersteuning staat in: {g}', en: 'ReShade with add-on support is in: {g}'},
    pq_asi_need: {nl: '.asi-mods hebben een ASI-loader nodig. Nog geen loader in:', en: '.asi mods need an ASI loader. No loader yet in:'},
    pq_asi_ok: {nl: 'ASI-loader aanwezig in: {g}', en: 'ASI loader present in: {g}'},
    pq_cleo_t: {nl: 'CLEO Redux', en: 'CLEO Redux'},
    pq_cleo_need: {nl: 'Het F2-modmenu voert zijn opdrachten uit via CLEO Redux (heeft ook de ASI-loader nodig). Nog niet in:', en: 'The F2 mod menu runs its commands through CLEO Redux (also needs the ASI loader). Not yet in:'},
    pq_cleo_ok: {nl: 'CLEO Redux aanwezig in: {g}', en: 'CLEO Redux present in: {g}'},
    pq_cleo_files: {nl: 'cleo_redux64.asi en CLEO/CLEO_PLUGINS/*.cleo', en: 'cleo_redux64.asi and CLEO/CLEO_PLUGINS/*.cleo'},
    pq_btn: {nl: 'Automatisch installeren…', en: 'Install automatically…'},
    pq_confirm: {nl: 'ModLab gaat dit downloaden en installeren:\n\n{n}\nBestand: {f} ({mb} MB)\nBron: {u}\nLicentie: {l}\n\nIn: {g}\nAls: {t} in Gameface/Binaries/Win64 (eerst een back-up op de game-pc{x}).\n\nDoorgaan?',
                 en: 'ModLab will download and install this:\n\n{n}\nFile: {f} ({mb} MB)\nSource: {u}\nLicense: {l}\n\nInto: {g}\nAs: {t} in Gameface/Binaries/Win64 (backup on the game PC first{x}).\n\nContinue?'},
    pq_keep: {nl: '; ReShade.ini, presets en shaders blijven', en: '; ReShade.ini, presets and shaders stay'},
    pq_done: {nl: 'Geïnstalleerd (back-up {b}). Start de game opnieuw.', en: 'Installed (backup {b}). Restart the game.'},
    pq_busy: {nl: 'Downloaden en installeren…', en: 'Downloading and installing…'},
    pq_unknown: {nl: 'niet te zien (nog geen ReShade.log)', en: 'cannot tell (no ReShade.log yet)'},
  });
  const esc = s => String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  async function api(u, o) { const r = await fetch(u, o); const t = await r.text(); let j; try { j = JSON.parse(t) } catch { j = t } if (!r.ok) throw new Error(I18N.err((j && j.detail) || t || r.status)); return j }
  const post = (u, b) => api(u, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b || {})});
  // The three boxes and the page ask the same status at the same moment: share one request for a few seconds.
  let shared = null, sharedAt = 0;
  function status(fresh) {
    if (fresh || !shared || Date.now() - sharedAt > 5000) { shared = api('/api/gta/prereq/status'); sharedAt = Date.now();
      shared.catch(() => { shared = null }) }
    return shared;
  }
  async function box(el, item, opts) {
    opts = opts || {};
    let st;
    try { st = await status(opts.fresh) } catch (e) { el.innerHTML = `<span class="bad">${esc(e.message)}</span>`; return }
    if (st.error) { el.innerHTML = ''; return }
    // A game whose folder could not be read comes back as {name, error} without the status fields:
    // list it with its error instead of reading fields that are not there (uncaught TypeError on the GTA pages).
    const all = Object.entries(st.games || {});
    const broken = all.filter(([k, g]) => g.error);
    const gs = all.filter(([k, g]) => !g.error);
    const need = item === 'reshade' ? gs.filter(([k, g]) => g.reshade !== 'full')
      : item === 'cleo' ? gs.filter(([k, g]) => !g.cleo) : gs.filter(([k, g]) => !(g.asi_loader || []).length);
    const ok = gs.filter(([k]) => !need.find(([n]) => n === k));
    const T = (k, v) => I18N.t(k, v);
    let h = `<b>${T('pq_' + item + '_t')}</b> `;
    for (const [k, g] of broken) h += `<div class="warn">${esc(g.name)}: ${esc(I18N.err(g.error))}</div>`;
    if (ok.length) h += `<span class="ok">${esc(T('pq_' + item + '_ok', {g: ok.map(([k, g]) => g.name).join(', ')}))}</span> `;
    if (need.length) h += `<div class="warn">${esc(T('pq_' + item + '_need'))} ${need.map(([k, g]) => esc(g.name) + (item === 'reshade' && g.reshade === 'unknown' ? ` <small>(${T('pq_unknown')})</small>` : '')).join(', ')}</div>
      <button class="pri" data-pq="1">${T('pq_btn')}</button>`;
    el.innerHTML = h + '<div class="pqmsg muted"></div>';
    const b = el.querySelector('[data-pq]');
    if (!b) return;
    b.onclick = async () => {
      const games = need.map(([k]) => k), m = el.querySelector('.pqmsg');
      try {
        const p = await post('/api/gta/prereq/install', {item, games});
        const s = p.source, t = item === 'cleo' ? T('pq_cleo_files') : Object.values(p.plans)[0].target;
        if (!confirm(T('pq_confirm', {n: s.name, f: s.file, mb: (s.size / 1e6).toFixed(1), u: s.url, l: s.license,
          g: Object.values(p.plans).map(x => x.name).join(', '), t, x: item === 'reshade' ? T('pq_keep') : ''}))) return;
        m.textContent = T('pq_busy');
        const r = await post('/api/gta/prereq/install', {item, games, dry_run: false});
        m.innerHTML = `<span class="ok">${esc(T('pq_done', {b: r.backup}))}</span>`;
        if (opts.onDone) opts.onDone();
        setTimeout(() => box(el, item, Object.assign({}, opts, {fresh: true})), 800);
      } catch (e) { m.innerHTML = `<span class="bad">${esc(e.message)}</span>` }
    };
  }
  window.GtaPrereq = {box, status};
})();
