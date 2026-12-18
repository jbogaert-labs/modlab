"""Een gelezen GTA V-model verder gebruiken: voorbeeldplaatje (PNG) en export naar .glb (glTF 2.0, binair).

.glb opent rechtstreeks in Blender (Bestand → Importeren → glTF): elk onderdeel is een los object op zijn bot
(deuren draaien om hun scharnier), met materialen en texturen erin. Van daaruit kan het naar FBX voor Unreal.
Assen: GTA V heeft Z omhoog en Y naar voren; glTF wil Y omhoog. De export draait het model, Blender draait het bij
het importeren terug, zodat de auto daar weer op zijn wielen staat met de neus naar +Y.

Het voorbeeldplaatje wordt hier zelf getekend (numpy, geen GPU): driehoeken naar pixels met een dieptebuffer,
kleur uit de diffuse textuur en de lakkleur, eenvoudig licht, ruiten half doorzichtig. Genoeg om te zien welke auto
het is.
"""
from __future__ import annotations

import io
import json
import re
import struct

import numpy as np

from . import rsc

# lakplekken van GTA V: matDiffuseColor = (2, n, n) betekent 'kleur n van de auto'
PAINT = {1: (0.62, 0.05, 0.07), 2: (0.07, 0.07, 0.08), 3: (0.62, 0.05, 0.07), 4: (0.60, 0.61, 0.63),
         5: (1.0, 1.0, 1.0), 6: (0.13, 0.12, 0.12), 7: (0.10, 0.10, 0.10)}


def texture_index(*dicts) -> dict:
    """{naam in kleine letters: Texture} uit één of meer lijsten; de eerste lijst met pixels wint."""
    out = {}
    for d in dicts:
        for t in d or []:
            k = t.name.lower()
            if k not in out or (out[k].data is None and t.data is not None):
                out[k] = t
    return out


def material_tint(mat):
    """(r, g, b) waarmee de textuur van dit materiaal vermenigvuldigd wordt (lak of vaste kleur)."""
    c = mat.params.get("matDiffuseColor")
    if not c:
        return (1.0, 1.0, 1.0)
    if abs(c[0] - 2.0) < 1e-3 and abs(c[1] - c[2]) < 1e-3 and round(c[1]) in PAINT:
        return PAINT[round(c[1])]
    return tuple(float(min(max(x, 0.0), 1.0)) for x in c[:3])


def paint_slot(mat):
    """Lakplek 1-7 van GTA V (1 = hoofdkleur, 2 = tweede kleur, 4 = velgen, 6 = interieur), of None."""
    c = mat.params.get("matDiffuseColor")
    if c and abs(c[0] - 2.0) < 1e-3 and abs(c[1] - c[2]) < 1e-3 and round(c[1]) in PAINT and round(c[1]) != 5:
        return int(round(c[1]))
    return None


# -------------------------------------------------------------------- voorbeeldplaatje
def _merge(model):
    pos, nrm, uv, tri, mat = [], [], [], [], []
    base = 0
    for m in model.meshes:
        n = len(m.positions)
        if not n or not len(m.triangles):
            continue
        pos.append(m.positions)
        if m.normals is not None:
            nrm.append(m.normals)
        else:
            fn = np.zeros((n, 3), np.float32)
            a, b, c = (m.positions[m.triangles[:, i]] for i in range(3))
            f = np.cross(b - a, c - a)
            for i in range(3):
                np.add.at(fn, m.triangles[:, i], f)
            nrm.append(fn)
        uv.append(m.uvs if m.uvs is not None else np.zeros((n, 2), np.float32))
        tri.append(m.triangles.astype(np.int64) + base)
        mat.append(np.full(len(m.triangles), m.material, np.int32))
        base += n
    if not pos:
        raise rsc.RscError("model zonder geometrie")
    return (np.concatenate(pos).astype(np.float32), np.concatenate(nrm).astype(np.float32),
            np.concatenate(uv).astype(np.float32), np.concatenate(tri), np.concatenate(mat))


def _raster(sx, sy, depth, tri, W, H):
    """Driehoeken naar pixels: per pixel het dichtste punt. Geeft (pixelnummer, driehoek, u, v, diepte) voor de
    gevulde pixels; u en v zijn de gewichten van het tweede en derde hoekpunt.
    Per driehoek worden de pixelmiddens in zijn omsluitende rechthoek getest; driehoeken met een even grote
    rechthoek gaan samen in één numpy-bewerking (in stukken, zodat het geheugen beperkt blijft)."""
    empty = (np.zeros(0, np.int64),) * 2 + (np.zeros(0, np.float32),) * 3
    if not len(tri):
        return empty
    x, y, z = sx[tri].astype(np.float64), sy[tri].astype(np.float64), depth[tri].astype(np.float64)
    ix0 = np.clip(np.ceil(x.min(1) - 0.5), 0, W - 1).astype(np.int64)
    ix1 = np.clip(np.floor(x.max(1) - 0.5), 0, W - 1).astype(np.int64)
    iy0 = np.clip(np.ceil(y.min(1) - 0.5), 0, H - 1).astype(np.int64)
    iy1 = np.clip(np.floor(y.max(1) - 0.5), 0, H - 1).astype(np.int64)
    den = (y[:, 1] - y[:, 2]) * (x[:, 0] - x[:, 2]) + (x[:, 2] - x[:, 1]) * (y[:, 0] - y[:, 2])
    size = np.maximum(ix1 - ix0, iy1 - iy0) + 1
    ok = (ix1 >= ix0) & (iy1 >= iy0) & (np.abs(den) > 1e-12) & np.isfinite(den) \
        & (x.max(1) > 0) & (x.min(1) < W) & (y.max(1) > 0) & (y.min(1) < H)
    out = [[], [], [], [], []]
    S = 1
    while True:
        sel = np.nonzero(ok & (size <= S) & (size > S // 2 if S > 1 else True))[0]
        step = max(1, 2_000_000 // (S * S))
        o = np.arange(S)
        for i in range(0, len(sel), step):
            t = sel[i:i + step]
            px = ix0[t, None, None] + o[None, None, :]
            py = iy0[t, None, None] + o[None, :, None]
            cx, cy = px + 0.5 - x[t, 2, None, None], py + 0.5 - y[t, 2, None, None]
            inv = 1.0 / den[t, None, None]
            l0 = ((y[t, 1] - y[t, 2])[:, None, None] * cx + (x[t, 2] - x[t, 1])[:, None, None] * cy) * inv
            l1 = ((y[t, 2] - y[t, 0])[:, None, None] * cx + (x[t, 0] - x[t, 2])[:, None, None] * cy) * inv
            l2 = 1.0 - l0 - l1
            e = -1e-6
            hit = (l0 >= e) & (l1 >= e) & (l2 >= e) & (px <= ix1[t, None, None]) & (py <= iy1[t, None, None])
            ti, yi, xi = np.nonzero(hit)
            if not len(ti):
                continue
            a, b, c = l0[ti, yi, xi], l1[ti, yi, xi], l2[ti, yi, xi]
            tt = t[ti]
            out[0].append((iy0[tt] + yi) * W + ix0[tt] + xi)
            out[1].append(tt)
            out[2].append(b.astype(np.float32))
            out[3].append(c.astype(np.float32))
            out[4].append((a * z[tt, 0] + b * z[tt, 1] + c * z[tt, 2]).astype(np.float32))
        if S >= max(W, H):
            break
        S *= 2
    if not out[0]:
        return empty
    pid, t, u, v, d = (np.concatenate(k) for k in out)
    order = np.lexsort((d, pid))
    pid = pid[order]
    first = np.ones(len(pid), bool)
    first[1:] = pid[1:] != pid[:-1]
    sel = order[first]
    return pid[first], t[sel], u[sel], v[sel], d[sel]


def render_preview(model, textures: dict | None = None, width: int = 720, height: int = 405, yaw: float = 35.0,
                   pitch: float = 16.0, supersample: float = 2.0) -> bytes:
    """PNG (met doorzichtige achtergrond) van het model, schuin van voren. yaw: graden vanaf de neus naar links."""
    from PIL import Image

    textures = textures or {}
    pos, nrm, uv, tri, tmat = _merge(model)
    W, H = int(width * supersample), int(height * supersample)
    a, e = np.radians(yaw), np.radians(pitch)
    cam = np.array([-np.sin(a) * np.cos(e), np.cos(a) * np.cos(e), np.sin(e)])       # richting naar de camera
    d = -cam
    r = np.cross(d, [0.0, 0.0, 1.0])
    r /= np.linalg.norm(r)
    up = np.cross(r, d)
    X, Y, Z = pos @ r, pos @ up, pos @ d
    span = max((X.max() - X.min()) / (W * 0.92), (Y.max() - Y.min()) / (H * 0.88), 1e-6)
    sx = ((X - (X.max() + X.min()) / 2) / span + W / 2).astype(np.float32)
    sy = (H / 2 - (Y - (Y.max() + Y.min()) / 2) / span).astype(np.float32)
    Z = Z.astype(np.float32)

    kinds = np.array([m.kind == "glass" for m in model.materials] + [False], bool)
    tmat_c = np.clip(tmat, 0, len(model.materials)) if len(model.materials) else np.zeros_like(tmat)
    glass = kinds[np.minimum(tmat_c, len(kinds) - 1)] if len(model.materials) else np.zeros(len(tri), bool)

    # kleur per materiaal: textuur (klein) en tint
    tex_px, tints = {}, []
    for m in model.materials:
        tints.append(material_tint(m))
        t = textures.get((m.textures.get("diffuse") or "").lower())
        if t is not None and t.supported and m.index not in tex_px:
            try:
                tex_px[m.index] = np.asarray(t.image(128).convert("RGB"), dtype=np.float32) / 255.0
            except rsc.RscError:
                pass
    tints = np.array(tints or [(0.7, 0.7, 0.7)], np.float32)
    light = np.array([-0.35, 0.45, 0.82])
    light /= np.linalg.norm(light)

    def shade(pid, t, u, v):
        w = 1.0 - u - v
        ia, ib, ic = tri[t, 0], tri[t, 1], tri[t, 2]
        n = w[:, None] * nrm[ia] + u[:, None] * nrm[ib] + v[:, None] * nrm[ic]
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.where(ln > 1e-9, ln, 1.0)
        n = np.where((n @ d)[:, None] > 0, -n, n)       # normaal altijd naar de camera toe
        lit = 0.42 + 0.58 * np.clip(n @ light, 0.0, 1.0)
        mi = np.clip(tmat[t], 0, len(tints) - 1)
        col = tints[mi].copy()
        tuv = w[:, None] * uv[ia] + u[:, None] * uv[ib] + v[:, None] * uv[ic]
        for k, px in tex_px.items():
            s = np.nonzero(mi == k)[0]
            if not len(s):
                continue
            th, tw = px.shape[:2]
            tx = np.floor((tuv[s, 0] % 1.0) * tw).astype(np.int64) % tw
            ty = np.floor((tuv[s, 1] % 1.0) * th).astype(np.int64) % th
            col[s] *= px[ty, tx]
        return np.clip(col * lit[:, None], 0.0, 1.0)

    img = np.zeros((H * W, 4), np.float32)
    zbuf = np.full(H * W, np.inf, np.float32)
    o = _raster(sx, sy, Z, tri[~glass], W, H)
    if len(o[0]):
        img[o[0], :3] = shade(o[0], np.nonzero(~glass)[0][o[1]], o[2], o[3])
        img[o[0], 3] = 1.0
        zbuf[o[0]] = o[4]
    if glass.any():
        g = _raster(sx, sy, Z, tri[glass], W, H)
        front = g[4] < zbuf[g[0]]
        gp = g[0][front]
        gc = np.array([0.05, 0.07, 0.09], np.float32)
        img[gp, :3] = img[gp, :3] * 0.45 + gc * 0.55
        img[gp, 3] = np.maximum(img[gp, 3], 0.82)
    img = img.reshape(H, W, 4)
    # gaatjes van één pixel dichtmaken met het gemiddelde van de gevulde buren
    alpha = img[..., 3]
    pad = np.pad(img, ((1, 1), (1, 1), (0, 0)))
    acc = sum(pad[1 + dy:H + 1 + dy, 1 + dx:W + 1 + dx] * pad[1 + dy:H + 1 + dy, 1 + dx:W + 1 + dx, 3:4]
              for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)
    cnt = acc[..., 3]
    hole = (alpha == 0) & (cnt >= 5)
    img[hole, :3] = acc[hole, :3] / cnt[hole, None]
    img[hole, 3] = 1.0
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGBA")
    if supersample != 1:
        im = im.resize((width, height), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


# -------------------------------------------------------------------- glb
def _safe(name: str, fallback: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", name or "").strip("_.")
    return s[:60] or fallback


def _quat_from_matrix(R):
    m = np.asarray(R, dtype=np.float64)
    tr = m[0, 0] + m[1, 1] + m[2, 2]
    if tr > 0:
        s = np.sqrt(tr + 1.0) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s)
    q = np.array(q)
    return (q / np.linalg.norm(q)).tolist()


# GTA V (x rechts, y voor, z omhoog) -> glTF (x rechts, y omhoog, z naar achteren)
_AXES = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])


def to_glb(model, textures: dict | None = None, max_texture: int | None = None, roles=("diffuse", "normal")) -> bytes:
    """Het model als .glb. textures = {naam: Texture} (zie texture_index); max_texture verkleint grote texturen.
    Elk onderdeel (bot) wordt een node met zijn eigen mesh; onderdelen zonder bot hangen aan de wortel."""
    textures = textures or {}
    buf = bytearray()
    views, accessors, images, tex_gltf, materials, meshes, nodes = [], [], [], [], [], [], []

    def add_view(data: bytes, target=None):
        buf.extend(bytes(-len(buf) % 4))
        v = {"buffer": 0, "byteOffset": len(buf), "byteLength": len(data)}
        if target:
            v["target"] = target
        buf.extend(data)
        views.append(v)
        return len(views) - 1

    def add_acc(arr, ctype, kind, target=None, minmax=False):
        a = np.ascontiguousarray(arr)
        acc = {"bufferView": add_view(a.tobytes(), target), "componentType": ctype, "count": int(len(a)),
               "type": kind}
        if minmax:
            acc["min"], acc["max"] = a.min(axis=0).tolist(), a.max(axis=0).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    img_of = {}

    def image(name):
        key = (name or "").lower()
        if not key or key not in textures:
            return None
        if key in img_of:
            return img_of[key]
        t = textures[key]
        if not t.supported:
            return None
        try:
            png = t.png(max_texture)
        except rsc.RscError:
            return None
        images.append({"bufferView": add_view(png), "mimeType": "image/png", "name": _safe(t.name, "texture")})
        tex_gltf.append({"source": len(images) - 1, "name": _safe(t.name, "texture")})
        img_of[key] = len(tex_gltf) - 1
        return img_of[key]

    for m in model.materials:
        tint = material_tint(m)
        diff = m.textures.get("diffuse", "")
        g = {"name": _safe(f"{m.index:02d}_{m.shader}_{diff}", f"mat_{m.index}"),
             "pbrMetallicRoughness": {"baseColorFactor": [tint[0], tint[1], tint[2], 1.0],
                                      "metallicFactor": 0.0, "roughnessFactor": 0.55},
             "doubleSided": True,
             "extras": {"shader": m.shader, "kind": m.kind, "paint": paint_slot(m), "textures": m.textures}}
        if m.kind == "glass":       # ruiten: half doorzichtig donker, zonder textuur
            g["alphaMode"] = "BLEND"
            g["pbrMetallicRoughness"]["baseColorFactor"] = [0.1, 0.12, 0.14, 0.45]
        else:
            if "diffuse" in roles:
                ti = image(diff)
                if ti is not None:
                    g["pbrMetallicRoughness"]["baseColorTexture"] = {"index": ti}
            if "normal" in roles:
                ti = image(m.textures.get("normal", ""))
                if ti is not None:
                    g["normalTexture"] = {"index": ti}
        materials.append(g)
    if not materials:
        materials.append({"name": "default", "pbrMetallicRoughness": {"baseColorFactor": [0.7, 0.7, 0.7, 1.0]}})

    # botten als nodes (plaats ten opzichte van de ouder), in glTF-assen
    bone_node = {}
    for b in model.bones:
        if b.matrix is not None:
            pm = model.bones[b.parent].matrix if 0 <= b.parent < len(model.bones) else np.eye(4)
            local = np.linalg.inv(pm) @ b.matrix
        else:
            local = np.eye(4)
        Rl, tl = _AXES @ local[:3, :3] @ _AXES.T, _AXES @ local[:3, 3]
        sc = np.linalg.norm(Rl, axis=0)
        sc = np.where(sc > 1e-9, sc, 1.0)
        node = {"name": _safe(b.name, f"bone_{b.index}"), "translation": tl.tolist(),
                "rotation": _quat_from_matrix(Rl / sc), "extras": {"tag": b.tag}}
        if np.abs(sc - 1.0).max() > 1e-5:
            node["scale"] = sc.tolist()
        nodes.append(node)
        bone_node[b.index] = len(nodes) - 1
    roots = []
    for b in model.bones:
        if 0 <= b.parent < len(model.bones) and b.parent in bone_node:
            nodes[bone_node[b.parent]].setdefault("children", []).append(bone_node[b.index])
        else:
            roots.append(bone_node[b.index])

    by_name = {}
    for b in model.bones:
        by_name.setdefault(b.name, b)
    groups = {}
    for m in model.meshes:
        groups.setdefault(m.part, []).append(m)
    for part, ms in groups.items():
        bone = by_name.get(part)
        inv = np.linalg.inv(bone.matrix) if bone is not None and bone.matrix is not None else np.eye(4)
        prims = []
        for m in ms:
            if not len(m.triangles):
                continue
            p = m.positions.astype(np.float64) @ inv[:3, :3].T + inv[:3, 3]
            p = (p @ _AXES.T).astype(np.float32)
            attrs = {"POSITION": add_acc(p, 5126, "VEC3", 34962, True)}
            if m.normals is not None:
                n = m.normals.astype(np.float64) @ inv[:3, :3].T @ _AXES.T
                ln = np.linalg.norm(n, axis=1, keepdims=True)
                n = np.where(ln > 1e-9, n / np.where(ln > 1e-9, ln, 1.0), [0.0, 1.0, 0.0])
                attrs["NORMAL"] = add_acc(n.astype(np.float32), 5126, "VEC3", 34962)
            if m.uvs is not None:
                attrs["TEXCOORD_0"] = add_acc(m.uvs.astype(np.float32), 5126, "VEC2", 34962)
            idx = add_acc(m.triangles.astype(np.uint32).reshape(-1), 5125, "SCALAR", 34963)
            prims.append({"attributes": attrs, "indices": idx, "mode": 4,
                          "material": int(min(max(m.material, 0), len(materials) - 1))})
        if not prims:
            continue
        meshes.append({"name": _safe(part, "part"), "primitives": prims})
        if bone is not None:
            nodes[bone_node[bone.index]]["mesh"] = len(meshes) - 1
        else:
            nodes.append({"name": _safe(part, "part"), "mesh": len(meshes) - 1})
            roots.append(len(nodes) - 1)
    doc = {"asset": {"version": "2.0", "generator": "ModLab gta5.export"},
           "scene": 0, "scenes": [{"name": _safe(model.name.split("/")[-1], "model"), "nodes": roots}],
           "nodes": nodes, "meshes": meshes, "materials": materials, "accessors": accessors, "bufferViews": views}
    if images:
        doc["images"], doc["textures"] = images, tex_gltf
    buf.extend(bytes(-len(buf) % 4))
    doc["buffers"] = [{"byteLength": len(buf)}]
    js = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(buf)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(buf), b"BIN\0") + bytes(buf))


def manifest(model, textures: dict | None = None) -> dict:
    """Beschrijving van het model voor wie het verder verwerkt (onderdelen, botten, materialen, texturen)."""
    textures = textures or {}
    used = sorted({v.lower() for m in model.materials for v in m.textures.values()})
    return {"model": model.stats(), "parts": model.parts(), "bones": [b.info() for b in model.bones],
            "materials": [dict(m.info(), paint=paint_slot(m)) for m in model.materials],
            "textures": [{"name": n, "found": n in textures,
                          **({k: v for k, v in textures[n].info().items() if k != "name"} if n in textures else {})}
                         for n in used]}
