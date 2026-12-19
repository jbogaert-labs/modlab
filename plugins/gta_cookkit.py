"""GTA V-automod: cookset maken om het model van een GTA V-auto echt in GTA Trilogy DE te krijgen.

Waarom een cookset op Windows en niet in de Unreal-container van ModLab (plugins/unreal_engine.py): de game leest
alleen gecookte Unreal 4.26-bestanden voor Windows, en daarvoor moeten de shaders van de materialen voor DirectX
(PCD3D_SM5) gecompileerd worden. Dat kan de Linux-editor niet; cooken voor Windows moet op Windows. ModLab zet daarom
alles klaar wat op Windows nodig is, in een map op de game-pc (naast de game, via de gedeelde map):

    <game>/ModLab-cook/<doelauto>/
        cook.bat, cook.ps1          dubbelklikken: importeren -> cooken -> pak (log in out/cook.log)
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

from plugins.gta5 import export, fbx

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "addons" / "unreal"
TEMPLATE_FILES = ["cook.bat", "cook.ps1", "Gameface.uproject", "Config/DefaultGame.ini", "Config/DefaultEngine.ini"]
SKR_RE = re.compile(r"^Gameface/Content/(.+)/(SKR_[A-Za-z0-9]+)\.uasset$", re.I)
DIR_NAME = "ModLab-cook"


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
          source: str = "", label: str = "") -> dict:
    """{'files': {pad in de set: bytes}, 'info': {...}} — alles wat in <game>/ModLab-cook/<doel>/ komt."""
    paths = target_paths(target, assets)
    bones = (target_info or {}).get("bones")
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
    stem = slug(f"{source or 'mod'}-{target}")
    cfg = {"content_dir": paths["content_dir"], "mesh": paths["mesh"], "skeleton": paths["skeleton"],
           "physics": paths["physics"], "material_dir": f"{paths['content_dir']}/ModLab_{target}",
           "fbx": "car.fbx", "materials": mats, "pak_name": f"{stem}.pak", "yaw": yaw, "label": label,
           "source": source, "target": target,
           "skeleton_from_game": rig["from_game"], "bones": [b["name"] for b in rig["bones"]],
           "target_slots": (target_info or {}).get("materials")}
    files["modlab/car.fbx"] = fbx.to_fbx(model, rig, yaw).encode("utf-8")
    files["modlab/vehicle.json"] = json.dumps(cfg, indent=1, ensure_ascii=False).encode("utf-8")
    files["modlab/cook_vehicle.py"] = (TEMPLATE / "cook_vehicle.py").read_bytes()
    for rel in TEMPLATE_FILES:
        data = (TEMPLATE / rel).read_bytes()
        files[rel] = _crlf(data) if rel.endswith((".bat", ".ps1", ".ini")) else data
    files["LEESMIJ.txt"] = _crlf(README.format(label=label or source, target=target, pak=cfg["pak_name"]).encode("utf-8"))
    warnings = list((target_info or {}).get("warnings") or [])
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
                                     "skeleton_from_game": rig["from_game"], "warnings": warnings}}


README = """ModLab - auto cooken voor GTA Trilogy DE
========================================

{label} -> vervangt {target}

1. Installeer Unreal Engine 4.26 via de Epic Games Launcher (eenmalig, gratis).
2. Dubbelklik cook.bat in deze map. De eerste keer duurt het lang (shaders compileren).
3. Klaar? Dan staat out\\{pak} hier. Ga in ModLab naar GTA V-automod en druk op 'Gecookte pak installeren'
   (ModLab zet hem met back-up in Content\\Paks\\~mods).

Log: out\\cook.log. Deze map mag je daarna weggooien.
Experimenteel: de materialen zijn eenvoudig en of de game het nieuwe skelet aanvaardt is nog niet getest.

English: install Unreal Engine 4.26 (Epic Games Launcher), double-click cook.bat, then in ModLab (GTA V automod)
press 'Install cooked pak'. Log: out\\cook.log. Experimental, not tested in the game yet.
"""
