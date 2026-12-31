"""GTA Trilogy sub-plugin: drive San Andreas DE with a real steering wheel (page ui/gta-wheel.html).

The wheel is read by a small program, ModLab Wheel (addons/gta-wheel), on the PC that the wheel is plugged into. That may be the
game PC, or the PC on which somebody streams the game. It sends steering and pedals over the network to the driving model
(addons/gta-mods/handling), which only listens to the one address in CLEO/modlab-wheel.ini. This plugin hands out the program for
Windows and Linux and writes that address. No file of the game changes.
"""
from __future__ import annotations

import io
import ipaddress
import re
import threading
import zipfile
from pathlib import Path

from fastapi import HTTPException, Response

from plugins import fh6_gamefiles as G
from plugins import gta_mods

ID = "gta_wheel"
NAME = "GTA Stuur"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
PROGRAMS = {"windows": ROOT / "vendor" / "gta-wheel" / "modlab-wheel.exe", "linux": ROOT / "vendor" / "gta-wheel" / "modlab-wheel"}
READMES = ROOT / "assets" / "gta-wheel"
PORT = 47790                        # same as in addons/gta-wheel/protocol.h
HERE = "127.0.0.1"
INI = "CLEO/modlab-wheel.ini"       # read by addons/gta-mods/handling
MODEL = gta_mods.MODS["handling"]["dll"]
MODEL_SCRIPT = gta_mods.script_of("handling")


def address_of(text: str) -> str | None:
    """The address in an ini, read like the driving model does."""
    m = re.search(r"(?m)^\s*from\s*=\s*([0-9.]{7,15})", text)
    return m[1] if m else None


def wanted(value) -> str:
    """The address of the PC with the wheel; empty = the game PC itself."""
    if value in (None, ""):
        return HERE
    try:
        a = ipaddress.IPv4Address(value.strip() if isinstance(value, str) else b"")
    except ValueError:
        a = None
    if a is None or a.is_unspecified or a.is_multicast or a.is_reserved:
        raise HTTPException(400, "dit is geen geldig adres")
    return HERE if a.is_loopback else str(a)


def package(system: str) -> bytes:
    """Zip with the program and a short manual."""
    program, buf = PROGRAMS[system], io.BytesIO()
    readme = (READMES / f"README-{system}.txt").read_text()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob, mode in ((program.name, program.read_bytes(), 0o755),
                                 ("README.txt", (readme.replace("\n", "\r\n") if system == "windows" else readme).encode(), 0o644)):
            info = zipfile.ZipInfo(f"modlab-wheel/{name}", (2026, 1, 1, 0, 0, 0))
            info.external_attr, info.create_system, info.compress_type = (0o100000 | mode) << 16, 3, zipfile.ZIP_DEFLATED
            z.writestr(info, blob)
    return buf.getvalue()


def register(app, C):
    lock = threading.Lock()

    def place():
        a = getattr(C, "gta", None)
        if not a:
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        f = a.fs()
        g = a.game("sa", f)
        if not g.get("win64"):
            raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
        return a, f, g

    def model(f, g) -> str:
        """The driving model in the game: none, off, old (does not know this wheel) or on."""
        at = lambda name: f.find(G.join(g["win64"], name))      # noqa: E731
        script = at(MODEL_SCRIPT)
        if not script:
            return "off" if at(MODEL_SCRIPT + ".off") else "none"
        dll = at("CLEO/" + MODEL)
        return "on" if dll and f.read_bytes(dll) == (gta_mods.DLLS / MODEL).read_bytes() else "old"

    def read(f, g) -> str | None:
        p = f.find(G.join(g["win64"], INI))
        return address_of(f.read_bytes(p).decode("utf-8", "replace")) if p and (f.size(p) or 0) < 1 << 16 else None

    def wrap(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001 - share out of reach: readable message
            from plugins.fh6_cars import fs_error
            raise fs_error(e) from None

    @app.get("/api/gta/wheel/sa")
    def overview():
        def go():
            a, f, g = place()
            at = read(f, g)
            return {"game": g["name"], "running": a.running(f, g), "model": model(f, g), "on": at is not None,
                    "address": at if at != HERE else None, "port": PORT}
        return wrap(go)

    @app.post("/api/gta/wheel/sa/on")
    def switch_on(body: dict):
        """Let the driving model listen to a wheel. address: IPv4 of the PC with the wheel; empty = this same game PC."""
        address = wanted(body.get("address"))

        def go():
            a, f, g = place()
            if model(f, g) == "none":
                raise HTTPException(409, "zet eerst het eigen rijmodel in de game via Meer mods")
            a.refuse_if_running(f, g)
            path = G.join(g["win64"], INI)
            blob = f"; ModLab: the only address that may steer\r\nfrom = {address}\r\n".encode()
            with lock:
                p = f.find(path) or path
                with G.open_write(f, p) as out:
                    out.write(blob)
                if f.read_bytes(p) != blob:
                    raise HTTPException(502, f"controle mislukt: {p}")
            return {"on": True, "address": address if address != HERE else None}
        return wrap(go)

    @app.post("/api/gta/wheel/sa/off")
    def switch_off():
        """The driving model no longer listens to the network at all."""
        def go():
            a, f, g = place()
            if p := f.find(G.join(g["win64"], INI)):
                a.refuse_if_running(f, g)
                with lock:
                    f.remove(p)
            return {"on": False}
        return wrap(go)

    @app.get("/api/gta/wheel/program/{system}")
    def program(system: str):
        """ModLab Wheel for Windows or Linux as a zip."""
        if system not in PROGRAMS:
            raise HTTPException(404, "dit programma bestaat niet")
        if not PROGRAMS[system].is_file():
            raise HTTPException(500, "het stuurprogramma ontbreekt op de server (addons/gta-wheel)")
        return Response(package(system), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="modlab-wheel-{system}.zip"'})
