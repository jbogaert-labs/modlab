"""Edit cooked Cascade particle systems and material instances of Unreal 4.26 (GTA Trilogy DE).

A cooked particle system is a flat list of exports: the system, its emitters, their LOD levels and the modules (lifetime,
size, colour over life...). An Effect opens such a package, copies the modules that a new emitter needs, gives them new
values and rewrites the list of emitters. Nothing is made from scratch, so flags and references that the engine expects
stay as the game has them.
"""
from __future__ import annotations

import copy
import struct

import numpy as np

from plugins import ue4de
from plugins import ue4pkg

NEW_NUMBER = 900            # copies are called <Module>_900 and up, clear of the numbers in the game


def tags_of(package, data: bytes, start=0, end=None) -> list:
    return ue4de._tags(data, start, len(data) if end is None else end, package.names)[0]


def class_of(package, export: int) -> str:
    """Class name of an export (1 is the first), '' when there is no such export."""
    if not 0 < export <= len(package.exports) or package.exports[export - 1]["class"] >= 0:
        return ""
    return package.text(package.imports[-package.exports[export - 1]["class"] - 1][5:7])


def rename_package(package, old: str, new: str):
    """Give the package and its main object another path (/Game/...)."""
    for a, b in ((old, new), (old.rsplit("/", 1)[-1], new.rsplit("/", 1)[-1])):
        if a not in package.names:
            raise ue4pkg.PackageError(f"naam niet gevonden: {a}")
        i = package.names.index(a)
        package.names[i], package._hash[i] = b, ue4pkg.name_hashes(b)


class Props:
    """Writes tagged properties with the names of one package."""

    def __init__(self, package):
        self.package = package

    def name(self, text, number=0) -> bytes:
        return struct.pack("<ii", *self.package.name(text, number))

    def tag(self, key, kind, body, extra=b"") -> bytes:
        return self.name(key) + self.name(kind) + struct.pack("<ii", len(body), 0) + extra + b"\0" + body

    def float(self, key, value):
        return self.tag(key, "FloatProperty", struct.pack("<f", value))

    def int(self, key, value):
        return self.tag(key, "IntProperty", struct.pack("<i", value))

    def object(self, key, index):
        return self.tag(key, "ObjectProperty", struct.pack("<i", index))

    def bool(self, key, value):
        return self.name(key) + self.name("BoolProperty") + struct.pack("<iiBB", 0, 0, int(value), 0)

    def byte(self, key, value):
        return self.tag(key, "ByteProperty", bytes([value]), self.name("None"))

    def enum(self, key, kind, value):
        return self.tag(key, "ByteProperty", self.name(value), self.name(kind))

    def text(self, key, value):
        return self.tag(key, "NameProperty", self.name(value))

    def struct(self, key, kind, body):
        return self.tag(key, "StructProperty", body, self.name(kind) + bytes(16))

    def objects(self, key, indexes):
        return self.tag(key, "ArrayProperty", struct.pack(f"<{len(indexes) + 1}i", len(indexes), *indexes),
                        self.name("ObjectProperty"))

    def structs(self, key, kind, items):
        body = b"".join(items)
        inner = self.name(key) + self.name("StructProperty") + struct.pack("<ii", len(body), 0) + self.name(kind) + bytes(17)
        return self.tag(key, "ArrayProperty", struct.pack("<i", len(items)) + inner + body, self.name("StructProperty"))

    def table(self, key, rows, op, entries, stride, sub):
        """RawDistributionFloat or RawDistributionVector with its lookup table and no distribution object."""
        low, high = rows.min(0), rows.max(0)
        values = struct.pack(f"<i{rows.size}f", rows.size, *rows.ravel())
        table = (self.float("TimeScale", entries - 1) + self.float("TimeBias", 0)
                 + self.tag("Values", "ArrayProperty", values, self.name("FloatProperty")) + self.byte("Op", op)
                 + self.byte("EntryCount", entries) + self.byte("EntryStride", stride) + self.byte("SubEntryStride", sub)
                 + self.name("None"))
        body = self.float("MinValue", low.min()) + self.float("MaxValue", high.max())
        vector = rows.shape[1] == 3
        if vector:
            body += (self.struct("MinValueVec", "Vector", struct.pack("<3f", *low))
                     + self.struct("MaxValueVec", "Vector", struct.pack("<3f", *high)))
        body += self.object("Distribution", 0) + self.struct("Table", "DistributionLookupTable", table) + self.name("None")
        return self.struct(key, "RawDistributionVector" if vector else "RawDistributionFloat", body)

    def fixed(self, key, value):
        """One value (number or 3 numbers) for every particle."""
        rows = np.atleast_1d(np.asarray(value, float))[None]
        return self.table(key, rows, 1, 1, rows.shape[1], 0)

    def between(self, key, low, high):
        """A random value per particle between low and high."""
        rows = np.stack([np.atleast_1d(np.asarray(v, float)) for v in (low, high)])
        return self.table(key, rows, 2, 1, 2 * rows.shape[1], rows.shape[1])

    def over_life(self, key, values):
        """Values spread evenly over the life of a particle: a list of numbers or an array (n, 3)."""
        rows = np.asarray(values, float)
        rows = rows[:, None] if rows.ndim == 1 else rows
        if not 1 < len(rows) < 256:
            raise ValueError("2 to 255 values")
        return self.table(key, rows, 1, len(rows), rows.shape[1], 0)


class Effect(Props):
    """One particle system. Exports are numbered from 1, as references in the package are."""

    def __init__(self, uasset: bytes, uexp: bytes):
        super().__init__(ue4pkg.Package(uasset, uexp))
        self.number = NEW_NUMBER

    def expect(self, classes: dict):
        """{export number: class name}: refuse a file that is not laid out like the one the recipe was made for."""
        for i, want in classes.items():
            if class_of(self.package, i) != want:
                raise ue4pkg.PackageError(f"onderdeel {i} is geen {want}")

    def props(self, i: int) -> dict:
        """{property: (start, end) of its value in the data of export i}."""
        return {t[0]: (t[4], t[5]) for t in tags_of(self.package, self.package.exports[i - 1]["data"])}

    def reference(self, i, key) -> int:
        return struct.unpack_from("<i", self.package.exports[i - 1]["data"], self.props(i)[key][0])[0]

    def references(self, i, key) -> list:
        data, (start, end) = self.package.exports[i - 1]["data"], self.props(i)[key]
        return list(struct.unpack_from(f"<{(end - start) // 4 - 1}i", data, start + 4))

    def copy(self, i: int) -> int:
        self.number += 1
        new = copy.deepcopy(self.package.exports[i - 1])
        new["name"] = (new["name"][0], self.number)
        self.package.exports.append(new)
        return len(self.package.exports)

    def set(self, i: int, /, **new) -> int:
        """Replace or add properties of export i; None leaves a property out, so the engine uses its default."""
        export = self.package.exports[i - 1]
        data, out = export["data"], b""
        tags = tags_of(self.package, data)
        for key, _type, _extra, tag, _start, end in tags:
            out += (new.pop(key) or b"") if key in new else data[tag:end]
        rest = data[tags[-1][5]:] if tags else data
        export["data"] = out + b"".join(v for v in new.values() if v) + rest
        self.preload(i)
        return i

    def new(self, i: int, /, **props) -> int:
        """A copy of export i with other properties."""
        return self.set(self.copy(i), **props)

    def preload(self, i: int):
        """What export i refers to must be loaded before it: rebuild that list of the package."""
        export, found = self.package.exports[i - 1], []
        data = export["data"]

        def walk(start, end):
            for _key, kind, extra, _tag, a, b in tags_of(self.package, data, start, end):
                if kind == "ObjectProperty":
                    found.append(struct.unpack_from("<i", data, a)[0])
                elif kind == "ArrayProperty" and extra == "ObjectProperty":
                    found.extend(struct.unpack_from(f"<{(b - a) // 4 - 1}i", data, a + 4))
                elif kind == "StructProperty" and extra.startswith("RawDistribution"):
                    walk(a, b)
        walk(0, len(data))
        export["deps"][1] = list(dict.fromkeys(r for r in found if r))

    # ------------------------------------------------------------------ bursts
    def burst(self, i: int) -> dict:
        """{'Count': position, 'Time': position} of the first burst in the data of spawn module i ({} without a burst)."""
        if "BurstList" not in self.props(i):
            return {}
        start, end = self.props(i)["BurstList"]
        data = self.package.exports[i - 1]["data"]
        if not struct.unpack_from("<i", data, start)[0]:
            return {}
        return {t[0]: t[4] for t in tags_of(self.package, data, start + 53, end)}

    def burst_count(self, i: int) -> int:
        at = self.burst(i).get("Count")
        return struct.unpack_from("<i", self.package.exports[i - 1]["data"], at)[0] if at else 0

    def set_burst(self, i: int, count: int, time: float | None = None):
        at, export = self.burst(i), self.package.exports[i - 1]
        if "Count" not in at or (time is not None and "Time" not in at):
            raise ue4pkg.PackageError(f"onderdeel {i} heeft geen salvo")
        data = bytearray(export["data"])
        struct.pack_into("<i", data, at["Count"], count)
        if time is not None:
            struct.pack_into("<f", data, at["Time"], time)
        export["data"] = bytes(data)

    # ------------------------------------------------------------------ emitters
    def required(self, i: int, material: str, whole=True, **props) -> int:
        """Copy of a Required module with another material (/Game/...). whole: draw the whole square, because the outline
        that was cooked for the old picture does not fit another one."""
        ref = self.package.import_asset(material, "MaterialInstanceConstant")
        if whole:
            props["CutoutTexture"] = None
        new = self.new(i, Material=self.object("Material", ref), **props)
        if whole:
            export = self.package.exports[new - 1]
            data = export["data"]
            at = ue4de._tags(data, 0, len(data), self.package.names)[1]
            if struct.unpack_from("<2i", data, at) != (0, 1) or len(data) != at + 12 + 8 * struct.unpack_from("<i", data, at + 8)[0]:
                raise ue4pkg.PackageError(f"onderdeel {i}: onverwachte uitsnede")
            export["data"] = data[:at + 8] + struct.pack("<i", 0)
        return new

    def emitter(self, i: int, name: str, required: int, spawn: int, count: int, modules: list, time=0.0) -> int:
        """A copy of emitter i that fires `count` particles at once and has its own modules."""
        spawn = self.new(spawn, BurstScale=self.fixed("BurstScale", 1))
        self.set_burst(spawn, count, time)
        emitter = self.copy(i)
        level = self.new(self.references(i, "LODLevels")[0], bEnabled=None, RequiredModule=self.object("RequiredModule", required),
                         Modules=self.objects("Modules", modules), SpawnModule=self.object("SpawnModule", spawn),
                         PeakActiveParticles=self.int("PeakActiveParticles", count))
        self.package.exports[level - 1]["outer"] = emitter
        self.package.exports[level - 1]["deps"][3] = [emitter]
        return self.set(emitter, EmitterName=self.text("EmitterName", name), LODLevels=self.objects("LODLevels", [level]))


def material(uasset: bytes, uexp: bytes, old: str, new: str, texture: str, scalars: dict, vectors: dict | None = None):
    """Copy of a material instance with one texture, BaseColor: another path, texture and values. (uasset, uexp)"""
    package = ue4pkg.Package(uasset, uexp)
    w, export = Props(package), package.exports[0]
    data = export["data"]
    tags = tags_of(package, data)
    start, end = next(((t[4], t[5]) for t in tags if t[0] == "TextureParameterValues"), (0, 0))
    if end - start != 4 + 49 + 33 or struct.unpack_from("<i", data, start)[0] != 1:
        raise ue4pkg.PackageError(f"{old}: onverwachte textures")
    was = struct.unpack_from("<i", data, start + 53 + 13)[0]
    ref = package.import_asset(texture, "Texture2D")

    def values(key, kind, items):
        # FMaterialParameterInfo (name, GlobalParameter, index -1), the value, and an empty expression id
        return w.structs(key, kind, [w.name(n) + b"\x02" + struct.pack("<i", -1) + v + bytes(16) for n, v in items])

    out = b""
    for key, _type, _extra, tag, _start, stop in tags:
        if key == "ScalarParameterValues":
            out += values(key, "ScalarParameterValue", [(n, struct.pack("<f", v)) for n, v in scalars.items()])
        elif key == "VectorParameterValues":
            out += values(key, "VectorParameterValue", [(n, struct.pack("<4f", *v)) for n, v in (vectors or {}).items()])
        elif key == "TextureParameterValues":
            out += values(key, "TextureParameterValue", [("BaseColor", struct.pack("<i", ref))])
        elif key != "TextureStreamingData":
            out += data[tag:stop]
    export["data"] = out + data[tags[-1][5]:]
    export["deps"][1] = [ref if r == was else r for r in export["deps"][1]]
    rename_package(package, old, new)
    return package.write()
