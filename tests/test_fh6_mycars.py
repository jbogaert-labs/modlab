"""Mijn auto's en de pagina per auto (FH6 Audio): python tests/test_fh6_mycars.py

1. GET /api/fh6audio/cars en /cars/{code}: builds, installaties, back-ups, autolijst en controles samen, zonder game-bron.
2. Met node + playwright: tests/ui_mycars.js op dezelfde testdata (lijst, filters, vijf stappen, menu, NL/EN, gsm).
"""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="modlab_mycars_"))
DATA = TMP / "data"
os.environ.update(MODLAB_DATA=str(DATA), MODLAB_TELEMETRY_PORT="0", MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1")
os.environ.pop("MODLAB_GAME_REF", None)
fails = []


def check(cond, name, extra=""):
    print(("OK   " if cond else "FOUT ") + name + (f"  ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

T0 = 1797200000
LC, RS, GT, R8 = "LEX_LC500_21", "AUD_RS5_11", "FOR_MustangGT_24", "AUD_R8_20"


def build(jid, code, created, checks=None, log="", rpm_end=7000, limit=7500, levels=("Stock", "Street", "Sport"), op="workbench-build"):
    cfg = DATA / "jobs" / jid / "cfg"
    cfg.mkdir(parents=True)
    (cfg / "config.json").write_text(json.dumps({
        "name": code, "vehicle": code, "cylinders": 8, "limiter_rpm": limit, "car": {"engine_xml": f"{code}-Engine.xml", "levels": list(levels)},
        "channels": {"Exh": {"Acc": {"rpm_start": 1000, "rpm_end": rpm_end}, "Dec": {"rpm_start": 7000, "rpm_end": 1000}}}}))
    (cfg.parent / "log.txt").write_text(log)
    if checks is not None:
        (cfg / "checks.json").write_text(json.dumps({"checks": checks}))
    with sqlite3.connect(DATA / "modlab.db") as db:
        db.execute("INSERT INTO jobs (id, plugin, op, status, argv, exit_code, created) VALUES (?,?,?,?,?,?,?)",
                   (jid, "audio_workbench", op, "done", json.dumps([code]), 0, created))


def backup(stamp, created, job=None, cars=(), **extra):
    d = DATA / "backups" / stamp
    d.mkdir(parents=True)
    rels = [f"mediapc/Audio/ModularCars/{c}-Engine.xml" for c in cars]
    (d / "manifest.json").write_text(json.dumps({"id": stamp, "job": job, "created": created, "backed_up": rels, "added": [],
                                                 "written": rels, **extra}))


def ck(cid, step, level, value=None):
    return {"id": cid, "step": step, "level": level, "nl": f"nl {cid}", "en": f"en {cid}", "value": value}


# Lexus: v1 in de game (goed), nieuwere v2 niet gecontroleerd; een tweede installatie is al teruggezet
build("a" * 12, LC, T0, [ck("music", "source", "ok"), ck("coverage", "build", "ok", 94), ck("x", "onzin", "ok"), "kapot"])
build("b" * 12, LC, T0 + 500)
backup("20261222_100000", T0 + 100, "a" * 12, [LC])
backup("20261222_110000", T0 + 600, "b" * 12, [LC], restored=T0 + 700)
# RS5: stopt te vroeg (gemeten in het buildlog, niet het einde van de opname)
build("c" * 12, RS, T0, log="[Exh Acc] 40/60 granules bruikbaar, bereik 1500-4300 rpm\n[Exh Dec] 9/9 granules bruikbaar, bereik 900-7400 rpm\n")
backup("20261222_101000", T0 + 110, "c" * 12, [RS])
# Mustang: aanpassen volstaat; de laatste wijziging raakte twee auto's
build("d" * 12, GT, T0, [ck("slow_climb", "build", "bad", 2.9), ck("level_jumps", "build", "warn")])
backup("20261222_102000", T0 + 120, "d" * 12, [GT])
backup("20261222_120000", T0 + 800, None, [GT, "NIS_Zonder_01"], label="geluid per auto: 2 auto's")
# R8: gebouwd, nooit geïnstalleerd, begrenzer onbekend (10000 uit de bank telt niet); een mislukte build telt niet
build("e" * 12, R8, T0, limit=10000, rpm_end=2050)
with sqlite3.connect(DATA / "modlab.db") as db:
    db.execute("INSERT INTO jobs (id, plugin, op, status, argv, exit_code, created) VALUES (?,?,?,?,?,?,?)",
               ("f" * 12, "audio_workbench", "workbench-build", "failed", "[]", 1, T0))
(DATA / "cars").mkdir(exist_ok=True)


def index_car(code, **exhausts):
    make, model = code.split("_", 1)
    return {"code": code, "make_code": make, "model_code": model, "layout": "V8", "aspiration": "atmosferisch", "era": "", "family": "",
            "fuel": "", "source": "game", "rst_mod": False, "parts": [], "props": {}, "Exhaust_Stock": "", "Engine_Stock": "", **exhausts}


stock = "G_V8NM_X_Exh"
(DATA / "cars" / "index.json").write_text(json.dumps({"engsynth": {}, "cars": [
    index_car(LC, Exhaust_Stock=f"{LC}_Exh", Exhaust_Street=f"{LC}_Exh", Exhaust_Sport=stock, Exhaust_Race=stock),
    index_car("BMW_M3_08", Exhaust_Stock=stock)]}))

c = TestClient(app.app)
r = c.get("/api/fh6audio/cars")
check(r.status_code == 200, "lijst laadt zonder game-bron", r.text[:200])
cars = {x["code"]: x for x in r.json()["cars"]}
check(set(cars) == {LC, RS, GT, R8}, "alleen auto's met een eigen build of installatie", str(list(cars)))
lc = cars[LC]
check(lc["in_game"] and lc["installed_build"] == "a" * 12 and lc["newer"] and lc["builds"] == 2, "Lexus: v1 in de game, nieuwere klaar", str(lc))
check(lc["levels"] == ["Stock", "Street"], "hoorbaar volgens de autolijst van de game, niet volgens de build", str(lc["levels"]))
check(lc["status"] == "ok" and lc["coverage"] == 94 and lc["attention"] == 0, "Lexus: status van de build in de game", str(lc))
check(lc["restore"]["id"] == "20261222_100000" and lc["restore"]["cars"] == 1, "terugzetten: laatste die nog niet teruggezet is", str(lc["restore"]))
check(cars[RS]["status"] == "rebuild" and cars[RS]["coverage"] == round(100 * 4300 / 7500), "RS5: bereik uit het buildlog, opnieuw bouwen", str(cars[RS]))
check(cars[RS]["levels"] == ["Stock", "Street", "Sport"], "RS5: zonder autolijst de levels van de build")
check(cars[GT]["status"] == "adjust" and cars[GT]["attention"] == 2, "Mustang: aanpassen", str(cars[GT]))
check(cars[GT]["installed_build"] == "d" * 12 and cars[GT]["restore"]["cars"] == 2, "Mustang: back-up met twee auto's herkend", str(cars[GT]))
check(not cars[R8]["in_game"] and cars[R8]["coverage"] is None and cars[R8]["top"] == 2050 and cars[R8]["status"] == "unchecked" and cars[R8]["restore"] is None,
      "R8: niet in de game, zonder echte begrenzer geen percentage", str(cars[R8]))
L = f"/api/fh6audio/cars/{R8}/limiter"
check(c.post(L, json={"rpm": 8700}).json()["rpm"] == 8700, "begrenzer bewaard")
r8 = {x["code"]: x for x in c.get("/api/fh6audio/cars").json()["cars"]}[R8]
check(r8["limiter"] == 8700 and r8["coverage"] == round(100 * 2050 / 8700) and r8["status"] == "rebuild",
      "R8: met de ingevulde begrenzer blijkt het geluid te vroeg te stoppen", str(r8))
check(c.post(L, json={"rpm": 100}).status_code == 400 and c.post(L, json={"rpm": "x"}).status_code == 400, "onmogelijke begrenzer geweigerd")
c.post(L, json={"rpm": None})
check(c.get(f"/api/fh6audio/cars/{R8}").json()["limiter"] is None, "lege begrenzer: vergeten")
d = c.get(f"/api/fh6audio/cars/{LC.lower()}").json()
check(d["code"] == LC and [b["id"][0] for b in d["build_list"]] == ["b", "a"] and len(d["backups"]) == 2, "pagina: builds en back-ups", str(d)[:300])
check([k["id"] for k in d["build_list"][1]["checks"]] == ["music", "coverage"], "controles: onbekende stap en kapotte regel genegeerd")
check([k["id"] for k in d["build_list"][0]["checks"]] == ["coverage"] and not d["build_list"][0]["checked"], "zonder controles: alleen het bereik")
n = c.get("/api/fh6audio/cars/BMW_M3_08").json()
check(n["known"] and not n["builds"] and n["name"].startswith("BMW M3"), "auto zonder build uit de autolijst", str(n)[:200])
check(c.get("/api/fh6audio/cars/a%20b").status_code == 400, "ongeldige autocode geweigerd")
(DATA / "jobs" / ("b" * 12) / "cfg" / "checks.json").write_text(json.dumps({"checks": [ck("loop_pops", "build", "bad")]}))
d = c.get(f"/api/fh6audio/cars/{LC}").json()
check(d["build_list"][0]["status"] == "rebuild" and d["status"] == "ok", "nieuwe controles komen door; de status blijft die van de build in de game")

if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
    print("SKIPPED: node + playwright not found")
else:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(port)], cwd=ROOT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "/api/version", timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        if subprocess.run(["node", str(ROOT / "tests" / "ui_mycars.js")], env={**os.environ, "MODLAB_URL": url}).returncode:
            fails.append("ui_mycars.js")
    finally:
        srv.terminate()
        srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
print("ALLES OK" if not fails else f"{len(fails)} FOUT: {fails}")
sys.exit(1 if fails else 0)
