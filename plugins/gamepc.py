"""Game PC control (Admin › Game PC): manage the Windows game PC from ModLab over OpenSSH, with a fixed set of actions.

How it works
  - ModLab has its own SSH key (ed25519, made on first use in <data>/gamepc/id_ed25519, never leaves the server).
  - The game PC runs Win32-OpenSSH (installed from the MSI of github.com/PowerShell/Win32-OpenSSH by
    addons/gamepc/install-gamepc.ps1, which ModLab hands out as a zip with its public key filled in).
  - The key is only accepted for one Windows user, only from ModLab's address (from="..." in authorized_keys,
    AllowUsers user@address in sshd_config and a firewall rule), and only to run the agent
    (command="...modlab-gamepc.ps1", restrict). Whatever ModLab sends, the game PC runs the agent and nothing else:
    there is no free shell, not even if ModLab itself were taken over.
  - The agent (addons/gamepc/modlab-gamepc.ps1) knows a handful of actions (ACTIONS below) and answers with JSON.
  - The game PC's host key is pinned on first contact (compare it with the fingerprint the installer prints);
    a different key afterwards is refused until you forget the old one on the page.

Settings: address, port and user on the page, or MODLAB_GAMEPC_HOST / _PORT / _USER in .env; the address ModLab
connects from (for the firewall rule) in MODLAB_GAMEPC_ALLOW_FROM or on the page. Never in the code.
Every action is written to <data>/gamepc/history.jsonl.
"""
from __future__ import annotations

import base64
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import threading
import time
import zipfile
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response

ID = "gamepc"
NAME = "Game-pc beheer"
SCRIPT = ""
OPS = []

HERE = Path(__file__).resolve().parent.parent
ADDON = HERE / "addons" / "gamepc"
if not ADDON.is_dir():  # in the image the add-ons sit next to plugins/ in /app
    ADDON = Path("/app/addons/gamepc")
AGENT_VERSION = 1
KEY_COMMENT = "modlab-gamepc"
CONNECT_S = 8
ACTION_S = 60
DUMP_S = 600
KEEP_DUMPS = 5
MAX_HISTORY = 500
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
USER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
ID_RE = re.compile(r"^[a-z0-9-]{1,40}$")
NAME_RE = re.compile(r"[^A-Za-z0-9._-]")

# action -> (argument pattern or None, changes something on the game PC)
ACTIONS = {
    "ping": (None, False),
    "status": (None, False),
    "processes": (None, False),
    "logs": (None, False),
    "log": (ID_RE, False),
    "dumps": (None, False),
    "dump": (ID_RE, False),
    "kill-game": (None, True),
    "kill": (re.compile(r"^[1-9][0-9]{0,6}$"), True),
    "restart": (None, True),
    "restart-cancel": (None, True),
}

_lock = threading.Lock()
_busy = threading.Lock()   # one changing action at a time


class GamePCError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status
        self.msg = msg


# ==================================================================== settings and key
class Store:
    def __init__(self, data: Path):
        self.dir = Path(data) / "gamepc"
        self.cfg_file = self.dir / "config.json"
        self.key_file = self.dir / "id_ed25519"
        self.hist_file = self.dir / "history.jsonl"
        self.dumps = self.dir / "dumps"

    # ---------------------------------------------------------------- config
    def config(self):
        c = {}
        try:
            c = json.loads(self.cfg_file.read_text())
        except (OSError, ValueError):
            pass
        env = os.environ
        port = c.get("port") or env.get("MODLAB_GAMEPC_PORT") or 22
        try:
            port = int(port)
        except (TypeError, ValueError):
            port = 22
        return {
            "host": c.get("host") or env.get("MODLAB_GAMEPC_HOST", ""),
            "port": port,
            "user": c.get("user") or env.get("MODLAB_GAMEPC_USER", ""),
            "allow_from": c.get("allow_from") or env.get("MODLAB_GAMEPC_ALLOW_FROM", ""),
            "hostkey": c.get("hostkey") or None,
        }

    def save(self, **kw):
        with _lock:
            c = {}
            try:
                c = json.loads(self.cfg_file.read_text())
            except (OSError, ValueError):
                pass
            c.update(kw)
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.cfg_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(c, indent=1))
            tmp.replace(self.cfg_file)

    # ---------------------------------------------------------------- key
    def key(self):
        """ModLab's private key (paramiko), made on first use."""
        import paramiko
        with _lock:
            if not self.key_file.is_file():
                from cryptography.hazmat.primitives import serialization
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
                self.dir.mkdir(parents=True, exist_ok=True)
                pem = Ed25519PrivateKey.generate().private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption())
                tmp = self.key_file.with_suffix(".tmp")
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(pem)
                tmp.replace(self.key_file)
            try:
                os.chmod(self.key_file, 0o600)
            except OSError:
                pass
            return paramiko.Ed25519Key.from_private_key_file(str(self.key_file))

    def public_key(self):
        k = self.key()
        return f"{k.get_name()} {k.get_base64()} {KEY_COMMENT}"

    # ---------------------------------------------------------------- history
    def log(self, action, arg, ok, msg=""):
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with _lock:
                with self.hist_file.open("a") as f:
                    f.write(json.dumps({"t": time.time(), "action": action, "arg": arg or "", "ok": bool(ok),
                                        "msg": str(msg)[:300]}) + "\n")
                lines = self.hist_file.read_text().splitlines()
                if len(lines) > MAX_HISTORY:
                    self.hist_file.write_text("\n".join(lines[-MAX_HISTORY:]) + "\n")
        except OSError:
            pass

    def history(self, n=50):
        try:
            lines = self.hist_file.read_text().splitlines()
        except OSError:
            return []
        out = []
        for line in reversed(lines[-n:]):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out


def fingerprint(key_b64_or_bytes):
    """SHA256 fingerprint like ssh-keygen -l: 'SHA256:...' without padding."""
    raw = key_b64_or_bytes if isinstance(key_b64_or_bytes, bytes) else base64.b64decode(key_b64_or_bytes)
    return "SHA256:" + base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")


def valid_allow_from(s):
    """One IPv4/IPv6 address or network (CIDR). Returns the normalised text or None."""
    s = (s or "").strip()
    if not s:
        return None
    try:
        if "/" in s:
            n = ipaddress.ip_network(s, strict=False)
            return str(n)
        return str(ipaddress.ip_address(s))
    except ValueError:
        return None


def command_line(action, arg=None):
    """The exact text ModLab sends; only known actions with a checked argument."""
    spec = ACTIONS.get(action)
    if spec is None:
        raise GamePCError(400, f"onbekende actie: {action}")
    pat = spec[0]
    if pat is None:
        if arg not in (None, ""):
            raise GamePCError(400, "deze actie neemt geen argument")
        return action
    arg = str(arg or "")
    if not pat.fullmatch(arg):
        raise GamePCError(400, "ongeldig argument")
    return f"{action} {arg}"


# ==================================================================== SSH
class Conn:
    """One SSH connection to the game PC: host key pinned, ModLab's key, one exec per action."""

    def __init__(self, store: Store, cfg=None):
        self.store = store
        self.cfg = cfg or store.config()

    def _transport(self):
        import paramiko
        c = self.cfg
        if not c["host"] or not HOST_RE.match(c["host"]):
            raise GamePCError(400, "stel eerst het adres van de game-pc in")
        if not c["user"] or not USER_RE.match(c["user"]):
            raise GamePCError(400, "stel eerst de Windows-gebruiker in")
        try:
            sock = socket.create_connection((c["host"], int(c["port"])), timeout=CONNECT_S)
        except OSError as e:
            raise GamePCError(502, f"game-pc niet bereikbaar: {e}")
        t = paramiko.Transport(sock)
        t.banner_timeout = CONNECT_S
        t.auth_timeout = CONNECT_S
        try:
            opts = t.get_security_options()
            kt = list(opts.key_types)
            if "ssh-ed25519" in kt:   # same key type the installer prints
                kt.remove("ssh-ed25519")
                opts.key_types = ["ssh-ed25519"] + kt
            t.start_client(timeout=CONNECT_S)
            hk = t.get_remote_server_key()
            fp = fingerprint(hk.asbytes())
            pinned = c.get("hostkey")
            if pinned and pinned.get("sha256") != fp:
                raise GamePCError(409, f"de host key van de game-pc is veranderd (nu {fp}, bewaard "
                                       f"{pinned.get('sha256')}): vergeet de oude op de pagina als dit klopt")
            if not pinned:
                self.store.save(hostkey={"type": hk.get_name(), "sha256": fp, "first_seen": time.time()})
                self.cfg["hostkey"] = {"type": hk.get_name(), "sha256": fp}
            try:
                t.auth_publickey(c["user"], self.store.key())
            except paramiko.SSHException:
                raise GamePCError(403, "de game-pc weigert de sleutel van ModLab: draai het installatiescript "
                                       "(opnieuw) op de game-pc")
            return t
        except GamePCError:
            t.close()
            raise
        except (paramiko.SSHException, OSError, EOFError) as e:
            t.close()
            raise GamePCError(502, f"SSH-verbinding mislukt: {e}")

    def run(self, action, arg=None, timeout=ACTION_S, sink=None):
        """Run one action. Returns the agent's JSON. With sink (dump), the base64 lines after the JSON header go
        decoded into sink (a binary file)."""
        line = command_line(action, arg)
        t = self._transport()
        try:
            ch = t.open_session(timeout=CONNECT_S)
            ch.settimeout(timeout)
            ch.exec_command(line)
            try:   # fallback for an sshd that does not set SSH_ORIGINAL_COMMAND
                ch.sendall((line + "\n").encode())
                ch.shutdown_write()
            except (OSError, EOFError):
                pass
            f = ch.makefile("rb")
            head = f.readline(1 << 20)
            if sink is not None:
                for chunk in f:
                    chunk = chunk.strip()
                    if chunk:
                        sink.write(base64.b64decode(chunk))
                out = head
            else:
                out = head + f.read(16 << 20)
            err = ch.makefile_stderr("rb").read(65536)
            code = ch.recv_exit_status()
        except socket.timeout:
            raise GamePCError(504, "de game-pc antwoordt niet op tijd")
        except (OSError, EOFError, ValueError) as e:
            raise GamePCError(502, f"SSH-verbinding mislukt: {e}")
        finally:
            t.close()
        try:
            res = json.loads(out.decode("utf-8-sig").strip() or "null")
        except ValueError:
            res = None
        if not isinstance(res, dict):
            msg = (err or out).decode("utf-8", "replace").strip()[:400]
            raise GamePCError(502, f"onverwacht antwoord van de game-pc (exit {code}): {msg}")
        if not res.get("ok"):
            raise GamePCError(422, agent_error(res))
        return res


AGENT_ERRORS = {
    "config": "config.json van de agent is niet leesbaar",
    "bad-request": "de agent weigert de vraag",
    "unknown-action": "het agentscript op de game-pc is te oud",
    "not-found": "niet (meer) gevonden op de game-pc",
    "protected": "dit is een beschermd systeemproces",
    "kill": "sluiten mislukt",
    "unsupported": "kan niet op deze game-pc",
    "restart": "herstarten mislukt",
    "events": "Windows-logboek niet leesbaar",
    "too-big": "crashdump is te groot",
    "error": "fout op de game-pc",
}


def agent_error(res):
    """Agent errors as a sentence in the UI language: the fixed part is translated, the agent's own detail
    (English, from Windows) follows after the colon."""
    code = str(res.get("error") or "error")
    detail = str(res.get("message") or "").strip()[:300]
    if code == "kill-game" or res.get("still_running"):
        names = ", ".join(str(p.get("name")) for p in res.get("still_running") or [])
        return f"game draait na 5 s nog: {names}"
    base = AGENT_ERRORS.get(code, AGENT_ERRORS["error"])
    return f"{base}: {detail}" if detail else base


# ==================================================================== installer zip
def installer_zip(store: Store, lang="en"):
    c = store.config()
    allow = valid_allow_from(c["allow_from"])
    if not allow:
        raise GamePCError(400, "vul eerst het adres van de ModLab-server in (vanaf waar ModLab verbindt)")
    settings = {"allow_from": allow, "user": c["user"], "port": c["port"], "lang": lang,
                "agent_version": AGENT_VERSION}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in ("install-gamepc.bat", "install-gamepc.ps1", "uninstall-gamepc.bat", "uninstall-gamepc.ps1",
                  "modlab-gamepc.ps1"):
            data = (ADDON / n).read_bytes()
            if n.endswith(".bat"):   # cmd.exe wants CRLF
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            z.writestr(f"modlab-gamepc/{n}", data)
        z.writestr("modlab-gamepc/modlab.pub", store.public_key() + "\n")
        z.writestr("modlab-gamepc/settings.json", json.dumps(settings, indent=1) + "\n")
        readme = ("ModLab game PC control\r\n\r\n"
                  "1. Copy this folder to the game PC.\r\n"
                  "2. Double-click install-gamepc.bat (Windows asks for administrator rights).\r\n"
                  "3. Compare the host key fingerprint it prints with the one ModLab shows after 'Test connection'.\r\n"
                  "Remove again: uninstall-gamepc.bat.\r\n") if lang == "en" else (
                  "ModLab game-pc beheer\r\n\r\n"
                  "1. Kopieer deze map naar de game-pc.\r\n"
                  "2. Dubbelklik install-gamepc.bat (Windows vraagt om beheerdersrechten).\r\n"
                  "3. Vergelijk de vingerafdruk van de host key die het toont met die in ModLab na 'Verbinding "
                  "testen'.\r\n"
                  "Weer weghalen: uninstall-gamepc.bat.\r\n")
        z.writestr("modlab-gamepc/README.txt", readme)
    return buf.getvalue()


# ==================================================================== endpoints
def register(app, C):
    from plugins import i18n_server as T
    store = Store(C.DATA)

    def call(fn):
        try:
            return fn()
        except GamePCError as e:
            raise HTTPException(e.status, e.msg)

    def act(action, arg=None, **kw):
        changes = ACTIONS.get(action, (None, False))[1]
        if changes and not _busy.acquire(blocking=False):
            raise HTTPException(409, "er loopt al een actie op de game-pc")
        try:
            res = Conn(store).run(action, arg, **kw)
            if changes or action == "ping":   # language-neutral summary; errors are translated on the page
                summary = ", ".join(str(k.get("name")) for k in res.get("killed") or [])
                store.log(action, arg, True, summary or res.get("host") or (f"{res['in_s']} s" if res.get("in_s") else ""))
            return res
        except GamePCError as e:
            if changes or action == "ping":
                store.log(action, arg, False, e.msg)
            raise HTTPException(e.status, e.msg)
        finally:
            if changes:
                _busy.release()

    def public_cfg():
        c = store.config()
        try:
            pub = store.public_key()
        except Exception as e:  # noqa: BLE001 - shown on the page, never fatal
            pub = ""
            c["key_error"] = str(e)
        c["public_key"] = pub
        c["configured"] = bool(c["host"] and c["user"])
        c["agent_version"] = AGENT_VERSION
        return c

    @app.get("/api/gamepc/config")
    def get_config():
        return public_cfg()

    @app.post("/api/gamepc/config")
    def set_config(body: dict):
        upd = {}
        if "host" in body:
            h = str(body.get("host") or "").strip()
            if h and not HOST_RE.match(h):
                raise HTTPException(400, "ongeldig adres voor de game-pc")
            upd["host"] = h
        if "port" in body:
            try:
                p = int(body.get("port") or 22)
            except (TypeError, ValueError):
                p = 0
            if not 1 <= p <= 65535:
                raise HTTPException(400, "ongeldige poort")
            upd["port"] = p
        if "user" in body:
            u = str(body.get("user") or "").strip()
            if u and not USER_RE.match(u):
                raise HTTPException(400, "ongeldige gebruikersnaam")
            upd["user"] = u
        if "allow_from" in body:
            a = str(body.get("allow_from") or "").strip()
            if a and not valid_allow_from(a):
                raise HTTPException(400, "ongeldig IP-adres of netwerk voor de ModLab-server")
            upd["allow_from"] = valid_allow_from(a) or ""
        old = store.config()
        if ("host" in upd and upd["host"] != old["host"]) or ("port" in upd and upd["port"] != old["port"]):
            upd["hostkey"] = None   # another machine: pin its key again on first contact
        store.save(**upd)
        return public_cfg()

    @app.post("/api/gamepc/hostkey/forget")
    def forget_hostkey():
        store.save(hostkey=None)
        store.log("forget-hostkey", "", True)
        return public_cfg()

    @app.get("/api/gamepc/installer.zip")
    def installer(request: Request):
        lang = T.lang_of(request)
        data = call(lambda: installer_zip(store, lang))
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="modlab-gamepc.zip"'})

    @app.post("/api/gamepc/test")
    def test():
        res = act("ping")
        res["hostkey"] = store.config().get("hostkey")
        res["agent_outdated"] = int(res.get("agent_version") or 0) < AGENT_VERSION
        return res

    @app.get("/api/gamepc/status")
    def status():
        return act("status")

    @app.get("/api/gamepc/processes")
    def processes():
        return act("processes")

    @app.get("/api/gamepc/logs")
    def logs():
        return act("logs")

    @app.get("/api/gamepc/logs/{lid}")
    def log(lid: str):
        return act("log", lid)

    @app.get("/api/gamepc/dumps")
    def dumps():
        res = act("dumps")
        res["local"] = local_dumps()
        return res

    @app.post("/api/gamepc/dumps/{did}/fetch")
    def fetch_dump(did: str):
        if not ID_RE.fullmatch(did):
            raise HTTPException(400, "ongeldig argument")
        store.dumps.mkdir(parents=True, exist_ok=True)
        tmp = store.dumps / f".{did}.part"
        try:
            with tmp.open("wb") as f:
                head = act("dump", did, timeout=DUMP_S, sink=f)
            name = NAME_RE.sub("_", str(head.get("name") or did))[:120] or did
            if tmp.stat().st_size != int(head.get("size") or -1):
                raise HTTPException(502, "crashdump onvolledig ontvangen")
            dst = store.dumps / name
            tmp.replace(dst)
        finally:
            tmp.unlink(missing_ok=True)
        old = sorted((p for p in store.dumps.iterdir() if p.is_file() and not p.name.startswith(".")),
                     key=lambda p: p.stat().st_mtime, reverse=True)
        for p in old[KEEP_DUMPS:]:
            p.unlink(missing_ok=True)
        store.log("dump", did, True, name)
        return {"ok": True, "name": name, "size": dst.stat().st_size, "local": local_dumps()}

    def local_dumps():
        if not store.dumps.is_dir():
            return []
        return [{"name": p.name, "size": p.stat().st_size, "mtime": p.stat().st_mtime}
                for p in sorted(store.dumps.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
                if p.is_file() and not p.name.startswith(".")]

    @app.get("/api/gamepc/dumps/local/{name}")
    def get_local_dump(name: str):
        if NAME_RE.search(name) or name.startswith("."):
            raise HTTPException(400, "ongeldige naam")
        p = store.dumps / name
        if not p.is_file():
            raise HTTPException(404, "bestand bestaat niet")
        return FileResponse(p, media_type="application/octet-stream", filename=name)

    @app.post("/api/gamepc/kill-game")
    def kill_game():
        return act("kill-game")

    @app.post("/api/gamepc/kill/{pid}")
    def kill(pid: str):
        return act("kill", pid)

    @app.post("/api/gamepc/restart")
    def restart():
        return act("restart")

    @app.post("/api/gamepc/restart-cancel")
    def restart_cancel():
        return act("restart-cancel")

    @app.get("/api/gamepc/history")
    def history():
        return {"items": store.history()}
