"""Plugin: ReShade. Leest .fx-shaders van de server, bouwt preset-INI's, beheert bestanden."""
from __future__ import annotations

import configparser
import json
import re
import shutil
from pathlib import Path

from fastapi import File, HTTPException, Request, UploadFile

from plugins.inputs import objects, table, text, texts

ID = "reshade"
NAME = "ReShade Presets"
SCRIPT = ""
OPS = []

# Een tekst tussen aanhalingstekens telt als één geheel: in een annotatie <...> kan '>' of ';' in een tooltip staan
# (qUINT: ui_tooltip = ">> qUINT::MXAO <<") en '//' in een link. Zonder dat verdwenen zulke effecten uit de lijst.
_STR = r'"(?:[^"\\\n]|\\.)*"'
_ANN = r'(?:[^>"]|' + _STR + r')*'
# tussen de naam, de annotatie en de { mag een preprocessorregel staan (OtisFX: #if __RESHADE__ >= 40000)
_GAP = r'(?:\s|#[^\n]*)*'
UNIFORM_RE = re.compile(
    r'uniform\s+(?P<type>bool|int|uint|float|float2|float3|float4)\s+(?P<name>\w+)\s*'
    r'(?:<(?P<ann>' + _ANN + r')>\s*)?=\s*(?P<init>[^;]+);', re.S)
TECH_RE = re.compile(r'\btechnique\s+(?P<name>\w+)' + _GAP + r'(?:<' + _ANN + r'>' + _GAP + r')?\{')
_COMMENT_RE = re.compile(_STR + r'|/\*.*?\*/|//[^\n]*', re.S)
_ANN_ITEM_RE = re.compile(r'(?P<k>\w+)\s*=\s*(?P<v>(?:[^;"]|' + _STR + r')*)')
_NUM_RE = re.compile(r'\(?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*[fFuUdDlL]?\s*\)?')
_cache = {}
# voorbeeldpresets die met ModLab meekomen (alleen .ini's; de shaders komen uit de pakketlijst van de installer)
EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "reshade"


def strip_comments(s: str) -> str:
    """Haalt /* */ en // weg, maar niet binnen een tekst tussen aanhalingstekens ("https://...")."""
    return _COMMENT_RE.sub(lambda m: m.group(0) if m.group(0)[0] == '"' else '', s)


def _parse_ann(ann: str) -> dict:
    """'ui_label = "X"; ui_min = 0.0;' -> {ui_label: X, ui_min: 0.0}. Losse teksten achter elkaar ("a" "b") horen bij
    elkaar; een macro of type vóór de naam (__UNIFORM_SLIDER_INT1 ui_min = 1, string ui_label = ...) telt niet mee."""
    out = {}
    for m in _ANN_ITEM_RE.finditer(ann or ''):
        v = m.group('v').strip()
        if v.startswith('"'):
            parts = re.findall(_STR, v)
            v = ''.join(p[1:-1] for p in parts) if parts else v
        out[m.group('k')] = v
    return out


def _num(v):
    """Getal uit een annotatie: 0.5, 0.0f, 1u, -150.0f, .5, (5). Iets anders (BUFFER_WIDTH, 1.0 / 200.0) geeft None:
    dan kent de editor geen grens, maar het effect blijft wel in de lijst."""
    m = _NUM_RE.fullmatch(str(v).strip()) if v is not None else None
    return float(m.group(1)) if m else None


def _nums(s: str):
    """Getallen uit een beginwaarde. Cijfers in een naam tellen niet mee: 'float3(1.0, 0.5, 0.25)' is 1.0, 0.5, 0.25
    (en niet 3, 1.0, 0.5), en '.5' is 0.5."""
    return [float(x) for x in re.findall(r'(?<![\w.])-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', s)]


def _parse_init(typ: str, init: str):
    init = init.strip()
    try:
        if typ == 'bool':
            return init.lower() in ('true', '1')
        if typ in ('int', 'uint'):
            return int(float(_nums(init)[0]))
        if typ == 'float':
            return float(_nums(init)[0])
        v = _nums(init)
        n = int(typ[-1])
        while len(v) < n:
            v.append(v[-1] if v else 0.0)
        return v[:n]
    except Exception:
        return None


def parse_fx(path: Path) -> dict:
    key = (str(path), path.stat().st_mtime, path.stat().st_size)
    if key in _cache:
        return _cache[key]
    src = strip_comments(path.read_text(errors="replace"))
    techs = [m.group('name') for m in TECH_RE.finditer(src)]
    uniforms = []
    for m in UNIFORM_RE.finditer(src):
        ann = _parse_ann(m.group('ann') or '')
        if ann.get('ui_hidden', '').lower() in ('true', '1'):
            continue
        typ = m.group('type')
        default = _parse_init(typ, m.group('init'))
        if default is None:
            continue
        items = []
        if 'ui_items' in ann:
            items = [i for i in ann['ui_items'].replace('\\0', '|').split('|') if i]
        uniforms.append({
            "name": m.group('name'), "type": typ, "default": default,
            "label": ann.get('ui_label') or m.group('name'),
            "category": ann.get('ui_category') or '',
            "min": _num(ann.get('ui_min')), "max": _num(ann.get('ui_max')), "step": _num(ann.get('ui_step')),
            "items": items})
    res = {"file": path.name, "techniques": techs, "uniforms": uniforms}
    _cache[key] = res
    return res


def scan(root: Path):
    out = []
    if not root.is_dir():
        return out
    for pack in sorted(p for p in root.iterdir() if p.is_dir()):
        for fx in sorted(pack.rglob("*.fx")):
            try:
                e = parse_fx(fx)
            except Exception:
                continue
            if e["techniques"]:
                out.append({"pack": pack.name, "rel": str(fx.relative_to(pack)), **e})
    return out


def _fmt(typ, v):
    if typ == 'bool':
        return '1' if v else '0'
    if typ in ('int', 'uint'):
        return str(int(v))
    if isinstance(v, (list, tuple)):
        return ",".join(f"{float(x):.6f}" for x in v)
    return f"{float(v):.6f}"


def generate_ini(active: list, type_map: dict) -> str:
    techs = []
    for a in active:
        if not text(a.get("file"), "file"):
            raise HTTPException(400, "ongeldige waarde voor active: file ontbreekt")
        techs += texts(a.get("techniques"), "techniques")
    lines = ["PreprocessorDefinitions=",
             "Techniques=" + ",".join(techs),
             "TechniqueSorting=" + ",".join(techs), ""]
    for a in active:
        lines.append(f"[{a['file']}]")
        for k, v in table(a.get("params"), "params").items():
            typ = type_map.get((a['file'], k), 'float')
            lines.append(f"{k}={_fmt(typ, v)}")
        lines.append("")
    return "\n".join(lines)


def parse_ini(ini: str) -> dict:
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read_string("[GLOBAL]\n" + ini)
    except configparser.Error:
        raise HTTPException(400, "ongeldig ini-bestand") from None
    out = {"global": dict(cp["GLOBAL"]), "sections": {}}
    for sec in cp.sections():
        out["sections"][sec] = dict(cp[sec])
    return out


def load_examples(root: Path = EXAMPLES_DIR) -> list:
    """reshade/examples.json -> de voorbeeldpresets, met per preset de technieken en .fx-bestanden uit de ini.
    Een regel waarvan het bestand ontbreekt of buiten de map valt, wordt overgeslagen."""
    try:
        data = json.loads((root / "examples.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for e in data.get("examples") or []:
        rel = str(e.get("file") or "")
        f = (root / rel).resolve()
        try:
            f.relative_to(root.resolve())
        except ValueError:
            continue
        if not rel.lower().endswith(".ini") or not f.is_file():
            continue
        g = parse_ini(f.read_text(encoding="utf-8", errors="replace"))["global"]
        techs = [t.strip() for t in (g.get("Techniques") or "").split(",") if "@" in t]
        files = sorted({t.split("@", 1)[1] for t in techs}, key=str.lower)
        out.append({"id": str(e.get("id") or f.stem), "file": rel, "name": f.name, "game": e.get("game") or "",
                    "title": e.get("title") or {}, "description": e.get("description") or {},
                    "packages": list(e.get("packages") or []), "techniques": techs, "effect_files": files,
                    "path": f})
    return out


BASE_DIRS = ("shaders", "presets", "screenshots")


def register(app, C):
    base = (C.DATA / "reshade").resolve()
    for sub in BASE_DIRS:
        (base / sub).mkdir(parents=True, exist_ok=True)

    def _resolve(rel: str, must_dir=False, kind=None):
        """kind: None = bestand (of map bij must_dir), 'any' = bestaand bestand of map, 'new' = mag nog niet bestaan."""
        if "\0" in text(rel, "path"):       # not every Python version refuses this in resolve()
            raise HTTPException(400, "ongeldig pad")
        q = (base / text(rel, "path")).resolve()
        try:
            q.relative_to(base)
        except ValueError:
            raise HTTPException(400, "pad buiten reshade-map")
        if kind == "new":
            return q
        if kind == "any":
            if q == base or not q.exists():
                raise HTTPException(404, "niet gevonden")
            return q
        if must_dir and not q.is_dir():
            raise HTTPException(400, "geen map")
        if not must_dir and not q.is_file():
            raise HTTPException(404, "bestand niet gevonden")
        return q

    @app.get("/api/reshade/packs")
    def packs():
        return [p.name for p in sorted(base.glob("*/")) if p.is_dir()]

    @app.get("/api/reshade/effects")
    def effects():
        return scan(base / "shaders")

    @app.post("/api/reshade/generate")
    def generate(body: dict):
        known = {(e["file"], u["name"]): u["type"]
                 for e in scan(base / "shaders") for u in e["uniforms"]}
        return {"ini": generate_ini(objects(body.get("active"), "active"), known)}

    @app.post("/api/reshade/parseini")
    def parse(body: dict):
        return parse_ini(text(body.get("text"), "text"))

    @app.get("/api/reshade/examples")
    def examples():
        """Voorbeeldpresets die met ModLab meekomen. missing = .fx-bestanden die nog niet op de server staan
        (alleen als er al effecten op de server staan; anders weet de editor het niet)."""
        have = {p.name.lower() for p in (base / "shaders").rglob("*.fx")} if (base / "shaders").is_dir() else set()
        out = []
        for e in load_examples():
            item = {k: v for k, v in e.items() if k != "path"}
            item["missing"] = [f for f in e["effect_files"] if f.lower() not in have] if have else None
            out.append(item)
        return out

    @app.get("/api/reshade/examples/{eid}")
    def example(eid: str):
        for e in load_examples():
            if e["id"] == eid:
                return {"id": e["id"], "name": e["name"], "content": e["path"].read_text(encoding="utf-8")}
        raise HTTPException(404, "voorbeeld niet gevonden")

    @app.get("/api/reshade/files")
    def files(path: str = ""):
        t = _resolve(path, must_dir=True) if path else base
        items = [{"name": p.name, "path": str(p.relative_to(base)), "is_dir": p.is_dir(),
                  "size": p.stat().st_size if p.is_file() else 0}
                 for p in sorted(t.iterdir())]
        return {"path": str(t.relative_to(base)), "items": items}

    @app.post("/api/reshade/mkdir")
    def mkdir(body: dict):
        _resolve(body.get("path", ""), kind="new").mkdir(parents=True, exist_ok=True)  # map bestaat nog niet
        return {"ok": True}

    @app.post("/api/reshade/upload")
    def upload(path: str = "", file: UploadFile = File(...)):
        d = _resolve(path, must_dir=True) if path else base
        name = re.sub(r"[^A-Za-z0-9._-]", "_", file.filename or "upload.bin")
        with (d / name).open("wb") as f:
            while chunk := file.file.read(1 << 20):
                f.write(chunk)
        return {"path": str((d / name).relative_to(base)), "name": name}

    @app.get("/api/reshade/download")
    def download(path: str, request: Request):
        f = _resolve(path)
        mime = "image/png" if f.suffix.lower() == ".png" else (
               "image/jpeg" if f.suffix.lower() in (".jpg", ".jpeg") else "application/octet-stream")
        return C.stream(f, request, mime)

    @app.delete("/api/reshade/file")
    def delete(path: str):
        t = _resolve(path, kind="any")  # bestanden én mappen
        if t == base or (t.parent == base and t.name in BASE_DIRS):
            raise HTTPException(400, "deze basismap hoort bij ModLab en kan niet gewist worden")
        if t.is_dir():
            shutil.rmtree(t)
        else:
            t.unlink()
        return {"deleted": path}

    @app.get("/api/reshade/ini")
    def read_ini(path: str):
        return {"path": path, "content": _resolve(path).read_text(errors="replace")}

    @app.post("/api/reshade/ini")
    def write_ini(body: dict):
        f = _resolve(body.get("path", ""), kind="new")
        if f.is_dir() or not f.name:
            raise HTTPException(400, "geef een bestandsnaam op")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body.get("content", ""), encoding="utf-8")
        return {"path": body["path"]}
