"""Vertaling NL -> EN aan de serverkant, met hetzelfde woordenboek als de webpagina's (ui/i18n-en.js).

Voor tekst die de server zelf in een bestand zet (CSV, afdrukpagina, LEESMIJ in een zip): daar draait geen
i18n.js, dus vertalen we hier. De regels zijn dezelfde als I18N.tr in ui/i18n.js: getallen tellen als '#',
sleutels met {} zijn sjablonen, lange meldingen worden per deel vertaald en losse zinnen ook binnen langere tekst.

    from plugins import i18n_server as T
    T.tr("geen geldige zip", "en")   -> "not a valid zip"
    T.lang_of(request)               -> "en" of "nl" (query ?lang=, anders cookie/Accept-Language)
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DICT = Path(__file__).resolve().parents[1] / "ui" / "i18n-en.js"
if not DICT.is_file():  # in de Docker-image staat ui/ naast plugins/ in /app
    DICT = Path("/app/ui/i18n-en.js")

NUM = re.compile(r"\d+(?:[.,]\d+)?")
L = "A-Za-zÀ-ÿ"
PARTS = re.compile(rf"^([^{L}0-9]*)([\s\S]*?)([\s:.…!?,;·—–\-)\]]*)$")
LOGPRE = re.compile(r"^\s*(?:\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?\s+)?(?:\[[^\]\n]{1,40}\]\s*)*(?:!\s+|-{2,}\s+|={2,}\s+)?")
SEG = re.compile(r"(: |; | — | · | \| |\. (?=[A-ZÀ-Ý]))")
EN_WORDS = {"analyse", "auto", "curve", "gas", "map", "moment", "past", "in-game", "rem", "vast", "idle"}
ENTRY = re.compile(r'^\s*("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")\s*,?\s*$')


class _Dict:
    def __init__(self, path: Path):
        self.ph, self.phl, self.tpl, frags = {}, {}, [], []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in lines:
            m = ENTRY.match(line)
            if not m:
                continue
            k, v = json.loads(m.group(1)), json.loads(m.group(2))
            if "{}" in k:
                # {}{} direct na elkaar wordt één groep (anders loopt de regex exponentieel uit)
                parts, runs, rx = re.split(r"((?:\{\})+)", k), [], "^"
                for i, p in enumerate(parts):
                    if i % 2:
                        runs.append(len(p) // 2)
                        rx += "([\\s\\S]+?)"
                    else:
                        rx += re.escape(p)
                lits = [x.strip() for x in k.lower().split("{}") if x.strip()]
                self.tpl.append((k, re.compile(rx + "$", re.I), v, runs, lits))
                continue
            self.ph[k] = v
            self.phl[k.lower()] = v
            if re.search(r"\s", k.strip()):
                frags.append(k)
        self.tpl.sort(key=lambda t: -len(t[0].replace("{}", "")))
        frags.sort(key=len, reverse=True)
        self.frag = (re.compile(rf"(?<![\w{L}])(" + "|".join(re.escape(f) for f in frags) + rf")(?![\w{L}])")
                     if frags else None)


@lru_cache(maxsize=1)
def _d() -> _Dict:
    return _Dict(DICT)


def _case(src: str, t: str) -> str:
    if not t:
        return t
    return (t[0].upper() if src[:1] != src[:1].lower() else t[0].lower()) + t[1:]


def _look(core: str):
    d = _d()
    if core in d.ph:
        return d.ph[core]
    v = d.phl.get(core.lower())
    return None if v is None else _case(core, v)


def _cap(c: str) -> str:
    if not re.search(rf"[{L}]{{2}}", c):
        return c
    if re.search(r"\s", c.strip()):
        return _tr(c) or c
    w = re.match(rf"^([^{L}]*)([{L}'-]+)([^{L}]*)$", c)
    if not w or w.group(2).lower() in EN_WORDS:
        return c
    t = _look(w.group(2))
    return c if t is None else w.group(1) + t + w.group(3)


def _core(core: str):
    t = _look(core)
    if t is not None:
        return t
    lc = core.lower()
    for k, rx, v, runs, lits in _d().tpl:
        if not all(x in lc for x in lits):
            continue
        m = rx.match(core)
        if not m:
            continue
        caps = []
        for c, n in zip(m.groups(), runs):
            caps += [_cap(c)] + [""] * (n - 1)
        it = iter(caps)
        t = re.sub(r"\{(\d*)\}", lambda x: (caps[int(x.group(1))] if x.group(1) else next(it, "")), v)
        return t if k.startswith("{}") else _case(core, t)
    return None


def _segments(core: str):
    parts = SEG.split(core)
    if len(parts) < 3:
        return None
    hit, out = False, []
    for i, p in enumerate(parts):
        m = PARTS.match(p) if i % 2 == 0 else None
        if not m or not re.search(rf"[{L}]{{2}}", m.group(2)):
            out.append(p)
            continue
        t = _core(m.group(2))
        if t is None:
            t = _segments(m.group(2))
        if t is None:
            out.append(p)
        else:
            hit = True
            out.append(m.group(1) + t + m.group(3))
    return "".join(out) if hit else None


@lru_cache(maxsize=4096)
def _tr(text: str):
    if "\n" in text.strip():
        parts = [(_tr(x) or x) for x in text.split("\n")]
        j = "\n".join(parts)
        return j if j != text else None
    lp = LOGPRE.match(text)
    if lp and lp.group(0).strip() and len(lp.group(0)) < len(text):
        r = _tr(text[len(lp.group(0)):])
        return None if r is None else lp.group(0) + r
    m = PARTS.match(text)
    if not m or not re.search(rf"[{L}]{{2}}", m.group(2)):
        return None
    pre, body, post = m.groups()
    nums = []

    def keep(x):
        nums.append(x.group(0))
        return "#"
    core = NUM.sub(keep, re.sub(r"\s+", " ", body))
    t = _core(core)
    cl = re.match(r"^[\s.…]*[)\]]+", post)
    if t is None and cl:
        t = _core(core + cl.group(0).strip())
        if t is not None:
            post = post[len(cl.group(0)):]
    if t is None:
        t = _segments(core)
    if t is None and _d().frag:
        fc = core + (cl.group(0).strip() if cl else "")
        hit = []
        t = _d().frag.sub(lambda x: (hit.append(1), _d().ph[x.group(1)])[1], fc)
        if not hit:
            t = None
        elif cl:
            post = post[len(cl.group(0)):]
    if t is None:
        return None
    it = iter(nums)
    return pre + re.sub("#", lambda _x: next(it, "#"), t) + post


def tr(text, lang: str = "en"):
    """Tekst in de gevraagde taal: 'nl' geeft de tekst ongewijzigd terug, 'en' de vertaling (of het origineel)."""
    if lang != "en" or text is None:
        return text
    text = str(text)
    return _tr(text) or text


def pick(nl: str, en: str, lang: str) -> str:
    return en if lang == "en" else nl


def lang_of(request=None, lang: str | None = None) -> str:
    """'en' of 'nl': eerst een expliciete ?lang=, anders de cookie modlab-lang (zet i18n.js), anders 'en' zoals de UI."""
    if lang in ("en", "nl"):
        return lang
    if request is not None:
        q = request.query_params.get("lang")
        if q in ("en", "nl"):
            return q
        c = request.cookies.get("modlab-lang")
        if c in ("en", "nl"):
            return c
    return "en"
