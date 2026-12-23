"""Test for rebuilding sounds of the Definitive Edition with another length (plugins/gta_audio.py). The packages are
generated here; the byte layout was checked against the game's own files.

    python tests/test_gta_longsamples.py"""
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_audio as A  # noqa: E402
from plugins import ue4pkg  # noqa: E402


def make_package(cls="SkeletalMesh", data=b"\0" * 12):
    """Smallest cooked package: written with the writer, read back with the reader."""
    p = object.__new__(ue4pkg.Package)
    p._versions = struct.pack("<4i", -7, 0, 0, 0)
    p._folder, p.flags, p.guid = "None", 0x80000000, bytes(16)
    p._generations, p._engine = [(1, 1)], [(bytes(10), ""), (bytes(10), "")]
    p._compression = p._source = p._world = bytes(4)
    p._chunks, p._after, p._registry, p._raw_depends = [], b"", bytes(4), bytes(4)
    p._pc, p._uexp_tail = 0, b"\xc1\x83\x2a\x9e"
    p.names, p._hash, p.imports, p.exports = [], [], [], []
    c = p.import_index("/Script/CoreUObject", "Class", cls, p.import_index("/Script/CoreUObject", "Package", "/Script/Engine"))
    p.exports.append({"class": c, "super": 0, "template": 0, "outer": 0, "name": p.name("X"), "flags": 3,
                      "forced": (0, 0, 0), "guid": bytes(16), "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [c], []],
                      "first": 0, "counts": (), "data": data})
    return p



def tag(p, name, typ, data, extra=b""):
    return struct.pack("<4i", *p.name(name), *p.name(typ)) + struct.pack("<ii", len(data), 0) + extra + b"\0" + data


def ogg(seconds, rate):
    t = np.arange(int(seconds * rate)) / rate
    return A.encode_fit((0.3 * np.sin(2 * np.pi * 110 * t)).astype(np.float32)[:, None], rate, 1 << 20)[0]


def make_wave(sound, loop):
    _ch, rate, frames = A.ogg_info(sound)
    p = make_package("SoundWave")
    none = struct.pack("<ii", *p.name("None"))
    d = b""
    if loop:
        d += struct.pack("<4i", *p.name("bLooping"), *p.name("BoolProperty")) + struct.pack("<ii", 0, 0) + b"\1\0"
    d += (tag(p, "SampleRate", "IntProperty", struct.pack("<i", rate))
          + tag(p, "Duration", "FloatProperty", struct.pack("<f", frames / rate))
          + tag(p, "TotalSamples", "FloatProperty", struct.pack("<f", frames)) + none + bytes(16))
    p.exports[0]["data"] = d
    header = len(p.write()[0])
    d += struct.pack("<IIq", len(sound), len(sound), header + len(d) + 16)
    p.exports[0]["data"] = d + sound + bytes(range(16)) + bytes(4)
    return p.write()


short = ogg(0.5, 18000)
a, b = make_wave(short, True)
assert A.is_looping(a, b) and not A.is_looping(*make_wave(short, False))
assert A.rebuild_wave(a, b, short) == (a, b), "the same sound gives the same file"
long = ogg(6.0, 44100)
a2, b2 = A.rebuild_wave(a, b, long)
w = A.parse_wave(b2)
assert (w["rate"], w["size"]) == (44100, len(long)) and abs(w["duration"] - 6.0) < 0.01, w
assert len(a2) == len(a) and b2[w["start"]:w["start"] + w["size"]] == long and b2[-24:-8] == b[-24:-8]
assert ue4pkg.Package(a2, b2).write() == (a2, b2)
# a sound that the game plays once gets the loop flag, and its Ogg data is still found
c, d = make_wave(short, False)
c2, d2 = A.rebuild_wave(c, d, long, loop=True)
w2 = A.parse_wave(d2)
assert A.is_looping(c2, d2) and d2[w2["start"]:w2["start"] + w2["size"]] == long and len(c2) > len(c)
assert struct.unpack_from("<q", d2, w2["start"] - 8)[0] == len(c2) + w2["start"]
assert (w2["rate"], w2["size"]) == (44100, len(long)) and A.rebuild_wave(c2, d2, long, loop=True) == (c2, d2)
assert A.rebuild_wave(a, b, long, loop=True) == (a2, b2), "already looping: nothing extra"
# a sound that has to be louder than a file at full scale gets a volume of its own
c3, d3 = A.set_volume(*A.rebuild_wave(c, d, long), 2.0)
w3 = A.parse_wave(d3)
assert d3[w3["start"]:w3["start"] + w3["size"]] == long and not A.is_looping(c3, d3)
assert struct.unpack_from("<q", d3, w3["start"] - 8)[0] == len(c3) + w3["start"]
first = A.ue4de._tags(d3, 0, w3["start"], ue4pkg.Package(c3, d3).names)[0][0]
assert first[:2] == ("Volume", "FloatProperty") and struct.unpack_from("<f", d3, first[4])[0] == 2.0
c4, d4 = A.set_volume(c3, d3, 1.5)      # a volume that is there already is raised
assert c4 == c3 and struct.unpack_from("<f", d4, first[4])[0] == 3.0 and A.parse_wave(d4) == w3
two = ogg(2.0, 44100)                   # as long as the volume is high: the duration is still found
c5, d5 = A.set_volume(*A.rebuild_wave(c, d, two), 2.0)
assert A.parse_wave(d5)["duration"] == 2.0 and A.parse_wave(d5)["duration_at"] > first[4]
bad = bytearray(b)
bad[w["start"] - 8] ^= 1
try:
    A.rebuild_wave(a, bytes(bad), long)
    raise SystemExit("FAIL unknown layout must be refused")
except A.WaveError:
    pass
print("OK   sound: rebuilt with another length and sample rate, unknown layout refused")


def make_cue(parts):
    p = make_package("SoundNodeProceduralWavePlayer")
    none = struct.pack("<ii", *p.name("None"))
    body, start = b"", 0.0
    for name, frames, rate in parts:
        body += tag(p, "Duration", "FloatProperty", struct.pack("<f", frames / rate))
        if start:
            body += tag(p, "ActualStartTime", "FloatProperty", struct.pack("<f", start))
        body += tag(p, "TotalNumFrames", "UInt32Property", struct.pack("<I", frames))
        body += tag(p, "SoundAsset", "SoftObjectProperty", struct.pack("<3i", *p.name(f"/Game/X/{name}.{name}"), 0)) + none
        start += frames / rate
    inner = (struct.pack("<4i", *p.name("SoundWaveAssets"), *p.name("StructProperty")) + struct.pack("<ii", len(body), 0)
             + struct.pack("<ii", *p.name("CachedSoundWaveAsset")) + bytes(17))
    value = struct.pack("<i", len(parts)) + inner + body
    p.exports[0]["data"] = (tag(p, "SoundWaveAssets", "ArrayProperty", value, struct.pack("<ii", *p.name("StructProperty")))
                            + none + bytes(4))
    return p.write()


old = [("S_001_Start", 27609, 44100), ("S_001_Loop", 14938, 18000)]
new = [("S_001_Start", 27000, 44100), ("S_001_Loop", 264600, 44100)]
a, b = make_cue(old)
assert A.rebuild_cue(a, b, {n: (f, r) for n, f, r in old}) == (a, b)
assert A.rebuild_cue(a, b, {n: (f, r) for n, f, r in new}) == make_cue(new)
try:
    A.rebuild_cue(a, b, {"S_001_Start": (1, 1)})
    raise SystemExit("FAIL a missing part must be refused")
except A.WaveError:
    pass
print("OK   cue: start and loop get their new lengths")
