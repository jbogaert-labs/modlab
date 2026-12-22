// Contrast of every page in the light and dark theme. Run via: python tests/test_ui_theme.py (expects MODLAB_URL).
// Looks at all text on the page, also parts that are still hidden, and at every style rule that sets both a text colour
// and a background (labels and messages that only appear with data).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const BASE = process.env.MODLAB_URL, THEMES = (process.env.THEMES || 'light').split(','), PHOTO = process.env.PHOTO === '1';
let bad = 0, texts = 0;
const report = (ok, name, extra = '') => { console.log((ok ? 'OK   ' : 'FAIL ') + name + (ok ? '' : '  (' + extra + ')')); if (!ok) bad++; };

const audit = ({ photo }) => {
  const cv = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const parse = c => { cv.clearRect(0, 0, 1, 1); cv.fillStyle = '#000'; cv.fillStyle = c; cv.fillRect(0, 0, 1, 1); const d = cv.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const lum = c => { const [r, g, b] = c.map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
  const page = parse(getComputedStyle(document.documentElement).getPropertyValue('--bg') || '#000');
  const bases = photo ? [[0, 0, 0, 1], [255, 255, 255, 1]].map(p => over([page[0], page[1], page[2], .9], p)) : [page];
  // the background under an element: null when a picture or gradient is involved
  const under = (e, base) => {
    const layers = [];
    for (let x = e; x; x = x.parentElement) {
      const s = getComputedStyle(x);
      if (s.backgroundImage !== 'none') return null;
      const c = parse(s.backgroundColor);
      if (c[3]) layers.push(c);
      if (c[3] > .99) break;
    }
    return layers.reverse().reduce((b, l) => over(l, b), base);
  };
  const low = [], seen = new Set();
  let n = 0;
  const test = (e, what) => {
    const fg = parse(getComputedStyle(e).color);
    for (const b of bases) {
      const u = under(e, b);
      if (!u) return;
      const r = ratio(over(fg, u), u);
      if (r < 4.495) { const t = `${what} ${r.toFixed(2)} ${getComputedStyle(e).color} on ${u.slice(0, 3).map(Math.round)}`; if (!seen.has(t)) { seen.add(t); low.push(t); } return; }
    }
  };
  for (const e of document.body.querySelectorAll('*')) {
    if (e.closest('script,style,svg,:disabled,canvas,.sr') || ![...e.childNodes].some(c => c.nodeType === 3 && c.textContent.trim())) continue;
    n++; test(e, e.tagName.toLowerCase() + (e.id ? '#' + e.id : e.className ? '.' + e.className : ''));
  }
  const probe = document.body.appendChild(document.createElement('div'));
  const walk = rules => { for (const r of rules) {
    if (r.cssRules && r.cssRules.length) walk(r.cssRules);
    if (!r.style || !r.style.color || !(r.style.background || r.style.backgroundColor) || /::|:disabled/.test(r.selectorText) || /var\(--c\)/.test(r.cssText)) continue;
    n++; probe.style.cssText = `color:${r.style.color};background:${r.style.background || r.style.backgroundColor}`; test(probe, r.selectorText);
  } };
  for (const s of document.styleSheets) walk(s.cssRules);
  probe.remove();
  return { low, n };
};

(async () => {
  const browser = await chromium.launch();
  const queue = fs.readdirSync(path.join(__dirname, '..', 'ui')).filter(f => f.endsWith('.html') && f !== 'fh6-dash.html');   // the dashboard is black in every theme
  const work = async () => {
    for (let f; (f = queue.shift());) {
      for (const theme of THEMES) {
        const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
        await ctx.addInitScript(t => { localStorage.setItem('modlab-lang', 'nl'); localStorage.setItem('modlab-theme', t); }, theme);
        const page = await ctx.newPage();
        await page.goto(BASE + '/' + f);
        await page.waitForTimeout(700);
        const r = await page.evaluate(audit, { photo: PHOTO });
        texts += r.n;
        report(!r.low.length, `${f} ${theme}: text is readable (4.5:1)`, r.low.slice(0, 8).join(' | '));
        await ctx.close();
      }
    }
  };
  await Promise.all([1, 2, 3, 4].map(work));
  report(texts > 1000, `measured ${texts} texts`, 'too few: does the page still load?');
  await browser.close();
  process.exit(bad ? 1 : 0);
})();
