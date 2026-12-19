"""Oodle-uitpakken voor UE4-paks (GTA Trilogy DE: handling.cfg en andere datafiles staan met Oodle in de basis-pak).

Oodle is een gesloten bibliotheek van Epic (RAD); ModLab bevat ze niet. Bij het eerste gebruik haalt ModLab de officiële
Linux-bibliotheek (Oodle 2.9.10, dezelfde die FModel/CUE4Parse en repak gebruiken) van de OodleUE-spiegel op GitHub,
controleert de sha256 en bewaart ze in <data>/tools/oodle. Daarna werkt alles offline.

Zelf een bibliotheek aanwijzen kan met MODLAB_OODLE_LIB=/pad/naar/liboo2corelinux64.so.9 (bv. zonder internet), of
door het bestand in <data>/tools/oodle te zetten. Downloaden uitzetten: MODLAB_OODLE_DOWNLOAD=0.

Alleen uitpakken (OodleLZ_Decompress); ModLab schrijft zelf altijd ongecomprimeerde paks.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import platform
import threading
from pathlib import Path

BASE = ("https://github.com/WorkingRobot/OodleUE/raw/refs/heads/main/Engine/Source/Programs/Shared/EpicGames.Oodle/"
        "Sdk/2.9.10/")
# (pad op de spiegel, bestandsnaam, sha256) per architectuur
LIBS = {
    "x86_64": ("linux/lib/", "liboo2corelinux64.so.9",
               "ed7e98f70be1254a80644efd3ae442ff61f854a2fe9debb0b978b95289884e9c"),
    "aarch64": ("linuxarm/lib/", "liboo2corelinuxarm64.so.9",
                "161a8ecca8cc2d4ea6469779c2cc529ed5bb2765d99466273c29fdbef4657374"),
}
MAX_LIB = 8 << 20

_lock = threading.Lock()
_fn = None
_lib = None
_mem = None      # grootte van het geheugen dat de decoder nodig heeft (OodleLZDecoder_MemorySizeNeeded)
_error = None
_dir = Path(os.environ.get("MODLAB_DATA", "/data")) / "tools" / "oodle"


class OodleError(Exception):
    pass


def configure(data_dir):
    """Waar de gedownloade bibliotheek bewaard wordt (ModLab zet dit op <DATA>/tools/oodle)."""
    global _dir
    _dir = Path(data_dir) / "tools" / "oodle"


def _arch():
    m = platform.machine().lower()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(m, m)


def _sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _download(dest: Path, sub, name, sha):
    if os.environ.get("MODLAB_OODLE_DOWNLOAD", "1") in ("0", "false", "no"):
        raise OodleError("Oodle-bibliotheek ontbreekt en downloaden staat uit (MODLAB_OODLE_DOWNLOAD)")
    import requests
    try:
        r = requests.get(BASE + sub + name, timeout=60, stream=True, headers={"User-Agent": "ModLab"})
        r.raise_for_status()
        data = bytearray()
        for chunk in r.iter_content(65536):
            data += chunk
            if len(data) > MAX_LIB:
                raise OodleError("Oodle-download is groter dan verwacht")
    except requests.RequestException as ex:
        raise OodleError(f"Oodle-bibliotheek downloaden mislukt: {ex}") from None
    if hashlib.sha256(data).hexdigest() != sha:
        raise OodleError("Oodle-download heeft een andere controlesom dan verwacht: niet gebruikt")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(bytes(data))
    tmp.replace(dest)


def _locate():
    env = os.environ.get("MODLAB_OODLE_LIB")
    if env:
        if not Path(env).is_file():
            raise OodleError(f"MODLAB_OODLE_LIB wijst naar een bestand dat niet bestaat: {env}")
        return Path(env)
    spec = LIBS.get(_arch())
    if not spec:
        raise OodleError(f"geen Oodle-bibliotheek voor architectuur {_arch()}")
    sub, name, sha = spec
    dest = _dir / name
    if dest.is_file() and _sha(dest) == sha:
        return dest
    _download(dest, sub, name, sha)
    return dest


def _load():
    global _fn, _lib, _mem, _error
    if _fn is not None:
        return _fn
    with _lock:
        if _fn is not None:
            return _fn
        try:
            lib = ctypes.CDLL(str(_locate()))
            fn = lib.OodleLZ_Decompress
        except OodleError as ex:
            _error = str(ex)
            raise
        except (OSError, AttributeError) as ex:
            _error = f"Oodle-bibliotheek laden mislukt: {ex}"
            raise OodleError(_error) from None
        # OodleLZ_Decompress(comp, compLen, raw, rawLen, fuzzSafe, checkCRC, verbosity, decBufBase, decBufSize,
        #                    fpCallback, callbackUserData, decoderMemory, decoderMemorySize, threadPhase) -> rawLen
        fn.restype = ctypes.c_ssize_t
        fn.argtypes = [ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int,
                       ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p,
                       ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int]
        # Eigen geheugen voor de decoder meegeven: de Oodle-bibliotheek uit Unreal heeft niet altijd een eigen
        # allocator ingesteld, en zonder geheugen geeft OodleLZ_Decompress dan 0 terug.
        mem = 0
        try:
            need = lib.OodleLZDecoder_MemorySizeNeeded
            need.restype = ctypes.c_int
            need.argtypes = [ctypes.c_int, ctypes.c_ssize_t]
            mem = int(need(-1, -1))       # -1, -1 = elke compressor, elke grootte
        except AttributeError:
            mem = 0
        _fn, _lib, _mem, _error = fn, lib, (mem if 0 < mem <= (64 << 20) else 4 << 20), None
        return fn


def available(load=True):
    """True als Oodle bruikbaar is. load=False: alleen kijken of het al geladen is (geen download)."""
    if _fn is not None:
        return True
    if not load:
        return False
    try:
        _load()
        return True
    except OodleError:
        return False


def last_error():
    return _error


def decompress(data: bytes, raw_size: int) -> bytes:
    """Eén Oodle-blok uitpakken naar precies raw_size bytes."""
    fn = _load()
    src = ctypes.create_string_buffer(bytes(data), len(data))
    out = ctypes.create_string_buffer(raw_size)
    mem = ctypes.create_string_buffer(_mem)
    n = 0
    # eerst met eigen decodergeheugen, dan zonder 'fuzz safe' (oudere compressors: LZH, LZNA, BitKnit), dan zoals
    # FModel/repak het doen (zonder eigen geheugen)
    for fuzz, m, msize in ((1, mem, _mem), (0, mem, _mem), (1, None, 0)):
        n = fn(src, len(data), out, raw_size, fuzz, 0, 0, None, 0, None, None, m, msize, 3)
        if n == raw_size:
            break
    if n != raw_size:
        raise OodleError(f"Oodle-blok uitpakken mislukt (kreeg {n} van {raw_size} bytes)")
    return out.raw


def self_test() -> dict:
    """Controle op de server: tekst met de bibliotheek zelf comprimeren (Kraken) en weer uitpakken.
    docker compose exec modlab python -c "from plugins import oodle; print(oodle.self_test())" """
    out = {"library": None, "decoder_memory": None, "ok": False}
    try:
        _load()
        out["library"], out["decoder_memory"] = str(_locate()), _mem
        comp = _lib.OodleLZ_Compress
        comp.restype = ctypes.c_ssize_t
        comp.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_int,
                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t]
        raw = b"".join(b"%d, landstal, landstal, car, LANDSTAL\n" % i for i in range(400))
        buf = ctypes.create_string_buffer(len(raw) * 2 + 65536)
        n = comp(8, raw, len(raw), buf, 4, None, None, None, None, 0)   # 8 = Kraken, 4 = Normal
        out["compressed"] = int(n)
        out["ok"] = n > 0 and decompress(buf.raw[:n], len(raw)) == raw
    except (OodleError, AttributeError, OSError) as ex:
        out["error"] = str(ex)
    return out
