"""Voorbeeldpresets die met ModLab meekomen: python tests/test_reshade_examples.py

Controleert reshade/examples.json en de ini's: elk bestand bestaat, technieken staan er één keer in, TechniqueSorting is
gelijk aan Techniques, elke sectie hoort bij een actief effect, de presetcontrole geeft geen fouten, de pakketten
komen uit de lijst van de installer, en de vaste waarden van de FH6-preset van Jonas en de diepte-instellingen voor
GTA SA DE (Unreal Engine 4) kloppen. Daarna de endpoints /api/reshade/examples en /api/reshade/examples/{id}."""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from plugins import reshade as R  # noqa: E402
from plugins.reshade_ingame import lint_preset  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FOUT ") + name + (f"  ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# pakketnamen uit EffectPackages.ini van de installer (crosire/reshade-shaders, tak list)
INSTALLER_PACKAGES = {
    "Standard effects", "SweetFX by CeeJay.dk", "Legacy effects", "OtisFX by Otis_Inf", "qUINT by Marty McFly",
    "Color effects by prod80", "Insane-Shaders by Lord of Lunacy", "GShade-Shaders by Marot",
    "potatoFX by PotatoFury", "reshade-shaders by Barbatos",
}
# betaalde of niet vrij te verspreiden pakketten horen niet in een voorbeeld
FORBIDDEN_FX = ("MartysMods_RTGI", "MartysMods_RTGI.fx", "qUINT_rtgi.fx")

ex = R.load_examples()
data = json.loads((ROOT / "reshade" / "examples.json").read_text(encoding="utf-8"))
check("examples.json: elk voorbeeld geladen", len(ex) == len(data["examples"]) >= 4, len(ex))
check("examples.json: unieke id's", len({e["id"] for e in ex}) == len(ex))

for e in ex:
    text = e["path"].read_text(encoding="utf-8")
    p = R.parse_ini(text)
    g = p["global"]
    techs = [t for t in g.get("Techniques", "").split(",") if t]
    sorting = [t for t in g.get("TechniqueSorting", "").split(",") if t]
    files = {t.split("@", 1)[1] for t in techs}
    check(f"{e['id']}: geen dubbele technieken", len(techs) == len(set(techs)))
    check(f"{e['id']}: geen lege secties", all(p["sections"][s] for s in p["sections"]))
    if "jonas" in e["id"]:   # opgeruimd: geen lange sorteerlijst en geen instellingen van uitgeschakelde effecten
        check(f"{e['id']}: TechniqueSorting = Techniques", sorting == techs)
        extra = sorted(set(p["sections"]) - files - {"GLOBAL"})
        check(f"{e['id']}: geen secties van uitgeschakelde effecten", not extra, extra)
    res = lint_preset(text)
    check(f"{e['id']}: presetcontrole zonder fouten", res["ok"], [i["en"] for i in res["issues"]])
    check(f"{e['id']}: diepte omgekeerd (REVERSED=1)", res["defines"].get("RESHADE_DEPTH_INPUT_IS_REVERSED") == "1")
    unknown = [x for x in e["packages"] if x not in INSTALLER_PACKAGES]
    check(f"{e['id']}: pakketten uit de lijst van de installer", e["packages"] and not unknown, unknown)
    check(f"{e['id']}: geen betaalde shaders", not any(f in FORBIDDEN_FX for f in files))
    check(f"{e['id']}: titel en uitleg in NL en EN",
          all(e[k].get("nl") and e[k].get("en") for k in ("title", "description")))

by = {e["id"]: e for e in ex}
fh6 = R.parse_ini(by["fh6-jonas-clean"]["path"].read_text(encoding="utf-8"))
techs = fh6["global"]["Techniques"].split(",")
check("FH6 Jonas: 16 effecten, Lightroom uit", len(techs) == 16 and not any("Lightroom" in t for t in techs))
check("FH6 Jonas: volgorde begint met kleurcorrectie en eindigt met vignet",
      techs[0].startswith("prod80_01B_RT_Correct_Color@") and techs[-1] == "Vignette@Vignette.fx")
s = fh6["sections"]
check("FH6 Jonas: waarden ongewijzigd",
      s["AdaptiveFog.fx"]["FogCurve"] == "1.500000" and s["AdaptiveFog.fx"]["FogStart"] == "0.301000"
      and s["CMAA_2.fx"]["iPreset"] == "2" and s["qUINT_mxao.fx"]["MXAO_SSAO_AMOUNT"] == "0.850000"
      and s["pColors.fx"]["ShadowTintColor"] == "0.940000,0.965000,1.000000"
      and s["Vignette.fx"]["Amount"] == "-0.120000")

sa = by["gtasa-de-jonas-clean"]["path"].read_text(encoding="utf-8")
fh6_text = by["fh6-jonas-clean"]["path"].read_text(encoding="utf-8")
sa_p = R.parse_ini(sa)
diff = {(sec, k) for sec, kv in fh6["sections"].items() for k, v in kv.items() if sa_p["sections"][sec].get(k) != v}
check("SA Jonas Clean: zelfde effecten als FH6", sa_p["global"]["Techniques"] == fh6["global"]["Techniques"])
check("SA Jonas Clean: alleen nevel en DPX-verzadiging anders dan FH6 (SA heeft zelf al blauwe nevel)",
      diff == {("AdaptiveFog.fx", "MaxFogFactor"), ("AdaptiveFog.fx", "FogStart"), ("AdaptiveFog.fx", "FogColor"),
               ("DPX.fx", "Saturation")}, diff)
d = lint_preset(sa)["defines"]
check("SA: UE4-diepte (omgekeerd, niet ondersteboven, niet logaritmisch)",
      d.get("RESHADE_DEPTH_INPUT_IS_REVERSED") == "1" and d.get("RESHADE_DEPTH_INPUT_IS_UPSIDE_DOWN") == "0"
      and d.get("RESHADE_DEPTH_INPUT_IS_LOGARITHMIC") == "0")

rt = R.parse_ini(by["gtasa-de-jonas-rt"]["path"].read_text(encoding="utf-8"))
rtech = rt["global"]["Techniques"].split(",")
check("SA RT: BaBa Launcher eerst, dan GI en SSR",
      rtech[:3] == ["BaBa_Launcher@BaBa_Launcher.fx", "BaBa_GI@BaBa_GI.fx", "BaBa_SSR@BaBa_SSR.fx"])
check("SA RT: daarna de look van Jonas Clean", rtech[3:] == techs
      and all(rt["sections"][k] == sa_p["sections"][k] for k in sa_p["sections"] if k != "GLOBAL"))
check("SA RT: geen glaslaag (geen luchtreflectie als terugval, zwakke en ruwe reflecties)",
      rt["sections"]["BaBa_SSR.fx"]["EnableRayFallback"] == "0"
      and float(rt["sections"]["BaBa_SSR.fx"]["Intensity"]) <= 0.3
      and float(rt["sections"]["BaBa_SSR.fx"]["SurfaceGlossiness"]) <= 0.2)
check("SA RT: geen zonnewidget in beeld", rt["sections"]["BaBa_GI.fx"]["Show_Sun_Widget"] == "0")
check("SA RT: reflecties alleen op de grond", rt["sections"]["BaBa_SSR.fx"]["ReflectionMode"] == "0")
check("SA RT: als experimenteel gemarkeerd, Clean aanbevolen", "experimental" in by["gtasa-de-jonas-rt"]["title"]["en"] and "recommended" in by["gtasa-de-jonas-clean"]["title"]["en"])
check("SA RT: Barbatos-pakket nodig", "reshade-shaders by Barbatos" in by["gtasa-de-jonas-rt"]["packages"])

# ---------------------------------------------------------------- load_examples: foute regels overslaan
with tempfile.TemporaryDirectory() as t:
    root = Path(t) / "reshade"
    (root / "x").mkdir(parents=True)
    (root / "x" / "a.ini").write_text("Techniques=A@a.fx\n[a.fx]\nk=1\n")
    (Path(t) / "buiten.ini").write_text("Techniques=B@b.fx\n")
    (root / "examples.json").write_text(json.dumps({"examples": [
        {"id": "ok", "file": "x/a.ini"}, {"id": "buiten", "file": "../buiten.ini"},
        {"id": "weg", "file": "x/bestaat-niet.ini"}, {"id": "geen-ini", "file": "examples.json"}]}))
    got = R.load_examples(root)
    check("load_examples: alleen geldige ini binnen de map", [e["id"] for e in got] == ["ok"], [e["id"] for e in got])
    check("load_examples: technieken en .fx uit de ini", got and got[0]["effect_files"] == ["a.fx"])
    check("load_examples: zonder examples.json een lege lijst", R.load_examples(Path(t) / "leeg") == [])


# ---------------------------------------------------------------- endpoints
with tempfile.TemporaryDirectory() as t:
    class C:
        DATA = Path(t) / "data"

    app = FastAPI()
    R.register(app, C)
    c = TestClient(app)
    r = c.get("/api/reshade/examples")
    lst = r.json()
    check("GET examples: alle voorbeelden", r.status_code == 200 and len(lst) == len(ex))
    check("GET examples: geen serverpad in het antwoord", all("path" not in e for e in lst))
    check("GET examples: zonder effecten op de server is missing onbekend", all(e["missing"] is None for e in lst))
    sh = C.DATA / "reshade" / "shaders" / "eigen"
    sh.mkdir(parents=True)
    (sh / "qUINT_mxao.fx").write_text("technique MXAO {}")
    lst = {e["id"]: e for e in c.get("/api/reshade/examples").json()}
    m = lst["fh6-jonas-clean"]["missing"]
    check("GET examples: missing toont wat nog niet op de server staat",
          "qUINT_mxao.fx" not in m and "CAS.fx" in m and len(m) == 15, m)
    r = c.get("/api/reshade/examples/gtasa-de-jonas-rt")
    check("GET example: inhoud en bestandsnaam", r.status_code == 200 and r.json()["name"] == "GTASA_DE_Jonas_RT.ini"
          and r.json()["content"].startswith("PreprocessorDefinitions="))
    check("GET example: onbekend id geeft 404", c.get("/api/reshade/examples/bestaat-niet").status_code == 404)
    check("GET example: geen pad als id", c.get("/api/reshade/examples/..%2Fexamples.json").status_code == 404)

print()
if fails:
    print(f"{len(fails)} FOUT(EN): " + "; ".join(fails))
    sys.exit(1)
print("ALLES OK")
