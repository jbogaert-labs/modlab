/* ModLab i18n (NL/EN), gedeeld door alle pagina's.
   Gebruik:
     <script src="/i18n.js"></script>
     I18N.add({save:{nl:'Opslaan',en:'Save'}});
     I18N.t('save')                 -> tekst in de gekozen taal
     I18N.pick(nl, en)              -> kies tussen twee teksten (bv. uitleg die de server in beide talen geeft)
     I18N.split('Laag|Low')         -> 'Laag' of 'Low'
     <span data-i18n="save"></span>, <input data-i18n-ph="search">, <b data-i18n-title="tip">
     I18N.switcher()                -> HTML voor de NL | EN-knop; I18N.onchange(fn) om opnieuw te tekenen
     I18N.err(serverfout)          -> serverfout in de gekozen taal (laad i18n.js met data-phrases of data-auto)
     <pre data-i18n-log>            -> een log van de server wordt ook vertaald (gewone <pre>'s niet)
   Woordenboek: ui/i18n-en.js, Nederlandse zin -> Engelse zin; {} in een zin staat voor ingevulde tekst. Dezelfde
   regels gelden aan de serverkant (plugins/i18n_server.py) en tests/test_i18n.py bewaakt dat alles vertaald is.
   De keuze staat in localStorage 'modlab-lang' en geldt voor alle ModLab-pagina's. */
/* Veilig HTML bouwen (gedeeld door alle pagina's):
     escHtml(v)  -> tekst veilig in HTML en in een attribuut tussen "..." (ook ').
     jsArg(v)    -> waarde als JS-tekst voor een inline handler: onclick="edit(${jsArg(code)})". Nooit '${...}'
                    in een handler zetten: de HTML-parser maakt &#39; weer een ' vóór het script draait.
   tests/test_ui_xss.py controleert dat geen handler nog '${...}' bevat. */
window.escHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
window.jsArg = v => window.escHtml(JSON.stringify(String(v ?? '')).replace(/[\u2028\u2029]/g, c => c === '\u2028' ? '\\u2028' : '\\u2029'));
(function () {
  // webcheck 7: screenshotmodus (?mask=1 / ?mask=0) vóór de paginascripts laden, zie mask.js
  try {
    const mq = new URLSearchParams(location.search).get('mask');
    if (mq === '1') localStorage.setItem('modlab-mask', '1');
    if (mq === '0') localStorage.removeItem('modlab-mask');
    if (localStorage.getItem('modlab-mask') === '1' && !window.ModLabMask && document.readyState === 'loading') {
      document.write('<script src="/mask.js"><\/script>');
    }
  } catch (e) { /* geen localStorage: geen screenshotmodus */ }
  const saved = localStorage.getItem('modlab-lang');
  // de server leest de taal uit deze cookie voor bestanden die hij zelf maakt (CSV, afdrukpagina, LEESMIJ in een zip)
  const setCookie = l => { try { document.cookie = 'modlab-lang=' + l + '; path=/; max-age=31536000; SameSite=Lax'; } catch (e) { /* geen cookies */ } };
  const I = {
    // no choice made yet: Dutch for a browser set to Dutch, English for everyone else
    lang: saved === 'en' || saved === 'nl' ? saved : /^nl\b/i.test((window.navigator || {}).language || '') ? 'nl' : 'en',
    dict: {}, cbs: [],
    add(d) { Object.assign(this.dict, d); },
    t(k, vars) {
      const e = this.dict[k];
      let s = e ? (e[this.lang] ?? e.nl ?? k) : k;
      if (vars) for (const [a, b] of Object.entries(vars)) s = s.split('{' + a + '}').join(b);
      return s;
    },
    pick(nl, en) { return this.lang === 'en' ? (en || nl || '') : (nl || en || ''); },
    split(s) { s = String(s ?? ''); const i = s.indexOf('|'); return i < 0 ? s : (this.lang === 'en' ? s.slice(i + 1) : s.slice(0, i)); },
    apply(root) {
      root = root || document;
      root.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = this.t(el.dataset.i18n); });
      root.querySelectorAll('[data-i18n-html]').forEach(el => { el.innerHTML = this.t(el.dataset.i18nHtml); });
      root.querySelectorAll('[data-i18n-ph]').forEach(el => { el.placeholder = this.t(el.dataset.i18nPh); });
      root.querySelectorAll('[data-i18n-title]').forEach(el => { el.title = this.t(el.dataset.i18nTitle); });
      document.documentElement.lang = this.lang;
      document.querySelectorAll('.i18n-sw button').forEach(b => b.classList.toggle('on', b.dataset.lang === this.lang));
    },
    set(l) {
      if (l !== 'nl' && l !== 'en') return;
      this.lang = l; localStorage.setItem('modlab-lang', l); setCookie(l); this.apply(); this.cbs.forEach(f => { try { f(l); } catch (e) { console.error(e); } });
    },
    onchange(f) { this.cbs.push(f); },
    // datum/tijd in de paginataal (NL: 13-12-2026 16:05, EN: 13/12/2026, 16:05); t = seconden, milliseconden of Date
    date(t, opts) {
      const d = t instanceof Date ? t : new Date(+t < 1e11 ? +t * 1000 : +t);
      if (isNaN(d)) return '';
      return d.toLocaleString(this.lang === 'en' ? 'en-GB' : 'nl-BE', opts || { dateStyle: 'short', timeStyle: 'short' });
    },
    switcher() {
      return `<span class="i18n-sw"><button data-lang="nl" onclick="I18N.set('nl')">NL</button><button data-lang="en" onclick="I18N.set('en')">EN</button></span>`;
    },
  };
  /* Automatische vertaling voor pagina's zonder eigen I18N.add-teksten:
     <script src="/i18n.js" data-auto></script> laadt /i18n-en.js (Nederlands -> Engels per zin) en
     vertaalt tekst, placeholders, titels en alert/confirm/prompt, ook wat later door de pagina wordt
     ingevoegd. Getallen tellen niet mee bij het opzoeken (sleutel '12 bestanden' = '# bestanden'). */
  const me = document.currentScript;
  const AUTO = !!(me && me.hasAttribute('data-auto'));
  // data-phrases: alleen het woordenboek laden (voor I18N.err), zonder de pagina zelf te vertalen
  // webcheck ronde 2: het woordenboek laadt op elke pagina (in het Engels), zodat serverfouten overal vertaald kunnen worden
  const PHRASES = true;
  setCookie(I.lang);
  const PH = {}, PHL = {}, frags = [], cache = new Map(), orig = new WeakMap(), oattr = new WeakMap();
  let fragRe = null;
  const NUM = /\d+(?:[.,]\d+)?/g;
  const LOGPRE = /^\s*(?:\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?\s+)?(?:\[[^\]\n]{1,40}\]\s*)*(?:!\s+|-{2,}\s+|={2,}\s+)?/;
  const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'CODE', 'PRE', 'CANVAS', 'SVG']);
  const ATTRS = ['placeholder', 'title', 'aria-label'];
  /* Sjablonen: een sleutel met {} staat voor willekeurige tekst (een naam, pad of een andere melding), zoals
     '{} niet gevonden': '{} not found'. In de Engelse tekst mag {} ook {0}, {1} … zijn om de volgorde te wisselen.
     Tekst op de plek van {} wordt zelf ook vertaald als het een zin is. */
  const TPL = [];
  // {}{} direct na elkaar wordt één groep (anders loopt de regex exponentieel uit); runs = aantal {} per groep
  const tplRe = k => {
    const parts = k.split(/((?:\{\})+)/), runs = [];
    let src = '^';
    parts.forEach((p, i) => {
      if (i % 2) { runs.push(p.length / 2); src += '([\\s\\S]+?)'; } else src += p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    });
    const re = new RegExp(src + '$', 'i');
    re.runs = runs;
    return re;
  };
  I.phrases = function (d) {
    for (const [k, v] of Object.entries(d)) {
      if (k.includes('{}')) {
        // vaste stukken van het sjabloon: alleen als die allemaal in de tekst staan, proberen we de (dure) regex
        const lits = k.toLowerCase().split('{}').map(x => x.trim()).filter(Boolean);
        TPL.push({ k, re: tplRe(k), v, lits });
        continue;
      }
      PH[k] = v; PHL[k.toLowerCase()] = v;
      if (/\s/.test(k.trim())) frags.push(k);
    }
    TPL.sort((a, b) => b.k.replace(/\{\}/g, '').length - a.k.replace(/\{\}/g, '').length);
    frags.sort((a, b) => b.length - a.length);
    nlOnly = null;
    const esc = frags.map(f => f.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    fragRe = esc.length ? new RegExp('(?<![\\wÀ-ÿ])(' + esc.join('|') + ')(?![\\wÀ-ÿ])', 'g') : null;
    cache.clear();
  };
  function look(core) {
    if (core in PH) return PH[core];
    const l = core.toLowerCase();
    if (l in PHL) {
      const v = PHL[l], up = core[0] !== core[0].toLowerCase();
      return (up ? v[0].toUpperCase() : v[0].toLowerCase()) + v.slice(1);
    }
    return null;
  }
  // tekst op de plek van {}: een zin vertalen we, één woord alleen als exacte sleutel (bv. 'voor' -> 'front')
  function capTr(c) {
    if (!/[A-Za-zÀ-ÿ]{2}/.test(c)) return c;
    if (/\s/.test(c.trim())) return I.tr(c) ?? c;
    const w = c.match(/^([^A-Za-zÀ-ÿ]*)([A-Za-zÀ-ÿ'-]+)([^A-Za-zÀ-ÿ]*)$/);
    if (!w || EN_WORDS.has(w[2].toLowerCase())) return c;
    const t = look(w[2]);
    return t == null ? c : w[1] + t + w[3];
  }
  function trCore(core) {   // core: zonder voor- en achtertekens, getallen als '#'
    let t = look(core);
    if (t != null) return t;
    const lc = core.toLowerCase();
    for (const x of TPL) {
      if (!x.lits.every(l => lc.includes(l))) continue;
      const m = core.match(x.re);
      if (!m) continue;
      const caps = [];
      m.slice(1).forEach((c, i) => { caps.push(capTr(c)); for (let r = 1; r < x.re.runs[i]; r++) caps.push(''); });
      let i = 0;
      t = x.v.replace(/\{(\d*)\}/g, (_, n) => caps[n === '' ? i++ : +n] ?? '');
      if (x.k.startsWith('{}') || !t) return t;
      return (core[0] !== core[0].toLowerCase() ? t[0].toUpperCase() : t[0].toLowerCase()) + t.slice(1);
    }
    return null;
  }
  // Lange meldingen bestaan vaak uit delen ('x: y; z'): vertaal elk deel apart als het geheel niet bekend is.
  const SEG = /(: |; | — | · | \| |\. (?=[A-ZÀ-Ý]))/;
  function trSegments(core) {
    const parts = core.split(SEG);
    if (parts.length < 3) return null;
    let hit = false;
    const outp = parts.map((p, i) => {
      if (i % 2) return p;
      const m = p.match(/^([^A-Za-zÀ-ÿ0-9]*)([\s\S]*?)([\s:.…!?,;·—–\-)\]]*)$/);
      if (!m || !/[A-Za-zÀ-ÿ]{2}/.test(m[2])) return p;
      const t = trCore(m[2]) ?? trSegments(m[2]);
      if (t == null) return p;
      hit = true; return m[1] + t + m[3];
    });
    return hit ? outp.join('') : null;
  }
  // Vertaal één tekst (één tekstknoop of één regel), of geef null als er niets te vertalen viel.
  I.tr = function (text) {
    if (text == null) return null;
    text = String(text);
    if (cache.size > 5000) cache.clear();   // live values (speed, time) are new texts all the time
    if (cache.has(text)) return cache.get(text);
    let out = null;
    // meerdere regels: per regel vertalen, zodat de regeleinden blijven staan
    if (/\n/.test(text.trim())) {
      const parts = text.split('\n').map(x => I.tr(x) ?? x);
      const j = parts.join('\n');
      out = j !== text ? j : null;
      cache.set(text, out);
      return out;
    }
    // logregels: tijd, '[onderdeel]', '!' of '---' vooraan blijven staan, de melding erachter wordt vertaald
    const lp = text.match(LOGPRE);
    if (lp && lp[0].trim() && lp[0].length < text.length) {
      const r = I.tr(text.slice(lp[0].length));
      out = r == null ? null : lp[0] + r;
      cache.set(text, out);
      return out;
    }
    const m = text.match(/^([^A-Za-zÀ-ÿ0-9]*)([\s\S]*?)([\s:.…!?,;·—–\-)\]]*)$/);
    if (m && /[A-Za-zÀ-ÿ]{2}/.test(m[2])) {
      const nums = [];
      const core = m[2].replace(/\s+/g, ' ').replace(NUM, x => { nums.push(x); return '#'; });
      let t = trCore(core);
      // sleutels mogen hun slot-')' wel of niet hebben: 'Uitlaat (Exh' en 'Map (optioneel)'
      const cl = m[3].match(/^[\s.…]*[)\]]+/);
      if (t == null && cl) { t = trCore(core + cl[0].trim()); if (t != null) m[3] = m[3].slice(cl[0].length); }
      if (t == null) t = trSegments(core);
      if (t == null && fragRe) {
        let hit = false;
        const fc = core + (cl ? cl[0].trim() : '');
        t = fc.replace(fragRe, f => { hit = true; return PH[f]; });
        if (!hit) t = null; else if (cl) m[3] = m[3].slice(cl[0].length);
      }
      if (t != null) { let i = 0; out = m[1] + t.replace(/#/g, () => (i < nums.length ? nums[i++] : '#')) + m[3]; }
    }
    if (text.includes('\n') && out == null) {
      const parts = text.split('\n').map(x => I.tr(x) ?? x);
      const j = parts.join('\n');
      out = j !== text ? j : null;
    }
    cache.set(text, out);
    return out;
  };
  function skipEl(el) {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      // <pre data-i18n-log>: logs van de server worden wel vertaald (andere <pre>'s, zoals diffs en JSON, niet)
      if (e.tagName.toUpperCase() === 'PRE' && e.hasAttribute('data-i18n-log')) continue;
      if (SKIP.has(e.tagName.toUpperCase()) || e.isContentEditable || e.hasAttribute('data-no-i18n')) return true;
    }
    return false;
  }
  /* Pagina's met eigen woordenlijsten (I18N.add, zonder data-auto) tonen ook tekst van de server (logs, status,
     uitleg) die Nederlands is. Die vertalen we nu ook, maar alleen als de tekst er Nederlands uitziet en niet
     al een Engelse tekst van de pagina zelf is (anders zou bv. een Engels 'Map' een Nederlandse sleutel raken). */
  const NLW = /(^|[^A-Za-zÀ-ÿ])(de|het|een|niet|geen|voor|naar|wordt|worden|zijn|bij|uit|nog|ook|eerst|alleen|bestand|bestanden|weggehaald|teruggezet|gevonden|ongeldige?|onbekende?|mislukt|bezig|kies|staat|heeft|tegels?|eigen|regels?|geschreven|verwijderd|toegevoegd|opnames?|knipsels?|zoeken|terugzetten|kopie|kopieën|onderdelen|uitlaat|seizoen|seizoenen|lege?|wissen|laden|niets|moet|deze|dit|dat|wat|welke|hier|daar|zonder|tussen|tegen|sluit|klik|zet|vink|gebruik|geldig|geldige|te|kan|wel|maar|als|wagen|auto's|van|game-pc|back-up)(?=$|[^A-Za-zÀ-ÿ])/i;
  const EN_WORDS = new Set(['analyse', 'auto', 'curve', 'gas', 'map', 'moment', 'past', 'in-game', 'rem', 'vast', 'idle']);
  let enVals = null;
  function pageEnglish(v) {
    if (!enVals) {
      enVals = new Set();
      for (const e of Object.values(I.dict)) if (e && typeof e.en === 'string') enVals.add(e.en.trim().toLowerCase());
    }
    return enVals.has(v.trim().toLowerCase());
  }
  /* Woorden die alleen in de Nederlandse sleutels voorkomen en nooit in de Engelse vertalingen (bv. 'achter',
     'bandenspanning'): tekst met zo'n woord is zeker Nederlands, ook zonder lidwoord of werkwoord. */
  let nlOnly = null;
  const WORD = /[A-Za-zÀ-ÿ]{2,}/g;
  function dutchWord(v) {
    if (!nlOnly) {
      const nl = new Set(), en = new Set();
      const words = (s, into) => { for (const w of String(s).match(WORD) || []) into.add(w.toLowerCase()); };
      for (const [k, x] of Object.entries(PH)) { words(k, nl); words(x, en); }
      for (const x of TPL) { words(x.k, nl); words(x.v, en); }
      for (const e of Object.values(I.dict)) if (e && typeof e.en === 'string') words(e.en, en);
      for (const w of en) nl.delete(w);
      for (const w of nl) if (w.length < 4) nl.delete(w);   // korte woorden ('ups', 'pad') zijn te dubbelzinnig
      nlOnly = nl;
    }
    return (v.match(WORD) || []).some(w => nlOnly.has(w.toLowerCase()));
  }
  I.trSafe = function (v) {
    if (v == null) return null;
    v = String(v);
    if (pageEnglish(v)) return null;
    if (!NLW.test(v) && !dutchWord(v)) {
      const m = v.match(/^[^A-Za-zÀ-ÿ0-9]*([A-Za-zÀ-ÿ'-]+)[\s:.…!?,;·—–\-)\]]*$/);   // één woord: alleen exacte sleutel
      // Nederlandse sleutels die ook een gewoon Engels woord zijn (bv. 'Map' = folder) laten we hier met rust
      if (!m || !(m[1].toLowerCase() in PHL) || EN_WORDS.has(m[1].toLowerCase())) return null;
    }
    return I.tr(v);
  };
  const add0 = I.add;
  I.add = function (d) { enVals = null; nlOnly = null; return add0.call(this, d); };
  function doText(n) {
    const rec = orig.get(n);
    if (rec && n.nodeValue === rec.tr) return;          // al vertaald door ons
    const v = n.nodeValue;
    if (!v || !v.trim() || skipEl(n.parentElement)) return;
    const t = AUTO ? I.tr(v) : I.trSafe(v);
    if (t != null && t !== v) { orig.set(n, { o: v, tr: t }); n.nodeValue = t; }
  }
  function doAttrs(el) {
    if (skipEl(el)) return;
    let rec = oattr.get(el);
    const names = ATTRS.slice();
    if (el.tagName === 'INPUT' && /^(button|submit|reset)$/i.test(el.type)) names.push('value');
    for (const a of names) {
      const v = el.getAttribute(a);
      if (!v || (rec && rec[a] && rec[a].tr === v)) continue;
      const t = AUTO ? I.tr(v) : I.trSafe(v);
      if (t != null && t !== v) { rec = rec || {}; rec[a] = { o: v, tr: t }; oattr.set(el, rec); el.setAttribute(a, t); }
    }
  }
  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) return doText(root);
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) doAttrs(root);
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) n.nodeType === 3 ? doText(n) : doAttrs(n);
  }
  function restore(root) {
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
      if (n.nodeType === 3) { const r = orig.get(n); if (r && n.nodeValue === r.tr) n.nodeValue = r.o; orig.delete(n); }
      else { const r = oattr.get(n); if (r) { for (const [a, x] of Object.entries(r)) if (n.getAttribute(a) === x.tr) n.setAttribute(a, x.o); oattr.delete(n); } }
    }
  }
  let obs = null, ntitle = null;
  function autoApply() {
    if (!document.body) return;
    if (I.lang === 'en') {
      if (ntitle == null) ntitle = document.title;
      document.title = (AUTO ? I.tr(ntitle) : I.trSafe(ntitle)) || ntitle;
      walk(document.body);
      if (!obs) {
        obs = new MutationObserver(ms => {
          for (const m of ms) {
            if (m.type === 'characterData') doText(m.target);
            else if (m.type === 'attributes') doAttrs(m.target);
            else m.addedNodes.forEach(walk);
          }
        });
        obs.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS.concat('value') });
      }
    } else {
      if (obs) { obs.disconnect(); obs = null; }
      if (ntitle != null) document.title = ntitle;
      restore(document.body);
    }
  }
  // Foutmelding van de server (die is Nederlands) in de gekozen taal.
  I.err = msg => (I.lang === 'en' && msg != null ? (I.tr(String(msg)) ?? String(msg)) : msg);
  let phrasesLoaded;
  const phrasesReady = I.ready = new Promise(r => { phrasesLoaded = r; });   // I18N.ready: the dictionary is loaded
  // Serverfouten ({"detail": "..."} bij een HTTP-fout) in het Engels, voor elke pagina (ook zonder I18N.err)
  const ofetch = window.fetch.bind(window);
  // No game PC set up yet (the server puts data-no-source on this script, see plugins/webfiles.py): what a page asks
  // the game PC when it opens is answered here, so there is one explanation (noSourceBar) and no failing requests.
  // tests/ui_pages.js opens every page without a source and fails when a request is missing in this list.
  const GAME_API = new RegExp('^/api/(' + ['addon/(modzip|backups)', 'backupall/list', 'branding/status', 'cars/refresh',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/light/[^/]+', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/effects/[^/]+', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/relief/sa', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+', 'gta/wet/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/night/[^/]+', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/explosions/sa', 'gta/hdtex/[^/]+/mod', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/people/sa', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/nature/sa', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/dlss/[^/]+', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/weather/[^/]+',
    'crashlog/status', 'fxsounds/list', 'fxvalues/list', 'gta/engine/[^/]+', 'gta/hdtex/[^/]+/mod', 'gta/soundpack/[^/]+/inventory', 'gta/viewdistance', 'gta/rain/[^/]+', 'gta/weather/[^/]+',
    'handling/surfaces', 'lights/(cars|backups)', 'livery/library', 'lucht/backups', 'map/info', 'mods/manifest-backups',
    'parts/wheels', 'quickstart/status', 'reshade/game/shots', 'settings/(file|backups)', 'sounds/state',
    'textures/(status|cars)', 'weergod/backups'].join('|') + ')$');
  const NO_SOURCE = 'Nog geen game-bron ingesteld: stel de gedeelde map op de game-pc in op de startpagina';   // as in plugins/fh6_cars.py
  I.noSource = !!(me && me.hasAttribute('data-no-source'));
  /* Every request of a page goes through here:
     - reading is tried again when the connection drops or the proxy has no answer, so following a job goes on;
     - the same text sent twice within half a second (double click) goes out once, both callers get the answer;
     - no connection, or an error page of the proxy, becomes a readable message in the chosen language. */
  const sending = new Map(), pause = ms => new Promise(ok => setTimeout(ok, ms));
  const NO_ANSWER = () => I.pick('Geen verbinding met ModLab. Controleer je netwerk en probeer opnieuw.',
    'No connection to ModLab. Check your network and try again.');
  async function reach(args, url) {
    const own = url.origin === location.origin, o = args[1] || {};
    const reads = own && !(args[0] instanceof Request) && /^(GET|HEAD)$/i.test(o.method || 'GET');
    for (let n = 0; ; n++) {
      const last = !reads || n === 2;
      try {
        const r = await ofetch(...args);
        const proxy = own && [502, 503, 504].includes(r.status) && (r.headers.get('content-type') || '').includes('html');
        if (!proxy) return r;
        if (last) return new Response(JSON.stringify({ detail: NO_ANSWER() }), { status: r.status, headers: { 'content-type': 'application/json', 'x-modlab-error': 'offline' } });
      } catch (e) {
        if (!own || e.name === 'AbortError' || (o.signal && o.signal.aborted)) throw e;
        if (last) throw Object.assign(new Error(NO_ANSWER()), { cause: e });
      }
      await pause(n ? 3000 : 1000);
    }
  }
  function once(args, url) {
    const o = args[1] || {}, method = (o.method || 'GET').toUpperCase();
    if (args[0] instanceof Request || method === 'GET' || method === 'HEAD' || o.signal || (o.body != null && typeof o.body !== 'string'))
      return reach(args, url);
    const key = method + ' ' + url.href + ' ' + (o.body || ''), now = Date.now(), first = sending.get(key);
    if (first && now - first.at < 500) return new Promise((ok, no) => first.also.push([ok, no]));
    const entry = { at: now, also: [] };
    sending.set(key, entry);
    const done = () => { if (sending.get(key) === entry) sending.delete(key); };
    return reach(args, url).then(r => { done(); entry.also.forEach(w => w[0](r.clone())); return r; },
      e => { done(); entry.also.forEach(w => w[1](e)); throw e; });
  }
  window.fetch = async (...args) => {
    const url = new URL(args[0] instanceof Request ? args[0].url : args[0], location.href);
    if (I.noSource && url.origin === location.origin && GAME_API.test(url.pathname)) {
      noSourceBar();
      return new Response(JSON.stringify({ detail: '–' }), { status: 400, headers: { 'content-type': 'application/json', 'x-modlab-error': 'no-source' } });
    }
    const r = await once(args, url);
    if (r.ok && url.pathname === '/api/source' && (args[1] || {}).method === 'POST') I.noSource = false;   // set up on this page
    if (r.status === 400 && r.headers.get('x-modlab-error') === 'no-source') noSourceBar();
    // session expired or signed out in another tab: back to the login page, then back here
    if (r.status === 401 && r.headers.get('x-modlab-error') === 'login' && location.pathname !== '/login.html')
      location.assign('/login.html?next=' + encodeURIComponent(location.pathname + location.search));
    if (I.noSource && r.ok && url.origin === location.origin && (r.headers.get('content-type') || '').includes('json')) {
      const text = await r.clone().text();   // the same explanation inside an answer: the bar tells it once
      if (!text.includes(NO_SOURCE)) return r;
      noSourceBar();
      const h = new Headers(r.headers); h.delete('content-length');
      return new Response(text.replaceAll(NO_SOURCE, '–'), { status: r.status, statusText: r.statusText, headers: h });
    }
    if (r.ok || I.lang !== 'en' || !(r.headers.get('content-type') || '').includes('json')) return r;
    try {
      await Promise.race([phrasesReady, new Promise(ok => setTimeout(ok, 3000))]);
      const j = await r.clone().json();
      if (!j || typeof j !== 'object') return r;
      let changed = false;
      for (const k of ['detail', 'error', 'message']) {
        if (typeof j[k] !== 'string') continue;
        const en = (typeof j[k + '_en'] === 'string' && j[k + '_en']) || I.tr(j[k]);
        if (en && en !== j[k]) { j[k] = en; changed = true; }
      }
      if (!changed) return r;
      const h = new Headers(r.headers); h.delete('content-length');
      return new Response(JSON.stringify(j), { status: r.status, statusText: r.statusText, headers: h });
    } catch (e) { return r; }
  };
  // Nog geen game-pc: één duidelijke balk met een link naar het instellen, i.p.v. losse foutjes per onderdeel.
  function noSourceBar() {
    if (location.pathname === '/' || location.pathname === '/index.html') return;   // daar staat het instelpaneel al
    const show = () => {
      if (!document.body || document.getElementById('i18nNoSrc')) return;
      const d = document.createElement('div');
      d.id = 'i18nNoSrc'; d.setAttribute('role', 'status'); d.setAttribute('data-no-i18n', '');
      d.style.cssText = 'background:var(--warnbg,#3a2a10);color:var(--warn-ink,#ffd58a);border:1px solid var(--warn-line,#6b4a14);border-radius:6px;padding:8px 12px;margin:44px 10px 8px;font-size:14px';
      const draw = () => {
        const en = I.lang === 'en';
        d.textContent = (en ? 'Set up your game PC first: ModLab cannot read the game files yet. ' : 'Stel eerst je game-pc in: ModLab kan de gamebestanden nog niet lezen. ');
        const a = document.createElement('a');
        a.href = '/?bron=1'; a.style.color = 'inherit'; a.style.fontWeight = '700';
        a.textContent = en ? 'Set up the shared folder →' : 'Gedeelde map instellen →';
        d.appendChild(a);
      };
      draw(); I.onchange(draw);
      const fl = document.querySelector('.i18n-float');
      document.body.insertBefore(d, fl ? fl.nextSibling : document.body.firstChild);
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', show); else show();
  }
  // the dictionary (335 kB) is only needed in English: loaded at the start or when the language is switched
  let phrasesAsked = false;
  function loadPhrases() {
    if (!PHRASES || phrasesAsked || I.lang !== 'en') return;
    phrasesAsked = true;
    const sc = document.createElement('script');
    sc.src = '/i18n-en.js' + (me && me.src ? new URL(me.src).search : '');  // same ?v= as this script
    sc.onerror = () => phrasesLoaded();
    sc.onload = () => {
      phrasesLoaded();
      if (document.readyState !== 'loading') autoApply();
      // pagina's met eigen teksten tekenen opnieuw, zodat al getoonde serverfouten ook vertaald worden
      if (!AUTO && I.lang === 'en') I.cbs.forEach(f => { try { f(I.lang); } catch (e) { console.error(e); } });
    };
    document.head.appendChild(sc);
  }
  loadPhrases();
  I.onchange(loadPhrases);
  // alle pagina's: data-auto vertaalt alles, de andere pagina's alleen tekst die er Nederlands uitziet (I18N.trSafe)
  for (const f of ['alert', 'confirm', 'prompt']) {
    const o = window[f].bind(window);
    window[f] = (msg, ...rest) => o(I.lang === 'en' && msg != null ? ((AUTO ? I.tr(String(msg)) : I.trSafe(String(msg))) ?? msg) : msg, ...rest);
  }
  I.onchange(autoApply);
  document.addEventListener('DOMContentLoaded', () => {
    if (AUTO) placeSwitcher();
    autoApply();
  });
  window.I18N = I;
  const st = document.createElement('style');
  st.textContent = '.i18n-sw{display:inline-flex;gap:2px}.i18n-sw button{padding:3px 8px;font-size:12px}.i18n-float{position:absolute;top:8px;right:10px;z-index:9999;background:var(--bar,rgba(20,20,24,.85));border-radius:6px;padding:3px;display:flex;flex-direction:row-reverse;align-items:center;gap:6px}.i18n-ver{font-size:11px;padding:0 3px;white-space:nowrap}.i18n-out{padding:3px 8px;font-size:12px}.i18n-sw button.on{background:var(--ac,#ff7a3c);color:var(--on-ac,#1a1010);border-color:var(--ac,#ff7a3c);font-weight:700}'
    // smal scherm (telefoon): brede tabellen scrollen binnen zichzelf, de pagina zelf niet (webronde 3 punt 10)
    + '@media (max-width:760px){.i18n-float{position:static;display:flex;justify-content:flex-end;flex-wrap:wrap;background:none}.i18n-ver{white-space:normal;overflow-wrap:anywhere;min-width:0;flex:0 1 auto}table{display:block;max-width:100%;overflow-x:auto}input,select,textarea,figure,img,canvas,video,iframe{max-width:100%}input,select,textarea{box-sizing:border-box}pre,code{white-space:pre-wrap;overflow-wrap:anywhere}figure{margin-left:0;margin-right:0}details,summary{overflow-wrap:anywhere}.row,.top,.toolbar{flex-wrap:wrap}'
    // iOS zooms in on every field below 16px; labels must not push a long select out of view; touch targets of 32px or more
    + 'input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]),select,textarea{font-size:16px!important}label{max-width:100%}'
    + '.i18n-float{gap:8px;padding:6px 0}.i18n-sw button,.i18n-out{min-height:34px;min-width:42px;font-size:14px}.top a:not([class]){display:inline-block;padding:6px 0}'
    // <table class="cards">: every row becomes a card with the column name in front of each value (labelCards below);
    // with "brief" only the first cell and the cells with class key or chg are shown
    + 'table.cards{overflow:visible}table.cards>:is(thead,tbody),table.cards>:is(thead,tbody)>tr{display:block}table.cards>thead th:not([onclick]){display:none}table.cards>thead th[onclick]{display:inline-block;position:static;border:0;padding:6px 10px 6px 0}'
    + 'table.cards>tbody>tr{border:1px solid var(--line,var(--ln,#393447));border-radius:10px;padding:8px 10px;margin:8px 0}table.cards>tbody>tr>*{display:block;width:auto!important;min-width:0!important;border:0;padding:4px 0;white-space:normal;overflow-wrap:anywhere;text-align:left}'
    + 'table.cards td[data-th]{position:relative;padding-left:8.5em;min-height:1.5em}table.cards td[data-th]::before{content:attr(data-th);position:absolute;left:0;top:4px;width:8em;color:var(--faint,#a9a2b6);font-size:12px;font-weight:400}'
    + 'table.cards>tbody>tr>td:empty{display:none}table.cards.brief>tbody>tr>td:not(:first-child):not(.key):not(.chg){display:none}table.cards td button{min-height:34px}}';
  document.head.appendChild(st);
  // cards on phones: copy the column names of <table class="cards"> to its cells, also for rows added or translated later
  function labelCards() {
    document.querySelectorAll('table.cards').forEach(t => {
      const heads = [...(t.tHead ? t.tHead.rows[0].cells : [])].map(h => h.textContent.trim());
      for (const b of t.tBodies) for (const r of b.rows) {
        for (const c of r.cells) {
          const h = c.colSpan === 1 && c.cellIndex > 0 && c.tagName === 'TD' ? heads[c.cellIndex] || '' : '';
          if (h !== (c.dataset.th || '')) { if (h) c.dataset.th = h; else delete c.dataset.th; }
        }
      }
    });
  }
  // Form fields without a name for screen readers get one: the label in front of them, the column name in a table, or
  // the text just before them in the same row. A field with a placeholder or title already has a name.
  const FIELDS = 'input:not([type=hidden]):not([type=button]):not([type=submit]),select,textarea';
  let fieldId = 0;
  const clean = t => t.replace(/\s+/g, ' ').replace(/[\s:]*[\d.,]*\s*$/, '').trim();   // without a trailing colon or value
  function nameFields() {
    document.querySelectorAll(FIELDS).forEach(e => {
      if ((e.hasAttribute('aria-label') && !e.dataset.autoname) || e.hasAttribute('aria-labelledby') || (e.labels && e.labels.length)) return;
      const prev = e.previousElementSibling;
      if (prev && prev.tagName === 'LABEL' && !prev.htmlFor && !prev.querySelector(FIELDS)) {
        if (!e.id) e.id = 'field-' + (++fieldId);
        prev.htmlFor = e.id;
        return;
      }
      if (e.placeholder || e.title) return;
      const td = e.closest('td'), head = td && td.closest('table').tHead;
      let name = head && head.rows[0].cells[td.cellIndex] ? clean(head.rows[0].cells[td.cellIndex].textContent) : '';
      for (let x = e, up = 0; !name && x && up < 3; x = x.parentElement, up++) {
        for (let p = x.previousSibling; p && !name; p = p.previousSibling) {
          if (p.nodeType === 1 && (p.matches(FIELDS) || p.querySelector(FIELDS))) break;   // that text belongs to the other field
          if (p.nodeType === 3 || (p.nodeType === 1 && p.childElementCount < 3 && !p.matches('script,style,button') && !p.querySelector('button')))
            name = clean(p.textContent);
          if (name.length > 60) name = '';   // an explanation, not a name
        }
      }
      if (!name && e.tagName === 'SELECT' && e.options[0]) name = clean(e.options[0].text);   // 'all packs'
      if (name && name !== e.getAttribute('aria-label')) { e.dataset.autoname = '1'; e.setAttribute('aria-label', name); }
    });
  }
  // What reacts to a click also works with the keyboard (Tab, then Enter or space), and so does a log that scrolls.
  const CLICKS = ':is(div,tr,th,span)[onclick]';
  function reachable() {
    document.querySelectorAll(CLICKS + ':not([tabindex])').forEach(e => {
      e.tabIndex = 0;
      if (/^(DIV|SPAN)$/.test(e.tagName) && !e.hasAttribute('role') && !e.querySelector('a,button,input,select,textarea,[tabindex]')) e.setAttribute('role', 'button');
    });
    document.querySelectorAll('pre:not([tabindex])').forEach(e => { if (e.scrollHeight > e.clientHeight + 1 && getComputedStyle(e).overflowY !== 'visible') e.tabIndex = 0; });
  }
  document.addEventListener('keydown', ev => {
    if ((ev.key !== 'Enter' && ev.key !== ' ') || ev.repeat || !ev.target.matches || !ev.target.matches(CLICKS)) return;
    ev.preventDefault(); ev.target.click();
  });
  document.addEventListener('DOMContentLoaded', () => {
    let due = 0;
    const plan = () => { due = due || requestAnimationFrame(() => { due = 0; labelCards(); nameFields(); reachable(); }); };
    new MutationObserver(plan).observe(document.body, { subtree: true, childList: true, characterData: true });
    plan();
  });
  // webcheck 8: de NL/EN-knop staat op elke pagina op dezelfde plek (rechtsboven in de hoek van de pagina)
  function placeSwitcher() {
    if (document.querySelector('.i18n-float')) return;
    const own = document.getElementById('langsw') || document.querySelector('.i18n-sw');
    const d = document.createElement('div');
    d.className = 'i18n-float';
    if (own) d.appendChild(own); else d.innerHTML = I.switcher();
    // webcheck 9: versie/commit naast de taalknop
    const v = document.createElement('small');
    v.className = 'i18n-ver'; v.setAttribute('data-no-i18n', '');
    d.appendChild(v);
    const showVer = () => {
      const ver = I._ver;
      v.textContent = ver === undefined ? '' : ver ? 'v ' + ver : (I.lang === 'en' ? 'version unknown' : 'versie onbekend');
      v.title = I.lang === 'en' ? 'ModLab version (commit)' : 'ModLab-versie (commit)';
    };
    fetch('/api/version').then(r => r.json()).then(j => { I._ver = j.version || null; showVer(); }).catch(() => {});
    I.onchange(showVer);
    // built-in login: 'Sign out' next to the language switch (not shown with MODLAB_AUTH=off)
    fetch('/api/auth/status').then(r => r.json()).then(j => {
      if (!j.enabled || !j.user) return;
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'i18n-out'; b.setAttribute('data-no-i18n', '');
      const label = () => { b.textContent = I.lang === 'en' ? 'Sign out' : 'Afmelden'; b.title = j.user; };
      label(); I.onchange(label);
      b.onclick = () => fetch('/api/auth/logout', {method: 'POST'}).finally(() => location.assign('/login.html'));
      d.appendChild(b);
    }).catch(() => {});
    if (window.ModLabTheme) { d.appendChild(ModLabTheme.button()); ModLabTheme.logo(); }
    document.body.insertBefore(d, document.body.firstChild);
    I.apply();
  }
  I.placeSwitcher = placeSwitcher;
  // Experimental-label (14-12): plugins die nog niet stabiel zijn. Eén lijst voor de kaarten én de pagina zelf.
  I.EXPERIMENTAL = ['/fh6-autoaudio.html', '/fh6-audiosim.html', '/fh6-addon.html', '/fh6-parts.html', '/fh6-radio.html',
    '/fh6-lights.html', '/fh6-weergod.html', '/fh6-fxsounds.html', '/fh6-fxvalues.html', '/fh6-branding.html',
    '/fh6-tirefx.html', '/fh6-quickstart.html', '/fh6-hud.html', '/fh6-map.html', '/fh6-lucht.html',
    '/fh6-telemetry.html', '/ai.html', '/gamepc.html'];
  function markExperimental() {
    const lbl = () => I.lang === 'en' ? 'Experimental' : 'Experimenteel';
    const tip = () => I.lang === 'en'
      ? 'Early stage: this plugin is still experimental. Make a backup of your mods and saves first (FH6 Backup all).'
      : 'Vroeg stadium: deze plugin is nog experimenteel. Maak eerst een back-up van je mods en saves (FH6 Back-up alles).';
    const st2 = document.createElement('style');
    st2.textContent = '.exp-badge{font-size:.68rem;background:#7c4dff;color:#fff;border-radius:9px;padding:1px 7px;margin-left:6px;vertical-align:middle;font-weight:700}.exp-banner{background:rgba(124,77,255,.15);border:1px solid #7c4dff;border-radius:6px;padding:.5rem .8rem;margin:.4rem 0 1rem;font-size:.9rem}';
    document.head.appendChild(st2);
    const paint = () => {
      document.querySelectorAll('.exp-badge').forEach(e => { e.textContent = lbl(); e.title = tip(); });
      const b = document.querySelector('.exp-banner');
      if (b) b.innerHTML = '🧪 <b>' + lbl() + '</b> — ' + tip().replace(/^[^:]*: /, '');
    };
    document.querySelectorAll('a[href]').forEach(a => {
      const h = a.getAttribute('href');
      if (I.EXPERIMENTAL.includes(h) && a.querySelector('h3') && !a.querySelector('.exp-badge')) {
        const sp = document.createElement('span'); sp.className = 'exp-badge'; sp.setAttribute('data-no-i18n', '');
        a.querySelector('h3').appendChild(sp);
      }
    });
    if (I.EXPERIMENTAL.includes(location.pathname) && !document.querySelector('.exp-banner')) {
      const d = document.createElement('div'); d.className = 'exp-banner'; d.setAttribute('data-no-i18n', '');
      const h = document.querySelector('h1');
      const anchor = h ? (h.closest('.top') || h) : null;
      if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(d, anchor.nextSibling);
      else document.body.insertBefore(d, document.body.firstChild);
    }
    paint();
    I.onchange(paint);
  }
  I.markExperimental = markExperimental;
  document.addEventListener('DOMContentLoaded', () => { placeSwitcher(); I.apply(); markExperimental(); });
  // Crashlog (Beheer): JavaScript-fouten van deze pagina naar de server (hoogstens 10 per pagina; de server maskeert
  // geheimen en bewaart geen querystring). Uit te zetten op de Beheer-pagina.
  let sent = 0;
  const canListen = typeof window !== 'undefined' && typeof window.addEventListener === 'function';
  const report = (message, source, line, column, stack) => {
    if (sent >= 10 || !message) return;
    sent++;
    try {
      fetch('/api/crashlog/client', {method: 'POST', keepalive: true, headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({message: String(message).slice(0, 2000), page: location.pathname,
          source: String(source || '').split('?')[0], line, column, stack: String(stack || '').slice(0, 6000)})}).catch(() => {});
    } catch (e) { /* melden mag nooit zelf een fout geven */ }
  };
  if (canListen) window.addEventListener('error', ev => { if (ev && ev.message) report(ev.message, ev.filename, ev.lineno, ev.colno, ev.error && ev.error.stack); });
  if (canListen) window.addEventListener('unhandledrejection', ev => {
    const r = ev && ev.reason;
    // alleen echte programmeerfouten: een gewone Error met de melding van de server (409, 404 ...) is verwacht en
    // een 500 staat al in het serverlog
    if (!r || !['TypeError', 'ReferenceError', 'SyntaxError', 'RangeError'].includes(r.name)) return;
    if (/Failed to fetch|NetworkError|Load failed/i.test(r.message || '')) return;   // server even weg (bv. update)
    report(r && r.message ? 'Unhandled promise: ' + r.message : 'Unhandled promise: ' + String(r), '', null, null, r && r.stack);
  });
})();
