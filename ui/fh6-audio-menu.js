/* FH6 Audio: één kort menu op alle audiopagina's (plugin plugins/fh6audio/, menu uit /api/fh6audio/menu).
   In de balk staan 'Mijn auto's' en 'Nieuwe mod'; al het andere gereedschap staat achter 'Meer'.
   Gebruik: <script src="/fh6-audio-menu.js"></script> ná i18n.js; het menu komt bovenaan de pagina.
   De link terug naar de FH6-hub blijft die van de pagina zelf (geen tweede). */
(function () {
  const lang = () => (window.I18N && I18N.lang === 'en') ? 'en' : 'nl';
  const css = `
#fh6AudioMenu{position:sticky;top:0;z-index:50;display:flex;align-items:center;gap:.3rem;
 margin:-.2rem 0 1rem;padding:.35rem .8rem;background:var(--inset,rgba(24,21,33,.97));border:1px solid var(--ln,#3a3446);
 border-radius:10px;font-size:.95rem}
#fh6AudioMenu .am-home{font-weight:700;color:var(--ac-ink,var(--ac,#ff7a3c));margin-right:.7rem;white-space:nowrap}
#fh6AudioMenu a,#fh6AudioMenu summary{box-sizing:border-box;display:flex;align-items:center;min-height:44px;color:var(--text,#e6e1ee);text-decoration:none;
 padding:.2rem .8rem;border-radius:8px;border:1px solid transparent;cursor:pointer;white-space:nowrap}
#fh6AudioMenu a:hover,#fh6AudioMenu summary:hover{border-color:var(--ln,#3a3446);background:var(--field,#26222f)}
#fh6AudioMenu :focus-visible{outline:2px solid var(--ac,#ff7a3c);outline-offset:1px}
#fh6AudioMenu .cur{background:var(--field,#2d2839);border-color:var(--ln,#3a3446);font-weight:700}
#fh6AudioMenu details{position:relative;margin:0}
#fh6AudioMenu summary{list-style:none}#fh6AudioMenu summary::-webkit-details-marker{display:none}
#fh6AudioMenu summary::after{content:"";width:.45em;height:.45em;margin:-.25em 0 0 .6em;border:solid;border-width:0 2px 2px 0;transform:rotate(45deg)}
#fh6AudioMenu .am-list{position:absolute;left:0;top:calc(100% + 6px);width:300px;max-width:calc(100vw - 24px);max-height:75vh;overflow:auto;
 padding:.5rem;background:var(--inset,#211d2b);border:1px solid var(--ln,#3a3446);border-radius:10px;box-shadow:0 12px 30px #000a}
#fh6AudioMenu .am-label{display:block;color:var(--soft,#b0a9bd);font-size:.82rem;padding:.6rem .8rem .1rem}
@media (min-width:900px){#fh6AudioMenu{padding-right:18rem}}
@media (max-width:560px){#fh6AudioMenu{padding:.3rem;gap:.1rem;font-size:1rem}#fh6AudioMenu .am-home{display:none}#fh6AudioMenu a,#fh6AudioMenu summary{padding:.2rem .65rem}
 #fh6AudioMenu details{position:static}#fh6AudioMenu .am-list{left:0;right:0;width:auto;max-width:none}}`;

  // welke menukeuze hoort bij deze pagina? De paginalink zelf mag een ?-deel hebben ('Nieuwe mod' = fh6-audio.html?new=1)
  function current(data) {
    const path = location.pathname.replace(/\/+$/, '') || '/', q = new URLSearchParams(location.search);
    const all = [...data.main, ...data.menu.flatMap(g => g.pages)];
    const hit = all.find(p => {
      const [pp, pq] = p.href.split('?');
      return pp === path && (!pq || [...new URLSearchParams(pq)].every(([k, v]) => q.get(k) === v));
    });
    return hit ? hit.href : path === '/fh6-audio.html' ? data.main[0].href : '';
  }
  function link(p, here) {
    const a = document.createElement('a');
    a.className = 'am-link' + (p.href === here ? ' cur' : '');
    a.href = p.href; a.textContent = p[lang()] || p.nl; a.dataset.amPage = p.href;
    if (p.href === here) a.setAttribute('aria-current', 'page');
    return a;
  }

  function render(data) {
    const here = current(data), L = lang();
    const nav = document.createElement('nav');
    nav.id = 'fh6AudioMenu';
    nav.setAttribute('aria-label', data.name); nav.setAttribute('data-no-i18n', '');
    const home = document.createElement('span');
    home.className = 'am-home'; home.textContent = data.name;
    nav.appendChild(home);
    for (const p of data.main) nav.appendChild(link(p, here));
    const more = document.createElement('details'), sum = document.createElement('summary'), list = document.createElement('div');
    const inside = data.menu.flatMap(g => g.pages).find(p => p.href === here);
    sum.textContent = L === 'en' ? 'More' : 'Meer';
    if (inside) sum.className = 'cur';
    list.className = 'am-list';
    for (const g of data.menu) {
      const lab = document.createElement('span');
      lab.className = 'am-label'; lab.textContent = g[L] || g.nl;
      list.append(lab, ...g.pages.map(p => link(p, here)));
    }
    more.append(sum, list); nav.appendChild(more);
    if (!document.getElementById('fh6AudioMenuCss')) {
      const st = document.createElement('style');
      st.id = 'fh6AudioMenuCss'; st.textContent = css;
      document.head.appendChild(st);
    }
    const old = document.getElementById('fh6AudioMenu');
    if (old) old.replaceWith(nav); else document.body.insertBefore(nav, document.body.firstChild);
  }
  function close(e) {
    const d = document.querySelector('#fh6AudioMenu details[open]');
    if (!d) return;
    if (e.type === 'keydown') { if (e.key === 'Escape') { d.open = false; d.querySelector('summary').focus(); } }
    else if (!d.contains(e.target)) d.open = false;
  }

  let last = null;
  window.FH6AudioMenu = { refresh: () => { if (last) render(last); } };   // na een adreswijziging zonder herladen
  function start() {
    fetch('/api/fh6audio/menu').then(r => r.ok ? r.json() : null).then(d => { if (d) { last = d; render(d); } })
      .catch(() => {});
    // taalwissel: menu opnieuw in de nieuwe taal
    if (window.I18N && I18N.onchange) I18N.onchange(() => { if (last) render(last); });
    document.addEventListener('click', close); document.addEventListener('keydown', close);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
