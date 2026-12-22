// Choice of AI worker per game: <span data-ai-worker="fh6"></span> (or "gta"). Addresses are set on /ai.html.
// Fires 'aiworker' on the element after loading and after a change.
(() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  I18N.add({
    awLabel: {nl: 'AI-worker', en: 'AI worker'},
    awPc: {nl: 'Game-pc', en: 'Game PC'}, awServer: {nl: 'AI-server', en: 'AI server'},
    awOk: {nl: 'bereikbaar', en: 'reachable'}, awBad: {nl: 'nu niet bereikbaar', en: 'not reachable now'},
    awNone: {nl: 'geen AI-worker ingesteld', en: 'no AI worker set'},
    awOff: {nl: 'AI-opschaling staat uit', en: 'AI upscaling is off'},
    awOne: {nl: 'tweede worker toevoegen', en: 'add a second worker'}, awManage: {nl: 'beheren', en: 'manage'}
  });
  const call = async (url, body) => {
    const r = await fetch(url, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : undefined);
    const j = await r.json().catch(() => null);
    if (!r.ok) throw new Error(I18N.err((j && j.detail) || r.status));
    return j;
  };
  const name = w => (w.gamepc ? I18N.t('awPc') : I18N.t('awServer')) + ' · ' + w.url.replace(/^https?:\/\//, '') + (w.gpu ? ' · ' + w.gpu : '');
  function draw(el, d) {
    const game = el.dataset.aiWorker, link = t => `<a href="/ai.html">${I18N.t(t)}</a>`;
    if (!d.enabled || !d.workers.length) {
      el.innerHTML = `<span class="muted">${I18N.t(d.enabled ? 'awNone' : 'awOff')}</span> ${link('awManage')}`;
    } else {
      const cur = d.workers.find(w => w.id === d.use[game]) || d.workers[0];
      el.innerHTML = `<label>${I18N.t('awLabel')} <select>${d.workers.map(w =>
        `<option value="${esc(w.id)}" ${w === cur ? 'selected' : ''}>${esc(name(w))}</option>`).join('')}</select></label> ` +
        `<span class="${cur.ok ? 'ok' : 'warn'}">${I18N.t(cur.ok ? 'awOk' : 'awBad')}</span> ${link(d.workers.length > 1 ? 'awManage' : 'awOne')}`;
      el.querySelector('select').addEventListener('change', async e => {
        try { draw(el, await call('/api/ai/workers/use', {game, worker: e.target.value})); } catch (err) { fail(el, err); }
      });
    }
    el.dispatchEvent(new CustomEvent('aiworker', {detail: d}));
  }
  const fail = (el, e) => { el.innerHTML = `<span class="bad">${esc(e.message)}</span>`; };
  window.AiWorker = {
    async load() {
      const els = [...document.querySelectorAll('[data-ai-worker]')];
      if (!els.length) return;
      try { const d = await call('/api/ai/workers'); els.forEach(el => draw(el, d)); } catch (e) { els.forEach(el => fail(el, e)); }
    }
  };
  I18N.onchange(() => window.AiWorker.load());
  document.addEventListener('DOMContentLoaded', () => window.AiWorker.load());
})();
