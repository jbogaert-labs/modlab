"""Plugin: FH6 Bandenrook & spray.

Past de banden-effecten van Forza Horizon 6 aan: bandenrook op asfalt, stof op zand/gravel, opspattend water,
sneeuw en modder (media/Physics/TireEffectsDefinitions.xml) en de brokstukken van omver gereden objecten
(media/Physics/BreakEffects.xml). Beide zijn gewone XML (niet versleuteld); community-mods als Real Wheel Feel
(VFX-add-on) en No Tyre Smoke vervangen precies deze bestanden.

Hoe het werkt:
  - Lezen, voorbeeld (diff), back-up en schrijven lopen via FH6 Game-instellingen (fh6_settings): media/ blijft
    origineel, de gewijzigde versie gaat als eigen kopie naar mediapc/Physics/ en verschijnt op 'Mijn eigen kopieën'
    (soort instelling, terug naar origineel met één klik).
  - Echte opbouw (gelezen 20-12): per ondergrond <Surface Name=..> een of meer <Effect Name="Surface_*_Master"> met
    <Attribute Name=".." Type="vec4" Value="a, b, c, d"/>. De naam van het attribuut zegt wat elk getal is, bv.
    DebrisTypeAmountSizeColour = soort-id, hoeveelheid, grootte, kleur-id; DustRGBDepth = kleur R, G, B en dikte.
    VEC hieronder vertaalt die namen naar eigenschappen per getal; id's (soort, textuur, kleurindex) blijven altijd
    staan. Bandenrook zelf staat niet in dit bestand: alleen de drempel MinTyreTemperatureForSmoke (hoe heet de band
    moet zijn voor rook). Die wordt omgekeerd geschaald: meer rook = lagere drempel, 0 = geen rook. Zo ook
    MinEnvIntensity (hoe nat de weg moet zijn voor opspattend water). Andere vormen herkent de plugin nog altijd op
    naam (soort effect x eigenschap); wat niet herkend wordt, staat apart en kan met de hand worden aangepast.
  - Een preset is een set factoren per soort x eigenschap, altijd toegepast op de ORIGINELE waarde uit media/
    (dus nooit opgestapeld op een eerdere aanpassing). Handmatige waarden winnen van de factoren.
"""
from __future__ import annotations

import re

from fastapi import HTTPException

from plugins.inputs import table

ID = "fh6_tirefx"
NAME = "FH6 Bandenrook & spray"
OPS = []

FILES = {
    "tire": "game:Physics/TireEffectsDefinitions.xml",
    "break": "game:Physics/BreakEffects.xml",
}
TYPES = ["smoke", "dust", "spray", "snow", "mud", "kickup", "debris", "other"]
PROPS = ["amount", "lifetime", "size", "opacity", "color"]
TYPE_LABELS = {
    "smoke": ("Bandenrook", "Tyre smoke"), "dust": ("Stof en gravel", "Dust and gravel"),
    "spray": ("Water en spray", "Water and spray"), "snow": ("Sneeuw en ijs", "Snow and ice"),
    "mud": ("Modder", "Mud"), "kickup": ("Gras, bladeren en gewas", "Grass, leaves and crops"), "debris": ("Brokstukken (BreakEffects)", "Debris (BreakEffects)"),
    "other": ("Overig", "Other"),
}
PROP_LABELS = {
    "amount": ("Hoeveelheid", "Amount"), "lifetime": ("Levensduur", "Lifetime"), "size": ("Grootte", "Size"),
    "opacity": ("Dekking", "Opacity"), "color": ("Kleur", "Colour"),
}

# volgorde telt: het eerste wat past wint
TYPE_RX = [
    ("spray", re.compile(r"water|spray|wet|puddle|rain|splash|aqua|river|lake|ford", re.I)),
    ("snow", re.compile(r"snow|ice|icy|frost|slush", re.I)),
    ("mud", re.compile(r"mud", re.I)),
    ("kickup", re.compile(r"debris|grass|blossom|leaf|leaves|crop|flower|foliage|groundcover|gcr_", re.I)),
    ("dust", re.compile(r"dust|dirt|gravel|sand|offroad|off_road|grass|soil|earth|dry|rally|desert|beach", re.I)),
    ("smoke", re.compile(r"smoke|burn|skid|drift|spin|tarmac|asphalt|road|rubber|tyre|tire|paved|concrete", re.I)),
]
CHANNEL_RX = re.compile(r"^(r|g|b|a|red|green|blue|alpha)$|(?<=[a-z])(R|G|B)$|(Red|Green|Blue)$")
PROP_RX = [
    ("color", re.compile(r"colou?r|tint", re.I)),
    ("opacity", re.compile(r"alpha|opacity|transparen", re.I)),
    ("lifetime", re.compile(r"life|duration|fade|decay|linger|time", re.I)),
    ("size", re.compile(r"size|radius|width|height|scale", re.I)),
    ("amount", re.compile(r"rate|density|count|emission|emit|spawn|amount|number|particle|intensity|frequency|"
                          r"multiplier|strength|volume", re.I)),
]
# Attribute Name -> (soort of None = uit Effect/Surface afleiden, eigenschap per getal). None = niet schalen (id's,
# diepte van sporen, AI-kwaliteit); 'r'/'g'/'b' = kleurkanaal.
VEC = {
    "DustRGBDepth": ("dust", ["r", "g", "b", "opacity"]),
    "RGBSize": (None, ["r", "g", "b", "size"]),
    "DebrisTypeAmountSizeColour": (None, [None, "amount", "size", None]),
    "DebrisTypeAmountSizeAIQual": (None, [None, "amount", "size", None]),
    "DepthAmountSizeAIQual": ("snow", [None, "amount", "size", None]),
    "GrassAmountSize": ("kickup", ["amount", "size", None, None]),
    "MudTypeAmountSizeDepth": ("mud", [None, "amount", "size", None]),
    "Debris_TexID_SpawnCount_GlassRocksDust": ("debris", [None, "amount", "amount", "amount"]),
    "Debris_TexID_SpawnCount_SparksSplintersPlastic": ("debris", [None, "amount", "amount", "amount"]),
    "Dust": ("debris", [None, None, "amount", None]),
    "WoodSplinters": ("debris", [None, None, "amount", None]),
}
# drempels: hogere waarde = minder effect. Factor f -> waarde / f; f = 0 -> OFF (nooit bereikt).
INVERSE = {"MinTyreTemperatureForSmoke": ("smoke", "100"), "MinEnvIntensity": ("spray", "2")}
COMPOSITE = re.compile(r"\s*-?\d+(\.\d+)?(\s*[,; ]\s*-?\d+(\.\d+)?){2,3}\s*")
HEXCOL = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{8})")

# factoren per soort x eigenschap; tint = {soort: [kleur, mate 0..1]}
PRESETS = [
    {"id": "original", "nl": "Origineel", "en": "Original", "factors": {}, "tint": {},
     "dnl": "Alles zoals de game het levert.", "den": "Everything as the game ships it."},
    {"id": "drift", "nl": "Dikke drift-rook", "en": "Thick drift smoke",
     "factors": {"smoke": {"amount": 2.0, "lifetime": 1.6, "size": 1.3, "opacity": 1.15}},
     "dnl": "Veel meer en langer blijvende bandenrook, zoals bij een driftshow.",
     "den": "Much more and longer lasting tyre smoke, like at a drift show."},
    {"id": "real", "nl": "Realistisch (stof en spray)", "en": "Realistic (dust and spray)",
     "factors": {"dust": {"amount": 1.5, "lifetime": 1.4, "size": 1.2, "opacity": 1.2},
                 "spray": {"amount": 1.5, "lifetime": 1.3, "size": 1.2}, "kickup": {"amount": 1.4},
                 "snow": {"amount": 1.4, "lifetime": 1.3}, "mud": {"amount": 1.4, "lifetime": 1.2},
                 "smoke": {"amount": 1.1}},
     "dnl": "Meer stofwolken op onverhard en meer opspattend water, rook bijna origineel.",
     "den": "More dust clouds off-road and more water spray, smoke nearly original."},
    {"id": "subtle", "nl": "Subtiel", "en": "Subtle",
     "factors": {t: {"amount": 0.55, "lifetime": 0.7} for t in ("smoke", "dust", "spray", "snow", "mud", "kickup")},
     "dnl": "Rustiger beeld: ongeveer de helft van alle effecten, sneller weg.",
     "den": "Calmer picture: about half of all effects, gone sooner."},
    {"id": "clear", "nl": "Beter zicht (minder stof en spray)", "en": "Better visibility (less dust and spray)",
     "factors": {"dust": {"amount": 0.4, "lifetime": 0.6, "opacity": 0.7}, "spray": {"amount": 0.4, "lifetime": 0.6, "opacity": 0.7},
                 "snow": {"amount": 0.5, "lifetime": 0.7}, "mud": {"amount": 0.5}, "kickup": {"amount": 0.5}},
     "dnl": "Voor races achter andere auto's: minder stof- en waterwolken, rook blijft.",
     "den": "For racing behind other cars: fewer dust and water clouds, smoke stays."},
    {"id": "nosmoke", "nl": "Geen bandenrook", "en": "No tyre smoke",
     "factors": {"smoke": {"amount": 0.0}},
     "dnl": "Bandenrook uit (zoals de mod No Tyre Smoke); stof en spray blijven.",
     "den": "Tyre smoke off (like the No Tyre Smoke mod); dust and spray stay."},
    {"id": "debris", "nl": "Meer brokstukken", "en": "More debris",
     "factors": {"debris": {"amount": 1.8, "lifetime": 1.5}},
     "dnl": "Meer en langer liggende brokstukken bij hekken, borden en muurtjes.",
     "den": "More and longer lasting debris from fences, signs and walls."},
]
LIMIT = (0.0, 5.0)


def classify_type(file_key, path, attr):
    if file_key == "break":
        return "debris"
    text = " ".join(path) + " " + attr
    for t, rx in TYPE_RX:
        if rx.search(text):
            return t
    return "other"


def classify_prop(attr, value_kind, value):
    """-> (eigenschap, kanaal) of (None, None). kanaal = 'r'/'g'/'b'/'a' voor losse kleurkanalen."""
    if value_kind == "text":
        if PROP_RX[0][1].search(attr) and (COMPOSITE.fullmatch(value) or HEXCOL.fullmatch(value.strip())):
            return "color", None
        return None, None
    if value_kind not in ("int", "float"):
        return None, None
    m = CHANNEL_RX.search(attr)
    if m:
        ch = (m.group(1) or m.group(2) or m.group(3) or "").lower()[:1]
        if ch == "a":
            return "opacity", None
        return "color", ch
    for p, rx in PROP_RX:
        if rx.search(attr):
            return p, None
    return None, None


def _decimals(s):
    s = s.strip()
    return len(s.split(".")[1]) if "." in s and "e" not in s.lower() else 0


def fmt_num(v, like):
    """Getal in dezelfde stijl als het origineel (geheel getal blijft geheel, anders genoeg decimalen)."""
    if re.fullmatch(r"[+-]?\d+", like.strip()):
        return str(int(round(v)))
    d = max(_decimals(like), 3)
    out = f"{v:.{d}f}".rstrip("0")
    return out + "0" if out.endswith(".") else out


def scale_value(orig, factor, prop):
    v = float(orig) * factor
    if prop == "opacity" and float(orig) <= 1.0:
        v = min(v, 1.0)
    return fmt_num(max(v, 0.0) if float(orig) >= 0 else v, orig)


def hex_rgb(h):
    h = h.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        raise HTTPException(400, f"ongeldige kleur: {h}")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def tint_composite(orig, rgb, amount):
    """'r,g,b[,a]' (0..1 of 0..255) of '#rrggbb[aa]' mengen met rgb (0..1)."""
    s = orig.strip()
    if HEXCOL.fullmatch(s):
        h = s.lstrip("#")
        cur = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        mix = [round((c + (t - c) * amount) * 255) for c, t in zip(cur, rgb)]
        return ("#" if s.startswith("#") else "") + "".join(f"{x:02x}" for x in mix) + h[6:]
    sep = "," if "," in s else (";" if ";" in s else " ")
    parts = [p.strip() for p in s.split(sep) if p.strip()]
    nums = [float(p) for p in parts]
    big = max(nums[:3]) > 1.0
    out = []
    for i, (p, n) in enumerate(zip(parts, nums)):
        if i < 3:
            t = rgb[i] * (255 if big else 1)
            out.append(fmt_num(n + (t - n) * amount, p))
        else:
            out.append(p)
    joiner = ", " if ", " in s else sep
    return joiner.join(out)


def tint_channel(orig, ch, rgb, amount):
    n = float(orig)
    big = n > 1.0
    t = rgb["rgb".index(ch)] * (255 if big else 1)
    return fmt_num(n + (t - n) * amount, orig)


def check_factor(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise HTTPException(400, f"ongeldige factor: {v}")
    if not LIMIT[0] <= f <= LIMIT[1]:
        raise HTTPException(400, f"factor {f} buiten bereik ({LIMIT[0]}..{LIMIT[1]})")
    return f


def _label_name(label):
    m = re.fullmatch(r"\w+\[(.+)\]", label or "")
    return m.group(1) if m else ""


def vec_info(file_key, x):
    """Echt formaat: <Attribute Name=".." Type="vecN" Value="a, b, c, d"/>. -> (soort, [eigenschap per getal]) of None."""
    if x.get("tag") != "Attribute" or x["attr"] != "Value" or not x["path"] or _debug(x):
        return None
    spec = VEC.get(_label_name(x["path"][-1]))
    if not spec:
        return None
    parts = [q.strip() for q in x["value"].split(",")]
    if len(parts) != len(spec[1]) or not all(re.fullmatch(r"-?\d+(\.\d+)?", q) for q in parts):
        return None
    # soort eerst uit de Effect-naam (Surface_Debris_Master op riet bij water = gras/gewas, geen spray)
    eff = next((q for q in reversed(x["path"][:-1]) if q.startswith("Effect[")), "")
    t = spec[0] or (classify_type(file_key, [eff], "") if eff else "other")
    if t == "other":
        t = classify_type(file_key, x["path"][:-1], "")
    return t, list(spec[1])


def _debug(x):
    return any("debug" in q.lower() for q in x["path"])


def inverse_info(x):
    if _debug(x):
        return None
    inv = INVERSE.get(x["attr"])
    return inv if inv and x["kind"] in ("int", "float") else None


def edit_vec(base, props, t, factors, tint):
    parts = [q.strip() for q in base.split(",")]
    out = list(parts)
    tv = (tint or {}).get(t)
    rgb = hex_rgb(tv[0]) if tv and float(tv[1]) > 0 else None
    amount = min(max(float(tv[1]), 0.0), 1.0) if rgb else 0
    for i, (q, pr) in enumerate(zip(parts, props)):
        if pr in ("r", "g", "b"):
            if rgb:
                out[i] = tint_channel(q, pr, rgb, amount)
        elif pr:
            f = (factors or {}).get(t, {}).get(pr)
            if f is not None and check_factor(f) != 1.0:
                out[i] = scale_value(q, check_factor(f), pr)
    return ", ".join(out) if out != parts else base


def edit_inverse(base, t, off, factors):
    f = (factors or {}).get(t, {}).get("amount")
    if f is None or check_factor(f) == 1.0:
        return base
    f = check_factor(f)
    return off if f == 0 else fmt_num(float(base) / f, base)


def plan_edits(fields, file_key, factors, tint, manual):
    """fields = velden van /api/settings/file (met 'orig' als er een media-origineel is).
    -> {key: nieuwe waarde} voor alles wat afwijkt van de huidige waarde."""
    edits = {}
    for x in fields:
        base = x.get("orig", x["value"])
        vi, inv = vec_info(file_key, x), inverse_info(x)
        if vi or inv:
            new = edit_vec(base, vi[1], vi[0], factors, tint) if vi else edit_inverse(base, inv[0], inv[1], factors)
            if new != x["value"]:
                edits[x["key"]] = new
            continue
        prop, ch = classify_prop(x["attr"], x["kind"], x["value"])
        if not prop:
            continue
        t = classify_type(file_key, x["path"], x["attr"])
        base = x.get("orig", x["value"])
        new = base
        if prop == "color":
            tv = (tint or {}).get(t)
            if tv and float(tv[1]) > 0:
                rgb, amount = hex_rgb(tv[0]), min(max(float(tv[1]), 0.0), 1.0)
                new = tint_channel(base, ch, rgb, amount) if ch else tint_composite(base, rgb, amount)
        else:
            f = (factors or {}).get(t, {}).get(prop)
            if f is not None and check_factor(f) != 1.0:
                new = scale_value(base, check_factor(f), prop)
        if new != x["value"]:
            edits[x["key"]] = new
    for k, v in (manual or {}).items():
        edits[str(k)] = str(v)
    # niets veranderen wat al zo is (handmatig = huidige waarde)
    cur = {x["key"]: x["value"] for x in fields}
    return {k: v for k, v in edits.items() if cur.get(k) != v}


def overview_of(file_key, info):
    out, counts = [], {}
    for x in info.get("fields", []):
        vi, inv, comps = vec_info(file_key, x), inverse_info(x), None
        if vi:
            t = vi[0]
            comps = [("color" if c in ("r", "g", "b") else c) if c else None for c in vi[1]]
            for c in {c for c in comps if c}:
                counts.setdefault(t, {}).setdefault(c, 0)
                counts[t][c] += 1
            prop, ch = next((c for c in comps if c), None), None
        elif inv:
            t, prop, ch = inv[0], "amount", None
            counts.setdefault(t, {}).setdefault(prop, 0)
            counts[t][prop] += 1
        else:
            prop, ch = classify_prop(x["attr"], x["kind"], x["value"])
            t = classify_type(file_key, x["path"], x["attr"]) if prop else None
            if prop:
                counts.setdefault(t, {}).setdefault(prop, 0)
                counts[t][prop] += 1
        out.append({"key": x["key"], "path": x["path"], "attr": x["attr"], "value": x["value"], "kind": x["kind"],
                    "components": comps, "inverse": bool(inv), "orig": x.get("orig"), "line": x.get("line"), "type": t, "prop": prop, "channel": ch})
    return out, counts


def register(app, C):
    def need(name):
        fn = getattr(C, "settings_" + name, None)
        if not fn:
            raise HTTPException(503, "FH6 Game-instellingen-plugin niet geladen")
        return fn

    def read(file_key):
        try:
            return need("file")(FILES[file_key]), None
        except HTTPException as e:
            if e.status_code in (404, 400):
                return None, e.detail
            raise

    @app.get("/api/tirefx/overview")
    def overview():
        files = {}
        for k, fid in FILES.items():
            info, err = read(k)
            if info is None:
                files[k] = {"id": fid, "found": False, "error": err}
                continue
            fields, counts = overview_of(k, info) if info.get("readable") else ([], {})
            files[k] = {"id": fid, "found": True, "readable": info.get("readable"), "origin": info.get("origin"),
                        "target": info.get("target"), "path": info.get("path"), "sha": info.get("sha"),
                        "orig_source": info.get("orig_source"), "parse_error": info.get("parse_error"),
                        "note": info.get("note"), "fields": fields, "counts": counts}
        return {"files": files, "types": [{"id": t, "nl": TYPE_LABELS[t][0], "en": TYPE_LABELS[t][1]} for t in TYPES],
                "props": [{"id": p, "nl": PROP_LABELS[p][0], "en": PROP_LABELS[p][1]} for p in PROPS],
                "presets": PRESETS, "limit": LIMIT}

    @app.post("/api/tirefx/apply")
    def apply(body: dict):
        """{factors: {soort: {eigenschap: factor}}, tint: {soort: [#kleur, mate]}, manual: {tire|break: {key: waarde}},
        sha: {tire|break: sha}, dry_run (standaard true)} -> per bestand voorbeeld of opgeslagen."""
        factors = body.get("factors") or {}
        if not isinstance(factors, dict) or any(t not in TYPES or not isinstance(v, dict) or
                                                any(p not in PROPS for p in v) for t, v in factors.items()):
            raise HTTPException(400, "factoren: {soort: {eigenschap: factor}}")
        tint = body.get("tint") or {}
        if not isinstance(tint, dict) or any(t not in TYPES or not isinstance(v, (list, tuple)) or len(v) != 2
                                             for t, v in tint.items()):
            raise HTTPException(400, "tint: {soort: [#kleur, mate]}")
        manual = {k: table(v, k) for k, v in table(body.get("manual"), "manual").items()}
        dry = body.get("dry_run", True)
        out, total = {}, 0
        for k, fid in FILES.items():
            info, err = read(k)
            if info is None or not info.get("readable"):
                out[k] = {"skipped": err or info.get("note") or "niet leesbaar"}
                continue
            edits = plan_edits(info["fields"], k, factors, tint, manual.get(k))
            if not edits:
                out[k] = {"changes": [], "target": info["target"], "nothing": True}
                continue
            req = {"id": fid, "sha": (body.get("sha") or {}).get(k) or info["sha"], "edits": edits}
            res = need("preview" if dry else "save")(req)
            total += len(res.get("changes", []))
            out[k] = res
        if not dry and not total:
            raise HTTPException(400, "geen wijzigingen ten opzichte van wat er nu in de game staat")
        return {"dry_run": dry, "files": out, "changes": total}

    @app.post("/api/tirefx/revert")
    def revert(body: dict):
        """Terug naar origineel: de eigen kopieën in mediapc/Physics weg (via Mijn eigen kopieën, met back-up)."""
        dry = body.get("dry_run", True)
        if not getattr(C, "owncopy_act", None):
            raise HTTPException(503, "Mijn eigen kopieën is niet geladen")
        done = []
        for k, fid in FILES.items():
            info, _ = read(k)
            if not info or info.get("origin") != "mediapc":
                continue
            rel = info["target"]
            rec = next((r for r in C.owncopy_records("preset") if r["name"].lower() == rel.lower()
                        and r.get("origin") != "teruggezet naar origineel"), None)
            if not rec:
                done.append({"file": k, "target": rel, "skipped": "niet door ModLab gemaakt (bv. een community-mod): "
                                                                  "laat ModLab hem niet weghalen"})
                continue
            res = C.owncopy_act("revert", "preset", rec["name"], dry)
            done.append({"file": k, "target": rel, **res})
        return {"dry_run": dry, "files": done}
