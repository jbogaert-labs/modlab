/* FH6 Audio: één menu op alle audiopagina's (plugin plugins/fh6audio/, menu uit /api/fh6audio/menu).
   Gebruik: <script src="/fh6-audio-menu.js"></script> ná i18n.js; het menu komt bovenaan de pagina.
   De link terug naar de FH6-hub blijft die van de pagina zelf (geen tweede). */
(function () {
  const lang = () => (window.I18N && I18N.lang === 'en') ? 'en' : 'nl';
  const css = `
#fh6AudioMenu{position:sticky;top:0;z-index:50;display:flex;flex-wrap:wrap;align-items:center;gap:.35rem 1.1rem;
 margin:-.2rem 0 1rem;padding:.55rem .8rem;background:rgba(24,21,33,.96);border:1px solid var(--ln,#3a3446);
 border-radius:10px;font-size:.88rem;backdrop-filter:blur(4px)}
#fh6AudioMenu .am-home{font-weight:700;color:var(--ac,#ff7a3c);text-decoration:none;margin-right:.2rem}
#fh6AudioMenu .am-group{display:flex;align-items:center;gap:.3rem;flex-wrap:wrap}
#fh6AudioMenu .am-label{color:#9d96ad;font-size:.75rem;text-transform:uppercase;letter-spacing:.04em;margin-right:.15rem}
#fh6AudioMenu a.am-link{color:#ddd;text-decoration:none;padding:.18rem .55rem;border-radius:6px;border:1px solid transparent}
#fh6AudioMenu a.am-link:hover{border-color:var(--ln,#3a3446);background:#26222f}
@media (min-width:900px){#fh6AudioMenu{padding-right:15rem}}
#fh6AudioMenu a.am-link.cur{background:var(--ac,#ff7a3c);color:#1a1010;font-weight:700}
#fh6AudioMenu .am-toggle{display:none}
@media (max-width:760px){
#fh6AudioMenu{padding:.35rem .6rem;max-height:100vh;overflow-y:auto}
#fh6AudioMenu .am-home{display:none}
#fh6AudioMenu .am-toggle{display:flex;width:100%;min-height:36px;align-items:center;gap:.5rem;padding:0 .2rem;background:none;border:0;
 color:var(--ac,#ff7a3c);font:inherit;font-size:.95rem;font-weight:700;text-align:left;cursor:pointer}
#fh6AudioMenu .am-toggle .am-here{flex:1;min-width:0;color:#ddd;font-weight:400;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#fh6AudioMenu .am-toggle::after{content:'▾'}#fh6AudioMenu.open .am-toggle::after{content:'▴'}
#fh6AudioMenu .am-group{display:none;width:100%}#fh6AudioMenu.open .am-group{display:flex}
#fh6AudioMenu .am-label{width:100%}#fh6AudioMenu a.am-link{padding:.4rem .7rem;border-color:var(--ln,#3a3446)}}`;

  function render(data) {
    const here = location.pathname.replace(/\/+$/, '') || '/';
    const L = lang();
    const nav = document.createElement('nav');
    nav.id = 'fh6AudioMenu';
    nav.setAttribute('aria-label', 'FH6 Audio');
    const home = document.createElement('a');
    home.className = 'am-home'; home.href = '/fh6-audio.html'; home.textContent = '🎵 ' + data.name;
    nav.appendChild(home);
    // phone: one line with the current page; a tap opens the menu
    const tog = document.createElement('button'), cur = document.createElement('span');
    tog.type = 'button'; tog.className = 'am-toggle'; tog.textContent = '🎵 ' + data.name;
    cur.className = 'am-here'; tog.appendChild(cur);
    for (const g of data.menu) for (const p of g.pages) if (p.href === here) cur.textContent = '· ' + (p[L] || p.nl);
    tog.setAttribute('aria-expanded', 'false');
    tog.onclick = () => tog.setAttribute('aria-expanded', String(nav.classList.toggle('open')));
    nav.appendChild(tog);
    for (const g of data.menu) {
      const grp = document.createElement('span');
      grp.className = 'am-group';
      const lab = document.createElement('span');
      lab.className = 'am-label'; lab.textContent = g[L] || g.nl;
      grp.appendChild(lab);
      for (const p of g.pages) {
        const a = document.createElement('a');
        a.className = 'am-link' + (p.href === here ? ' cur' : '');
        a.href = p.href; a.textContent = p[L] || p.nl; a.dataset.amPage = p.href;
        if (p.href === here) a.setAttribute('aria-current', 'page');
        grp.appendChild(a);
      }
      nav.appendChild(grp);
    }
    const st = document.createElement('style');
    st.textContent = css;
    document.head.appendChild(st);
    const old = document.getElementById('fh6AudioMenu');
    if (old) old.replaceWith(nav); else document.body.insertBefore(nav, document.body.firstChild);
  }

  let last = null;
  function start() {
    fetch('/api/fh6audio/menu').then(r => r.ok ? r.json() : null).then(d => { if (d) { last = d; render(d); } })
      .catch(() => {});
    // taalwissel: menu opnieuw in de nieuwe taal
    if (window.I18N && I18N.onchange) I18N.onchange(() => { if (last) render(last); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
