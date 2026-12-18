"""Geluid uit een GTA V-.awc (Audio Wave Container): alle kanalen met hun samples.

Opbouw: kop ('ADAT', vlaggen, aantal kanalen), per kanaal een naam-hash (29 bits van joaat) en een rij blokken
(formaat, data, en bij motorgeluid ook korrels en loops), dan de blokken zelf. Samples zijn PCM (16 bit) of
IMA-ADPCM (blokken van 2048 bytes). De naam zelf staat niet in het bestand: bekende namen van motorgeluid
(engine_accel, exhaust_accel, idle, ...) worden uit de hash herkend, de rest heet 0x........

Niet ondersteund: versleutelde .awc (radio en muziek van de game) en meerkanaals-streams (muziek).
"""
from __future__ import annotations

import struct

import numpy as np

from .meta import joaat

MAGIC = b"ADAT"
DATA, FORMAT, PEAK, GRAINS, LOOPS, MARKERS, STREAMFORMAT, SEEKTABLE, MIDI = 0x55, 0xFA, 0x36, 0x5A, 0xD9, 0xBD, 0x48, \
    0xA3, 0x68
PCM, ADPCM = 0, 4
MAX_STREAMS = 4096
MAX_SAMPLES = 96_000 * 600

# namen van kanalen in motor-awc's (hash -> naam wordt hiermee opgezocht)
_KNOWN = ("engine_accel engine_decel exhaust_accel exhaust_decel engine_idle exhaust_idle idle engine exhaust "
          "engine_low engine_high exhaust_low exhaust_high engine_loop exhaust_loop low_revs high_revs "
          "revs_off limiter rev_limiter limiter_pops ignition startup start_loop shutdown induction turbo "
          "turbo_whine dump_valve blow_off transmission gear_change gearbox npc_engine npc_exhaust "
          "engine_npc exhaust_npc npc_low npc_high npc_idle left right").split()
KNOWN = {joaat(n) & 0x1FFFFFFF: n for n in _KNOWN}

_INDEX = (-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8)
_STEP = (7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97,
         107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
         876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428,
         4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350,
         22385, 24623, 27086, 29794, 32767)


class AwcError(Exception):
    pass


def decode_adpcm(data: bytes, samples: int) -> np.ndarray:
    """IMA-ADPCM van GTA V (blokken van 2048 bytes: 4 bytes kop, dan 2044 bytes met twee samples per byte)."""
    n_blocks = (len(data) + 2047) // 2048
    if not n_blocks:
        return np.zeros(0, dtype=np.int16)
    step_tab = np.array(_STEP, dtype=np.int64)
    idx_tab = np.array(_INDEX, dtype=np.int64)
    blocks = np.zeros((n_blocks, 2048), dtype=np.uint8)
    flat = np.frombuffer(data, dtype=np.uint8)
    blocks.reshape(-1)[:len(flat)] = flat
    index = np.clip(blocks[:, 0].astype(np.int64), 0, 88)
    pred = blocks[:, 2:4].copy().view("<i2").reshape(-1).astype(np.int64)
    body = blocks[:, 4:]
    nib = np.empty((n_blocks, 4088), dtype=np.int64)
    nib[:, 0::2] = body & 0x0F
    nib[:, 1::2] = body >> 4
    res = np.empty((n_blocks, 4088), dtype=np.int16)
    # binnen een blok hangt elk sample van het vorige af; alle blokken lopen tegelijk door numpy
    for i in range(4088):
        n = nib[:, i]
        diff = (((n & 7) << 1) + 1) * step_tab[index] >> 3
        pred = pred + np.where(n & 8, -diff, diff)
        index = np.clip(index + idx_tab[n], 0, 88)
        res[:, i] = np.clip(pred, -32768, 32767)
    out = res.reshape(-1)
    return out[:samples] if samples else out


class Stream:
    __slots__ = ("id", "name", "rate", "samples", "codec", "chunks", "_data", "_grains", "loop_point", "headroom")

    def __init__(self, sid):
        self.id = sid
        self.name = KNOWN.get(sid, f"0x{sid:08X}")
        self.rate = self.samples = 0
        self.codec = None
        self.chunks = {}
        self._data = None
        self._grains = None
        self.loop_point = -1
        self.headroom = 0

    @property
    def playable(self) -> bool:
        return self._data is not None and self.codec in (PCM, ADPCM) and self.rate > 0

    @property
    def duration(self) -> float:
        return self.samples / self.rate if self.rate else 0.0

    @property
    def granular(self) -> bool:
        """Motorgeluid voor korrelsynthese (een opname die door de toeren loopt)."""
        return GRAINS in self.chunks

    def grains(self):
        """Korrels van een motoropname: (beginpositie in samples, toonhoogte in Hz) per korrel. Eén korrel is één
        motorcyclus (twee omwentelingen van de krukas); de toonhoogte is dus toeren / 120. Lege rijen als het
        kanaal geen korrels heeft."""
        if self._grains is None or len(self._grains) < 16:
            return np.zeros(0, np.int64), np.zeros(0, np.float32)
        n = (len(self._grains) - 4) // 12
        g = np.frombuffer(self._grains, dtype=[("pos", "<u4"), ("hz", "<f4"), ("lo", "<u2"), ("hi", "<u2")], count=n)
        ok = np.isfinite(g["hz"]) & (g["hz"] > 0.5) & (g["hz"] < 500) & (g["pos"] < max(self.samples, 1))
        return g["pos"][ok].astype(np.int64), g["hz"][ok].astype(np.float32)

    def pcm(self) -> np.ndarray:
        """Samples als int16 (mono)."""
        if not self.playable:
            raise AwcError(f"kanaal {self.name}: geen afspeelbaar geluid, codec {self.codec}")
        if self.codec == PCM:
            n = len(self._data) // 2
            x = np.frombuffer(self._data, dtype="<i2", count=n)
        else:
            x = decode_adpcm(bytes(self._data), self.samples)
        if self.samples and len(x) > self.samples:
            x = x[:self.samples]
        return x

    def floats(self) -> np.ndarray:
        """Samples als float32 tussen -1 en 1."""
        return self.pcm().astype(np.float32) / 32768.0

    def wav(self) -> bytes:
        """Compleet .wav-bestand (PCM 16 bit mono)."""
        x = self.pcm().astype("<i2").tobytes()
        return (b"RIFF" + struct.pack("<I", 36 + len(x)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, self.rate,
                                                                                  self.rate * 2, 2, 16)
                + b"data" + struct.pack("<I", len(x)) + x)

    def info(self) -> dict:
        out = {"id": f"0x{self.id:08X}", "name": self.name, "rate": self.rate, "samples": self.samples,
               "duration": round(self.duration, 3), "codec": {PCM: "PCM", ADPCM: "ADPCM"}.get(self.codec, "?"),
               "playable": self.playable, "granular": self.granular}
        if self.granular:
            hz = self.grains()[1]
            if len(hz):     # toeren = korrels per seconde x 120
                out["grains"] = int(len(hz))
                out["rpm"] = [int(round(float(hz.min()) * 120)), int(round(float(hz.max()) * 120))]
        return out


def parse(raw: bytes) -> list:
    """Alle kanalen van een .awc als [Stream]."""
    if len(raw) < 16:
        raise AwcError("geen AWC-bestand: te kort")
    if raw[:4] == b"TADA":
        raise AwcError("dit is een .awc van een console (big endian): niet ondersteund")
    if raw[:4] != MAGIC:
        raise AwcError("geen AWC-bestand, of versleuteld zoals de radio en muziek van de game")
    _ver, flags, count, _data_off = struct.unpack_from("<HHii", raw, 4)
    if not 0 <= count <= MAX_STREAMS:
        raise AwcError("ongeldig aantal kanalen in de .awc")
    if flags & 4:
        raise AwcError("meerkanaals-.awc (muziek/radio) wordt niet ondersteund")
    pos = 16 + (count * 2 if flags & 1 else 0)
    if pos + count * 4 > len(raw):
        raise AwcError(".awc is afgekapt")
    heads = struct.unpack_from(f"<{count}I", raw, pos)
    pos += count * 4
    streams = []
    for h in heads:
        s = Stream(h & 0x1FFFFFFF)
        n = h >> 29
        if pos + n * 8 > len(raw):
            raise AwcError(".awc is afgekapt")
        for v in struct.unpack_from(f"<{n}Q", raw, pos):
            s.chunks[v >> 56] = (v & 0x0FFFFFFF, (v >> 28) & 0x0FFFFFFF)      # soort -> (positie, grootte)
        pos += n * 8
        streams.append(s)
    view = memoryview(raw)
    for s in streams:
        f = s.chunks.get(FORMAT)
        if f and f[1] >= 20 and f[0] + 20 <= len(raw):
            samples, loop, rate, headroom, _lb, _le, _pe, _pb, codec = struct.unpack_from("<IiHhHHHBB", raw, f[0])
            s.samples, s.loop_point, s.rate = min(samples, MAX_SAMPLES), loop, rate
            s.headroom, s.codec = headroom, codec
        d = s.chunks.get(DATA)
        if d and d[0] + d[1] <= len(raw) and d[1] > 0:
            s._data = view[d[0]:d[0] + d[1]]
            if s.codec == PCM and s.samples == 0:
                s.samples = d[1] // 2
        g = s.chunks.get(GRAINS)
        if g and g[0] + g[1] <= len(raw) and g[1] >= 16:
            s._grains = view[g[0]:g[0] + g[1]]
    return streams


def build(streams: list) -> bytes:
    """Maak een eenvoudige .awc met PCM-kanalen (voor tests): streams = [(naam of hash, rate, int16-samples)] of
    [(naam, rate, samples, korrels)] met korrels = [(beginpositie, Hz), ...] voor een motoropname."""
    items = []
    for st in streams:
        name, rate, x = st[0], st[1], np.asarray(st[2], dtype="<i2")
        chunks = [(FORMAT, struct.pack("<IiHhHHHBB", len(x), -1, rate, 0, 0, 0, 0, 0, PCM)), (DATA, x.tobytes())]
        if len(st) > 3 and st[3] is not None:
            g = b"".join(struct.pack("<IfHH", int(pos), float(hz), 0, 0) for pos, hz in st[3])
            chunks.append((GRAINS, g + struct.pack("<f", 1.0)))
        items.append(((name if isinstance(name, int) else joaat(name)) & 0x1FFFFFFF, chunks))
    off = 16 + len(items) * 4 + sum(len(c) for _, c in items) * 8
    head = struct.pack("<4sHHii", MAGIC, 1, 0xFF00, len(items), off)
    infos = b"".join(struct.pack("<I", sid | (len(c) << 29)) for sid, c in items)
    table, body = b"", b""
    for _sid, chunks in items:
        for kind, data in chunks:
            body += bytes(-(off + len(body)) % 16)
            table += struct.pack("<Q", (off + len(body)) | (len(data) << 28) | (kind << 56))
            body += data
    return head + infos + table + body
