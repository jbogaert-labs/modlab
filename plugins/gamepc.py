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

AI worker (optional, addons/gamepc/install-aiworker.ps1): the game PC's NVIDIA GPU runs ModLab's AI worker
(upscaler/app.py) from C:\\ProgramData\\ModLab\\aiworker, started and stopped by a scheduled task following a switch:
off / only while no game runs (default) / always, with an optional hour window. ModLab flips the switch through the
agent (aiworker-mode, aiworker-hours) and can point its AI settings at the game PC ('Use as AI worker'). The worker
answers only ModLab's address (firewall) and only with the key ModLab generated (aiworker_token).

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
import secrets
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
UPSCALER = HERE / "upscaler"
if not UPSCALER.is_dir():
    UPSCALER = Path("/app/upscaler")
AGENT_VERSION = 2
AIWORKER_PORT = 7860
AIWORKER_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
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
    "aiworker": (None, False),
    "aiworker-mode": (re.compile(r"^(off|idle|always)$"), True),
    "aiworker-hours": (re.compile(r"^(all|([01][0-9]|2[0-3])-([01][0-9]|2[0-3]))$"), True),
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
        self.data = Path(data)
        self.dir = self.data / "gamepc"
        self.cfg_file = self.dir / "config.json"
        self.key_file = self.dir / "id_ed25519"
        self.hist_file = self.dir / "history.jsonl"
        self.dumps = self.dir / "dumps"

    # ---------------------------------------------------------------- config
    def _read(self):
        try:
            c = json.loads(self.cfg_file.read_text())
        except (OSError, ValueError):
            return {}
        return c if isinstance(c, dict) else {}

    def _write(self, c):
        """For the owner only, like ModLab's other files with a key in them. Call it with _lock held."""
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.cfg_file.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)      # a file an older version left behind would keep its own mode
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(c, f, indent=1)
        tmp.replace(self.cfg_file)

    def config(self):
        c = self._read()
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
            "aiworker_prev_url": c.get("aiworker_prev_url"),
        }

    def aiworker_token(self):
        """Key the game PC's AI worker asks for; made once, goes to the game PC in the installer zip. It is stored
        encrypted, like the copy in the AI settings (plugins/secretstore.py). A key that an older version stored as
        it is stays the same key and is encrypted here; one that cannot be read any more is replaced by a new one."""
        from plugins.secretstore import Box, sealed
        box = Box(self.data)
        with _lock:
            c = self._read()
            stored = c.get("aiworker_token")
            t = box.open(stored) or ""
            fresh = not AIWORKER_TOKEN_RE.fullmatch(t)
            if fresh:
                t = secrets.token_urlsafe(32)
            if fresh or not sealed(stored):
                c["aiworker_token"] = box.seal(t)
                try:
                    self._write(c)
                except OSError:
                    if fresh:       # a new key that is not kept would be another one the next time
                        raise
            return t

    def protect(self):
        """Settings an older version wrote: for the owner only, and the AI worker key encrypted. Never in the way of
        the start: on a data folder that cannot be written everything stays as it was."""
        try:
            if not self.cfg_file.is_file():
                return
            t = self._read().get("aiworker_token")
            if isinstance(t, str) and AIWORKER_TOKEN_RE.fullmatch(t):
                self.aiworker_token()
            os.chmod(self.cfg_file, 0o600)
        except (OSError, RuntimeError) as e:
            print(f"[modlab] game PC settings left as they are: {e}", flush=True)

    def save(self, **kw):
        with _lock:
            c = self._read()
            c.update(kw)
            self._write(c)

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
    "not-game": "alleen dumpbestanden van een game worden verstuurd",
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
ADDON_FILES = ("install-gamepc.bat", "install-gamepc.ps1", "uninstall-gamepc.bat", "uninstall-gamepc.ps1",
               "modlab-gamepc.ps1", "install-aiworker.bat", "install-aiworker.ps1", "uninstall-aiworker.bat",
               "uninstall-aiworker.ps1", "modlab-aiworker.ps1")


def installer_zip(store: Store, lang="en"):
    c = store.config()
    allow = valid_allow_from(c["allow_from"])
    if not allow:
        raise GamePCError(400, "vul eerst het adres van de ModLab-server in (vanaf waar ModLab verbindt)")
    settings = {"allow_from": allow, "user": c["user"], "port": c["port"], "lang": lang,
                "agent_version": AGENT_VERSION, "aiworker_port": AIWORKER_PORT,
                "aiworker_token": store.aiworker_token()}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in ADDON_FILES:
            data = (ADDON / n).read_bytes()
            if n.endswith(".bat"):   # cmd.exe wants CRLF
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            z.writestr(f"modlab-gamepc/{n}", data)
        for n in ("app.py", "audio_clean.py"):   # the same AI worker as on a Linux AI server
            z.writestr(f"modlab-gamepc/aiworker/{n}", (UPSCALER / n).read_bytes())
        z.writestr("modlab-gamepc/modlab.pub", store.public_key() + "\n")
        z.writestr("modlab-gamepc/settings.json", json.dumps(settings, indent=1) + "\n")
        readme = ("ModLab game PC control\r\n\r\n"
                  "ModLab is a modding tool that you run yourself. With these scripts it can show the status of this PC, close\r\n"
                  "a frozen game, restart Windows and read logs. Only use them if you downloaded this zip from your own ModLab:\r\n"
                  "it holds a key that belongs to that server. Do not share it.\r\n\r\n"
                  "1. Unzip the zip and copy the whole folder to the game PC.\r\n"
                  "2. Double-click install-gamepc.bat. Windows may warn about a file from the internet, and asks for\r\n"
                  "   administrator rights. The script first shows what it changes and asks whether to go on.\r\n"
                  "3. Compare the host key fingerprint it prints with the one ModLab shows after 'Test connection'.\r\n"
                  "Remove again: uninstall-gamepc.bat.\r\n\r\n"
                  "AI worker (optional): double-click install-aiworker.bat to let this PC's NVIDIA GPU upscale for\r\n"
                  "ModLab while you are not gaming. Remove: uninstall-aiworker.bat.\r\n") if lang == "en" else (
                  "ModLab game-pc beheer\r\n\r\n"
                  "ModLab is een modding-tool die je zelf draait. Met deze scripts kan het de status van deze pc tonen, een\r\n"
                  "vastgelopen game sluiten, Windows herstarten en logs lezen. Gebruik ze alleen als je deze zip uit je eigen\r\n"
                  "ModLab hebt gedownload: er zit een sleutel in die bij die server hoort. Deel de zip niet.\r\n\r\n"
                  "1. Pak de zip uit en kopieer de hele map naar de game-pc.\r\n"
                  "2. Dubbelklik install-gamepc.bat. Windows kan waarschuwen voor een bestand van internet en vraagt om\r\n"
                  "   beheerdersrechten. Het script toont eerst wat het verandert en vraagt of je door wilt gaan.\r\n"
                  "3. Vergelijk de vingerafdruk van de host key die het toont met die in ModLab na 'Verbinding "
                  "testen'.\r\n"
                  "Weer weghalen: uninstall-gamepc.bat.\r\n\r\n"
                  "AI-worker (optioneel): dubbelklik install-aiworker.bat om de NVIDIA-GPU van deze pc voor ModLab\r\n"
                  "te laten opschalen terwijl je niet gamet. Weghalen: uninstall-aiworker.bat.\r\n")
        z.writestr("modlab-gamepc/README.txt", readme)
    return buf.getvalue()


# ==================================================================== endpoints
def register(app, C):
    from plugins import i18n_server as T
    store = Store(C.DATA)
    store.protect()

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

    # ---------------------------------------------------------------- AI worker on the game PC
    def aiworker_url():
        c = store.config()
        if not c["host"] or not HOST_RE.match(c["host"]):
            raise HTTPException(400, "stel eerst het adres van de game-pc in")
        host = f"[{c['host']}]" if ":" in c["host"] else c["host"]
        return f"http://{host}:{AIWORKER_PORT}"

    def ai_hook():
        hook = getattr(C, "ai", None)
        if hook is None or not hasattr(hook, "set_worker"):
            raise HTTPException(503, "de AI-assistent-plugin is niet geladen")
        return hook

    def aiworker_info(res):
        hook = getattr(C, "ai", None)
        cur = hook.worker() if hook is not None and hasattr(hook, "worker") else ""
        try:
            url = aiworker_url()
        except HTTPException:
            url = ""
        res["url"] = url
        res["in_use"] = bool(url) and cur == url
        res["ai_worker_url"] = cur
        res["prev_url"] = store.config().get("aiworker_prev_url") or ""
        return res

    @app.get("/api/gamepc/aiworker")
    def aiworker():
        return aiworker_info(act("aiworker"))

    @app.post("/api/gamepc/aiworker")
    def aiworker_set(body: dict):
        mode, hours = body.get("mode"), body.get("hours")
        if mode is None and hours is None:
            raise HTTPException(400, "geef mode en/of hours")
        if mode is not None:
            act("aiworker-mode", str(mode))
        if hours is not None:
            act("aiworker-hours", str(hours).strip() or "all")
        return aiworker_info(act("aiworker"))

    @app.post("/api/gamepc/aiworker/use")
    def aiworker_use(body: dict):
        hook = ai_hook()
        url = aiworker_url()
        cur = hook.worker()
        if body.get("on", True):
            if cur != url:
                store.save(aiworker_prev_url=cur)
            hook.set_worker(url, store.aiworker_token())
            store.log("aiworker-use", "", True, url)
        else:
            prev = store.config().get("aiworker_prev_url") or ""
            if cur == url:
                hook.set_worker(prev, "")
            store.save(aiworker_prev_url=None)
            store.log("aiworker-use", "off", True, prev)
        return aiworker_info({"ok": True})

    @app.get("/api/gamepc/history")
    def history():
        return {"items": store.history()}
