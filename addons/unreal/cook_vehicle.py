"""ModLab: GTA V-auto in Unreal Engine 4.26 klaarzetten voor GTA Trilogy DE (draait ín de Unreal-editor).

Wordt gestart door cook.ps1 (cookset van de automod) met:
    UE4Editor-Cmd.exe Gameface.uproject -run=pythonscript -script=<map>/modlab/cook_vehicle.py

Leest modlab/vehicle.json naast dit script en doet:
  1. de texturen (PNG) importeren in <material_dir>;
  2. per materiaal een eenvoudig materiaal maken (textuur of kleur; ruiten half doorzichtig);
  3. car.fbx importeren als SkeletalMesh <mesh> in <content_dir>, met een nieuw skelet en een PhysicsAsset;
  4. skelet en PhysicsAsset hernoemen naar de namen van het origineel (<skeleton>, <physics>), zodat het pakket
     precies dezelfde paden vervangt als de auto in de game;
  5. de materialen aan de slots van het model hangen en alles opslaan.
Cooken en de pak maken doet cook.ps1 daarna (cook-commandlet en UnrealPak).

Alleen de editor-API van UE 4.26 (unreal-module met EditorScriptingUtilities). Geen tekst van buiten als code.
"""
import json
import os
import sys

try:
    import unreal  # in de editor
except ImportError:  # pragma: no cover - buiten de editor (tests zetten een nep-module)
    unreal = None

HERE = os.path.dirname(os.path.abspath(__file__))


def log(msg):
    if unreal is not None and hasattr(unreal, "log"):
        unreal.log("ModLab: " + msg)
    print("ModLab: " + msg)
    sys.stdout.flush()


def tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def import_task(filename, dest_dir, dest_name, options=None):
    t = unreal.AssetImportTask()
    t.set_editor_property("filename", filename)
    t.set_editor_property("destination_path", dest_dir)
    t.set_editor_property("destination_name", dest_name)
    t.set_editor_property("automated", True)
    t.set_editor_property("replace_existing", True)
    t.set_editor_property("save", True)
    if options is not None:
        t.set_editor_property("options", options)
    tools().import_asset_tasks([t])
    return t


def fbx_options():
    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", True)
    ui.set_editor_property("import_as_skeletal", True)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH)
    ui.set_editor_property("import_materials", False)
    ui.set_editor_property("import_textures", False)
    ui.set_editor_property("import_animations", False)
    ui.set_editor_property("create_physics_asset", True)
    sk = ui.get_editor_property("skeletal_mesh_import_data")
    sk.set_editor_property("import_morph_targets", False)
    sk.set_editor_property("convert_scene", True)
    sk.set_editor_property("convert_scene_unit", True)
    sk.set_editor_property("import_uniform_scale", 1.0)
    sk.set_editor_property("normal_import_method", unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS)
    return ui


def make_material(spec, mat_dir, textures):
    """Eén materiaal: textuur (of kleur) op Base Color, vaste ruwheid; ruiten doorzichtig."""
    mel = unreal.MaterialEditingLibrary
    name = "M_" + spec["name"]
    path = mat_dir + "/" + name
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    mat = tools().create_asset(name, mat_dir, unreal.Material, unreal.MaterialFactoryNew())
    mat.set_editor_property("two_sided", True)
    tex = textures.get(spec.get("texture") or "")
    c = spec.get("color") or [1.0, 1.0, 1.0]
    if tex is not None:
        node = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -600, 0)
        node.set_editor_property("texture", tex)
        if max(abs(x - 1.0) for x in c) > 0.01:      # GTA V vermenigvuldigt de textuur met de lak of een vaste kleur
            tint = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -600, -200)
            tint.set_editor_property("constant", unreal.LinearColor(c[0], c[1], c[2], 1.0))
            mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 0)
            mel.connect_material_expressions(node, "RGB", mul, "A")
            mel.connect_material_expressions(tint, "", mul, "B")
            mel.connect_material_property(mul, "", unreal.MaterialProperty.MP_BASE_COLOR)
        else:
            mel.connect_material_property(node, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    else:
        node = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -400, 0)
        node.set_editor_property("constant", unreal.LinearColor(c[0], c[1], c[2], 1.0))
        mel.connect_material_property(node, "", unreal.MaterialProperty.MP_BASE_COLOR)
    rough = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -400, 250)
    rough.set_editor_property("r", 0.3 if spec.get("kind") == "paint" else 0.6)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    if spec.get("kind") == "glass":
        mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
        op = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -400, 400)
        op.set_editor_property("r", 0.45)
        mel.connect_material_property(op, "", unreal.MaterialProperty.MP_OPACITY)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def asset_path(obj):
    """'/Game/map/Naam' van een geladen asset (zonder '.Naam'), of None."""
    if obj is None:
        return None
    try:
        p = unreal.EditorAssetLibrary.get_path_name_for_loaded_asset(obj)
    except Exception:  # noqa: BLE001 - nep-objecten in de tests, of geen asset
        return None
    return str(p).split(".")[0] if p else None


# Materialen 'zoals de game': materiaalinstanties met als ouder een materiaal dat al in de game zit. Zo hoeven er geen
# eigen shaders mee (eigen shaders, gemaakt met een gewone Unreal 4.26, laten de DE vastlopen bij het laden). In dit
# project staat op dat pad een stand-in met dezelfde parameters; die gaat niet mee in de pak (alleen content_dir).
# MI_Env_Base gebruikt de game zelf, bv. voor de HD-kaartmod: BaseColor (textuur), ColorMult, Metallic, Roughness.
GAME_PARENT = "/Game/Common/Materials/MI_Env_Base"
STANDIN_MASTER = "/Game/ModLabStandIn/M_StandIn"


def standin_parent(path=GAME_PARENT):
    """Stand-in voor het materiaal van de game: een instantie (zelfde klasse als in de game) op hetzelfde pad, met
    een eenvoudig hoofdmateriaal met dezelfde parameternamen erachter."""
    lib, mel = unreal.EditorAssetLibrary, unreal.MaterialEditingLibrary
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    mdir, mname = STANDIN_MASTER.rsplit("/", 1)
    master = lib.load_asset(STANDIN_MASTER) if lib.does_asset_exist(STANDIN_MASTER) else None
    if master is None:
        master = tools().create_asset(mname, mdir, unreal.Material, unreal.MaterialFactoryNew())
        master.set_editor_property("used_with_skeletal_mesh", True)
        tex = mel.create_material_expression(master, unreal.MaterialExpressionTextureSampleParameter2D, -700, 0)
        tex.set_editor_property("parameter_name", "BaseColor")
        mult = mel.create_material_expression(master, unreal.MaterialExpressionVectorParameter, -700, -250)
        mult.set_editor_property("parameter_name", "ColorMult")
        mult.set_editor_property("default_value", unreal.LinearColor(1.0, 1.0, 1.0, 1.0))
        mul = mel.create_material_expression(master, unreal.MaterialExpressionMultiply, -350, 0)
        mel.connect_material_expressions(tex, "RGB", mul, "A")
        mel.connect_material_expressions(mult, "", mul, "B")
        mel.connect_material_property(mul, "", unreal.MaterialProperty.MP_BASE_COLOR)
        for i, (name, val, prop) in enumerate((("Metallic", 0.0, unreal.MaterialProperty.MP_METALLIC),
                                               ("Roughness", 0.6, unreal.MaterialProperty.MP_ROUGHNESS),
                                               ("Specular", 0.5, unreal.MaterialProperty.MP_SPECULAR))):
            sp = mel.create_material_expression(master, unreal.MaterialExpressionScalarParameter, -350, 250 + i * 120)
            sp.set_editor_property("parameter_name", name)
            sp.set_editor_property("default_value", val)
            mel.connect_material_property(sp, "", prop)
        mel.recompile_material(master)
        lib.save_loaded_asset(master)
    pdir, pname = path.rsplit("/", 1)
    mi = tools().create_asset(pname, pdir, unreal.MaterialInstanceConstant,
                              unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, master)
    lib.save_loaded_asset(mi)
    return mi


def make_instance(spec, mat_dir, textures, parent):
    """Eén materiaal als instantie van het materiaal van de game: textuur in BaseColor, kleur in ColorMult. Geen eigen
    shaders, dus ook geen doorzichtige ruiten (die zouden een eigen shader nodig hebben): glas wordt donker."""
    lib, mel = unreal.EditorAssetLibrary, unreal.MaterialEditingLibrary
    name = "MI_" + spec["name"]
    path = mat_dir + "/" + name
    if lib.does_asset_exist(path):
        lib.delete_asset(path)
    mi = tools().create_asset(name, mat_dir, unreal.MaterialInstanceConstant,
                              unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    c = list(spec.get("color") or [1.0, 1.0, 1.0])
    if spec.get("kind") == "glass":
        c = [0.08, 0.09, 0.1]
    tex = textures.get(spec.get("texture") or "")
    if tex is not None and spec.get("kind") != "glass":
        mel.set_material_instance_texture_parameter_value(mi, "BaseColor", tex)
    else:
        mel.set_material_instance_texture_parameter_value(mi, "BaseColor", white_texture())
    mel.set_material_instance_vector_parameter_value(mi, "ColorMult", unreal.LinearColor(c[0], c[1], c[2], 1.0))
    mel.set_material_instance_scalar_parameter_value(mi, "Roughness", 0.3 if spec.get("kind") == "paint" else 0.6)
    lib.save_loaded_asset(mi)
    return mi


def white_texture():
    """Een witte textuur die elke cooked game heeft (motorinhoud)."""
    for p in ("/Engine/EngineResources/WhiteSquareTexture", "/Engine/EngineResources/DefaultTexture"):
        t = unreal.EditorAssetLibrary.load_asset(p)
        if t is not None:
            return t
    return None


def rename(src, dst):
    if src == dst or not unreal.EditorAssetLibrary.does_asset_exist(src):
        return False
    if unreal.EditorAssetLibrary.does_asset_exist(dst):
        unreal.EditorAssetLibrary.delete_asset(dst)
    return unreal.EditorAssetLibrary.rename_asset(src, dst)


def run(cfg, base=HERE):
    content, mesh_name = cfg["content_dir"], cfg["mesh"]
    mat_dir = cfg["material_dir"]
    log(f"model {mesh_name} naar {content}")
    # 1. texturen
    textures = {}
    for rel in sorted({m["texture"] for m in cfg["materials"] if m.get("texture")}):
        name = "T_" + os.path.splitext(os.path.basename(rel))[0]
        import_task(os.path.join(base, rel), mat_dir, name)
        tex = unreal.EditorAssetLibrary.load_asset(mat_dir + "/" + name)
        if tex is None:
            log(f"textuur niet geïmporteerd: {rel}")
            continue
        textures[rel] = tex
    log(f"{len(textures)} texturen")
    # 2. materialen: standaard instanties van een materiaal van de game (geen eigen shaders); 'own' = eigen materialen
    mode = cfg.get("material_mode") or "game"
    if mode == "own":
        mats = {m["name"]: make_material(m, mat_dir, textures) for m in cfg["materials"]}
    else:
        parent = standin_parent(cfg.get("parent_material") or GAME_PARENT)
        mats = {m["name"]: make_instance(m, mat_dir, textures, parent) for m in cfg["materials"]}
    log(f"{len(mats)} materialen ({'eigen shaders' if mode == 'own' else 'instanties van ' + (cfg.get('parent_material') or GAME_PARENT)})")
    # 3. model: eerst de binaire FBX, lukt dat niet dan de ASCII-versie (zelfde model)
    mesh_path = content + "/" + mesh_name
    mesh = None
    tried = [cfg["fbx"]] + [f for f in (cfg.get("fbx_alt") or []) if f != cfg["fbx"]]
    for fbx in tried:
        import_task(os.path.join(base, fbx), content, mesh_name, fbx_options())
        mesh = unreal.EditorAssetLibrary.load_asset(mesh_path)
        if mesh is not None:
            log(f"model geïmporteerd uit {fbx}")
            break
        log(f"{fbx}: importeren mislukt" + (", de volgende versie proberen" if fbx != tried[-1] else ""))
        for left in (mesh_path, mesh_path + "_Skeleton", mesh_path + "_PhysicsAsset"):   # halve resten weg
            if unreal.EditorAssetLibrary.does_asset_exist(left):
                unreal.EditorAssetLibrary.delete_asset(left)
    if mesh is None:
        raise RuntimeError("het model is niet geïmporteerd uit " + " of ".join(tried) + " (zie het log hierboven)")
    # 4. skelet en PhysicsAsset onder de namen van het origineel: het model verwijst dan naar de paden van de game, en
    # die bestanden zelf gaan niet mee in de pak (de game houdt zijn eigen skelet en physics). Welke assets de import
    # maakte, vragen we het model zelf (de namen verschillen per FBX-versie).
    for prop, suffix, target in (("skeleton", "_Skeleton", cfg["skeleton"]),
                                 ("physics_asset", "_PhysicsAsset", cfg.get("physics"))):
        if not target:
            continue
        src = asset_path(mesh.get_editor_property(prop)) or (content + "/" + mesh_name + suffix)
        dst = content + "/" + target
        done = rename(src, dst)
        log(f"{prop}: {src} -> {dst}" + ("" if done or src == dst else " (niet gelukt)"))
    mesh = unreal.EditorAssetLibrary.load_asset(mesh_path)
    for prop, target in (("skeleton", cfg["skeleton"]), ("physics_asset", cfg.get("physics"))):
        got = asset_path(mesh.get_editor_property(prop))
        if target and got and got != content + "/" + target:
            log(f"LET OP: het model verwijst naar {got}, niet naar {content}/{target}")
    # 5. materialen in de slots (de slots heten zoals de materialen in car.fbx: mat_00, mat_01 ...)
    slots = []
    for sm in mesh.get_editor_property("materials"):
        slot = str(sm.get_editor_property("material_slot_name"))
        m = mats.get(slot) or next(iter(mats.values()), None)
        slots.append(unreal.SkeletalMaterial(material_interface=m, material_slot_name=slot))
    mesh.set_editor_property("materials", slots)
    unreal.EditorAssetLibrary.save_loaded_asset(mesh)
    unreal.EditorAssetLibrary.save_directory(content, only_if_is_dirty=False, recursive=True)
    log(f"klaar: {mesh_path} met {len(slots)} materiaalslots")
    return {"mesh": mesh_path, "slots": len(slots), "textures": len(textures)}


def main():
    with open(os.path.join(HERE, "vehicle.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    run(cfg)


# in de editor is __name__ niet altijd "__main__": starten zodra de unreal-module er is (tests zetten MODLAB_TEST)
if unreal is not None and not os.environ.get("MODLAB_TEST"):
    try:
        main()
    except Exception as e:  # noqa: BLE001 - de commandlet moet een duidelijke fout tonen
        log(f"MISLUKT: {type(e).__name__}: {e}")
        raise
