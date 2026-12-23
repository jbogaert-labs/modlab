"""Gedeelde hulpjes voor schrijven naar de game-bron (SMB of lokaal): streamend kopiëren met sha256,
mappen doorlopen, vrije ruimte en 'draait de game?'. Gebruikt door fh6_backup en fh6_sounds."""
from __future__ import annotations

import errno
import hashlib
import importlib.util
import json
import os
import shutil
import uuid
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

from plugins import dircache

GAME_EXE = "forzahorizon6.exe"
CHUNK = 1 << 20


def is_smb(fs):
    return hasattr(fs, "_unc")


def join(*parts):
    return "/".join(p.strip("/") for p in parts if p and p.strip("/"))


def locked(fs, rel):
    """True als een ander programma het bestand gebruikt (SMB: exclusief openen lukt niet),
    False als het vrij is, None als dit niet te bepalen is (lokale bron of bestand ontbreekt).

    Bewust "r+b": van een draaiende .exe sluit Windows het bestand na het laden, dus alleen-lezen openen
    lukt gewoon. Openen met schrijfrecht geeft wél een sharing violation. Er wordt niets geschreven."""
    if not is_smb(fs):
        return None
    try:
        with fs._smb().open_file(fs._unc(rel), mode="r+b", share_access=None, **fs._kw()):
            return False
    except Exception as e:
        low = (type(e).__name__ + str(e)).lower()
        if "sharing" in low or "c0000043" in low:
            return True
        return None


def game_running(fs):
    """True/False als dat via de bron te zien is, anders None (dan alleen een waarschuwing tonen)."""
    exe = fs.find(GAME_EXE)
    return locked(fs, exe) if exe else None


def refuse_if_running(fs):
    """Weiger (409) als de game zeker draait; geeft True/False/None terug zoals game_running."""
    run = game_running(fs)
    if run:
        raise HTTPException(409, "Forza Horizon 6 draait (forzahorizon6.exe is in gebruik). Sluit de game eerst af.")
    return run


def walk(fs, rel, depth=0):
    """Alle bestanden onder rel: [(pad, grootte)]. Ontbrekende map = lege lijst."""
    if depth > 16:
        raise HTTPException(400, f"map te diep genest: {rel}")
    out = []
    for e in fs.listdir(rel):
        r = f"{rel}/{e.name}" if rel else e.name
        if e.is_dir:
            out.extend(walk(fs, r, depth + 1))
        else:
            out.append((r, e.size))
    return out


STATUS_SHARING_VIOLATION = 0xC0000043


def is_sharing_violation(e):
    """SMB: het bestand is open in een ander programma (meestal de game zelf)."""
    return getattr(e, "ntstatus", None) == STATUS_SHARING_VIOLATION


def smb_replace(sm, tmp, final, kw):
    """Zet tmp (al volledig geschreven) op de plaats van final en ruim tmp op als dat niet lukt.

    Vroeger: final verwijderen (fout genegeerd) en dan hernoemen. Lukte het verwijderen niet, dan faalde het hernoemen
    met 'File exists' (STATUS_OBJECT_NAME_COLLISION) en kreeg de gebruiker een 500. Nu eerst een rename die een
    bestaand bestand vervangt. Weigert de server dat (bv. alleen-lezen of open met delete-toegang), dan gaat het oude
    bestand opzij, komt het nieuwe op zijn plaats en wordt het oude daarna opgeruimd (of bij een fout teruggezet).
    Een bestand dat de game open heeft (sharing violation) blijft ongemoeid: die fout gaat door naar de aanroeper,
    die er een duidelijke 409 'sluit eerst de game' van maakt."""
    try:
        try:
            sm.replace(tmp, final, **kw)
            return
        except OSError as e:
            if is_sharing_violation(e) or getattr(e, "errno", None) == errno.ENOENT:
                raise
        aside = f"{final}.modlab-old-{uuid.uuid4().hex[:8]}"
        moved = False
        try:
            sm.rename(final, aside, **kw)
            moved = True
        except OSError as e:
            if getattr(e, "errno", None) != errno.ENOENT:     # geen oud bestand = gewoon hernoemen
                raise
        try:
            sm.rename(tmp, final, **kw)
        except OSError:
            if moved:
                try:
                    sm.rename(aside, final, **kw)
                except OSError:
                    pass
            raise
        if moved:
            try:
                sm.remove(aside, **kw)
            except OSError:
                pass        # nog open op de game-pc: blijft als .modlab-old-* staan, schaadt niets
    except BaseException:
        try:
            sm.remove(tmp, **kw)
        except OSError:
            pass
        raise
    finally:
        dircache.changed()


def rmdir(fs, rel):
    """Remove an empty folder on the source."""
    if not is_smb(fs):
        fs._p(rel).rmdir()
        return
    try:
        fs._smb().rmdir(fs._unc(rel), **fs._kw())
    finally:
        dircache.changed()


@contextmanager
def open_write(fs, rel):
    """Schrijf-handle naar rel via een tijdelijk bestand dat pas aan het eind op zijn plaats komt."""
    if is_smb(fs):
        sm, kw = fs._smb(), fs._kw()
        parts = [p for p in rel.split("/") if p]
        parent = "\\\\" + fs.server + "\\" + "\\".join([fs.share] + fs.base + parts[:-1])
        sm.makedirs(parent, exist_ok=True, **kw)
        final = fs._unc(rel)
        tmp = final + ".modlab-part"
        ok = False
        try:
            with sm.open_file(tmp, mode="wb", **kw) as f:
                yield f
            ok = True
        finally:
            if ok:
                smb_replace(sm, tmp, final, kw)
            else:
                try:
                    sm.remove(tmp, **kw)
                except OSError:
                    pass
                dircache.changed()
    else:
        p = fs._p(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".modlab-part")
        ok = False
        try:
            with open(tmp, "wb") as f:
                yield f
            ok = True
        finally:
            if ok:
                os.replace(tmp, p)
            elif tmp.exists():
                tmp.unlink()


def copy(src_fs, src_rel, dst_fs, dst_rel, progress=None):
    """Kopieer streamend en geef (grootte, sha256) van de bron terug. Controleert de grootte na het schrijven."""
    h, n = hashlib.sha256(), 0
    with src_fs.open(src_rel) as src, open_write(dst_fs, dst_rel) as dst:
        while True:
            b = src.read(CHUNK)
            if not b:
                break
            h.update(b)
            dst.write(b)
            n += len(b)
            if progress:
                progress(len(b))
    got = dst_fs.size(dst_rel)
    if got != n:
        raise HTTPException(502, f"controle mislukt: {dst_rel} is {got} bytes na het schrijven, verwacht {n}")
    return n, h.hexdigest()


SERVER_COPY_MIN = 8 << 20   # from this size the game PC copies the file itself


class FreshCopy:
    """Copies files into a new folder that nobody uses until it is complete (a full back-up), with far fewer round trips
    than copy(): no temporary file and rename, every folder is created once, and check() compares all sizes at the end
    from the folder listings. On the same share the game PC copies large files itself; the sha256 is then read from
    the copy."""

    def __init__(self, src_fs, dst_fs, base):
        self.src, self.dst, self.base = src_fs, dst_fs, base
        self.made, self.sizes = set(), {}
        self.same_pc = (is_smb(src_fs) and is_smb(dst_fs) and src_fs.server.lower() == dst_fs.server.lower()
                        and src_fs.share.lower() == dst_fs.share.lower() and src_fs.port == dst_fs.port)

    def _open(self, rel):
        parent = rel.rsplit("/", 1)[0]
        if is_smb(self.dst):
            sm, kw = self.dst._smb(), self.dst._kw()
            if parent not in self.made:
                sm.makedirs(self.dst._unc(parent), exist_ok=True, **kw)
                self.made.add(parent)
            return sm.open_file(self.dst._unc(rel), mode="wb", **kw)
        p = self.dst._p(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        return open(p, "wb")

    def _on_the_pc(self, src_rel, dst_rel):
        """True when the game PC made the copy itself; False = not supported or refused, copy it through ModLab."""
        try:
            self._open(dst_rel).close()
            self.dst._smb().copyfile(self.src._unc(src_rel), self.dst._unc(dst_rel), **self.dst._kw())
            return True
        except Exception:  # noqa: BLE001
            return False

    def copy(self, src_rel, rel, size=0, progress=None):
        """src_rel -> base/rel; gives (size, sha256) of what was copied."""
        dst_rel = join(self.base, rel)
        if self.same_pc and size >= SERVER_COPY_MIN and self._on_the_pc(src_rel, dst_rel):
            n, sha = sha256_of(self.dst, dst_rel, progress)
        else:
            h, n = hashlib.sha256(), 0
            with self.src.open(src_rel) as src, self._open(dst_rel) as dst:
                while b := src.read(CHUNK):
                    h.update(b)
                    dst.write(b)
                    n += len(b)
                    if progress:
                        progress(len(b))
            sha = h.hexdigest()
        self.sizes[dst_rel] = n
        return n, sha

    def check(self):
        """Every copied file must be there with the right size."""
        dircache.changed()
        got = dict(walk(self.dst, self.base)) if self.sizes else {}
        for rel, n in self.sizes.items():
            if got.get(rel) != n:
                raise HTTPException(502, f"controle mislukt: {rel} is {got.get(rel)} bytes na het schrijven, verwacht {n}")


def backup_manifest(fs, root, bid):
    """manifest.json van een back-up op de game-pc -> dict, of None als de back-up weg of kapot is. Lukt het lezen
    niet terwijl de back-up er nog kan zijn (verbinding weg, bestand vergrendeld): 502, nooit 'weg'."""
    path = join(root, bid, "manifest.json")
    try:
        raw = fs.read_bytes(path)
    except Exception as e:
        for folder, name in ((root, bid), (join(root, bid), "manifest.json")):
            try:
                there = any(x.name.lower() == name.lower() for x in fs.listdir(folder))
            except Exception:
                break
            if not there:
                return None
        raise HTTPException(502, f"de back-up kon niet gelezen worden: {type(e).__name__}. Probeer het opnieuw zodra "
                                 "de game-pc bereikbaar is") from e
    try:
        man = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    return man if isinstance(man, dict) else None


def sha256_of(fs, rel, progress=None):
    h, n = hashlib.sha256(), 0
    with fs.open(rel) as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
            n += len(b)
            if progress:
                progress(len(b))
    return n, h.hexdigest()


def free_space(fs, rel=""):
    """Vrije bytes op de schijf van de bron, of None als dat niet op te vragen is."""
    try:
        if is_smb(fs):
            r = fs._smb().stat_volume(fs._unc(rel), **fs._kw())
            return int(r.caller_available_size)
        return shutil.disk_usage(fs._p(rel)).free
    except Exception:
        return None


# ---------------------------------------------------------------- zipmanifest.user.xml terugzetten (bug 1.15)
MANIFEST_NAME = "zipmanifest.user.xml"
_COMMENT_MARK = __import__("re").compile("\0\\d+\0")


@lru_cache(maxsize=1)
def zipmanifest():
    """vendor/fh6synth/zipmanifest.py: de enige plek die regels in het manifest toevoegt, vervangt of weghaalt."""
    dirs = [os.environ.get("MODLAB_TOOL"), "/app/tools/fh6synth",      # in de container staat de tool daar (zie app.py)
            Path(__file__).resolve().parents[1] / "vendor" / "fh6synth"]
    f = next(p for p in (Path(d) / "zipmanifest.py" for d in dirs if d) if p.is_file())
    spec = importlib.util.spec_from_file_location("modlab_zipmanifest", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def manifest_key(rel):
    """mediapc/Audio/EngineSynth/X.zip -> game:\\mediapc\\audio\\enginesynth\\x.zip (zoals in het manifest)."""
    return ("game:\\" + rel.replace("/", "\\")).lower()


def is_manifest(rel):
    return (rel or "").replace("\\", "/").rsplit("/", 1)[-1].lower() == MANIFEST_NAME and "/" not in rel.strip("/")


def manifest_restore_lines(cur_raw, bak_raw, relevant):
    """Zet in het HUIDIGE manifest alleen de regels terug waarvoor relevant(path) waar is, zoals ze in de back-up
    stonden (regel terug, of weg als hij er toen niet was). Alle andere regels (mods die later geïnstalleerd zijn:
    kaart, andere auto's, velgen, ...) blijven staan. Nooit het hele bestand overschrijven.
    Geeft (nieuwe bytes, [(path, 'terug'|'weg'|'bijgewerkt')])."""
    zm = zipmanifest()
    bak = {}
    text, _ = zm.hide_comments(bak_raw.decode("utf-8-sig", "surrogateescape"))      # commentaar telt niet als regel
    for line in text.replace("\r\n", "\n").split("\n"):
        k = zm._path_of(line)
        if k is not None and relevant(k):
            bak[k] = _COMMENT_MARK.sub("", line)
    bom = cur_raw.startswith(b"\xef\xbb\xbf")
    text, show_comments = zm.hide_comments(cur_raw.decode("utf-8-sig", "surrogateescape"))
    text = zm.opened(text)
    nl = "\r\n" if "\r\n" in text else "\n"
    out, seen, changes = [], set(), []
    for line in text.replace("\r\n", "\n").split("\n"):
        k = zm._path_of(line)
        if k is not None and relevant(k):
            if k in bak and k not in seen:
                if line.strip() != bak[k].strip():
                    changes.append((k, "bijgewerkt"))
                out.append(bak[k])
                seen.add(k)
            elif k not in bak:
                changes.append((k, "weg"))
            continue
        out.append(line)
    missing = [k for k in bak if k not in seen]
    if missing:
        end = max((i for i, l in enumerate(out) if "</ZipFiles>" in l), default=len(out))
        out[end:end] = [bak[k] for k in missing]
        changes += [(k, "terug") for k in missing]
    new = show_comments(nl.join(out)).encode("utf-8", "surrogateescape")
    return (b"\xef\xbb\xbf" + new if bom else new), changes
