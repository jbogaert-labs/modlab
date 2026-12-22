/* Dark, light or like the system: every visitor chooses, saved in the browser (localStorage 'modlab-theme'), like the
   language. Without a choice ModLab stays dark. Loaded in the head of every page by plugins/webfiles.py, before anything
   is drawn. The logo of the installation (Admin > House style) is added here too. */
(function () {
  const root = document.documentElement, KEY = 'modlab-theme', MODES = ['dark', 'light', 'system'];
  const ICON = { dark: '🌙', light: '☀️', system: '🖥️' };
  const NAMES = { dark: ['donker', 'dark'], light: ['licht', 'light'], system: ['volgens systeem', 'like the system'] };
  const sys = window.matchMedia ? matchMedia('(prefers-color-scheme: light)') : null;
  const listeners = [];
  const T = {
    get mode() { let m = null; try { m = localStorage.getItem(KEY); } catch (e) { /* no storage */ } return MODES.includes(m) ? m : 'dark'; },
    apply() {
      const m = T.mode;
      root.dataset.theme = !root.hasAttribute('data-plain') && (m === 'light' || (m === 'system' && sys && sys.matches)) ? 'light' : 'dark';
      listeners.forEach(f => f());
    },
    set(m) { try { localStorage.setItem(KEY, m); } catch (e) { /* no storage */ } T.apply(); },
    onchange(f) { listeners.push(f); },
    name(m) { return I18N.pick(...NAMES[m]); },
    // the button next to the language switch (ui/i18n.js puts it there)
    button() {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'theme-btn'; b.setAttribute('data-no-i18n', '');
      const draw = () => {
        const next = MODES[(MODES.indexOf(T.mode) + 1) % 3];
        b.textContent = ICON[T.mode];
        b.title = I18N.pick('Weergave: ', 'Appearance: ') + T.name(T.mode) + I18N.pick('. Klik voor ', '. Click for ') + T.name(next);
        b.setAttribute('aria-label', b.title);
      };
      b.onclick = () => T.set(MODES[(MODES.indexOf(T.mode) + 1) % 3]);
      draw(); T.onchange(draw); I18N.onchange(draw);
      return b;
    },
    async logo() {
      document.querySelectorAll('.theme-home,.login-logo').forEach(e => e.remove());
      let v = null;
      try { v = (await (await fetch('/appearance.json')).json()).logo; } catch (e) { return; }
      if (!v || root.hasAttribute('data-plain')) return;
      const img = document.createElement('img');
      img.src = '/appearance/logo?v=' + v; img.alt = 'Logo';
      if (location.pathname === '/login.html') {
        img.className = 'login-logo';
        document.querySelector('main').prepend(img);
      } else {
        const a = document.createElement('a'), bar = document.querySelector('.i18n-float');
        if (!bar) return;
        img.className = 'theme-logo'; img.alt = 'ModLab';
        a.className = 'theme-home'; a.href = '/'; a.appendChild(img); bar.appendChild(a);
      }
    },
    // after a change in Admin: fetch the colours again without reloading the page
    refresh() {
      const old = document.querySelector('link[href^="/theme.css"]'), l = old.cloneNode();
      l.href = '/theme.css?t=' + Date.now(); l.onload = () => old.remove();
      old.after(l);
      return T.logo();
    },
  };
  window.ModLabTheme = T;
  T.apply();
  if (sys && sys.addEventListener) sys.addEventListener('change', T.apply);
  window.addEventListener('storage', e => { if (e.key === KEY) T.apply(); });
})();
