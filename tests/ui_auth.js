// UI test: first-account setup, sign out and sign in through the login page. Run via: python tests/test_ui_auth.py
const { chromium } = require('playwright');
const crypto = require('crypto');
const BASE = process.env.MODLAB_URL, CODE = process.env.SETUP_CODE;
const fails = [];
const check = (name, ok, extra = '') => { console.log((ok ? 'OK   ' : 'FOUT ') + name + (!ok && extra ? '  (' + extra + ')' : '')); if (!ok) fails.push(name); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
function b32(s) { const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'; let bits = ''; for (const c of s.replace(/[\s=]/g, '').toUpperCase()) bits += A.indexOf(c).toString(2).padStart(5, '0');
  const out = []; for (let i = 0; i + 8 <= bits.length; i += 8) out.push(parseInt(bits.slice(i, i + 8), 2)); return Buffer.from(out); }
function totp(secret, off = 0) { const step = Math.floor(Date.now() / 30000) + off, buf = Buffer.alloc(8); buf.writeBigUInt64BE(BigInt(step));
  const h = crypto.createHmac('sha1', b32(secret)).update(buf).digest(), o = h[h.length - 1] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0'); }

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 900 }, locale: 'nl-NL' });
  await ctx.addInitScript(() => { if (!sessionStorage.getItem('t')) { sessionStorage.setItem('t', '1'); localStorage.setItem('modlab-lang', 'nl'); } });
  const page = await ctx.newPage();
  const errors = []; page.on('pageerror', e => errors.push(e.message));

  await page.goto(BASE + '/gta-menu.html?x=1'); await sleep(800);
  check('page without session goes to the login page', page.url().includes('/login.html?next=%2Fgta-menu.html%3Fx%3D1'), page.url());
  check('first visit shows the setup form', await page.isVisible('#fSetup1'));
  await page.fill('#sCode', 'wrong-code'); await page.click('#fSetup1 button'); await sleep(500);
  check('wrong setup code: message', (await page.textContent('#msg')).includes('Instelcode klopt niet'), await page.textContent('#msg'));
  await page.fill('#sCode', CODE); await page.fill('#sUser', 'jonas'); await page.click('#fSetup1 button'); await sleep(800);
  check('step 2: QR code shown', await page.isVisible('#qr svg'));
  const secret = (await page.textContent('#secret')).replace(/\s/g, '');
  check('step 2: key for manual entry shown', secret.length >= 32, secret);
  await page.fill('#sPw', 'a long pass phrase 1'); await page.fill('#sPw2', 'a long pass phrase 2'); await page.fill('#sTotp', '000000'); await page.click('#fSetup2 button'); await sleep(300);
  check('different passwords: message', (await page.textContent('#msg')).includes('niet gelijk'), await page.textContent('#msg'));
  await page.fill('#sPw2', 'a long pass phrase 1'); await page.fill('#sTotp', totp(secret)); await page.click('#fSetup2 button');
  await page.waitForURL('**/gta-menu.html?x=1', { timeout: 5000 }).catch(() => {});
  check('account made: back on the page asked for', page.url().endsWith('/gta-menu.html?x=1'), page.url());
  await sleep(800);
  const out = page.locator('.i18n-out');
  check('"Afmelden" button next to the language switch', await out.isVisible() && (await out.textContent()) === 'Afmelden', await out.count() + ' ' + (await out.count() ? await out.textContent() : ''));
  await out.click(); await page.waitForURL('**/login.html', { timeout: 5000 }).catch(() => {}); await sleep(500);
  check('sign out: back to the login form', await page.isVisible('#fLogin'));
  await page.goto(BASE + '/login.html?next=//evil.example/x'); await sleep(500);
  await page.fill('#lUser', 'jonas'); await page.fill('#lPw', 'a long pass phrase 1'); await page.fill('#lCode', totp(secret, 1));
  await page.click('#fLogin button'); await sleep(1200);
  check('sign in works and an outside "next" is ignored (no open redirect)', page.url() === BASE + '/', page.url());
  await page.goto(BASE + '/login.html'); await sleep(800);
  check('login page while signed in goes on to ModLab', page.url() === BASE + '/', page.url());
  // English
  await ctx.clearCookies(); await page.goto(BASE + '/login.html'); await sleep(500);
  await page.click('.i18n-sw button:has-text("EN")'); await sleep(400);
  check('login page in English', (await page.textContent('#fLogin button')) === 'Sign in', await page.textContent('#fLogin button'));
  await page.fill('#lUser', 'jonas'); await page.fill('#lPw', 'nope nope nope'); await page.fill('#lCode', '000000'); await page.click('#fLogin button');
  await page.waitForFunction(() => document.querySelector('#msg').textContent.includes('wrong'), null, {timeout: 8000}).catch(() => {});   // failed logins are slowed down on purpose
  check('error message in English', (await page.textContent('#msg')).includes('User name, password or code is wrong'), await page.textContent('#msg'));
  check('no script errors', errors.length === 0, errors.join(' | '));
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FOUT(EN)` : '\nALLE UI-TESTS GESLAAGD');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
