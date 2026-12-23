/* ModLab: gedeelde bron (SMB-share) controleren en instellen vanaf de startpagina.
   Gebruik: SourceSetup.panel(el) tekent de status met een knop 'Instellen'; opent vanzelf als er nog niets is
   ingesteld of als de pagina met ?bron=1 geopend wordt. */
(function () {
  I18N.add({
    ss_title: {nl: 'Gedeelde map op de game-pc (SMB)', en: 'Shared folder on the game PC (SMB)'},
    ss_why: {nl: 'ModLab leest en schrijft de gamebestanden via een gedeelde map op de game-pc. Alle plugins gebruiken deze ene instelling.', en: 'ModLab reads and writes the game files through a shared folder on the game PC. All plugins use this one setting.'},
    ss_ok: {nl: 'Verbonden', en: 'Connected'}, ss_none: {nl: 'Nog niet ingesteld', en: 'Not set up yet'}, ss_err: {nl: 'Geen verbinding', en: 'No connection'},
    ss_fh6: {nl: 'Forza Horizon 6', en: 'Forza Horizon 6'}, ss_gta: {nl: 'GTA Trilogy DE', en: 'GTA Trilogy DE'},
    ss_found: {nl: 'gevonden', en: 'found'}, ss_missing: {nl: 'niet gevonden', en: 'not found'},
    ss_setup: {nl: 'Instellen', en: 'Set up'}, ss_change: {nl: 'Wijzigen', en: 'Change'},
    ss_step1: {nl: '1. Gegevens van de gedeelde map', en: '1. Shared folder details'},
    ss_help: {nl: 'Op de game-pc: rechtsklik op de map waarin je games staan (geen hele schijf) → Eigenschappen → Delen → Geavanceerd delen → "Deze map delen". Geef toegang aan een lokale gebruiker (geen Microsoft-account). Hier vul je het IP-adres of de naam van de game-pc, de naam van de share en die gebruiker in.', en: 'On the game PC: right-click the folder that holds your games (not a whole drive) → Properties → Sharing → Advanced Sharing → "Share this folder". Give access to a local user (not a Microsoft account). Here you fill in the IP address or name of the game PC, the share name and that user.'},
    ss_server: {nl: 'Game-pc (IP of naam)', en: 'Game PC (IP or name)'}, ss_share: {nl: 'Share', en: 'Share'}, ss_user: {nl: 'Gebruiker', en: 'User'}, ss_pass: {nl: 'Wachtwoord', en: 'Password'},
    ss_keep: {nl: 'opgeslagen (leeg laten om te houden)', en: 'saved (leave empty to keep)'},
    ss_connect: {nl: 'Verbinden en games zoeken', en: 'Connect and find games'},
    ss_step2: {nl: '2. Gevonden games', en: '2. Games found'},
    ss_nofh6: {nl: 'Forza Horizon 6 niet gevonden (geen probleem als je het niet hebt).', en: 'Forza Horizon 6 not found (no problem if you do not have it).'},
    ss_nogta: {nl: 'GTA Trilogy DE niet gevonden (geen probleem als je het niet hebt).', en: 'GTA Trilogy DE not found (no problem if you do not have it).'},
    ss_noloader: {nl: 'FH6 gevonden, maar zonder mod-lader ({f}). Motorgeluid en andere zip-mods werken pas als die in de gamemap staat.', en: 'FH6 found, but without the mod loader ({f}). Engine sounds and other zip mods only work once it is in the game folder.'},
    ss_loaderhow: {nl: 'Waar haal ik die?', en: 'Where do I get it?'},
    ss_save: {nl: 'Opslaan', en: 'Save'}, ss_close: {nl: 'Sluiten', en: 'Close'},
    ss_busy: {nl: 'Verbinden en zoeken (kan even duren)…', en: 'Connecting and searching (may take a moment)…'},
    ss_searching: {nl: 'Games zoeken… {n} mappen doorzocht', en: 'Looking for games… {n} folders searched'},
    ss_stopped: {nl: 'Er is een game gevonden, daarom zijn niet alle mappen doorzocht.', en: 'A game was found, so not every folder was searched.'}, ss_more: {nl: 'Alle mappen doorzoeken', en: 'Search all folders'},
    ss_scan: {nl: 'Opgeslagen. Autolijst lezen… {n}', en: 'Saved. Reading the car list… {n}'},
    ss_scanbad: {nl: 'Opgeslagen, maar de autolijst lezen lukte niet: {e}. Probeer het later opnieuw bij FH6 Audio → Scan autolijst.', en: 'Saved, but the car list could not be read: {e}. Try again later in FH6 Audio → Scan car list.'},
    ss_saved: {nl: 'Opgeslagen.', en: 'Saved.'}, ss_incomplete: {nl: 'Zoeken stopte na {n} mappen; staat je game dieper, kies hem dan op de pagina van die game.', en: 'Search stopped after {n} folders; if your game is deeper, pick it on that game\'s page.'},
  });
  const T = (k, v) => I18N.t(k, v);
  const esc = s => String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  async function api(u, o) { const r = await fetch(u, o); const t = await r.text(); let j; try { j = JSON.parse(t) } catch { j = t } if (!r.ok) throw new Error(I18N.err((j && j.detail) || t || r.status)); return j }
  const post = (u, b) => api(u, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b || {})});
  let H = null, host = null;
  const dot = (ok, txt) => `<span style="color:${ok ? 'var(--ok,#6cc24a)' : 'var(--warn-ink,#ffc04d)'}">${ok ? '●' : '○'} ${esc(txt)}</span>`;
  function noLoader() {
    const l = H.fh6.ok && H.fh6.loader;
    const miss = l ? [l.dll ? '' : 'wevtapi.dll', l.manifest ? '' : 'zipmanifest.user.xml'].filter(Boolean) : [];
    const doc = I18N.lang === 'nl' ? 'windows.nl/#wat-er-in-de-gamemap-moet-staan' : 'windows/#what-the-game-folder-needs';
    return miss.length ? `<div id="ssLoader" style="color:var(--warn-ink,#ffc04d);font-size:.85rem;margin-top:.3rem">${esc(T('ss_noloader', {f: miss.join(', ')}))} <a href="https://docs.jbogaert.be/modlab/${doc}" target="_blank" rel="noopener" style="color:inherit">${T('ss_loaderhow')}</a></div>` : '';
  }
  function draw() {
    const st = !H.configured ? `<b style="color:var(--warn-ink,#ffc04d)">${T('ss_none')}</b>` : H.ok ? `<b style="color:var(--ok,#6cc24a)">${T('ss_ok')}</b> <small>${esc(H.desc)}</small>` : `<b style="color:var(--bad,#ff5d5d)">${T('ss_err')}</b> <small>${esc(I18N.err(H.error || ''))}</small>`;
    host.innerHTML = `<div class="row" style="justify-content:space-between"><div><b>🖧 ${T('ss_title')}</b>: ${st}</div>
      <button class="${H.configured && H.ok ? '' : 'pri'}" id="ssOpen">${H.configured ? T('ss_change') : T('ss_setup')}</button></div>
      ${H.ok ? `<div class="row" style="margin-top:.4rem">${dot(H.fh6.ok, T('ss_fh6') + ': ' + (H.fh6.ok ? (H.fh6.path || '/') : T('ss_missing')))} ${dot(H.gta.ok, T('ss_gta') + ': ' + (H.gta.ok ? H.gta.path : T('ss_missing')))}</div>${noLoader()}` : `<div style="color:var(--soft,#b9b3c6);font-size:.85rem;margin-top:.3rem">${T('ss_why')}</div>`}`;
    host.querySelector('#ssOpen').onclick = open;
  }
  let dlg = null;
  function open() {
    if (!dlg) { dlg = document.createElement('dialog'); dlg.style.cssText = 'background:var(--inset,#1d1a26);color:var(--text,#eee);border:1px solid var(--edge,#332f40);border-radius:10px;max-width:640px;width:95%;padding:1.2rem'; document.body.appendChild(dlg) }
    dlg.innerHTML = `<style>#ssServer,#ssShare,#ssUser,#ssPass{width:100%;box-sizing:border-box}</style><h3 style="margin-top:0">🖧 ${T('ss_title')}</h3><p style="color:var(--soft,#b9b3c6);font-size:.9rem">${T('ss_why')}</p>
      <b>${T('ss_step1')}</b><p style="color:var(--soft,#b9b3c6);font-size:.85rem">${T('ss_help')}</p>
      <div class="row"><label style="flex:2">${T('ss_server')}<input id="ssServer" value="${esc(H.server)}" placeholder="GAME-PC"></label>
      <label style="flex:1">${T('ss_share')}<input id="ssShare" value="${esc(H.share)}" placeholder="Mods"></label></div>
      <div class="row"><label style="flex:1">${T('ss_user')}<input id="ssUser" value="${esc(H.username)}" autocomplete="off"></label>
      <label style="flex:1">${T('ss_pass')}<input id="ssPass" type="password" autocomplete="new-password" placeholder="${H.has_password ? esc(T('ss_keep')) : ''}"></label></div>
      <div class="row" style="margin-top:.8rem"><button class="pri" id="ssGo">${T('ss_connect')}</button><span id="ssMsg" style="color:var(--soft,#b9b3c6)"></span></div>
      <div id="ssFound"></div>
      <div class="row" style="margin-top:1rem;justify-content:flex-end"><button id="ssClose">${T('ss_close')}</button></div>`;
    dlg.querySelector('#ssClose').onclick = () => dlg.close();
    dlg.querySelector('#ssGo').onclick = connect;
    dlg.showModal();
  }
  async function detect(m, full) {  // search with the number of folders searched so far
    const show = async () => { try { const p = await api('/api/source/detect/status'); if (timer && p.running) m.textContent = T('ss_searching', {n: p.searched}) } catch { /* only the progress text */ } };
    let timer = setInterval(show, 700);
    try { return await post('/api/source/detect', {full: !!full}) } finally { clearInterval(timer); timer = null }
  }
  async function connect() {
    const m = dlg.querySelector('#ssMsg');
    m.textContent = T('ss_busy');
    dlg.querySelector('#ssFound').innerHTML = '';   // the games of an earlier search
    try {
      const body = {mode: 'smb', server: dlg.querySelector('#ssServer').value.trim(), share: dlg.querySelector('#ssShare').value.trim(), username: dlg.querySelector('#ssUser').value.trim()};
      const pw = dlg.querySelector('#ssPass').value; if (pw) body.password = pw;
      await post('/api/source/test', body);
      await post('/api/source', body);
      dlg.querySelector('#ssPass').value = '';
      found(m, await detect(m));
    } catch (e) { m.innerHTML = `<span style="color:var(--bad,#ff5d5d)">${esc(e.message)}</span>` }
  }
  function found(m, d) {
      m.innerHTML = `<span style="color:var(--ok,#6cc24a)">${T('ss_ok')}</span>`;
      const opt = (name, list, cur) => list.length ? list.map((p, i) => `<label class="chk" style="color:var(--text,#eee)"><input type="radio" name="${name}" value="${esc(p)}" ${(cur ? p === cur : i === 0) ? 'checked' : ''}> /${esc(p)}</label>`).join('') : '';
      dlg.querySelector('#ssFound').innerHTML = `<div style="margin-top:1rem"><b>${T('ss_step2')}</b>
        <div style="margin-top:.4rem"><b>${T('ss_fh6')}</b>${opt('ssF', d.fh6, H.fh6.path) || `<div style="color:var(--soft,#b9b3c6)">${T('ss_nofh6')}</div>`}</div>
        <div style="margin-top:.4rem"><b>${T('ss_gta')}</b>${opt('ssG', d.gta, H.gta.path) || `<div style="color:var(--soft,#b9b3c6)">${T('ss_nogta')}</div>`}</div>
        ${d.complete ? '' : `<div style="color:var(--warn-ink,#ffc04d)">${T('ss_incomplete', {n: d.searched})}</div>`}
        ${d.stopped ? `<div style="color:var(--soft,#b9b3c6);margin-top:.4rem">${T('ss_stopped')} <button id="ssMore">${T('ss_more')}</button></div>` : ''}
        <div class="row" style="margin-top:.6rem"><button class="pri" id="ssSave">${T('ss_save')}</button></div></div>`;
      const more = dlg.querySelector('#ssMore');
      if (more) more.onclick = async () => {
        more.disabled = true;
        try { found(m, await detect(m, true)) } catch (e) { more.disabled = false; m.innerHTML = `<span style="color:var(--bad,#ff5d5d)">${esc(e.message)}</span>` }
      };
      dlg.querySelector('#ssSave').onclick = async () => {
        const f = dlg.querySelector('input[name=ssF]:checked'), g = dlg.querySelector('input[name=ssG]:checked');
        if (f) await post('/api/source', {game_path: f.value});
        if (g) await post('/api/gta/config', {path: g.value});
        m.innerHTML = `<span style="color:var(--ok,#6cc24a)">${T('ss_saved')}</span>`;
        await refresh();
        if (f) {
          try { await scanCars(m) } catch (e) { m.innerHTML = `<span style="color:var(--warn-ink,#ffc04d)">${esc(T('ss_scanbad', {e: e.message}))}</span>`; return }
        }
        setTimeout(() => { if (m.isConnected) dlg.close() }, 600);
      };
  }
  // The sound pages need the car list, so read it right after the FH6 folder is saved. It runs on the server: closing
  // the window does not stop it. A scan that is already running (409) is followed as well.
  async function scanCars(m) {
    await post('/api/cars/scan').catch(async e => { if ((await api('/api/cars/scan')).state !== 'running') throw e });
    for (;;) {
      const s = await api('/api/cars/scan');
      if (s.state === 'error') throw new Error(I18N.err(s.error));
      if (s.state !== 'running') break;
      m.textContent = T('ss_scan', {n: s.total ? `${s.done}/${s.total}` : ''});
      await new Promise(r => setTimeout(r, 700));
    }
    m.innerHTML = `<span style="color:var(--ok,#6cc24a)">${T('ss_saved')}</span>`;
  }
  async function refresh() { try { H = await api('/api/source/health'); draw() } catch (e) { host.textContent = e.message } }
  async function panel(el) {
    host = el; await refresh();
    if (!H.configured || new URLSearchParams(location.search).get('bron') === '1') open();
  }
  window.SourceSetup = {panel, refresh};
  I18N.onchange(() => { if (H) draw() });
})();
