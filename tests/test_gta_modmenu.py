"""Test voor het F2-modmenu van GTA Trilogy DE: IDE-bestanden lezen (model-ID's), wapens/weer per game, het
gegevensbestand voor de add-on en de CLEO Redux-download (meerdere bestanden).

    python tests/test_gta_modmenu.py

De add-on (C++) en het CLEO Redux-brugscript (JS) hebben een eigen test: addons/gta-menu/test.sh."""
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_modmenu_data as MD  # noqa: E402
from plugins import gta_menu as MN  # noqa: E402
from plugins import gta_prereq as PQ  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


# GTA III: voertuigen in default.ide (geen vehicles.ide), met commentaar en andere secties
GTA3_DEFAULT = """# default.ide
objs
170, grenade, grenade, 1, 100, 0
172, colt45, colt45, 1, 100, 0
end
cars
90, landstal, landstal, car, LANDSTAL, LANDSTK, normal, 10, 7, 0, 250, 0.8
126, train, train, train, TRAIN, TRAIN, ignore, 10, 7, 0, 0, 1
120, predator, predator, boat, PREDATOR, PREDATOR, ignore, 10, 7, 0
end
"""
SA_VEH = """cars
411, infernus, infernus, car, INFERNUS, INFERNUS, null, ignition, 5, 0, 0, -1, 0.7, 0.7, -1
425, hunter, hunter, heli, HUNTER, HUNTER, hunter, ignore, 1, 0, 0, -1, 1.0, 1.0, -1
end
"""
SA_DEF = "weap\n348, desert_eagle, desert_eagle, colt45, 1, 50, 0\n356, m4, m4, rifle, 1, 50, 0\nend\n"

r = MD.parse_ide(GTA3_DEFAULT)
check(r["cars"] == [(90, "landstal", "car"), (120, "predator", "boat")], "GTA III: voertuigen uit default.ide, trein weggelaten")
check(r["models"]["colt45"] == 172 and r["models"]["train"] == 126, "alle modelnamen met ID (ook objs/trein)")
check(MD.parse_ide("cars\nzomaar tekst\n, , ,\nend")["cars"] == [], "rommel geeft geen voertuigen")

m = MD.merge_ide([SA_VEH, SA_DEF, "cars\n411, infernus, x, car\nend\n"])
check([c[1] for c in m["cars"]] == ["infernus", "hunter"] and m["cars"][1][2] == "heli", "SA: vehicles.ide + default.ide samen, dubbele naam één keer")
w = {t: (mid, name) for t, mid, name in MD.weapons("sa", m["models"])}
check(w[24] == (348, "Desert Eagle") and w[31][0] == 356 and w[22][0] == 0, "wapens: model-ID uit de IDE, onbekend model = 0")
check(MD.weapons("vc", {}, "en")[0][2] == "Brass knuckles", "wapennamen in het Engels")
check(len(MD.weathers("gta3")) == 4 and MD.weathers("sa", "en")[8] == (8, "Rain (SF)"), "weertypes per game")
for k in ("gta3", "vc", "sa"):
    types = [t for t, _, _, _ in MD.WEAPONS[k]]
    check(len(types) == len(set(types)) and 0 not in types, f"{k}: wapentypes uniek, geen 'ongewapend'")

# gegevensbestand: nieuwe velden, tabs uit tekst gehaald
d = MN.build_data("GTA III", "nl", 0x70, [("GUNSGUNSGUNS", "wapens", "weapons")],
                  [{"model": "landstal", "label": "Land\tstalker", "id": 90, "kind": "car"}],
                  0x71, [(2, 172, "Pistool")], [(2, "Regen")]).decode()
lines = [x.split("\t") for x in d.splitlines() if not x.startswith("#")]
check(["modkey", "113"] in lines and ["key", "112"] in lines, "F2 (modmenu) en F1 (cheats) in het bestand")
car = next(x for x in lines if x[0] == "car")
check(len(car) == 8 and car[2] == "Land stalker" and car[6:] == ["90", "car"], "autoregel met model-ID en soort, geen tab in de naam")
check(["weapon", "2", "172", "Pistool"] in lines and ["weather", "2", "Regen"] in lines, "wapen- en weerregels")
check(MN.BRIDGE.is_file() and MN.BRIDGE_NAME == "modlab-menu[mem][dll].js", "brugscript in de repo, naam met CLEO-toestemmingen")

# CLEO Redux: alle bestanden uit de zip, ontbrekend bestand = fout
it = PQ.ITEMS["cleo"]
check(it["url"].startswith("https://github.com/cleolibrary/CLEO-Redux/releases/download/") and len(it["sha256"]) == 64,
      "CLEO Redux: officiële GitHub-release met sha256")
check(("CLEO/CLEO_PLUGINS/dylib64.cleo", "CLEO/CLEO_PLUGINS/dylib64.cleo") in it["files"], "Dylib-plugin wordt mee geïnstalleerd")
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    for member, _ in it["files"]:
        z.writestr(member, b"MZ" + member.encode())
got = PQ.extract_files(b.getvalue(), it["files"])
check(set(got) == {t for _, t in it["files"]} and got["cleo_redux64.asi"] == b"MZcleo_redux64.asi", "alle bestanden uit de zip")
b2 = io.BytesIO()
with zipfile.ZipFile(b2, "w") as z:
    z.writestr("cleo_redux64.asi", b"MZ")
try:
    PQ.extract_files(b2.getvalue(), it["files"])
    check(False, "ontbrekende plugin geeft een fout")
except Exception as e:
    check("niet gevonden" in str(getattr(e, "detail", e)), "ontbrekende plugin geeft een fout")

# het image moet de add-on én het CLEO-brugscript bevatten (zonder brugscript gaf installeren een 500)
docker = (ROOT / "Dockerfile").read_text()
rel_bridge = MN.BRIDGE.relative_to(ROOT).parent.as_posix()
check(MN.BRIDGE.is_file() and f"COPY {rel_bridge}/" in docker, "Dockerfile kopieert het CLEO-brugscript")
check(f"COPY {MN.ADDON.relative_to(ROOT).parent.as_posix()}/" in docker, "Dockerfile kopieert de modmenu-add-on")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
