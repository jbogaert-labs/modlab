"""GTA Eigen geluid per auto (San Andreas): tabelgegevens, slot geven/teruggeven, installeren in de CLEO-map.

Zonder game: de nep-share van test_gta.py met een extra geluid in de vrije bank COUPE_P.

    python tests/test_gta_audioslots.py"""
import io
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from plugins import ue4pak  # noqa: E402
from plugins import gta_audioslots as S  # noqa: E402
import test_gta as TG  # noqa: E402

SFX = "Gameface/Content/SanAndreas/Audio/SFX/GENRL/"


def test_image_has_files():
    docker = (ROOT / "Dockerfile").read_text()
    for f in (S.DLL, S.SCRIPT_SRC):
        assert f.is_file() and f"COPY {f.relative_to(ROOT).parent.as_posix()}/ " in docker, f
    print("OK   Dockerfile copies the DLL and the CLEO script")


def test_data():
    d = S.load_data()
    assert d["models"][445] == [87, 86], d["models"][445]               # Admiral = MERC_P / MERC_D
    assert d["banks"][87] == "MERC_P" and d["banks"][86] == "MERC_D"
    used = {b for pd in d["models"].values() for b in pd}
    slots = {s[0]: s for s in d["free_slots"]}
    assert "COUPE" in slots and slots["COUPE"][1:] == [43, 42], slots
    for name, p, dd in d["free_slots"]:                                 # vrij = door geen enkel voertuig gebruikt
        assert p not in used and dd not in used, name
        assert d["banks"][p] == f"{name}_P" and d["banks"][dd] == f"{name}_D", name
    assert all(400 <= m <= 631 for m in d["models"])
    txt = S.list_text({"445": "COUPE", "411": "NOPE", "9999": "SPORT"}, d)
    rows = [l for l in txt.splitlines() if not l.startswith("#")]
    assert rows == ["445 43 42 87 86"], txt                               # onbekend slot/model valt weg
    print("OK   gegevens: Admiral = MERC, vrije slots ongebruikt, lijst")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtaslots_"))
    share, tri = TG.make_share(tmp)
    sa = tri / "GTA San Andreas - The Definitive Edition"
    base = sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak"
    p = ue4pak.Pak(io.BytesIO(base.read_bytes()))
    files = {n: p.read(n) for n in p.entries}
    files[SFX + "COUPE_P/S_000.uexp"] = TG.synth_uexp(18000, 2.0, 120)
    base.write_bytes(TG.zlib_pak_v3(files))
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    win = sa / "Gameface/Binaries/Win64"
    cleo = win / "CLEO"

    assert c.get("/api/gta/audioslots/vc").status_code == 400
    ov = c.get("/api/gta/audioslots/sa").json()
    adm = next(x for x in ov["cars"] if x["model"] == 445)
    assert adm["bank_p"] == "GENRL/MERC_P" and adm["name"] == "admiral" and 405 in adm["shared_with"], adm
    coupe = next(s for s in ov["slots"] if s["name"] == "COUPE")
    assert coupe["sounds"] == 1 and coupe["bank_p"] == "GENRL/COUPE_P" and coupe["car"] is None, coupe
    assert all(s["sounds"] == 0 for s in ov["slots"] if s["name"] != "COUPE")
    assert not ov["files"]["script"] and not ov["running"]

    assert c.post("/api/gta/audioslots/sa/assign", json={"model": "x"}).status_code == 400
    assert c.post("/api/gta/audioslots/sa/assign", json={"model": 449}).status_code == 404     # tram: geen motorbank
    assert c.post("/api/gta/audioslots/sa/assign", json={"model": 445, "slot": "SPORT"}).status_code == 409
    r = c.post("/api/gta/audioslots/sa/assign", json={"model": 445})
    assert r.status_code == 200 and r.json()["slot"] == "COUPE", r.text
    assert c.post("/api/gta/audioslots/sa/assign", json={"model": 445}).json()["slot"] == "COUPE"  # al toegewezen
    own = modlab.C.gta_audioslots.original_bank        # the level of a slot follows the bank the car had
    assert own("sa", "GENRL/COUPE_P") == "GENRL/MERC_P" and own("sa", "GENRL/COUPE_D") == "GENRL/MERC_D"
    assert own("sa", "GENRL/SPORT_P") is None and own("sa", "GENRL/MERC_P") is None and own("vc", "GENRL/COUPE_P") is None
    assert c.post("/api/gta/audioslots/sa/assign", json={"model": 411}).status_code == 409        # geen slot meer vrij

    plan = c.post("/api/gta/audioslots/sa/install", json={}).json()
    assert plan["dry_run"] and plan["cars"] == 1 and not plan["remove"] and "445 43 42 87 86" in plan["list"], plan
    assert plan["warnings"] and "CLEO Redux" in plan["warnings"][0]["nl"] and not cleo.exists()
    r = c.post("/api/gta/audioslots/sa/install", json={"dry_run": False})
    assert r.status_code == 200, r.text
    assert (cleo / S.DLL_NAME).read_bytes() == S.DLL.read_bytes()
    assert (cleo / S.SCRIPT_NAME).read_bytes() == S.SCRIPT_SRC.read_bytes()
    assert "445 43 42 87 86" in (cleo / S.LIST_NAME).read_text()
    bid = r.json()["backup"]
    assert (share / "Games/ModLab-backups/gta-trilogy" / bid / "manifest.json").is_file()
    st = c.get("/api/gta/audioslots/sa").json()
    assert st["files"]["script"] and st["files"]["dll"] and st["files"]["list"], st["files"]
    assert next(x for x in st["cars"] if x["model"] == 445)["slot"] == "COUPE"
    assert next(s for s in st["slots"] if s["name"] == "COUPE")["car"] == 445

    # slot teruggeven -> installeren haalt alles weg
    assert c.post("/api/gta/audioslots/sa/release", json={"model": 445}).json()["assigned"] == {}
    plan = c.post("/api/gta/audioslots/sa/install", json={}).json()
    assert plan["remove"] and plan["cars"] == 0
    r = c.post("/api/gta/audioslots/sa/install", json={"dry_run": False})
    assert r.status_code == 200, r.text
    assert not any((cleo / n).exists() for n in (S.DLL_NAME, S.SCRIPT_NAME, S.LIST_NAME))
    assert json.loads((tmp / "data/gta/audioslots/sa.json").read_text()) == {"assigned": {}}
    print("OK   app: overzicht, slot geven/teruggeven, installeren en weghalen met back-up")


if __name__ == "__main__":
    test_image_has_files()
    test_data()
    test_app()
    print("alles OK")
