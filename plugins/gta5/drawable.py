"""Model uit een GTA V-fragment (.yft, voertuigen) of -drawable (.ydr): onderdelen, botten en materialen.

Een voertuig-yft bevat:
  - één hoofdmodel met vier detailniveaus (hoog, middel, laag, zeer laag). Het bestand <naam>_hi.yft heeft op 'hoog'
    het model van dichtbij, <naam>.yft dat van verder weg;
  - een skelet: per bot naam, ouder en plaats (chassis, door_dside_f, wheel_lf, bonnet, ...). Elk punt van de
    carrosserie hangt aan precies één bot: zo weet je welk punt bij welke deur of klep hoort;
  - losse onderdelen met eigen model (kinderen): één wiel, dat de game op elke wielpositie herhaalt;
  - materialen: per materiaal de shader (vehicle_paint1 = lak, vehicle_tire = band, ...) en de texturen op naam
    (de pixels zitten in het .ytd met dezelfde naam, soms in het yft zelf).
De lezer geeft per stuk geometrie de punten (al op hun plaats in het model, in meters, Z omhoog, Y naar voren),
normalen, uv's, driehoeken, het bot per punt en het materiaal.
"""
from __future__ import annotations

import numpy as np

from . import rsc, texture
from .meta import joaat

MAX_GEOMS = 4096
MAX_BONES = 1024
LODS = ("high", "med", "low", "vlow")
# bot-tags van de wielen (links krijgt het model zoals het is, rechts gespiegeld zoals in de game)
WHEELS_LEFT = {27922: "wheel_lf", 27902: "wheel_lr", 29921: "wheel_lm1", 29922: "wheel_lm2", 29923: "wheel_lm3"}
WHEELS_RIGHT = {26418: "wheel_rf", 26398: "wheel_rr", 5857: "wheel_rm1", 5858: "wheel_rm2", 5859: "wheel_rm3"}
WHEELS_FRONT = {27922, 26418}

# soorten vertex-componenten: (numpy-type, aantal, bytes)
_COMP = {1: ("<f2", 2, 4), 2: ("<f4", 1, 4), 3: ("<f2", 4, 8), 5: ("<f4", 2, 8), 6: ("<f4", 3, 12), 7: ("<f4", 4, 16),
         8: ("u1", 4, 4), 9: ("u1", 4, 4), 10: ("i1", 4, 4)}
_SEM = ("position", "weights", "indices", "normal", "colour0", "colour1", "uv0", "uv1", "uv2", "uv3", "uv4", "uv5",
        "uv6", "uv7", "tangent", "binormal")

_SHADERS = ("vehicle_paint1 vehicle_paint2 vehicle_paint3 vehicle_paint4 vehicle_paint5 vehicle_paint6 vehicle_paint7 "
            "vehicle_paint8 vehicle_paint9 vehicle_paint1_enveff vehicle_paint2_enveff vehicle_paint3_enveff "
            "vehicle_paint4_enveff vehicle_paint5_enveff vehicle_paint6_enveff vehicle_paint7_enveff "
            "vehicle_paint3_lvr vehicle_paint4_emissive vehicle_mesh vehicle_mesh2_enveff vehicle_mesh_enveff "
            "vehicle_tire vehicle_tire_emissive vehicle_interior vehicle_interior2 vehicle_vehglass "
            "vehicle_vehglass_inner vehicle_lightsemissive vehicle_licenseplate vehicle_badges vehicle_decal "
            "vehicle_decal2 vehicle_detail vehicle_detail2 vehicle_shuts vehicle_dash_emissive "
            "vehicle_dash_emissive_opaque vehicle_emissive_alpha vehicle_emissive_opaque vehicle_generic "
            "vehicle_basic vehicle_cutout vehicle_nosplash vehicle_nowater vehicle_track vehicle_track2 "
            "vehicle_track_emissive vehicle_track2_emissive vehicle_track_ammo vehicle_track_cutout "
            "vehicle_track_siren vehicle_cloth vehicle_cloth2 vehicle_blurredrotor vehicle_blurredrotor_emissive "
            "vehicle_lights vehicle_disc default normal normal_spec spec emissive glass cutout decal").split()
SHADER_NAMES = {joaat(n): n for n in _SHADERS}
_PARAMS = ("DiffuseSampler BumpSampler SpecSampler DirtSampler DirtBumpSampler DiffuseSampler2 DiffuseSampler3 "
           "DamageSampler EnvironmentSampler DetailSampler DetailMapSampler TextureSamplerDiffPal SnowSampler "
           "matDiffuseColor matDiffuseColor2 specularIntensityMult specularFalloffMult specularFresnel "
           "emissiveMultiplier diffuse2SpecMod reflectivePower bumpiness envEffThickness envEffScale "
           "envEffTexTileUV dirtLevelMod DiffuseTexTileUV specTexTileUV HardAlphaBlend useTessellation "
           "LetterIndex1 LetterIndex2 LetterSize NumLetters LicensePlateFontExtents LicensePlateFontTint "
           "PlateBgSampler PlateBgBumpSampler FontSampler FontNormalSampler FontNormalScale distanceMapSampler "
           "TyreDeformSwitchOn tyreDeformParams tyreDeformParams2 RenderTexArray matWheelWorldViewProj "
           "DamageTextureOffset DamageMultiplier wetnessMultiplier dirtColor DistEpsilonScaleMin DistMapCenterVal "
           "BoundRadius matMaterialColorScale specular2Color_DirLerp detailSettings globalAnimUV0 globalAnimUV1 "
           "specMapIntMask").split()
PARAM_NAMES = {joaat(n): n for n in _PARAMS}
TEXTURE_ROLES = {"DiffuseSampler": "diffuse", "BumpSampler": "normal", "SpecSampler": "specular",
                 "DirtSampler": "dirt", "DiffuseSampler2": "diffuse2", "DamageSampler": "damage"}


class Material:
    def __init__(self, index, shader_hash, textures, params):
        self.index, self.shader_hash = index, shader_hash
        self.shader = SHADER_NAMES.get(shader_hash, f"0x{shader_hash:08X}")
        self.textures = textures        # {rol of parameternaam: textuurnaam}
        self.params = params            # {parameternaam: (x, y, z, w)}

    @property
    def kind(self) -> str:
        """Grove soort voor wie het model verder verwerkt: paint, glass, tire, interior, lights, plate, other."""
        s = self.shader
        if s.startswith("vehicle_paint"):
            return "paint"
        if "glass" in s:
            return "glass"
        if "tire" in s or "track" in s:
            return "tire"
        if "interior" in s or "dash" in s:
            return "interior"
        if "light" in s or "emissive" in s:
            return "lights"
        if "licenseplate" in s:
            return "plate"
        return "other"

    def info(self) -> dict:
        return {"index": self.index, "shader": self.shader, "kind": self.kind, "textures": self.textures,
                "params": {k: [round(float(x), 4) for x in v] for k, v in self.params.items()}}


class Bone:
    __slots__ = ("index", "name", "parent", "tag", "translation", "rotation", "scale", "matrix")

    def __init__(self, index, name, parent, tag, translation, rotation, scale):
        self.index, self.name, self.parent, self.tag = index, name, parent, tag
        self.translation, self.rotation, self.scale = translation, rotation, scale
        self.matrix = None          # 4x4, plaats in het model (kolomvectoren)

    def info(self) -> dict:
        return {"index": self.index, "name": self.name, "parent": self.parent, "tag": self.tag,
                "translation": [round(float(x), 5) for x in self.translation],
                "rotation": [round(float(x), 6) for x in self.rotation],
                "world": [round(float(x), 5) for x in self.matrix[:3, 3]] if self.matrix is not None else None}


class Mesh:
    """Eén stuk geometrie: één materiaal, punten op hun plaats in het model."""

    def __init__(self, positions, normals, uvs, colours, triangles, bones, material, part):
        self.positions, self.normals, self.uvs, self.colours = positions, normals, uvs, colours
        self.triangles, self.bones, self.material, self.part = triangles, bones, material, part

    def copy(self, R=None, t=None, part=None):
        """Kopie, eventueel gedraaid (3x3) en verschoven."""
        p, n = self.positions, self.normals
        tri = self.triangles
        if R is not None:
            p = p @ R.T
            if n is not None:
                n = n @ R.T
            if np.linalg.det(R) < 0:        # gespiegeld: draairichting van de driehoeken omkeren
                tri = tri[:, ::-1]
        if t is not None:
            p = p + t
        return Mesh(p.astype(np.float32), None if n is None else n.astype(np.float32), self.uvs, self.colours, tri,
                    self.bones, self.material, part or self.part)


class Model:
    def __init__(self, name):
        self.name = name
        self.meshes: list[Mesh] = []
        self.materials: list[Material] = []
        self.bones: list[Bone] = []
        self.textures: list = []        # texturen die in het bestand zelf zitten
        self.lod = "high"
        self.wheels = 0
        self.warnings: list[str] = []

    def bounds(self):
        if not self.meshes:
            return None
        lo = np.min([m.positions.min(axis=0) for m in self.meshes], axis=0)
        hi = np.max([m.positions.max(axis=0) for m in self.meshes], axis=0)
        return lo, hi

    def stats(self) -> dict:
        b = self.bounds()
        size = [round(float(x), 3) for x in (b[1] - b[0])] if b else None
        return {"name": self.name, "lod": self.lod, "meshes": len(self.meshes),
                "vertices": int(sum(len(m.positions) for m in self.meshes)),
                "triangles": int(sum(len(m.triangles) for m in self.meshes)),
                "materials": len(self.materials), "bones": len(self.bones), "wheels": self.wheels,
                "size": size,       # breedte (x), lengte (y), hoogte (z) in meter
                "embedded_textures": len(self.textures), "warnings": self.warnings[:20]}

    def parts(self) -> dict:
        """{onderdeelnaam: aantal driehoeken}"""
        out = {}
        for m in self.meshes:
            out[m.part] = out.get(m.part, 0) + len(m.triangles)
        return out


# -------------------------------------------------------------------- onderdelen van de structuur
def _materials(res, ptr, model):
    if not ptr:
        return
    td, sp, count = res.u64(ptr + 0x8), res.u64(ptr + 0x10), res.u16(ptr + 0x18)
    if td:
        try:
            model.textures = texture.read_dictionary(res, td)
        except rsc.RscError as e:
            model.warnings.append(f"texturen in het model niet gelezen: {e}")
    for i, s in enumerate(res.pointers(sp, min(count, 1024))):
        if not s:
            model.materials.append(Material(i, 0, {}, {}))
            continue
        pp, name = res.u64(s), res.u32(s + 8)
        n = res.u8(s + 0x10)
        textures, params = {}, {}
        if pp and n:
            heads = [res.unpack("BBHIQ", pp + k * 16) for k in range(n)]
            inline = sum(16 * h[0] for h in heads)
            hashes = res.unpack(f"{n}I", pp + n * 16 + inline)
            for h, key in zip(heads, hashes):
                pname = PARAM_NAMES.get(key, f"0x{key:08X}")
                if h[0] == 0:
                    if h[4] and res.valid(h[4], 0x30):
                        tn = res.string(res.u64(h[4] + 0x28))
                        if tn:
                            textures[TEXTURE_ROLES.get(pname, pname)] = tn
                elif h[0] == 1 and h[4] and res.valid(h[4], 16):
                    params[pname] = res.unpack("4f", h[4])
        model.materials.append(Material(i, name, textures, params))


def _quat_matrix(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]], dtype=np.float64)


def _skeleton(res, ptr, model):
    if not ptr:
        return
    bp, count = res.u64(ptr + 0x20), res.u16(ptr + 0x5E)
    if not bp or not count:
        return
    if count > MAX_BONES:
        raise rsc.RscError("ongeldig aantal botten")
    for i in range(count):
        b = bp + i * 80
        rot = res.unpack("4f", b)
        tr = res.unpack("3f", b + 0x10)
        sc = res.unpack("3f", b + 0x20)
        parent = res.unpack("h", b + 0x32)[0]
        name = res.string(res.u64(b + 0x38), 64) or f"bone_{i}"
        tag = res.u16(b + 0x44)
        model.bones.append(Bone(i, name, parent if 0 <= parent < count else -1, tag, tr, rot, sc))
    for b in model.bones:       # ouders staan altijd vóór hun kinderen
        m = np.eye(4)
        m[:3, :3] = _quat_matrix(b.rotation) * np.array(b.scale, dtype=np.float64)
        m[:3, 3] = b.translation
        p = model.bones[b.parent].matrix if 0 <= b.parent < b.index else None
        b.matrix = m if p is None else p @ m


def _decl(res, ptr):
    """Vertex-indeling: {semantiek: (offset, numpy-type, aantal)} en de stride."""
    flags, stride, _u, _count, types = res.unpack("IHBBQ", ptr)
    out, off = {}, 0
    for k in range(16):
        if not (flags >> k) & 1:
            continue
        c = _COMP.get((types >> (k * 4)) & 0xF)
        if c is None:
            continue
        out[_SEM[k]] = (off, c[0], c[1])
        off += c[2]
    return out, stride or off


def _geometry(res, ptr):
    """Ruwe geometrie: (velden als numpy-arrays, driehoeken, bot-nummers van dit stuk)."""
    vbp, ibp = res.u64(ptr + 0x18), res.u64(ptr + 0x38)
    if not vbp or not ibp:
        return None
    bone_ptr, bone_n = res.u64(ptr + 0x68), res.u16(ptr + 0x72)
    stride, data_ptr, vcount = res.u16(vbp + 0x8), res.u64(vbp + 0x10), res.u32(vbp + 0x18)
    info = res.u64(vbp + 0x30)
    if not data_ptr:
        data_ptr = res.u64(vbp + 0x20)
    if not data_ptr or not info or not vcount:
        return None
    decl, dstride = _decl(res, info)
    stride = stride or dstride
    if "position" not in decl or stride < 12 or vcount > 2_000_000:
        return None
    raw = np.frombuffer(res.view(data_ptr, vcount * stride), dtype=np.uint8).reshape(vcount, stride)
    f = {}
    for sem, (off, typ, n) in decl.items():
        size = np.dtype(typ).itemsize * n
        if off + size > stride:
            continue
        f[sem] = np.ascontiguousarray(raw[:, off:off + size]).view(typ).reshape(vcount, n)
    icount, ip = res.u32(ibp + 0x8), res.u64(ibp + 0x10)
    icount -= icount % 3
    if not ip or icount <= 0:
        return None
    tri = np.frombuffer(res.view(ip, icount * 2), dtype="<u2").reshape(-1, 3).astype(np.uint32)
    if tri.size and int(tri.max()) >= vcount:
        tri = tri[(tri < vcount).all(axis=1)]
    ids = np.array(res.unpack(f"{bone_n}H", bone_ptr), dtype=np.int32) if bone_ptr and 0 < bone_n <= 256 else None
    return f, tri, ids


def _models(res, list_ptr):
    """Pointers naar de DrawableModels van één detailniveau."""
    if not list_ptr:
        return []
    p, count = res.list64(list_ptr)
    return [x for x in res.pointers(p, min(count, 512)) if x]


def _drawable(res, ptr, model, lod, transform=None, part=None, bone_poses=None):
    """Lees de geometrie van één drawable in het model. transform = (R, t) voor losse onderdelen."""
    lists = [res.u64(ptr + 0x50 + i * 8) for i in range(4)]
    want = LODS.index(lod)
    order = [want] + [i for i in range(4) if i != want]
    chosen = next((i for i in order if lists[i] and _models(res, lists[i])), None)
    if chosen is None:
        return 0
    n = 0
    for mp in _models(res, lists[chosen]):
        gp, gcount = res.u64(mp + 0x8), res.u16(mp + 0x10)
        map_ptr, binding = res.u64(mp + 0x20), res.u32(mp + 0x28)
        skinned, model_bone = bool((binding >> 8) & 0xFF), (binding >> 24) & 0xFF
        if gcount > MAX_GEOMS:
            raise rsc.RscError("ongeldig aantal geometrieën")
        shader_map = res.unpack(f"{gcount}H", map_ptr) if map_ptr and gcount else ()
        for gi, g in enumerate(res.pointers(gp, gcount)):
            if not g:
                continue
            try:
                got = _geometry(res, g)
            except rsc.RscError as e:
                model.warnings.append(f"geometrie overgeslagen: {e}")
                continue
            if got is None:
                continue
            f, tri, ids = got
            pos = f["position"].astype(np.float64)
            nrm = f["normal"].astype(np.float64)[:, :3] if "normal" in f else None
            if nrm is not None and f["normal"].dtype != np.float32:
                nrm = nrm / 127.0
            vb = None
            if skinned and "indices" in f:
                idx = f["indices"].astype(np.int32)
                if "weights" in f:      # elk punt hangt aan één bot: het bot met het grootste gewicht
                    sel = np.argmax(f["weights"], axis=1)
                    vb = idx[np.arange(len(idx)), sel]
                else:
                    vb = idx[:, 0]
                if ids is not None:
                    vb = ids[np.clip(vb, 0, len(ids) - 1)]
            elif transform is None and bone_poses is not None and model_bone < len(bone_poses):
                R, t = bone_poses[model_bone]      # niet-geskind: het hele stuk staat op zijn bot
                pos = pos @ R.T + t
                if nrm is not None:
                    nrm = nrm @ R.T
                vb = np.full(len(pos), model_bone, dtype=np.int32)
            if transform is not None:
                R, t = transform
                pos = pos @ R.T + t
                if nrm is not None:
                    nrm = nrm @ R.T
                if np.linalg.det(R) < 0:
                    tri = tri[:, ::-1]
            uv = f["uv0"].astype(np.float32) if "uv0" in f else None
            col = np.ascontiguousarray(f["colour0"]) if "colour0" in f else None
            mat = shader_map[gi] if gi < len(shader_map) else 0
            if vb is not None and part is None and model.bones:
                # per bot een eigen stuk: zo blijven deuren, kleppen en bumpers losse onderdelen
                tb = vb[tri[:, 0]]
                for b in np.unique(tb):
                    sub = tri[tb == b]
                    used, inv = np.unique(sub, return_inverse=True)
                    name = model.bones[b].name if 0 <= b < len(model.bones) else f"bone_{b}"
                    model.meshes.append(Mesh(pos[used].astype(np.float32),
                                             None if nrm is None else nrm[used].astype(np.float32),
                                             None if uv is None else uv[used], None if col is None else col[used],
                                             inv.reshape(-1, 3).astype(np.uint32),
                                             np.full(len(used), b, dtype=np.int32), mat, name))
                    n += 1
            else:
                model.meshes.append(Mesh(pos.astype(np.float32), None if nrm is None else nrm.astype(np.float32),
                                         uv, col, tri, vb, mat, part or "body"))
                n += 1
    return n


def _bone_poses(res, frag_ptr, model):
    """Standaardhouding per bot als (R, t): uit het fragment, anders uit het skelet."""
    bt = res.u64(frag_ptr + 0xA8)
    poses = []
    if bt and res.valid(bt, 0x20):
        n = res.u8(bt + 0x10)
        for i in range(n):
            r = np.array(res.unpack("12f", bt + 0x20 + i * 48), dtype=np.float64).reshape(3, 4)
            poses.append((r[:, :3].copy(), r[:, 3].copy()))
    if not poses:
        poses = [(b.matrix[:3, :3], b.matrix[:3, 3]) for b in model.bones]
    return poses


def load_yft(res: rsc.Resource, name: str = "", lod: str = "high") -> Model:
    """Voertuig (of ander fragment) als Model."""
    if res.version == rsc.GEN9["yft"]:
        raise rsc.RscError("dit is een .yft van GTA V Enhanced (gen9): alleen Legacy wordt ondersteund")
    if res.version != rsc.VERSIONS["yft"]:
        raise rsc.RscError(f"geen .yft van GTA V: resource-versie {res.version}")
    if lod not in LODS:
        raise rsc.RscError(f"onbekend detailniveau: {lod}")
    base = rsc.SYSTEM
    dp = res.u64(base + 0x30)
    if not dp:
        raise rsc.RscError("fragment zonder model")
    model = Model(name or res.string(res.u64(base + 0x58), 64))
    model.lod = lod
    _materials(res, res.u64(dp + 0x10), model)
    _skeleton(res, res.u64(dp + 0x18), model)
    poses = _bone_poses(res, base, model)
    _drawable(res, dp, model, lod, bone_poses=poses)
    _children(res, base, model, lod)
    if not model.meshes:
        raise rsc.RscError("geen geometrie gevonden in dit model")
    return model


def _children(res, base, model, lod):
    """Losse onderdelen (kinderen van het fragment). Wielen: één model, herhaald op elke wielpositie."""
    group = res.u64(base + 0xF0)
    if not group or not res.valid(group, 0x18):
        return
    lod1 = res.u64(group + 0x10)
    if not lod1 or not res.valid(lod1, 0x120):
        return
    offset = np.array(res.unpack("3f", lod1 + 0x30), dtype=np.float64)
    children = res.pointers(res.u64(lod1 + 0xD0), res.u8(lod1 + 0x11D))
    tp = res.u64(lod1 + 0x100)
    mats = []
    if tp and res.valid(tp, 0x20):
        mc = res.u32(tp + 0x10)
        for i in range(min(mc, 255)):
            if not res.valid(tp + 0x20 + i * 64, 64):
                break
            mats.append(np.array(res.unpack("16f", tp + 0x20 + i * 64), dtype=np.float64).reshape(4, 4))
    info = []
    for i, c in enumerate(children):
        if not c or not res.valid(c, 0xB0):
            info.append(None)
            continue
        info.append((res.u16(c + 0x12), res.u64(c + 0xA0)))
    wheel_f = wheel_r = None
    scratch = Model("wheel")
    scratch.materials, scratch.bones = model.materials, []

    def meshes_of(dptr):
        tmp = Model("part")
        try:
            _drawable(res, dptr, tmp, lod, transform=(np.eye(3), np.zeros(3)), part="part")
        except rsc.RscError as e:
            model.warnings.append(f"onderdeel overgeslagen: {e}")
        return tmp.meshes

    for it in info:
        if not it or not it[1]:
            continue
        tag = it[0]
        if tag in WHEELS_LEFT or tag in WHEELS_RIGHT:
            ms = meshes_of(it[1])
            if ms:
                if tag in WHEELS_FRONT:
                    wheel_f = wheel_f or ms
                else:
                    wheel_r = wheel_r or ms
    for i, it in enumerate(info):
        if not it:
            continue
        tag, dptr = it
        m = mats[i] if i < len(mats) else np.eye(4)
        t = m[3, :3] + offset
        if tag in WHEELS_LEFT or tag in WHEELS_RIGHT:
            src = (wheel_f or wheel_r) if tag in WHEELS_FRONT else (wheel_r or wheel_f)
            if not src:
                continue
            name = WHEELS_LEFT.get(tag) or WHEELS_RIGHT.get(tag)
            R = np.diag([-1.0, 1.0, -1.0]) if tag in WHEELS_RIGHT else m[:3, :3].T
            for x in src:
                model.meshes.append(x.copy(R, t, name))
            model.wheels += 1
        elif dptr:
            bone = next((b.name for b in model.bones if b.tag == tag), f"part_{i}")
            for x in meshes_of(dptr):
                model.meshes.append(x.copy(m[:3, :3].T, t, bone))


def load_ydr(res: rsc.Resource, name: str = "", lod: str = "high") -> Model:
    """Los model (.ydr) als Model."""
    if res.version != rsc.VERSIONS["ydr"]:
        raise rsc.RscError(f"geen .ydr van GTA V Legacy: resource-versie {res.version}")
    base = rsc.SYSTEM
    model = Model(name or res.string(res.u64(base + 0xA8), 64))
    model.lod = lod
    _materials(res, res.u64(base + 0x10), model)
    _skeleton(res, res.u64(base + 0x18), model)
    poses = [(b.matrix[:3, :3], b.matrix[:3, 3]) for b in model.bones] or None
    _drawable(res, base, model, lod, bone_poses=poses)
    if not model.meshes:
        raise rsc.RscError("geen geometrie gevonden in dit model")
    return model
