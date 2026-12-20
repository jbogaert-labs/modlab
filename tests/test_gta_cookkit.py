"""Test voor 'model echt in de game' van de GTA V-automod, zonder Unreal en zonder de game:
plugins/ue4asset.py (skelet en materiaalslots uit gecookte bestanden), plugins/gta5/fbx.py (FBX op het skelet van de
doelauto), plugins/gta_cookkit.py (de cookset) en addons/unreal/cook_vehicle.py (met een nep-'unreal'-module).

    python tests/test_gta_cookkit.py

Wat hier niet getest kan worden: of Unreal 4.26 de FBX zo importeert, of het cooken lukt en of de game de auto toont."""
import json
import os
import re
import struct
import sys
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_cookkit as CK  # noqa: E402
from plugins import ue4asset as UA  # noqa: E402
from plugins.gta5 import fbx  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


# ------------------------------------------------------------------ nep-gecookte bestanden (formaat van UE 4.26)
def fstr(s):
    b = s.encode() + b"\0"
    return struct.pack("<i", len(b)) + b


def make_uasset(names, imports):
    """Minimale gecookte .uasset-kop: unversioned, FilterEditorOnly, namen en imports."""
    head = struct.pack("<Iiiii", UA.TAG, -7, 864, 0, 0) + struct.pack("<i", 0)       # geen custom versions
    rest_fixed = struct.pack("<i", 0) + fstr("None") + struct.pack("<I", 0x80000000)  # TotalHeaderSize, map, flags
    # name_count, name_off, gatherable(2), export_count, export_off, import_count, import_off, depends_off
    pre = head + rest_fixed
    fixed_len = len(pre) + 4 * 9
    name_blob = b"".join(fstr(n) + b"\0\0\0\0" for n in names)
    name_off = fixed_len
    import_off = name_off + len(name_blob)
    imp_blob = b""
    idx = {n: i for i, n in enumerate(names)}
    for cp, cl, outer, nm in imports:
        imp_blob += struct.pack("<iiiiiii", idx[cp], 0, idx[cl], 0, outer, idx[nm], 0)
    summary = pre + struct.pack("<iiiiiiiii", len(names), name_off, 0, 0, 1, 0, len(imports), import_off, 0)
    assert len(summary) == fixed_len
    return summary + name_blob + imp_blob


BONES = [("chassis_dummy", -1), ("forks_front", 0), ("wheel_front", 1), ("forks_rear", 0), ("wheel_rear", 3),
         ("handlebars", 1), ("ped_frontseat", 0)]
names = ["None", "/Script/Engine", "Package", "MaterialInstanceConstant", "/Game/SanAndreas/Vehicles/MI_pcj600",
         "MI_pcj600", "/Game/SanAndreas/Vehicles/MI_pcj600_glass", "MI_pcj600_glass", "body", "glass"] + [b for b, _ in BONES]
N = {n: i for i, n in enumerate(names)}
imports = [("/Script/Engine", "Package", 0, "/Game/SanAndreas/Vehicles/MI_pcj600"),            # -1
           ("/Script/Engine", "MaterialInstanceConstant", -1, "MI_pcj600"),                   # -2
           ("/Script/Engine", "Package", 0, "/Game/SanAndreas/Vehicles/MI_pcj600_glass"),      # -3
           ("/Script/Engine", "MaterialInstanceConstant", -3, "MI_pcj600_glass")]             # -4


def ref_skeleton():
    b = struct.pack("<i", len(BONES))
    for n, p in BONES:
        b += struct.pack("<iii", N[n], 0, p)
    b += struct.pack("<i", len(BONES))
    for i in range(len(BONES)):
        b += struct.pack("<10f", 0, 0, 0, 1, i * 10.0, 0, 50.0, 1, 1, 1)
    b += struct.pack("<i", len(BONES))
    for i, (n, _) in enumerate(BONES):
        b += struct.pack("<iii", N[n], 0, i)
    return b


def mesh_uexp():
    props = bytes(range(37)) * 3 + b"\xff\xff\xff\xff" + b"\x01\x02"          # 'properties' met een valse -1
    mats = struct.pack("<i", 2) + struct.pack("<iiiII4f", -2, N["body"], 0, 1, 0, 1, 1, 1, 1) + \
        struct.pack("<iiiII4f", -4, N["glass"], 0, 1, 0, 1, 1, 1, 1)
    return props + mats + ref_skeleton() + b"\x00" * 40


ua = make_uasset(names, imports)
s = UA.read_summary(ua)
check(s["names"][N["wheel_front"]] == "wheel_front" and len(s["imports"]) == 4 and s["version"] == UA.VER_UE4_426,
      "uasset: namen en imports gelezen (unversioned = 4.26)")
check(UA.import_path(s["imports"], -2) == "/Game/SanAndreas/Vehicles/MI_pcj600", "import: volledig pad van het materiaal")
ue = mesh_uexp()
bones = UA.find_ref_skeleton(ue, s["names"])
check(bones and [b["name"] for b in bones] == [b for b, _ in BONES] and bones[4]["parent"] == 3
      and bones[2]["translation"][0] == 20.0, "skelet gevonden: namen, ouders en rustpose")
mats = UA.find_materials(ue, s["names"], s["imports"])
check(mats == [{"slot": "body", "material": "/Game/SanAndreas/Vehicles/MI_pcj600"},
               {"slot": "glass", "material": "/Game/SanAndreas/Vehicles/MI_pcj600_glass"}], "materiaalslots met hun materiaal")
check(UA.find_ref_skeleton(b"\x00" * 64 + b"\xff\xff\xff\xff" * 3, s["names"]) is None, "geen skelet -> None")
files = {"G/SKR_pcj600.uasset": ua, "G/SKR_pcj600.uexp": ue}
vi = UA.vehicle_info(lambda p: files[p], "G/SKR_pcj600")
check(vi["bones"] and len(vi["bones"]) == 7 and vi["source"] == "SKR_pcj600" and len(vi["materials"]) == 2
      and any("_skel" in w for w in vi["warnings"]), "vehicle_info: _skel ontbreekt, skelet uit het model zelf")
try:
    UA.read_summary(b"nope" * 10)
    check(False, "geen uasset -> fout")
except UA.AssetError:
    check(True, "geen uasset -> fout")


# ------------------------------------------------------------------ nep-model van GTA V (motor)
class B:
    def __init__(self, i, name, parent, pos):
        self.index, self.name, self.parent, self.tag = i, name, parent, 0
        self.matrix = np.eye(4)
        self.matrix[:3, 3] = pos


class M:
    def __init__(self, part, offset, material):
        self.part, self.material = part, material
        self.positions = (np.array([[0, 0, 0], [0.1, 0, 0], [0, 0.1, 0], [0, 0, 0.1]], dtype=np.float32)
                          + np.array(offset, dtype=np.float32))
        self.normals = np.tile(np.array([0, 0, 1.0], dtype=np.float32), (4, 1))
        self.uvs = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], dtype=np.float32)
        self.triangles = np.array([[0, 1, 2], [0, 2, 3]])


class Mat:
    def __init__(self, i, kind, diffuse):
        self.index, self.kind, self.shader = i, kind, "vehicle_paint1" if kind == "paint" else "vehicle_vehglass"
        self.textures = {"diffuse": diffuse} if diffuse else {}
        self.params = {}


class Tex:
    def __init__(self, name):
        self.name, self.supported = name, True

    def png(self, max_side=None):
        return b"\x89PNG-" + self.name.encode()


class Model:
    def __init__(self):
        gb = [("chassis", -1, (0, 0, 0)), ("forks_u", 0, (0, 0.7, 0.6)), ("wheel_lf", 1, (0, 0.8, 0.3)),
              ("swingarm", 0, (0, -0.4, 0.3)), ("wheel_lr", 3, (0, -0.7, 0.3)), ("misc_a", 0, (0, 0, 0.9))]
        self.bones = [B(i, n, p, pos) for i, (n, p, pos) in enumerate(gb)]
        self.meshes = [M("chassis", (0, 0, 0.5), 0), M("wheel_lf", (0, 0.8, 0.3), 0), M("wheel_lr", (0, -0.7, 0.3), 0),
                       M("misc_a", (0, 0, 0.9), 1)]
        self.materials = [Mat(0, "paint", "pcj_body"), Mat(1, "glass", None)]
        self.name = "cbrrr"


model = Model()
mp = fbx.map_bones([b.name for b in model.bones], [b for b, _ in BONES])
check(mp == {"chassis": "chassis_dummy", "forks_u": "forks_front", "wheel_lf": "wheel_front", "swingarm": "forks_rear",
             "wheel_lr": "wheel_rear"}, "botten gekoppeld: GTA V-motor -> klassieke namen")
rig = fbx.build_rig(model, [{"name": b, "parent": p} for b, p in BONES])
names_r = [b["name"] for b in rig["bones"]]
check(names_r == [b for b, _ in BONES] and rig["from_game"], "skelet = exact dat van de doelauto")
check(np.allclose(rig["bones"][2]["pos"], [0, 0.8, 0.3]) and np.allclose(rig["bones"][5]["pos"], rig["bones"][1]["pos"]),
      "wiel op de plaats van het GTA V-wiel; stuur zonder tegenhanger op de plaats van zijn ouder")
check(rig["part_bone"]["wheel_lf"] == 2 and rig["part_bone"]["misc_a"] == 0 and rig["unmapped_parts"] == [],
      "onderdelen aan hun bot; onbekend onderdeel via zijn ouder aan de carrosserie")
fb = fbx.to_fbx(model, rig)


def arr(field, text):
    m = re.search(field + r": \*(\d+) \{\s*a: ([^}]*)\}", text)
    return int(m.group(1)), [float(x) for x in m.group(2).split(",")]


nv, verts = arr("Vertices", fb)
npoly, poly = arr("PolygonVertexIndex", fb)
check(nv == 16 * 3 and npoly == 8 * 3 and sum(1 for p in poly if p < 0) == 8, "FBX: 16 punten, 8 driehoeken")
clusters = re.findall(r'"SubDeformer::(\w+)", "Cluster" \{\s*Version: 100\s*UserData: "", ""\s*Indexes: \*(\d+)', fb)
check(sorted(clusters) == sorted([("chassis_dummy", "8"), ("wheel_front", "4"), ("wheel_rear", "4")]),
      "FBX: clusters per bot met geometrie (carrosserie krijgt chassis + misc)")
check(len(re.findall(r'"Model::\w+", "LimbNode" \{', fb)) == 7 and fb.count("NodeAttribute::") == 7 and '"UnitScaleFactor", "double", "Number", "",1\n' in fb
      and '"UpAxisSign", "int", "Integer", "",1\n' in fb and '"FrontAxisSign", "int", "Integer", "",-1\n' in fb
      and '"CoordAxisSign", "int", "Integer", "",1\n' in fb,
      "FBX: 7 botten, assen en eenheid van Unreal zelf (centimeter, voorkant -y): geen schaal in het wortelbot")
m = re.search(r'"Model::wheel_front", "LimbNode" \{.*?"Lcl Translation", "Lcl Translation", "", "A",([^\n]+)', fb, re.S)
check(m and np.allclose([float(x) for x in m.group(1).split(",")], [0, 10, -30]), "FBX: botplaats in centimeter ten opzichte van de ouder")
_, mats_l = arr("Materials", fb)
check(mats_l == [0, 0, 0, 0, 0, 0, 1, 1], "FBX: materiaal per driehoek")
fb90 = fbx.to_fbx(model, fbx.build_rig(model, [{"name": b, "parent": p} for b, p in BONES], yaw=90), yaw=90)
_, v90 = arr("Vertices", fb90)
check(np.allclose(v90[3:6], [0, 10, 50], atol=1e-4), "draaiing 90°: x wordt y")
rig0 = fbx.build_rig(model, None)
check(not rig0["from_game"] and rig0["bones"][0]["name"] == "chassis_dummy", "zonder skelet uit de game: standaardbotten")

# ------------------------------------------------------------------ cookset
assets = ["Gameface/Content/SanAndreas/Vehicles/SKR_pcj600.uasset", "Gameface/Content/SanAndreas/Vehicles/SKR_pcj600.uexp",
          "Gameface/Content/SanAndreas/Vehicles/SKR_pcj600_Physics.uasset",
          "Gameface/Content/SanAndreas/Vehicles/SKR_pcj600_skel.uasset"]
tp = CK.target_paths("pcj600", assets)
check(tp == {"content_dir": "/Game/SanAndreas/Vehicles", "mesh": "SKR_pcj600", "skeleton": "SKR_pcj600_skel",
             "physics": "SKR_pcj600_Physics", "base": "Gameface/Content/SanAndreas/Vehicles/SKR_pcj600", "has_skel": True},
      "doelpaden uit de bestanden van de auto")
kit = CK.build(model, {"pcj_body": Tex("pcj_body"), "unused": Tex("unused")}, "pcj600", assets, vi, 0, "cbrrr", "Honda CBRRR")
fs = kit["files"]
cfg = json.loads(fs["modlab/vehicle.json"])
check(fs["modlab/car_bin.fbx"].startswith(b"Kaydara FBX Binary  \x00\x1a\x00") and cfg["fbx"] == "car_bin.fbx"
      and cfg["fbx_alt"] == ["car_arm.fbx", "car.fbx"] and fs["modlab/car_arm.fbx"] != fs["modlab/car_bin.fbx"],
      "cookset: binaire FBX eerst, dan onder een Armature-knoop, ASCII als reserve")
check({"cook.bat", "cook.ps1", "find-ue.ps1", "Gameface.uproject", "Config/DefaultGame.ini", "modlab/car.fbx", "modlab/cook_vehicle.py",
       "modlab/textures/pcj_body.png", "LEESMIJ.txt"} <= set(fs) and "modlab/textures/unused.png" not in fs,
      "cookset: project, scripts, FBX en alleen de gebruikte texturen")
check(cfg["mesh"] == "SKR_pcj600" and cfg["skeleton"] == "SKR_pcj600_skel" and cfg["physics"] == "SKR_pcj600_Physics"
      and cfg["material_dir"] == "/Game/SanAndreas/Vehicles/ModLab_pcj600" and cfg["pak_name"] == "cbrrr-pcj600.pak"
      and cfg["materials"][0]["texture"] == "textures/pcj_body.png" and cfg["materials"][1]["kind"] == "glass",
      "vehicle.json: doelpaden, materialen en paknaam")
check(b"\r\n" in fs["cook.bat"] and b"\r\n" in fs["cook.ps1"] and b'"EngineAssociation": "4.26"' in fs["Gameface.uproject"],
      "Windows-regeleinden; project voor UE 4.26")
check(b"bShareMaterialShaderCode=False" in fs["Config/DefaultGame.ini"], "shaders in de materialen zelf (geen eigen shaderbibliotheek)")
check(kit["info"]["skeleton_from_game"] and kit["info"]["bones"] == 7, "info: skelet uit de game")
try:
    CK.target_paths("banshee", assets)
    check(False, "doelauto zonder SKR-bestand -> fout")
except ValueError:
    check(True, "doelauto zonder SKR-bestand -> fout")

# ------------------------------------------------------------------ cook_vehicle.py met een nep-Unreal
calls = []


class Obj:
    def __init__(self, kind, name=""):
        self.kind, self.name, self.props = kind, name, {}

    def set_editor_property(self, k, v):
        self.props[k] = v
        calls.append(("set", self.kind, k, v if not isinstance(v, Obj) else v.kind))

    def get_editor_property(self, k):
        if k == "skeletal_mesh_import_data":
            return self.props.setdefault(k, Obj("SkImport"))
        return self.props.get(k)


assets_db = {}


class Lib:
    @staticmethod
    def does_asset_exist(p):
        return p in assets_db

    @staticmethod
    def delete_asset(p):
        assets_db.pop(p, None)
        calls.append(("delete", p))

    @staticmethod
    def load_asset(p):
        return assets_db.get(p)

    @staticmethod
    def rename_asset(a, b):
        assets_db[b] = assets_db.pop(a)
        calls.append(("rename", a, b))
        return True

    @staticmethod
    def save_loaded_asset(a):
        calls.append(("save", getattr(a, "name", "")))

    @staticmethod
    def save_directory(d, only_if_is_dirty=True, recursive=True):
        calls.append(("savedir", d))


class Tools:
    def import_asset_tasks(self, tasks):
        for t in tasks:
            p = t.props["destination_path"] + "/" + t.props["destination_name"]
            if t.props.get("options") is not None:       # FBX: mesh + skelet + PhysicsAsset
                mesh = Obj("SkeletalMesh", p)
                mesh.props["materials"] = [Obj("SkMat") for _ in range(2)]
                for i, sm in enumerate(mesh.props["materials"]):
                    sm.props["material_slot_name"] = f"mat_{i:02d}"
                assets_db[p] = mesh
                assets_db[p + "_Skeleton"] = Obj("Skeleton")
                assets_db[p + "_PhysicsAsset"] = Obj("PhysicsAsset")
            else:
                assets_db[p] = Obj("Texture2D", p)
            calls.append(("import", t.props["filename"].replace(os.sep, "/").split("/modlab/")[-1], p))

    def create_asset(self, name, path, cls, factory):
        o = Obj("Material", path + "/" + name)
        assets_db[o.name] = o
        return o


class MEL:
    @staticmethod
    def create_material_expression(mat, cls, x, y):
        return Obj(cls)

    @staticmethod
    def connect_material_property(node, out, prop):
        calls.append(("connect", node.kind, prop))

    @staticmethod
    def connect_material_expressions(a, ao, b, bi):
        calls.append(("link", a.kind, b.kind))

    @staticmethod
    def recompile_material(mat):
        calls.append(("recompile", mat.name))

    @staticmethod
    def set_material_instance_parent(mi, parent):
        mi.props["parent"] = parent
        calls.append(("parent", mi.name, parent.name))

    @staticmethod
    def set_material_instance_texture_parameter_value(mi, name, tex):
        calls.append(("texparam", mi.name, name, getattr(tex, "name", None)))

    @staticmethod
    def set_material_instance_vector_parameter_value(mi, name, v):
        calls.append(("vecparam", mi.name, name, tuple(v)))

    @staticmethod
    def set_material_instance_scalar_parameter_value(mi, name, v):
        calls.append(("scalar", mi.name, name, v))


fake = types.ModuleType("unreal")
fake.AssetImportTask = lambda: Obj("Task")
fake.FbxImportUI = lambda: Obj("FbxImportUI")
fake.FBXImportType = types.SimpleNamespace(FBXIT_SKELETAL_MESH="SK")
fake.FBXNormalImportMethod = types.SimpleNamespace(FBXNIM_IMPORT_NORMALS="N")
fake.AssetToolsHelpers = types.SimpleNamespace(get_asset_tools=lambda: TOOLS)
fake.EditorAssetLibrary = Lib
fake.MaterialEditingLibrary = MEL
fake.Material, fake.MaterialFactoryNew = "Material", lambda: None
fake.MaterialInstanceConstant, fake.MaterialInstanceConstantFactoryNew = "MIC", lambda: None
for n in ("MaterialExpressionTextureSampleParameter2D", "MaterialExpressionVectorParameter",
          "MaterialExpressionScalarParameter"):
    setattr(fake, n, n)
for n in ("MaterialExpressionTextureSample", "MaterialExpressionConstant3Vector", "MaterialExpressionConstant",
          "MaterialExpressionMultiply"):
    setattr(fake, n, n)
fake.MaterialProperty = types.SimpleNamespace(MP_BASE_COLOR="BaseColor", MP_ROUGHNESS="Roughness", MP_OPACITY="Opacity",
                                             MP_METALLIC="Metallic", MP_SPECULAR="Specular")
fake.BlendMode = types.SimpleNamespace(BLEND_TRANSLUCENT="Translucent")
fake.LinearColor = lambda *a: a
fake.SkeletalMaterial = lambda material_interface=None, material_slot_name="": ("slot", material_slot_name,
                                                                                getattr(material_interface, "name", None))
fake.log = lambda m: None
TOOLS = Tools()
sys.modules["unreal"] = fake
os.environ["MODLAB_TEST"] = "1"
sys.path.insert(0, str(ROOT / "addons" / "unreal"))
import cook_vehicle as CV  # noqa: E402

cfg["materials"][0]["color"] = [0.8, 0.1, 0.1]
check(cfg.get("material_mode") == "game", "vehicle.json: materialen als instanties van een materiaal van de game")
# standaard: instanties van een materiaal van de game, geen eigen shaders
resg = CV.run(cfg, base="/kit/modlab")
mesh_g = assets_db["/Game/SanAndreas/Vehicles/SKR_pcj600"]
check(("parent", "/Game/Common/Materials/MI_Env_Base", "/Game/ModLabStandIn/M_StandIn") in calls
      and ("parent", "/Game/SanAndreas/Vehicles/ModLab_pcj600/MI_mat_00", "/Game/Common/Materials/MI_Env_Base") in calls
      and ("texparam", "/Game/SanAndreas/Vehicles/ModLab_pcj600/MI_mat_00", "BaseColor",
           "/Game/SanAndreas/Vehicles/ModLab_pcj600/T_pcj_body") in calls
      and ("vecparam", "/Game/SanAndreas/Vehicles/ModLab_pcj600/MI_mat_00", "ColorMult", (0.8, 0.1, 0.1, 1.0)) in calls
      and not any(c[0] == "recompile" and "ModLab_pcj600" in c[1] for c in calls),
      "Unreal: materiaalinstanties met het materiaal van de game als ouder, zonder eigen shaders")
check(mesh_g.props["materials"][0] == ("slot", "mat_00", "/Game/SanAndreas/Vehicles/ModLab_pcj600/MI_mat_00"),
      "Unreal: instanties in de slots")
calls.clear()
assets_db.clear()
cfg["material_mode"] = "own"
res = CV.run(cfg, base="/kit/modlab")
imps = [c for c in calls if c[0] == "import"]
check(imps[0] == ("import", "textures/pcj_body.png", "/Game/SanAndreas/Vehicles/ModLab_pcj600/T_pcj_body")
      and imps[-1] == ("import", "car_bin.fbx", "/Game/SanAndreas/Vehicles/SKR_pcj600"), "Unreal: eerst de textuur, dan het model")
check(("rename", "/Game/SanAndreas/Vehicles/SKR_pcj600_Skeleton", "/Game/SanAndreas/Vehicles/SKR_pcj600_skel") in calls and
      ("rename", "/Game/SanAndreas/Vehicles/SKR_pcj600_PhysicsAsset", "/Game/SanAndreas/Vehicles/SKR_pcj600_Physics") in calls,
      "Unreal: skelet en PhysicsAsset krijgen de namen van het origineel")
mesh = assets_db["/Game/SanAndreas/Vehicles/SKR_pcj600"]
check(mesh.props["materials"] == [("slot", "mat_00", "/Game/SanAndreas/Vehicles/ModLab_pcj600/M_mat_00"),
                                  ("slot", "mat_01", "/Game/SanAndreas/Vehicles/ModLab_pcj600/M_mat_01")],
      "Unreal: eigen materialen in de slots")
check(("set", "Material", "blend_mode", "Translucent") in calls and ("link", "MaterialExpressionTextureSample", "MaterialExpressionMultiply") in calls,
      "Unreal: ruit doorzichtig, lak = textuur x kleur")
check(("set", "FbxImportUI", "create_physics_asset", True) in calls and ("set", "FbxImportUI", "import_materials", False) in calls,
      "Unreal: FBX als SkeletalMesh met PhysicsAsset, zonder eigen materialen")
check(res["slots"] == 2 and ("savedir", "/Game/SanAndreas/Vehicles") in calls, "Unreal: alles opgeslagen")
# binaire FBX mislukt -> ASCII-versie
_imp = Tools.import_asset_tasks


def _fail_bin(self, tasks):
    if tasks[0].props["filename"].endswith("car_bin.fbx"):
        calls.append(("import", "car_bin.fbx", "mislukt"))
        return
    _imp(self, tasks)


Tools.import_asset_tasks = _fail_bin
calls.clear()
assets_db.clear()
res2 = CV.run(cfg, base="/kit/modlab")
imps2 = [c[1] for c in calls if c[0] == "import" and c[1].endswith(".fbx")]
check(imps2 == ["car_bin.fbx", "car_arm.fbx"] and res2["slots"] == 2, "Unreal: binaire FBX mislukt -> de volgende versie")
Tools.import_asset_tasks = _imp
# het model verwijst naar een skelet met een andere naam: dat wordt hernoemd naar het pad van de game
Lib.get_path_name_for_loaded_asset = staticmethod(lambda o: o.name + "." + o.name.rsplit("/", 1)[-1])


def _odd_skel(self, tasks):
    _imp(self, tasks)
    p = tasks[0].props["destination_path"] + "/" + tasks[0].props["destination_name"]
    if tasks[0].props.get("options") is not None:
        sk = assets_db.pop(p + "_Skeleton")
        sk.name = "/Game/SanAndreas/Vehicles/Armature_Skeleton"
        assets_db[sk.name] = sk
        assets_db[p].props["skeleton"] = sk


Tools.import_asset_tasks = _odd_skel
calls.clear()
assets_db.clear()
CV.run(cfg, base="/kit/modlab")
check(("rename", "/Game/SanAndreas/Vehicles/Armature_Skeleton", "/Game/SanAndreas/Vehicles/SKR_pcj600_skel") in calls,
      "Unreal: skelet met een andere naam toch naar het pad van de game")
Tools.import_asset_tasks = _imp
del Lib.get_path_name_for_loaded_asset

docker = (ROOT / "Dockerfile").read_text()
check("COPY addons/unreal/ /app/addons/unreal/" in docker, "Dockerfile kopieert het cooksjabloon")
ps = (ROOT / "addons" / "unreal" / "cook.ps1").read_text()
check("-targetplatform=WindowsNoEditor" in ps and "-unversioned" in ps and "../../../Gameface/Content/" in ps,
      "cook.ps1: cooken voor Windows, unversioned, pak met Gameface/Content-paden")
check("$Skip = @($Cfg.skeleton, $Cfg.physics" in ps and "_(Skeleton|PhysicsAsset)$" in ps,
      "cook.ps1: skelet en PhysicsAsset blijven die van de game (niet in de pak)")

# ------------------------------------------------------------------ hulpje op de game-pc
hf = CK.helper_files()
check({"modlab-helper.ps1", "install-helper.bat", "install-helper.ps1", "uninstall-helper.bat", "template/cook.ps1",
       "template/cook_vehicle.py", "template/Gameface.uproject"} <= set(hf), "hulpje: scripts en eigen projectsjabloon")
check(hf["modlab-helper.ps1"].startswith(b"\xef\xbb\xbf") and b"\r\n" in hf["install-helper.bat"],
      "hulpje: .ps1 met BOM, Windows-regeleinden")
helper = hf["modlab-helper.ps1"].decode("utf-8-sig")
check('Join-Path $Template "cook.ps1"' in helper and '$Kit.FullName "cook.ps1"' not in helper
      and '.Extension -in ".fbx", ".json"' in helper, "hulpje voert alleen zijn eigen cook.ps1 uit en kopieert alleen gegevens")
check("'^[a-z0-9_]{1,32}$'" in helper and "request.txt" in helper and "helper.txt" in helper,
      "hulpje: naam gecontroleerd, opdracht via request.txt, hartslag in helper.txt")
inst = hf["install-helper.ps1"].decode("utf-8-sig")
check("LOCALAPPDATA" in inst and "Startup" in inst and "$Args " not in inst, "installatie: buiten de gedeelde map, start bij aanmelden")
cook = hf["template/cook.ps1"].decode("utf-8-sig")
check(cook.lstrip("#").find("param(") >= 0 and "Assert-Cfg" in cook and "'^/Game/[A-Za-z0-9_/]+$'" in cook,
      "cook.ps1: parameters voor het hulpje en controle van vehicle.json")
first_code = next(l for l in cook.splitlines() if l.strip() and not l.lstrip().startswith("#"))
check(first_code.startswith("param("), "cook.ps1: param() is de eerste opdracht (anders weigert PowerShell)")

# ------------------------------------------------------------------ Unreal Engine 4.26 zoeken (find-ue.ps1, gedeeld)
fu = (ROOT / "addons" / "unreal" / "find-ue.ps1").read_text()
check(all(ord(c) < 128 for c in fu), "find-ue.ps1: alleen ASCII (gaat zonder BOM mee in de cookset)")
order = ['"UE4_ROOT", $scope', "$script:UEConfigFile", "LocalMachine", "CurrentUser", "LauncherInstalled.dat",
         "$env:ProgramFiles", "$env:USERPROFILE", '"Users"', "GetDrives()"]
pos = [fu.find(x, fu.find("function Find-UE")) for x in order]
check(all(p > 0 for p in pos) and pos == sorted(pos),
      "find-ue: volgorde UE4_ROOT, bewaard pad, HKLM, HKCU, Epic Launcher, Program Files, gebruikersmap, alle gebruikers, schijven")
check('@("Process", "User", "Machine")' in fu and "[Environment]::GetEnvironmentVariable" in fu,
      "find-ue: UE4_ROOT ook als User- en Machine-variabele")
check("RegistryView]::Registry64" in fu and "RegistryView]::Registry32" in fu and "OpenBaseKey" in fu
      and 'SOFTWARE\\EpicGames\\Unreal Engine\\$script:UEVersion' in fu and '"InstalledDirectory"' in fu,
      "find-ue: register in 64- en 32-bit weergave (InstalledDirectory)")
check("Epic\\UnrealEngineLauncher\\LauncherInstalled.dat" in fu and "InstallationList" in fu and "AppName -eq $app" in fu
      and '"UE_$ver"' in fu, "find-ue: lijst van de Epic Games Launcher (UE_4.26)")
check('"Epic Games\\$app"' in fu and '"Program Files\\Epic Games\\$app"' in fu and "DriveType]::Fixed" in fu,
      "find-ue: <gebruiker>\\Epic Games, <schijf>:\\Epic Games en <schijf>:\\Program Files\\Epic Games")
check('"Engine\\Binaries\\Win64\\UE4Editor-Cmd.exe"' in fu and "$script:UESearch.Add" in fu and "function Write-UESearch" in fu,
      "find-ue: geldig = UE4Editor-Cmd.exe; elke geprobeerde plek gelogd")
check("ModLab\\helper\\ue-root.txt" in fu and "function Save-UERoot" in fu, "find-ue: bewaard pad in %LOCALAPPDATA%\\ModLab\\helper")
check(fu.count("{") == fu.count("}") and fu.count("(") == fu.count(")"), "find-ue.ps1: haakjes in evenwicht")
check(hf["template/find-ue.ps1"].startswith(b"\xef\xbb\xbf") and b"\r\n" in hf["template/find-ue.ps1"]
      and b"\r\n" in fs["find-ue.ps1"], "find-ue.ps1 in het hulpje (template) en in de cookset, Windows-regeleinden")
for name, text in (("cook.ps1", cook), ("hulpje", helper), ("installatie", inst)):
    check("function Find-UE" not in text and "find-ue.ps1" in text and "Find-UE" in text,
          f"{name}: gebruikt de gedeelde Find-UE (geen eigen kopie)")
check("Write-UESearch" in cook and "UnrealPak.exe niet gevonden" in cook, "cook.ps1: geprobeerde plekken in cook.log, UnrealPak nagekeken")
check(inst.find("Find-UE") < inst.find("Start-Process") and "Save-UERoot" in inst and "UE4_ROOT" in inst
      and "Program Files\\Epic Games\\UE_4.26\")" not in inst,
      "installatie: zoekt Unreal voor het hulpje start, bewaart het pad, legt UE4_ROOT uit")
hv = re.search(r'\$Version = "(\d+)"', helper)
check(hv and hv.group(1) == CK.HELPER_VERSION and CK.HELPER_VERSION != "1", "hulpje: versie gelijk aan HELPER_VERSION (en opgehoogd)")
check("Get-UECached" in helper and "tried`t" in helper, "hulpje: zoekt niet elke 5 s opnieuw; geprobeerde plekken in helper.txt")
hs2 = CK.read_helper("version\t2\nseen\t2026-12-19T12:00:00Z\nue\t\ntried\tUE4_ROOT (Process) -> (niets) | map C:\\X -> bestaat niet\n")
check(hs2["ue"] == "" and hs2["tried"].split(" | ")[1] == "map C:\\X -> bestaat niet", "helper.txt: geprobeerde plekken inlezen")
hs = CK.read_helper("version\t1\nseen\t2026-12-19T12:00:00Z\nue\tC:\\Program Files\\Epic Games\\UE_4.26\n")
check(hs == {"version": "1", "seen": "2026-12-19T12:00:00Z", "ue": "C:\\Program Files\\Epic Games\\UE_4.26"},
      "helper.txt inlezen")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
