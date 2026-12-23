"""Shaders inside a cooked material of Unreal Engine 4.26 (DirectX 11/12, stored in the material itself).

A material holds one archive of compiled shaders per combination of quality and feature level. archives() finds them and
let_light_through() gives every pixel shader that fills the G-buffer the shading model that the game uses for leaves: light
that falls on the back of the surface then shines through it in the colour of the surface. ModLab contains no shader code
of the game, it only changes the shaders in the files of the user.

An archive: <i count> <20-byte hash per shader> <i count>, then per shader <i size> <LZ4 block> <i size unpacked> <u8 kind>.
"""
from __future__ import annotations

import math
import struct

PIXEL = 3                                   # kind of a shader
SHADING = {129: 134, 193: 198}              # G-buffer byte: default lit -> two-sided foliage (low half 1 -> 6)
MOV, SQRT, CUSTOM_DATA = 54, 75, 53         # instructions of shader model 5
O2_W, O3_XYZ, O4_XYZ, O4_W, O4 = 0x102082, 0x102072, 0x102072, 0x102082, 0x1020F2
NUMBER, FOUR_NUMBERS = 0x4001, 0x4002


class ShaderError(ValueError):
    pass


# ------------------------------------------------------------------ LZ4 block
def unpack(b: bytes, size: int) -> bytes:
    out, i = bytearray(), 0

    def length(n, i):
        if n == 15:
            while True:
                more = b[i]
                n, i = n + more, i + 1
                if more != 255:
                    break
        return n, i

    try:
        while i < len(b):
            token = b[i]
            n, i = length(token >> 4, i + 1)
            out += b[i:i + n]
            i += n
            if i >= len(b):
                break
            back = b[i] | b[i + 1] << 8
            n, i = length(token & 15, i + 2)
            n += 4
            start = len(out) - back
            if not back or start < 0 or len(out) + n > size:
                raise ShaderError("shader niet leesbaar")
            if back >= n:
                out += out[start:start + n]
            else:
                out += (out[start:] * (n // back + 1))[:n]
    except IndexError:
        raise ShaderError("shader niet leesbaar") from None
    if len(out) != size:
        raise ShaderError("shader niet leesbaar")
    return bytes(out)


def pack(b: bytes) -> bytes:
    out, seen, i, done = bytearray(), {}, 0, 0

    def length(n):
        return b"" if n < 15 else b"\xff" * ((n - 15) // 255) + bytes([(n - 15) % 255])

    def put(end, match=0, back=0):
        n = end - done
        out.append(min(n, 15) << 4 | (min(match - 4, 15) if match else 0))
        out.extend(length(n) + b[done:end])
        if match:
            out.extend(struct.pack("<H", back) + length(match - 4))

    # the format wants the last match to start 12 bytes before the end and the last 5 bytes to be literal
    while i < len(b) - 12:
        key = b[i:i + 4]
        old = seen.get(key)
        seen[key] = i
        if old is None or i - old > 0xFFFF:
            i += 1
            continue
        n = 4
        while i + n < len(b) - 5 and b[old + n] == b[i + n]:
            n += 1
        put(i, n, i - old)
        i += n
        done = i
    put(len(b))
    return bytes(out)


# ------------------------------------------------------------------ DXBC container
_SINES = [int(abs(math.sin(i + 1)) * 2 ** 32) & 0xFFFFFFFF for i in range(64)]
_SHIFTS = [7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4 + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4


def _md5_block(state, block):
    m = struct.unpack("<16I", block)
    a, b, c, d = state
    for i in range(64):
        if i < 16:
            f, g = (b & c) | (~b & d), i
        elif i < 32:
            f, g = (d & b) | (~d & c), (5 * i + 1) % 16
        elif i < 48:
            f, g = b ^ c ^ d, (3 * i + 5) % 16
        else:
            f, g = c ^ (b | (~d & 0xFFFFFFFF)), (7 * i) % 16
        f = (f + a + _SINES[i] + m[g]) & 0xFFFFFFFF
        a, d, c = d, c, b
        b = (b + (f << _SHIFTS[i] | f >> (32 - _SHIFTS[i]))) & 0xFFFFFFFF
    return tuple((x + y) & 0xFFFFFFFF for x, y in zip(state, (a, b, c, d)))


def checksum(dxbc: bytes) -> bytes:
    """The checksum that DirectX wants in a shader: MD5 with an ending of its own, over everything after the first 20 bytes."""
    data = dxbc[20:]
    full = len(data) // 64 * 64
    state = (0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476)
    for i in range(0, full, 64):
        state = _md5_block(state, data[i:i + 64])
    rest = data[full:] + b"\x80"
    bits, end = struct.pack("<I", len(data) * 8 & 0xFFFFFFFF), struct.pack("<I", (len(data) * 2 | 1) & 0xFFFFFFFF)
    if len(rest) > 56:
        state = _md5_block(state, rest.ljust(64, b"\0"))
        rest = b""
        last = bits + bytes(56) + end
    else:
        last = bits + rest.ljust(56, b"\0") + end
    return struct.pack("<4I", *_md5_block(state, last))


def _instructions(words):
    """[(position, length)] in words; the first two words are the version and the length of the program."""
    i, out = 2, []
    while i < len(words):
        n = words[i + 1] if words[i] & 0x7FF == CUSTOM_DATA else words[i] >> 24 & 0x7F
        if not n or i + n > len(words):
            raise ShaderError("shader niet leesbaar")
        out.append((i, n))
        i += n
    return out


def _translucent(words):
    """The program with the shading model of leaves, or None when it does not write the default model to the G-buffer."""
    if words[0] >> 16:                      # not a pixel shader
        return None
    code = _instructions(words)
    values = {struct.unpack("<I", struct.pack("<f", a / 255))[0]: struct.unpack("<I", struct.pack("<f", b / 255))[0]
              for a, b in SHADING.items()}
    model = colour = extra = None
    for k, (i, n) in enumerate(code):
        if words[i] & 0x7FF != MOV:
            continue
        if words[i + 1:i + 4] == [O2_W, 2, NUMBER]:
            if model is not None or words[i + 4] not in values:
                raise ShaderError("onverwachte shader")
            model = i
        elif words[i + 1:i + 3] == [O3_XYZ, 3]:
            colour = k
        elif words[i + 1:i + 8] == [O4, 4, FOUR_NUMBERS, 0, 0, 0, 0]:
            if extra is not None:
                raise ShaderError("onverwachte shader")
            extra = k
    if model is None:
        return None
    if colour is None or extra is None or code[colour][1] != 5:
        raise ShaderError("onverwachte shader")
    # the register with the colour must still hold it where the extra data is written: only outputs are set in between
    first, last = sorted((colour, extra))
    if any(words[i] & 0x7FF != MOV or words[i + 1] >> 12 & 0xFF != 2 for i, _n in code[first:last]):
        raise ShaderError("onverwachte shader")
    source = words[code[colour][0] + 3:code[colour][0] + 5]
    at, size = code[extra]
    out = list(words)
    out[model + 4] = values[words[model + 4]]
    out[at:at + size] = [5 << 24 | SQRT, O4_XYZ, 4, *source,                         # the engine squares it again
                         5 << 24 | MOV, O4_W, 4, NUMBER, 0x3F800000]
    out[1] = len(out)
    return out


def let_light_through(dxbc: bytes):
    """A compiled shader with the shading model of leaves, or None when it is not one that needs it."""
    if dxbc[:4] != b"DXBC" or struct.unpack_from("<I", dxbc, 24)[0] != len(dxbc):
        raise ShaderError("shader niet leesbaar")
    parts, changed = [], False
    for at in struct.unpack_from(f"<{struct.unpack_from('<I', dxbc, 28)[0]}I", dxbc, 32):
        kind, size = struct.unpack_from("<4sI", dxbc, at)
        data = dxbc[at + 8:at + 8 + size]
        if kind in (b"SHEX", b"SHDR"):
            words = _translucent(list(struct.unpack(f"<{size // 4}I", data)))
            if words is None:
                return None
            data, changed = struct.pack(f"<{len(words)}I", *words), True
        parts.append(kind + struct.pack("<I", len(data)) + data)
    if not changed:
        return None
    places, at = [], 32 + 4 * len(parts)
    for part in parts:
        places.append(at)
        at += len(part)
    out = dxbc[20:24] + struct.pack(f"<{2 + len(parts)}I", at, len(parts), *places) + b"".join(parts)
    return b"DXBC" + checksum(bytes(20) + out) + out


# ------------------------------------------------------------------ archives in a material
def _entries(d, at, count):
    out = []
    for _ in range(count):
        if at + 9 > len(d):
            return None
        size = struct.unpack_from("<i", d, at)[0]
        if not 0 < size <= len(d) - at - 9:
            return None
        full, kind = struct.unpack_from("<iB", d, at + 4 + size)
        if not 0 < full < 1 << 24 or kind > 8:
            return None
        out.append((at, size, full, kind))
        at += 9 + size
    try:
        return out if b"DXBC" in _code(d, out[0]) else None      # a few numbers can look like an archive by chance
    except ShaderError:
        return None


def _code(d, entry):
    at, size, full, _kind = entry
    raw = d[at + 4:at + 4 + size]
    return raw if size == full else unpack(raw, full)


def archives(d: bytes) -> list:
    """[[(position, size, size unpacked, kind)]]: the shaders in the data of a material, per archive."""
    out, at = [], 0
    while at < len(d) - 8:
        n = struct.unpack_from("<i", d, at)[0]
        second = at + 4 + 20 * n
        if 0 < n < 5000 and second + 4 <= len(d) and struct.unpack_from("<i", d, second)[0] == n:
            found = _entries(d, second + 4, n)
            if found:
                out.append(found)
                last = found[-1]
                at = last[0] + 9 + last[1]
                continue
        at += 1
    return out


def _table(d, count, first):
    """Position of the table with the start of every archive's part: <i count> {<I start> <2 bytes>} <I total size>."""
    found = []
    for at in range(first):
        if struct.unpack_from("<i", d, at)[0] != count:
            continue
        starts = [struct.unpack_from("<I", d, at + 4 + 6 * k)[0] for k in range(count)]
        body = at + 8 + 6 * count
        total = struct.unpack_from("<I", d, body - 4)[0]
        if starts[0] == 0 and starts == sorted(set(starts)) and starts[-1] < total and body + total == len(d):
            found.append(at)
    if len(found) != 1:
        raise ShaderError("shaders niet gevonden")
    return found[0]


def translucent_material(d: bytes) -> tuple:
    """(data, number of changed shaders) of a material export whose surface lets light through."""
    groups = archives(d)
    if not groups:
        raise ShaderError("shaders niet gevonden")
    edits = []
    for entries in groups:
        for at, size, full, kind in entries:
            if kind != PIXEL:
                continue
            code = _code(d, (at, size, full, kind))
            start = code.find(b"DXBC")
            if start < 0:
                raise ShaderError("shader niet leesbaar")
            end = start + struct.unpack_from("<I", code, start + 24)[0]
            new = let_light_through(code[start:end])
            if new is None:
                continue
            code = code[:start] + new + code[end:]
            packed = pack(code)
            edits.append((at, at + 9 + size, struct.pack("<i", len(packed)) + packed + struct.pack("<iB", len(code), kind)))
    if not edits:
        raise ShaderError("onverwachte shader")
    count = len(groups)
    table = _table(d, count, groups[0][0][0])
    body = table + 8 + 6 * count

    def grown(position):
        return sum(len(new) - (end - at) for at, end, new in edits if end <= position)

    out = bytearray(d)
    for k in range(count):
        at = table + 4 + 6 * k
        start = struct.unpack_from("<I", d, at)[0]
        struct.pack_into("<I", out, at, start + grown(body + start))
    struct.pack_into("<I", out, body - 4, len(d) - body + grown(len(d)))
    for at, end, new in reversed(edits):
        out[at:end] = new
    return bytes(out), len(edits)
