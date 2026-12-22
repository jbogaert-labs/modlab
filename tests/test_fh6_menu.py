"""Test voor plugins/fh6_menu.py (FH6 Menu: ReShade-add-on, alleen offline).

    python tests/test_fh6_menu.py

De add-on zelf heeft een eigen test zonder Windows: addons/fh6-menu/test.sh."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from plugins import fh6_menu as M  # noqa: E402
from plugins.fh6_cars import LocalFS  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


FOUND = """# door het menu
exe\t6650aaaa-00010000
addr\t6640bbbb-00010000\tPositie\tpos\t1F00\t70,30
addr\t6650aaaa-00010000\tPositie\tpos\t2000\t80,30
addr\t6650aaaa-00010000\tTijd\tfloat\t3000\t10
addr\t6650aaaa-00010000\tKapot\tonbekend\t1\t1
loc\tThuis\t1.5\t2\t-3
loc\tFout\tx\t2\t3
"""

# ------------------------------------------------------------------ pure functies
f = M.parse_found(FOUND)
check(f["exe"] == "6650aaaa-00010000", "huidige gameversie gelezen")
check(set(f["versions"]) == {"6640bbbb-00010000", "6650aaaa-00010000"}, "oude versie blijft bewaard")
check([r["chain"] for r in f["versions"]["6650aaaa-00010000"]] ==
      ["forzahorizon6.exe+2000 > +80 > +30", "forzahorizon6.exe+3000 > +10"], "ketens als tekst, onbekende soort genegeerd")
check(f["locations"] == [{"name": "Thuis", "x": 1.5, "y": 2.0, "z": -3.0}], "locaties, kapotte regel genegeerd")

d = M.build_data("en", 0x71, "http://192.0.2.5:8080\tack\t1", True).decode()
lines = [x.split("\t") for x in d.splitlines() if not x.startswith("#")]
check(["lang", "en"] in lines and ["key", "113"] in lines and ["ack", "1"] in lines, "gegevensbestand: taal, toets, ack")
check(["url", "http://192.0.2.5:8080 ack 1"] in lines, "tab in het adres kan geen extra regel maken")
check(["dataout", "1"] in lines and ["dataout_port", "5685"] in lines, "ModLab-telemetrie standaard aan op poort 5685")
check(["dataout", "0"] in [x.split("\t") for x in M.build_data("nl", 0x71, "", True, dataout=False).decode().splitlines()],
      "ModLab-telemetrie uit te zetten")
check(["ack", "0"] in [x.split("\t") for x in M.build_data("nl", 0x71, "", False).decode().splitlines()], "ack 0 zonder bevestiging")

# ------------------------------------------------------------------ API
with tempfile.TemporaryDirectory() as t:
    tmp = Path(t)
    game = tmp / "game"
    (game / "media").mkdir(parents=True)
    (game / "forzahorizon6.exe").write_bytes(b"MZ")
    (game / "dxgi.dll").write_bytes(b"rs")
    (game / M.FOUND_NAME).write_text(FOUND)
    addon = tmp / "vendor" / M.ADDON_NAME
    addon.parent.mkdir()
    addon.write_bytes(b"MZ-addon")
    M.ADDON = addon
    data = tmp / "data"
    data.mkdir()

    class C:
        DATA = data
        game_fs = staticmethod(lambda: LocalFS(game))

    app = FastAPI()
    M.register(app, C)
    cl = TestClient(app)

    s = cl.get("/api/fh6/menu/status").json()
    check(s["addon"] and s["game"]["reshade"] and not s["game"]["installed"], f"status: add-on, ReShade, niet geïnstalleerd {s.get('error')}")
    check(s["found"]["source"] == "game" and (data / "fh6menu" / M.FOUND_NAME).is_file(), "found-bestand gelezen en bewaard")
    check("ban" in s["warning"]["nl"].lower() and "ban" in s["warning"]["en"].lower(), "banwaarschuwing NL/EN")

    check(cl.post("/api/fh6/menu/config", json={"key": "F13"}).status_code == 400, "foute toets geweigerd")
    check(cl.post("/api/fh6/menu/config", json={"url": "javascript:alert(1)"}).status_code == 400, "fout adres geweigerd")
    c = cl.post("/api/fh6/menu/config", json={"key": "F3", "lang": "en", "url": "http://modlab.local:8080/"}).json()
    check(c["key"] == "F3" and c["url"] == "http://modlab.local:8080", "instellingen bewaard")

    p = cl.post("/api/fh6/menu/install", json={}).json()
    check(p["dry_run"] and not (game / M.ADDON_NAME).exists(), "standaard alleen een plan")
    r = cl.post("/api/fh6/menu/install", json={"dry_run": False})
    check(r.status_code == 400 and not (game / M.ADDON_NAME).exists(), "zonder bevestiging geen installatie")
    r = cl.post("/api/fh6/menu/install", json={"dry_run": False, "ack": True})
    check(r.status_code == 200 and (game / M.ADDON_NAME).read_bytes() == b"MZ-addon", f"geïnstalleerd {r.text[:200]}")
    txt = (game / M.DATA_NAME).read_text()
    check("key\t114" in txt and "lang\ten" in txt and "url\thttp://modlab.local:8080" in txt and "ack\t1" in txt,
          "gegevensbestand naast de add-on")

    r = cl.post("/api/fh6/menu/toggle", json={"enabled": False}).json()
    check(not r["enabled"] and (game / (M.ADDON_NAME + ".off")).exists(), "uitzetten hernoemt naar .off")
    r = cl.post("/api/fh6/menu/install", json={"dry_run": False, "ack": True}).json()
    check(r["state"]["enabled"] and not (game / (M.ADDON_NAME + ".off")).exists(), "opnieuw installeren zet het weer aan")

    r = cl.post("/api/fh6/menu/uninstall", json={"dry_run": False}).json()
    check(not (game / M.ADDON_NAME).exists() and not (game / M.DATA_NAME).exists() and (game / M.FOUND_NAME).exists(),
          "verwijderen laat de gevonden adressen staan")
    (game / M.FOUND_NAME).unlink()
    cl.post("/api/fh6/menu/install", json={"dry_run": False, "ack": True})
    check((game / M.FOUND_NAME).read_text() == FOUND, "bewaarde kopie wordt teruggezet bij installeren")

    (game / "dxgi.dll").unlink()
    p = cl.post("/api/fh6/menu/install", json={}).json()
    check(any("ReShade" in w["nl"] for w in p["warnings"]), "waarschuwing zonder ReShade")
    cl.post("/api/fh6/menu/config", json={"url": "http://localhost:8080"})
    p = cl.post("/api/fh6/menu/install", json={}).json()
    check(any("LAN" in w["nl"] for w in p["warnings"]), "waarschuwing voor localhost")

# ------------------------------------------------------------------ ReShade with full add-on support
import io as _io  # noqa: E402
import zipfile as _zf  # noqa: E402

with tempfile.TemporaryDirectory() as t:
    tmp = Path(t)
    game = tmp / "game"
    game.mkdir()
    (game / "forzahorizon6.exe").write_bytes(b"MZ")
    (game / "dxgi.dll").write_bytes(b"MZ-gewone-reshade")
    (game / "ReShade.log").write_text(
        "old run\nInitializing crosire's ReShade version '6.8.0'\nSearching for add-ons (*.addon64)\n"
        "WARN | Skipped loading add-on from 'x\\modlab_fh6_menu.addon64' because this build of ReShade has only "
        "limited add-on functionality.\n")
    data = tmp / "data"
    data.mkdir()
    buf = _io.BytesIO()
    with _zf.ZipFile(buf, "w") as z:
        z.writestr("ReShade64.dll", b"MZ-addon-reshade")
    setup = b"MZ-stub" + buf.getvalue()
    calls = []

    class C2:
        DATA = data
        game_fs = staticmethod(lambda: LocalFS(game))

        @staticmethod
        def gta_prereq_fetch(url):
            calls.append(url)
            return setup

    app = FastAPI()
    M.register(app, C2)
    cl = TestClient(app)
    s = cl.get("/api/fh6/menu/status").json()
    check(s["game"]["reshade_build"] == "limited", "gewone ReShade herkend uit ReShade.log")
    p = cl.post("/api/fh6/menu/install", json={}).json()
    check(any("full add-on" in w["en"] for w in p["warnings"]), "installatieplan waarschuwt voor gewone ReShade")
    p = cl.post("/api/fh6/menu/reshade", json={}).json()
    check(p["dry_run"] and (game / "dxgi.dll").read_bytes() == b"MZ-gewone-reshade" and not calls,
          "ReShade: standaard alleen een plan, niets gedownload")
    r = cl.post("/api/fh6/menu/reshade", json={"dry_run": False})
    check(r.status_code == 200 and (game / "dxgi.dll").read_bytes() == b"MZ-addon-reshade", f"add-on-ReShade gezet {r.text[:200]}")
    bk = r.json()["backup"]
    check(bk and (data / "fh6menu" / "reshade-backup" / bk).read_bytes() == b"MZ-gewone-reshade", "oude dxgi.dll bewaard")
    check(calls == [M.RESHADE["url"]], "gedownload van reshade.me")
    s = cl.get("/api/fh6/menu/status").json()
    check(s["game"]["reshade_build"] == "full", "na het zetten: volledige add-on-ondersteuning (log nog oud)")
    cl.post("/api/fh6/menu/reshade", json={"dry_run": False})
    check(len(calls) == 1, "tweede keer uit de cache")
    r = cl.post("/api/fh6/menu/reshade", json={"dry_run": False, "restore": True})
    check(r.status_code == 200 and (game / "dxgi.dll").read_bytes() == b"MZ-gewone-reshade", "terugzetten werkt")
    check(cl.get("/api/fh6/menu/status").json()["game"]["reshade_build"] == "limited", "na terugzetten weer gewoon")

    # geluidsopnames van het menu
    sys.path.insert(0, str(ROOT / "tests"))
    from test_fh6_ingame_rec import recording
    wav, csvt = recording()
    (game / "modlab-audio").mkdir()
    (game / "modlab-audio" / "rec_20261221_150000.wav").write_bytes(wav)
    (game / "modlab-audio" / "rec_20261221_150000.csv").write_text(csvt)
    (game / "modlab-audio" / "rec_20261221_150500.wav").write_bytes(recording(gap=True)[0])
    (game / "modlab-audio" / "rec_20261221_150500.csv").write_text(csvt)
    lst = cl.get("/api/fh6/menu/recordings").json()["recordings"]
    check([x["name"] for x in lst] == ["rec_20261221_150500", "rec_20261221_150000"] and lst[0]["csv"], "opnames gelijst")
    r = cl.post("/api/fh6/menu/recordings/analyze", json={"name": "rec_20261221_150500", "ref": "rec_20261221_150000"}).json()
    check(r["report"]["ok"] and any(x["kind"] == "gap" for x in r["report"]["findings"]) and r["compare"]["ok"],
          "opname geanalyseerd en vergeleken")
    check((data / "fh6menu" / "recordings" / "rec_20261221_150500.json").is_file(), "analyse bewaard")
    check(cl.post("/api/fh6/menu/recordings/analyze", json={"name": "../x"}).status_code == 400, "foute naam geweigerd")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
