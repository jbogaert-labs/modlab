"""GTA V-automod: cookset maken om het model van een GTA V-auto echt in GTA Trilogy DE te krijgen.

Waarom een cookset op Windows en niet in de Unreal-container van ModLab (plugins/unreal_engine.py): de game leest
alleen gecookte Unreal 4.26-bestanden voor Windows, en daarvoor moeten de shaders van de materialen voor DirectX
(PCD3D_SM5) gecompileerd worden. Dat kan de Linux-editor niet; cooken voor Windows moet op Windows. ModLab zet daarom
alles klaar wat op Windows nodig is, in een map op de game-pc (naast de game, via de gedeelde map):

    <game>/ModLab-cook/<doelauto>/
        cook.bat, cook.ps1          dubbelklikken: importeren -> cooken -> pak (log in out/cook.log)
        find-ue.ps1                 Unreal Engine 4.26 zoeken (UE4_ROOT, register, Epic Launcher, gewone mappen)
        Gameface.uproject, Config/  leeg werkproject met de projectnaam van de game (paden /Game/... = Gameface/Content)
        modlab/vehicle.json         doelpaden, materialen
        modlab/car.fbx              het GTA V-model op het skelet van de doelauto (plugins/gta5/fbx.py)
        modlab/textures/*.png       de texturen van de mod
        modlab/cook_vehicle.py      Unreal-Python: importeren, materialen, skelet/PhysicsAsset hernoemen
        out/                        hier komt de pak; ModLab installeert hem daarna via Auto's vervangen

Nodig op Windows: Unreal Engine 4.26 (Epic Games Launcher). Wat niet zeker is tot het in de game getest is: of de game
het nieuwe skelet en de PhysicsAsset aanvaardt, de draairichting (yaw) en de schaal; de materialen zijn eenvoudig
(geen lak die de game van kleur kan veranderen, geen lichten die aangaan).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from plugins.gta5 import carfit, export, fbx

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "addons" / "unreal"
TEMPLATE_FILES = ["cook.bat", "cook.ps1", "find-ue.ps1", "Gameface.uproject", "Config/DefaultGame.ini", "Config/DefaultEngine.ini"]
SKR_RE = re.compile(r"^Gameface/Content/(.+)/(SKR_[A-Za-z0-9]+)\.uasset$", re.I)
DIR_NAME = "ModLab-cook"
HELPER_DIR = "_helper"
HELPER_VERSION = "7"     # gelijk aan $Version in modlab-helper.ps1; ophogen bij elke wijziging aan het hulpje
HELPER_FILES = ["modlab-helper.ps1", "install-helper.ps1", "install-helper.bat", "uninstall-helper.bat"]


def slug(s, fallback="x"):
    out = re.sub(r"[^A-Za-z0-9_-]+", "_", s or "").strip("_-")[:50]
    return out or fallback


def target_paths(target: str, assets) -> dict:
    """Paden van de doelauto in het project: content_dir (/Game/...), mesh, skeleton, physics, base (pakpad zonder
    extensie). assets = bestanden van de auto in de game (target_assets)."""
    assets = assets or []
    mesh = next((m for m in (SKR_RE.match(a) for a in assets)
                 if m and m.group(2).lower() == f"skr_{target}".lower()), None)
    if mesh is None:
        raise ValueError(f"het model SKR_{target}.uasset staat niet bij de bestanden van deze auto")
    folder, name = mesh.group(1), mesh.group(2)
    low = {a.lower() for a in assets}
    skel = f"{name}_skel"
    phys = f"{name}_Physics"
    return {"content_dir": f"/Game/{folder}", "mesh": name,
            "skeleton": skel, "physics": phys if f"gameface/content/{folder}/{phys}.uasset".lower() in low else None,
            "base": f"Gameface/Content/{folder}/{name}",
            "has_skel": f"gameface/content/{folder}/{skel}.uasset".lower() in low}


def material_specs(model, texture_files: dict) -> list:
    """Per materiaal van het model: naam (zoals in car.fbx), soort, textuur (PNG in de set) of kleur."""
    out = []
    for m in model.materials:
        diff = (m.textures.get("diffuse") or "").lower()
        tint = export.material_tint(m)
        out.append({"name": fbx.material_name(m), "kind": m.kind, "paint": export.paint_slot(m),
                    "texture": texture_files.get(diff), "color": [round(float(c), 4) for c in tint[:3]]})
    return out


def _crlf(b: bytes) -> bytes:
    return b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def build(model, textures: dict, target: str, assets, target_info: dict | None, yaw: float = 0.0,
          source: str = "", label: str = "", paint=None) -> dict:
    """{'files': {pad in de set: bytes}, 'info': {...}} — alles wat in <game>/ModLab-cook/<doel>/ komt."""
    paths = target_paths(target, assets)
    bones = (target_info or {}).get("bones")
    fitted, fit_warning = None, None
    if not yaw:                                 # cars: the size of the game, doors, separate wheels, damaged parts
        try:
            scratches = any("vehiclescratch" in (x.get("material") or "").lower()
                            for x in (target_info or {}).get("materials") or [])
            fitted = carfit.fit(model, bones, (target_info or {}).get("sockets"), scratches)
        except ValueError as e:
            fit_warning = str(e)
    if fitted:
        model, rig = fitted["model"], fitted["rig"]
    else:
        rig = fbx.build_rig(model, [{"name": b["name"], "parent": b["parent"]} for b in bones] if bones else None, yaw)
    files, tex_files = {}, {}
    used = {(m.textures.get("diffuse") or "").lower() for m in model.materials}
    for key, t in sorted(textures.items()):
        if key not in used or not getattr(t, "supported", False):
            continue
        try:
            png = t.png()
        except Exception:  # noqa: BLE001 - een textuur die niet te lezen is: dat materiaal krijgt een kleur
            continue
        rel = f"textures/{slug(t.name, 'textuur')}.png"
        files["modlab/" + rel] = png
        tex_files[key] = rel
    mats = material_specs(model, tex_files)
    for m in mats:                              # fixed colour chosen for the main paint (linear 0..1), else the game's paint
        if paint is not None and m["paint"] == 1:
            m["color"] = [round(float(c), 4) for c in paint]
    stem = slug(f"{source or 'mod'}-{target}")
    cfg = {"content_dir": paths["content_dir"], "mesh": paths["mesh"], "skeleton": paths["skeleton"],
           "physics": paths["physics"], "material_dir": f"{paths['content_dir']}/ModLab_{target}",
           "fbx": "car_bin.fbx", "fbx_alt": ["car_arm.fbx", "car.fbx"], "materials": mats, "material_mode": "game", "pak_name": f"{stem}.pak", "yaw": yaw, "label": label,
           "source": source, "target": target,
           "skeleton_from_game": rig["from_game"], "bones": [b["name"] for b in rig["bones"]],
           "target_slots": (target_info or {}).get("materials")}
    # drie keer hetzelfde model: binair (zoals Blender, wat Unreal het best leest), binair onder een 'Armature'-knoop
    # zoals Blender een skelet schrijft, en ASCII. Het cooken probeert ze in die volgorde en meldt welke lukte.
    files["modlab/car_bin.fbx"] = fbx.to_fbx_binary(model, rig, yaw)
    files["modlab/car_arm.fbx"] = fbx.to_fbx_binary(model, rig, yaw, armature=True)   # zoals Blender: onder 'Armature'
    files["modlab/car.fbx"] = fbx.to_fbx(model, rig, yaw).encode("utf-8")
    files["modlab/vehicle.json"] = json.dumps(cfg, indent=1, ensure_ascii=False).encode("utf-8")
    files["modlab/cook_vehicle.py"] = (TEMPLATE / "cook_vehicle.py").read_bytes()
    for rel in TEMPLATE_FILES:
        data = (TEMPLATE / rel).read_bytes()
        files[rel] = _crlf(data) if rel.endswith((".bat", ".ps1", ".ini")) else data
    files["LEESMIJ.txt"] = _crlf(README.format(label=label or source, target=target, pak=cfg["pak_name"]).encode("utf-8"))
    cfg["glass"] = {"MI_" + m["name"]: m["kind"] for m in mats if m["kind"] in ("glass", carfit.GLASS_BROKEN, carfit.SCRATCH)}
    cfg["fitted"] = bool(fitted)
    cfg["seats"] = (fitted or {}).get("seats") or {}
    cfg["paint"] = {"MI_" + m["name"]: m["paint"] for m in mats if m["kind"] == "paint" and m["paint"]}
    cfg["paint_mode"] = "game" if paint is None else "fixed"
    files["modlab/vehicle.json"] = json.dumps(cfg, indent=1, ensure_ascii=False).encode("utf-8")
    warnings = list((target_info or {}).get("warnings") or [])
    if fit_warning:
        warnings.append(fit_warning)
    if not rig["from_game"]:
        warnings.append({"nl": "Het skelet van de doelauto kon niet uit de game gelezen worden: het model krijgt de "
                               "standaardbotten (chassis_dummy, wheel_..._dummy ...). Wielen en deuren werken misschien "
                               "niet.",
                         "en": "The skeleton of the target car could not be read from the game: the model gets the "
                               "standard bones (chassis_dummy, wheel_..._dummy ...). Wheels and doors may not work."})
    if rig["unmapped_parts"]:
        warnings.append({"nl": f"{len(rig['unmapped_parts'])} onderdelen zonder bijpassend bot hangen aan de "
                               f"carrosserie: {', '.join(rig['unmapped_parts'][:12])}",
                         "en": f"{len(rig['unmapped_parts'])} parts without a matching bone hang on the body: "
                               f"{', '.join(rig['unmapped_parts'][:12])}"})
    return {"files": files, "info": {"pak_name": cfg["pak_name"], "paths": paths, "materials": len(mats),
                                     "textures": len(tex_files), "bones": len(rig["bones"]),
                                     "mapped": rig["mapped"], "unmapped_parts": rig["unmapped_parts"],
                                     "skeleton_from_game": rig["from_game"], "warnings": warnings,
                                     "scale": round(fitted["scale"], 3) if fitted else None},
            "wheel": fitted["wheel"] if fitted else []}


README = """ModLab - auto cooken voor GTA Trilogy DE
========================================

{label} -> vervangt {target}

1. Installeer Unreal Engine 4.26 via de Epic Games Launcher (eenmalig, gratis). Staat hij op een ongewone plek,
   zet dan de omgevingsvariabele UE4_ROOT op die map (de map met Engine\\Binaries\\Win64\\UE4Editor-Cmd.exe).
2. Dubbelklik cook.bat in deze map. De eerste keer duurt het lang (shaders compileren).
3. Klaar? Dan staat out\\{pak} hier. Ga in ModLab naar GTA V-automod en druk op 'Gecookte pak installeren'
   (ModLab zet hem met back-up in Content\\Paks\\~mods).

Log: out\\cook.log. Deze map mag je daarna weggooien.
Experimenteel: de materialen zijn eenvoudig en of de game het nieuwe skelet aanvaardt is nog niet getest.

English: install Unreal Engine 4.26 (Epic Games Launcher), double-click cook.bat, then in ModLab (GTA V automod)
press 'Install cooked pak'. Log: out\\cook.log. Experimental, not tested in the game yet.
"""


def _win_text(rel: str, data: bytes) -> bytes:
    """Windows-tekstbestand: CRLF, en .ps1 met BOM (anders leest PowerShell 5 é/ë verkeerd)."""
    data = _crlf(data)
    if rel.endswith(".ps1") and not data.startswith(b"\xef\xbb\xbf"):
        data = b"\xef\xbb\xbf" + data
    return data


def helper_files() -> dict:
    """Bestanden voor <game>/ModLab-cook/_helper/: het hulpje, de installatie en een eigen kopie van het
    projectsjabloon en de cook-scripts (het hulpje voert alleen die kopie uit, nooit iets uit een cookset)."""
    files = {}
    for rel in HELPER_FILES:
        files[rel] = _win_text(rel, (TEMPLATE / "helper" / rel).read_bytes())
    for rel in ["cook.ps1", "find-ue.ps1", "cook_vehicle.py", "Gameface.uproject", "Config/DefaultGame.ini", "Config/DefaultEngine.ini"]:
        data = (TEMPLATE / rel).read_bytes()
        files["template/" + rel] = _win_text(rel, data) if rel.endswith((".ps1", ".ini")) else data
    files["LEESMIJ.txt"] = _crlf(HELPER_README.encode("utf-8"))
    return files


def read_helper(text: str) -> dict:
    """helper.txt van het hulpje -> {'version', 'seen' (ISO, UTC), 'ue', en als Unreal niet gevonden is 'tried':
    de geprobeerde plekken, gescheiden door ' | '}."""
    out = {}
    for line in (text or "").splitlines():
        if "\t" in line:
            k, v = line.split("\t", 1)
            out[k.strip()] = v.strip()
    return out


HELPER_README = """ModLab-hulpje (eenmalig installeren)
==================================

Dubbelklik install-helper.bat. Het hulpje draait daarna verborgen op de achtergrond en start vanzelf bij het
aanmelden. Als je in ModLab (GTA V-automod) op 'Model in de game zetten' drukt, cookt het hulpje de auto met
Unreal Engine 4.26 en ModLab installeert de pak. Je hoeft niets meer te dubbelklikken.

Nodig: Unreal Engine 4.26 via de Epic Games Launcher (eenmalig, gratis). Het hulpje zoekt hem via UE4_ROOT, het
register, de lijst van de Epic Games Launcher en de gewone mappen (ook C:\\Users\\<naam>\\Epic Games\\UE_4.26).
Niet gevonden? Zet UE4_ROOT op de map, bv. in PowerShell:
    [Environment]::SetEnvironmentVariable('UE4_ROOT', 'D:\\Pad\\naar\\UE_4.26', 'User')
en dubbelklik install-helper.bat opnieuw. install-helper.bat toont ook waar gezocht is.
Stoppen en verwijderen: uninstall-helper.bat.
Het hulpje voert alleen zijn eigen geïnstalleerde kopie uit (in %LOCALAPPDATA%\\ModLab\\helper), nooit scripts uit
deze gedeelde map.

English: double-click install-helper.bat once. The helper runs hidden in the background and starts at logon; ModLab
then cooks cars without any clicking on this PC. Needs Unreal Engine 4.26 (Epic Games Launcher). Not found? Set the
UE4_ROOT environment variable (User) to the engine folder and run install-helper.bat again.
"""
