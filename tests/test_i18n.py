"""Tweetaligheid NL/EN: python tests/test_i18n.py

1. plugins/i18n_server.py vertaalt zoals ui/i18n.js (sjablonen met {}, getallen als '#', delen, regels, logregels).
2. Elke Nederlandse tekst in app.py, plugins/ (ook plugins/fh6audio/), vendor/fh6synth/ en audiocore/ die bij de gebruiker kan komen, heeft een Engelse
   vertaling: via ui/i18n-en.js, of omdat de code zelf al een Engelse tegenhanger heeft (nl/en-paren). Wat bewust
   Nederlands mag blijven (zoekwoorden voor de AI, regex, bestandsnamen) staat in tests/i18n_allow.json.
3. Als node er is: de Python-vertaler geeft exact hetzelfde als I18N.tr in de browser.

Nieuwe tekst toegevoegd en deze test faalt? Zet de zin (met {} voor wat ingevuld wordt) in ui/i18n-en.js.
"""
import ast
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plugins import i18n_server as T  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FOUT ") + name + (f"  ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ------------------------------------------------------------------ 1. vertaler
for nl, en in [
    ("geen geldige zip", "not a valid zip"),
    ("Geen geldige zip.", "Not a valid zip."),
    ("zip is groter dan 50 MB", "zip is larger than 50 MB"),
    ("Lexus_Exh: Exh_Acc.txt heeft geen bruikbare Granular-regel (sweep + .dat)",
     "Lexus_Exh: Exh_Acc.txt has no usable Granular line (sweep + .dat)"),
    ("Wielen blokkeren bij remmen (voor)", "Wheels lock up when braking (front)"),
    ("Bandenspanning achter", "Tyre pressure rear"),
    ("12:01:02  [Exh] ! extra Acc-stuk x overgeslagen: geen geldige zip",
     "12:01:02  [Exh] ! extra Acc piece x skipped: not a valid zip"),
    ("--- Exh: klaar na 12.5 s ---", "--- Exh: done after 12.5 s ---"),
    ("Naam: X\nCilinders: 6", "Name: X\nCylinders: 6"),
    ("6 cilinders (uit Lexus V10)", "6 cylinders (from Lexus V10)"),
]:
    got = T.tr(nl, "en")
    check(f"tr: {nl[:50]}", got == en, repr(got))
# {}{}{} direct na elkaar mag de regex niet laten ontsporen (was minuten voor één zin)
_t0 = time.time()
_got = T.tr("Gebouwd voor Lexus V10 uit 'Lexus V10'. " + "Een zin. " * 12 + "Installeren: FH6 Audio → Installeren "
            "(met back-up, game dicht).", "en")
check("tr: sjabloon met {}{}{} is snel", time.time() - _t0 < 2 and _got.startswith("Built for Lexus V10"), _got[:60])
check("tr: nl blijft nl", T.tr("geen geldige zip", "nl") == "geen geldige zip")
check("tr: onbekend blijft staan", T.tr("Lexus V10", "en") == "Lexus V10")
check("lang_of: expliciet", T.lang_of(None, "nl") == "nl" and T.lang_of(None, "en") == "en")
check("lang_of: standaard Engels zoals de UI", T.lang_of(None) == "en")

# ------------------------------------------------------------------ 2. dekking van servertekst
KEYS = []
for line in T.DICT.read_text(encoding="utf-8").splitlines():
    m = T.ENTRY.match(line)
    if m:
        KEYS.append((json.loads(m.group(1)), json.loads(m.group(2))))
WORD = re.compile(r"[A-Za-zÀ-ÿ]{2,}")
nl_w, en_w = set(), set()
for k, v in KEYS:
    nl_w |= {w.lower() for w in WORD.findall(k)}
    en_w |= {w.lower() for w in WORD.findall(v)}
VOCAB = {w for w in nl_w - en_w if len(w) >= 4}
NLW = re.compile(r"(^|[^A-Za-zÀ-ÿ.])(de|het|een|niet|geen|voor|naar|wordt|worden|zijn|bij|uit|nog|ook|eerst|alleen|"
                 r"bestand|bestanden|gevonden|ongeldige?|onbekende?|mislukt|bezig|kies|staat|heeft|eigen|moet|deze|"
                 r"dit|dat|wat|welke|hier|daar|zonder|tussen|tegen|klik|zet|vink|kan|wel|maar|als|van|met|op|en|er|"
                 r"je|ontbreekt|kon|klaar|fout|werd|zal|dan|waar|om|tot|naast|binnen|onder|na|mag)(?=$|[^A-Za-zÀ-ÿ])",
                 re.I)
ENW = re.compile(r"(^|[^A-Za-z])(the|is|not|and|of|to|with|for|from|no|found|file|missing|this|that|be|are|was|or|"
                 r"in|on|at|it|than|how|you|your)(?=$|[^A-Za-z])", re.I)


def dutch(s):
    return bool(NLW.search(s)) or any(w.lower() in VOCAB for w in WORD.findall(s))


def nl_score(s):
    return len(NLW.findall(s)) + sum(1 for w in WORD.findall(s) if w.lower() in VOCAB)


def english(s):
    return bool(re.search(r"[A-Za-z]{2}", s)) and not dutch(s) and (ENW.search(s) or " " in s.strip())


def text(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = text(n.left), text(n.right)
        if a is not None or b is not None:
            return (a if a is not None else "{}") + (b if b is not None else "{}")
    return None


# geen gebruikerstekst: regex, sjablonen voor game-bestanden, paden, AI-prompts, CLI-hulp
NOT_UI = re.compile(r"\\[bdsw(]|\(\?|<!--|<[A-Za-z]|^/|^\w+\.(py|json|xml|txt|zip|wav|csv|ini)$|%[YmdHMS]|"
                    r"Answer ONLY|JSON:|^Terms:|^[\w.-]+$")
ALLOW = set()
allow_f = ROOT / "tests" / "i18n_allow.json"
if allow_f.is_file():
    for _k, _v in json.loads(allow_f.read_text(encoding="utf-8")).items():
        if isinstance(_v, list):
            ALLOW |= {x.strip() for x in _v}

files = [ROOT / "app.py", *sorted((ROOT / "plugins").rglob("*.py")), *sorted((ROOT / "vendor" / "fh6synth").glob("*.py")),
         *sorted((ROOT / "audiocore").glob("*.py"))]
missing = []
for f in files:
    tree = ast.parse(f.read_text(encoding="utf-8"))
    par = {id(c): n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    skip = set()
    for n in ast.walk(tree):
        # docstrings en argparse-hulp zijn geen gebruikerstekst
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body \
                and isinstance(n.body[0], ast.Expr):
            skip.add(id(n.body[0].value))
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("add_argument", "add_parser", "ArgumentParser"):
            for c in ast.walk(n):
                skip.add(id(c))
        if isinstance(n, ast.Compare) or isinstance(n, ast.Subscript):
            for c in ast.walk(n):
                skip.add(id(c))
        if isinstance(n, ast.Dict):
            for k in n.keys:
                if k is not None:
                    skip.add(id(k))
    seen = set()
    for n in ast.walk(tree):
        if id(n) in seen or id(n) in skip:
            continue
        s = text(n)
        if s is None:
            continue
        p = par.get(id(n))
        if isinstance(p, (ast.BinOp, ast.JoinedStr, ast.FormattedValue)) and (
                isinstance(p, ast.FormattedValue) or text(p) is not None):
            continue
        for c in ast.walk(n):
            seen.add(id(c))
        if NOT_UI.search(s.strip()) or not dutch(s) or nl_score(s) <= len(ENW.findall(s)) or \
                (s.count("|") >= 2 and " " not in s.strip()):   # trefwoordenlijst voor een regex
            continue
        # nl/en-paar in dezelfde aanroep, tuple, lijst of dict
        paired = False
        if isinstance(p, (ast.Call, ast.Tuple, ast.List, ast.IfExp, ast.BoolOp)):
            for k in ast.iter_child_nodes(p):
                t = text(k)
                if k is not n and t and english(t):
                    paired = True
            if isinstance(p, ast.Call) and getattr(p.func, "id", "") in ("L", "pick", "P") or \
                    isinstance(p, ast.Call) and getattr(p.func, "attr", "") == "pick":
                paired = True
        if isinstance(p, ast.Dict):
            for k, v in zip(p.keys, p.values):
                if v is n and isinstance(k, ast.Constant) and isinstance(k.value, str):
                    other = k.value[:-2] + "en" if k.value.endswith("nl") else k.value + "_en"
                    if any(isinstance(kk, ast.Constant) and kk.value == other for kk in p.keys):
                        paired = True
        if isinstance(p, ast.Assign) and any(isinstance(t, ast.Name) and t.id.endswith("_nl") for t in p.targets):
            paired = True
        if isinstance(p, ast.Tuple):
            gp = par.get(id(p))
            if isinstance(gp, ast.Assign) and any(isinstance(t, ast.Tuple) and any(
                    isinstance(e, ast.Name) and e.id.endswith("_en") for e in t.elts) for t in gp.targets):
                paired = True
        if "|" in s and len(s.split("|")) == 2 and not dutch(s.split("|")[1]):   # 'Laag|Low' (I18N.split)
            paired = True
        if paired or s.strip() in ALLOW or any(a.endswith("…") and s.startswith(a[:-1]) for a in ALLOW):
            continue
        sample = s.replace("{}", "Q7x")
        out = T.tr(sample, "en")
        if dutch(out.replace("Q7x", "")):
            missing.append(f"{f.relative_to(ROOT)}:{n.lineno}: {s.strip()[:110]!r}")
check(f"servertekst heeft een Engelse vertaling ({len(files)} bestanden)", not missing,
      f"{len(missing)} zonder vertaling, bv.\n  " + "\n  ".join(missing[:40]))

# ------------------------------------------------------------------ 3. zelfde resultaat als ui/i18n.js
if shutil.which("node"):
    sample = [k.replace("{}", "Lexus V10") for k, _ in KEYS[::7]] + [
        "12:01:02  [Exh] ! extra Acc-stuk x overgeslagen: geen geldige zip", "Naam: X\nCilinders: 6",
        "Lexus: opname 3 bestaat niet in de sessie", "6 cilinders (uit Lexus V10)", "Bandenspanning achter",
        "fout: geen geldige zip; zip is groter dan 5 MB"]
    js = r"""
const fs=require('fs'),vm=require('vm');const noop=()=>{};const el=()=>({setAttribute:noop,appendChild:noop,hasAttribute:()=>false,style:{}});
const st={'modlab-lang':'en'};const c={console,URLSearchParams,Promise,setTimeout,Map,Set,WeakMap,RegExp,Object,JSON,String,Headers:class{},Response:class{},
location:{search:'',pathname:'/'},localStorage:{getItem:k=>st[k]??null,setItem:(k,v)=>{st[k]=v},removeItem:k=>{delete st[k]}},
document:{currentScript:{hasAttribute:a=>a==='data-auto'},readyState:'loading',createElement:el,head:{appendChild:noop},addEventListener:noop,querySelectorAll:()=>[],documentElement:{}},
fetch:async()=>({}),alert:noop,confirm:noop,prompt:noop};c.window=c;vm.createContext(c);
for(const f of ['ui/i18n.js','ui/i18n-en.js'])vm.runInContext(fs.readFileSync(process.argv[1]+'/'+f,'utf8'),c);
const it=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify(it.map(s=>c.I18N.tr(s))));"""
    r = subprocess.run(["node", "-e", js, str(ROOT)], input=json.dumps(sample), capture_output=True, text=True)
    if r.returncode:
        check("node: i18n.js laadt", False, r.stderr[-300:])
    else:
        diff = [(s, j, T._tr(s)) for s, j in zip(sample, json.loads(r.stdout)) if j != T._tr(s)]
        check(f"Python-vertaler = I18N.tr in de browser ({len(sample)} teksten)", not diff, repr(diff[:3]))
else:
    print("OVERGESLAGEN: node niet gevonden (vergelijking met ui/i18n.js)")

print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
