"""'Bestaande mod aanpassen' voor traag optrekken (POST /api/game/slow-climb-fix), december 2026.

    python tests/test_slow_climb_fix.py

Lokale game-map met gegenereerde banken (geen game-bestanden):
- een eigen bank met rustige lussen tot de begrenzer: wordt aangepast (blend 934/1150, GranularBalanceMin 0), de rest
  van de xml blijft byte voor byte gelijk (BOM, CRLF), met een back-up vooraf;
- een eigen bank waarvan lussen en sweep maar tot 2000 rpm gaan (R8 JB-mods): 'opnieuw bouwen', niet aangepast,
  ook al dekt hij zijn eigen sweep;
- zonder begrenzer: niet aanpassen (de eigen sweep telt niet);
- een bank van de game: nooit aangeraakt;
- dry_run (standaard) schrijft niets.
"""
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "vendor" / "fh6synth"
TMP = Path(tempfile.mkdtemp(prefix="modlab_slowclimb_"))
GAME = TMP / "game"
os.environ["MODLAB_DATA"] = str(TMP / "data")
os.environ["MODLAB_GAME_REF"] = str(GAME)
os.environ["MODLAB_TOOL"] = str(TOOL)
os.environ["MODLAB_TELEMETRY_PORT"] = "0"
os.environ.setdefault("MODLAB_AUTH", "off")
sys.path.insert(0, str(ROOT))

from plugins import audio_core as AC  # noqa: E402

M = AC.msadpcm
fails = []


def check(cond, msg):
    print(("OK   " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


def loop(rpm, n_cyc=24):
    n = int(round(120 * 48000 / rpm))
    cyc = (np.sin(2 * np.pi * np.arange(n) * 4 / n) * 9000).astype(np.int16)
    return M.encode(np.tile(cyc, n_cyc))


def bank_zip(rpms):
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        for i, r in enumerate(rpms, 1):
            z.writestr(f"Acc_{i:02d}_Acc_{r}_ADPCM.wav", loop(r))
    return bio.getvalue()


XML = ("\ufeff<?xml version=\"1.0\" encoding=\"utf-8\"?>\r\n<EngineSynthParameters>\r\n  <Channel MasterVolume=\"1.69\" "
       "LoopRPMRate=\"600\" GranularRPMRate=\"800\" MaxXFadeRPMRange=\"2000\" MinRPM=\"850\" MaxRPM=\"10000\" />\r\n"
       "  <GranularBalanceMinCurve>\r\n    <Point Key=\"0\" Value=\"0\" />\r\n    <Point Key=\"2663\" Value=\"0\" />\r\n"
       "    <Point Key=\"2664\" Value=\"1\" />\r\n    <Point Key=\"10000\" Value=\"1\" />\r\n  </GranularBalanceMinCurve>\r\n"
       "</EngineSynthParameters>\r\n").encode("utf-8")


def car_xml(bank, game_bank):
    return ("\ufeff<?xml version='1.0' encoding='utf-8'?>\r\n<ModularCar>\r\n  <GranularEngine>\r\n"
            f'    <Channel Name="Engine" Stock="{game_bank}" Street="{game_bank}" Sport="{game_bank}" Race="{game_bank}" />\r\n'
            f'    <Channel Name="Exhaust" Stock="{bank}" Street="{bank}" Sport="{bank}" Race="G_V8_Race_1_Exh" />\r\n'
            "  </GranularEngine>\r\n</ModularCar>\r\n").encode("utf-8")


def setup():
    for d in ("media/Audio/ModularCars", "media/Audio/EngineSynth", "mediapc/Audio/ModularCars", "mediapc/Audio/EngineSynth"):
        (GAME / d).mkdir(parents=True)
    (GAME / "forzahorizon6.exe").write_bytes(b"MZ")
    (GAME / "zipmanifest.user.xml").write_bytes(b"\xef\xbb\xbf<ZipFiles>\r\n</ZipFiles>\r\n")
    pe, mc = GAME / "mediapc/Audio/EngineSynth", GAME / "mediapc/Audio/ModularCars"
    (pe / "TST_Good_20_Exh.zip").write_bytes(bank_zip([2000, 3000, 4000, 5000, 6000, 7000]))
    (pe / "TST_Good_20_Exh.xml").write_bytes(XML)
    (pe / "TST_Short_20_Exh.zip").write_bytes(bank_zip([1500, 1850, 2000]))
    (pe / "TST_Short_20_Exh.xml").write_bytes(XML)
    (pe / "G_V8_Street_1_Eng.xml").write_bytes(XML)
    (mc / "TST_Good_20-Engine.xml").write_bytes(car_xml("TST_Good_20_Exh", "G_V8_Street_1_Eng"))
    (mc / "TST_Short_20-Engine.xml").write_bytes(car_xml("TST_Short_20_Exh", "G_V8_Street_1_Eng"))


def main():
    setup()
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    pe = GAME / "mediapc/Audio/EngineSynth"

    r = c.post("/api/game/slow-climb-fix", json={"vehicle": "TST_Good_20", "limiter_rpm": 7200}).json()
    rows = {b["bank"]: b for b in r.get("cars", [{}])[0].get("banks", [])}
    check(r.get("dry_run") and rows.get("TST_Good_20_Exh", {}).get("action") == "patch"
          and (pe / "TST_Good_20_Exh.xml").read_bytes() == XML, f"dry_run: plan 'patch', niets geschreven ({r})")
    check(rows.get("G_V8_Street_1_Eng", {}).get("action") == "skip", "bank van de game: overgeslagen")

    r = c.post("/api/game/slow-climb-fix", json={"vehicle": "TST_Good_20"}).json()
    check({b["bank"]: b for b in r["cars"][0]["banks"]}["TST_Good_20_Exh"]["action"] == "rebuild",
          "zonder begrenzer niet aanpassen (de eigen sweep telt niet)")

    r = c.post("/api/game/slow-climb-fix", json={"vehicle": "TST_Short_20", "limiter_rpm": 8700, "dry_run": False}).json()
    row = {b["bank"]: b for b in r["cars"][0]["banks"]}["TST_Short_20_Exh"]
    check(row["action"] == "rebuild" and "2000 van ~8700" in row["reason"] and (pe / "TST_Short_20_Exh.xml").read_bytes() == XML
          and "backup" not in r["cars"][0], f"lussen tot 2000 bij begrenzer 8700: opnieuw bouwen, niets geschreven ({row})")

    r = c.post("/api/game/slow-climb-fix", json={"vehicle": "TST_Good_20", "limiter_rpm": 7200, "dry_run": False})
    j = r.json()
    new = (pe / "TST_Good_20_Exh.xml").read_bytes()
    want = (XML.replace(b'LoopRPMRate="600"', b'LoopRPMRate="934"').replace(b'GranularRPMRate="800"', b'GranularRPMRate="1150"')
            .replace(b'    <Point Key="2663" Value="0" />\r\n    <Point Key="2664" Value="1" />\r\n    <Point Key="10000" Value="1" />',
                     b'    <Point Key="10000" Value="0" />'))
    check(r.status_code == 200 and new == want, f"aangepast: alleen blend en GranularBalanceMin, BOM en CRLF behouden ({j})")
    check(bool(j["cars"][0].get("backup")) and (pe / "G_V8_Street_1_Eng.xml").read_bytes() == XML, "back-up gemaakt, game-bank ongemoeid")
    # reeks: één back-up per auto, het kenmerk van de reeks in elk label
    (pe / "TST_Good_20_Exh.xml").write_bytes(XML)
    (pe / "TST_Two_20_Exh.zip").write_bytes((pe / "TST_Good_20_Exh.zip").read_bytes())
    (pe / "TST_Two_20_Exh.xml").write_bytes(XML)
    (GAME / "mediapc/Audio/ModularCars/TST_Two_20-Engine.xml").write_bytes(car_xml("TST_Two_20_Exh", "G_V8_Street_1_Eng"))
    j = c.post("/api/game/slow-climb-fix", json={"vehicles": [{"vehicle": "TST_Good_20", "limiter_rpm": 7200},
                                                               {"vehicle": "TST_Two_20", "limiter_rpm": 7200}],
                                                 "dry_run": False, "series": "test-reeks"}).json()
    ids = [x.get("backup") for x in j["cars"]]
    labels = [c.get("/api/backupall/list").json()] if ids[0] else []
    check(len(set(ids)) == 2 and all(ids) and j["series"] == "test-reeks" and "test-reeks" in str(labels),
          f"reeks: een back-up per auto, kenmerk in het label ({ids})")
    r2 = c.post("/api/game/slow-climb-fix", json={"vehicle": "TST_Good_20", "limiter_rpm": 7200}).json()
    check({b["bank"]: b for b in r2["cars"][0]["banks"]}["TST_Good_20_Exh"]["action"] == "none", "tweede keer: niets meer te doen")
    if fails:
        print(f"\n{len(fails)} FOUT(EN)")
        sys.exit(1)
    print("\ntrage-klimaanpassing: alles geslaagd")


if __name__ == "__main__":
    main()
