"""Game PC control (plugins/gamepc.py, addons/gamepc/): python tests/test_gamepc.py

1. Without network: allowed actions and arguments, addresses, fingerprints, key, installer zip, agent errors.
2. The PowerShell scripts: pure ASCII (Windows PowerShell 5.1), and they parse (if pwsh is installed).
3. Endpoints with a fake connection.
4. End to end (if sshd and pwsh are installed, as on the CI runners): a real OpenSSH server on 127.0.0.1 with the
   same authorized_keys line the installer writes (from=, restrict, command=), the real agent under pwsh, and the
   plugin talking to it: forced command (no free shell), from= restriction, host key pinning, kill-game, logs and
   dump download.
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plugins import gamepc as G  # noqa: E402

ADDON = ROOT / "addons" / "gamepc"
fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FOUT ") + name + (f"  ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def raises(fn, status=None):
    try:
        fn()
    except G.GamePCError as e:
        return status is None or e.status == status
    return False


# ------------------------------------------------------------------ 1. basics
check("command: plain action", G.command_line("status") == "status")
check("command: kill with pid", G.command_line("kill", "1234") == "kill 1234")
check("command: log with id", G.command_line("log", "f-0123456789abcdef") == "log f-0123456789abcdef")
for a, arg in [("shell", None), ("status", "x"), ("kill", "0"), ("kill", "12;whoami"), ("kill", ""),
               ("log", "../x"), ("log", "A B"), ("dump", "x" * 41), ("restart", "now"), ("kill", "1 2")]:
    check(f"command refused: {a} {arg!r}", raises(lambda: G.command_line(a, arg), 400))
check("allow_from: IPv4, IPv6 and networks",
      G.valid_allow_from("198.51.100.5") == "198.51.100.5" and G.valid_allow_from("198.51.100.0/24") == "198.51.100.0/24"
      and G.valid_allow_from("fd00::1") == "fd00::1" and G.valid_allow_from("198.51.100.7/24") == "198.51.100.0/24")
check("allow_from: rubbish refused", all(G.valid_allow_from(x) is None for x in ("", "host.example", "1.2.3", "x/24",
                                                                            "198.51.100.1 198.51.100.2")))
raw = os.urandom(51)
check("fingerprint like ssh-keygen", G.fingerprint(raw) == "SHA256:" + base64.b64encode(
    hashlib.sha256(raw).digest()).decode().rstrip("=") and G.fingerprint(base64.b64encode(raw).decode()) ==
    G.fingerprint(raw))
check("agent error: code translated, detail kept",
      G.agent_error({"error": "protected", "message": "csrss is a protected process"}) ==
      "dit is een beschermd systeemproces: csrss is a protected process")
check("agent error: game still running",
      G.agent_error({"ok": False, "still_running": [{"name": "forzahorizon6", "pid": 1}]}) ==
      "game draait na 5 s nog: forzahorizon6")

tmp = Path(tempfile.mkdtemp(prefix="modlab_gamepc_"))
store = G.Store(tmp / "data")
for k in ("MODLAB_GAMEPC_HOST", "MODLAB_GAMEPC_PORT", "MODLAB_GAMEPC_USER", "MODLAB_GAMEPC_ALLOW_FROM"):
    os.environ.pop(k, None)
check("config: empty by default", store.config() == {"host": "", "port": 22, "user": "", "allow_from": "",
                                                       "hostkey": None, "aiworker_prev_url": None})
os.environ.update(MODLAB_GAMEPC_HOST="gamepc.example", MODLAB_GAMEPC_USER="player", MODLAB_GAMEPC_PORT="2200")
c = store.config()
check("config: from .env", c["host"] == "gamepc.example" and c["user"] == "player" and c["port"] == 2200)
store.save(host="other.example")
check("config: page wins over .env", store.config()["host"] == "other.example")
for k in ("MODLAB_GAMEPC_HOST", "MODLAB_GAMEPC_PORT", "MODLAB_GAMEPC_USER"):
    os.environ.pop(k, None)
pub = store.public_key()
check("key: made once, private file 0600", store.key_file.is_file() and (store.key_file.stat().st_mode & 0o777) == 0o600
      and store.public_key() == pub)
ps_pub_re = r"^ssh-ed25519 [A-Za-z0-9+/=]{60,} modlab-gamepc$"   # same check as install-gamepc.ps1
check("key: public key passes the installer's check", re.match(ps_pub_re, pub) is not None, pub)
check("installer zip: refused without ModLab address", raises(lambda: G.installer_zip(store), 400))
store.save(allow_from="198.51.100.5", user="player")
z = zipfile.ZipFile(io.BytesIO(G.installer_zip(store, "nl")))
names = set(z.namelist())
check("installer zip: scripts, key and settings", names == {f"modlab-gamepc/{n}" for n in (
    "install-gamepc.bat", "install-gamepc.ps1", "uninstall-gamepc.bat", "uninstall-gamepc.ps1", "modlab-gamepc.ps1",
    "install-aiworker.bat", "install-aiworker.ps1", "uninstall-aiworker.bat", "uninstall-aiworker.ps1",
    "modlab-aiworker.ps1", "aiworker/app.py", "aiworker/audio_clean.py",
    "modlab.pub", "settings.json", "README.txt")}, names)
st = json.loads(z.read("modlab-gamepc/settings.json"))
tok = st.pop("aiworker_token", "")
check("installer zip: settings", st == {"allow_from": "198.51.100.5", "user": "player", "port": 22, "lang": "nl",
                                        "agent_version": G.AGENT_VERSION, "aiworker_port": G.AIWORKER_PORT}, st)
check("installer zip: AI worker key made once, passes the installer's check",
      re.fullmatch(r"[A-Za-z0-9_-]{32,128}", tok) is not None and tok == store.aiworker_token()
      and json.loads(zipfile.ZipFile(io.BytesIO(G.installer_zip(store, "en"))).read(
          "modlab-gamepc/settings.json"))["aiworker_token"] == tok)
raw = store.cfg_file.read_text()
check("AI worker key: encrypted in the settings file, which only the owner can read",
      tok not in raw and json.loads(raw)["aiworker_token"].startswith("enc:v1:")
      and (store.cfg_file.stat().st_mode & 0o777) == 0o600, oct(store.cfg_file.stat().st_mode))
store.save(user="player")
check("AI worker key: kept when other settings are saved", store.aiworker_token() == tok
      and G.Store(tmp / "data").aiworker_token() == tok and (store.cfg_file.stat().st_mode & 0o777) == 0o600)
older = G.Store(tmp / "older")      # settings as an older version wrote them
older.dir.mkdir(parents=True)
older.cfg_file.write_text(json.dumps({"host": "gamepc.example", "aiworker_token": "k" * 43}))
os.chmod(older.cfg_file, 0o644)
older.cfg_file.with_suffix(".tmp").write_text("{}")
older.protect()
raw = older.cfg_file.read_text()
check("AI worker key of an older version: the same key, encrypted and for the owner only from the start",
      "k" * 43 not in raw and (older.cfg_file.stat().st_mode & 0o777) == 0o600 and older.aiworker_token() == "k" * 43
      and older.config()["host"] == "gamepc.example" and not older.cfg_file.with_suffix(".tmp").exists(), raw)
older.save(aiworker_token="enc:v1:unreadable")
again = older.aiworker_token()
check("AI worker key that cannot be read any more: a new one, once",
      re.fullmatch(r"[A-Za-z0-9_-]{32,128}", again) is not None and again != "k" * 43 and older.aiworker_token() == again)
empty = G.Store(tmp / "empty")
empty.protect()
check("settings: nothing is written before there is something to keep", not empty.dir.exists())
check("installer zip: the same AI worker as the Linux image",
      z.read("modlab-gamepc/aiworker/app.py") == (ROOT / "upscaler" / "app.py").read_bytes())
check("installer zip: modlab.pub = ModLab's key", z.read("modlab-gamepc/modlab.pub").decode().strip() == pub)
check("installer zip: no private key", not any(b"PRIVATE KEY" in z.read(n) for n in names))
bat = z.read("modlab-gamepc/install-gamepc.bat")
check("installer zip: .bat with CRLF", b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b""))

for lang, words in (("en", ("what it changes", "Do not share it")), ("nl", ("wat het verandert", "Deel de zip niet"))):
    zl = zipfile.ZipFile(io.BytesIO(G.installer_zip(store, lang)))
    check(f"installer zip: README explains itself ({lang})", all(w in zl.read("modlab-gamepc/README.txt").decode() for w in words))
for n in ("install-gamepc", "uninstall-gamepc", "install-aiworker", "uninstall-aiworker"):
    text = (ADDON / f"{n}.bat").read_text()
    check(f"{n}.bat: started from inside the zip it says to unzip first", f'if exist "%~dp0{n}.ps1" goto run' in text and "pause" in text)

# ------------------------------------------------------------------ 2. PowerShell scripts
for f in sorted(ADDON.iterdir()):
    data = f.read_bytes()
    check(f"{f.name}: pure ASCII (PowerShell 5.1 reads BOM-less scripts as ANSI)", all(b < 128 for b in data))
PWSH = shutil.which("pwsh")
if PWSH:
    for f in sorted(ADDON.glob("*.ps1")):
        r = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command",
                            "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile($env:PS1,"
                            "[ref]$null,[ref]$e); if($e){$e|%{$_.ToString()}; exit 1}"],
                           capture_output=True, text=True, timeout=120, env=dict(os.environ, PS1=str(f)))
        check(f"{f.name}: parses", r.returncode == 0, r.stdout + r.stderr)
else:
    print("SKIPPED parse check (no pwsh)")
inst = (ADDON / "install-gamepc.ps1").read_text()
uninst = (ADDON / "uninstall-gamepc.ps1").read_text()
for n in ("install-gamepc", "install-aiworker"):
    t = (ADDON / f"{n}.ps1").read_text()
    ask = t.index("Continue? [Y/n]")
    check(f"{n}: explains and asks before the first change", t.index("This script changes the following:") < ask
          < min(t.index(w) for w in ("New-Item", "msiexec.exe", "Invoke-WebRequest", "netsh.exe advfirewall") if w in t))
for n in ("uninstall-gamepc", "uninstall-aiworker"):
    t = (ADDON / f"{n}.ps1").read_text()
    check(f"{n}: Dutch and English, and an error stays on the screen", "trap {" in t and "'Klaar.' 'Done.'" in t)
check("uninstaller: an OpenSSH server that ModLab installed does not stay on",
      "openssh-installed.txt" in inst and "openssh-installed.txt" in uninst
      and "if (-not $StopSshd -and (Test-Path -LiteralPath $OffFile))" in uninst)
check("installer: MSI from PowerShell/Win32-OpenSSH, server only, signature checked",
      "PowerShell/Win32-OpenSSH/releases/latest" in inst and "ADDLOCAL=Server" in inst
      and "Get-AuthenticodeSignature" in inst and "O=Microsoft Corporation" in inst)
check("installer: key only from ModLab, forced command, restrict",
      'from=`"$AllowFrom`",restrict,command=' in inst and "modlab-gamepc.ps1" in inst)
check("installer: sshd keys only, one user from one address",
      "PasswordAuthentication no" in inst and '$Allow = "$($User.ToLowerInvariant())@$AllowFrom"' in inst and "AllowUsers $Allow" in inst)
check("installer: firewall rule only from ModLab", "remoteip=$AllowFrom" in inst and "localport=$Port" in inst)
check("installer: no optional Windows features", "Add-WindowsCapability" not in inst and "DISM" not in inst.upper().replace("DISMISS", ""))
check("installer: well-known SIDs (works on any Windows language)", "S-1-5-32-544" in inst and "S-1-5-18" in inst)
ai = (ADDON / "install-aiworker.ps1").read_text()
check("AI worker installer: pinned Python and model, sha256 checked, signature checked",
      re.search(r"\$PySha = '[0-9a-f]{64}'", ai) is not None and re.search(r"\$ModelSha = '[0-9a-f]{64}'", ai) is not None
      and "Get-FileHash" in ai and "Python Software Foundation" in ai and "api.nuget.org" in ai)
check("AI worker installer: firewall only from ModLab, key required, no PATH changes",
      "remoteip=$AllowFrom" in ai and "aiworker_token" in ai and "PrependPath" not in ai and "setx" not in ai.lower())
check("AI worker installer: worker runs as LOCAL SERVICE by default, never in the game folder",
      "-UserId 'S-1-5-19'" in ai and "LOCAL SERVICE'" not in ai.replace("# LOCAL SERVICE", "")
      and "Games" not in ai and "SteamLibrary" not in ai)
check("AI worker installer: accounts by SID only (works on any Windows language)",
      "NT AUTHORITY" not in ai and "trap {" in ai)
bad_acl = [l for t in (inst, ai) for l in t.splitlines()
           if "icacls" in l and "(OI)(CI)" in l and " /T" in l]
check("installers: inheritable grants never combined with /T (files stay readable)", not bad_acl, bad_acl)
check("installers: repair and reset child rights to inherit",
      all('/reset /T /C /Q' in t for t in (inst, ai)))
guard = (ADDON / "modlab-aiworker.ps1").read_text()
check("AI worker guard: modes off/idle/always and an hour window",
      all(x in guard for x in ("'off'", "'idle'", "'always'", "Test-Hours", "Stop-Process")))
agent = (ADDON / "modlab-gamepc.ps1").read_text()
check("agent: the same actions as the plugin",
      set(re.findall(r"^\s+'([a-z-]+)'\s+\{ (?:Invoke|Set)-", agent, re.M)) == set(G.ACTIONS), set(G.ACTIONS))
check("command: AI worker switch", G.command_line("aiworker-mode", "idle") == "aiworker-mode idle"
      and G.command_line("aiworker-hours", "22-08") == "aiworker-hours 22-08"
      and G.command_line("aiworker-hours", "all") == "aiworker-hours all")
for a, arg in [("aiworker-mode", "on"), ("aiworker-mode", ""), ("aiworker-hours", "24-08"), ("aiworker-hours", "2-8"),
               ("aiworker-hours", "22-08;x"), ("aiworker", "x")]:
    check(f"command refused: {a} {arg!r}", raises(lambda: G.command_line(a, arg), 400))
check("agent: no Invoke-Expression / free commands", "Invoke-Expression" not in agent and "iex " not in agent.lower())

# ------------------------------------------------------------------ 3. endpoints (fake connection)
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


class FakeAI:
    def __init__(self):
        self.url, self.token = "http://ai.example:7860", ""

    def worker(self):
        return self.url

    def set_worker(self, url, token=""):
        self.url, self.token = url, token


class Ctx:
    DATA = tmp / "api"
    ai = FakeAI()


calls = []


def fake_run(self, action, arg=None, timeout=None, sink=None):
    G.command_line(action, arg)
    calls.append((action, arg))
    if action == "ping":
        return {"ok": True, "agent_version": 0, "host": "GAMEPC", "user": "player"}
    if action == "dump":
        sink.write(b"MDMP" + b"\0" * 96)
        return {"ok": True, "id": arg, "name": "forzahorizon6.exe.42.dmp", "size": 100}
    if action == "aiworker":
        return {"ok": True, "installed": True, "mode": "idle", "hours": "", "task": "Running",
                "state": {"running": True, "reason": "idle"}}
    if action.startswith("aiworker-"):
        return {"ok": True}
    if action == "kill" and arg == "4":
        raise G.GamePCError(422, G.agent_error({"error": "protected", "message": "System is a protected process"}))
    return {"ok": True, "items": [], "killed": []}


G.Conn.run, real_run = fake_run, G.Conn.run
app = FastAPI()
G.register(app, Ctx)
cl = TestClient(app)
r = cl.get("/api/gamepc/config").json()
check("api: config with public key, not configured", r["public_key"].startswith("ssh-ed25519 ") and not r["configured"])
check("api: invalid settings refused", cl.post("/api/gamepc/config", json={"host": "a b"}).status_code == 400
      and cl.post("/api/gamepc/config", json={"allow_from": "ModLab"}).status_code == 400
      and cl.post("/api/gamepc/config", json={"port": 70000}).status_code == 400
      and cl.post("/api/gamepc/config", json={"user": "a;b"}).status_code == 400)
r = cl.post("/api/gamepc/config", json={"host": "gamepc.example", "user": "player", "allow_from": "198.51.100.5"}).json()
check("api: config saved", r["configured"] and r["host"] == "gamepc.example" and r["allow_from"] == "198.51.100.5")
check("api: installer zip", cl.get("/api/gamepc/installer.zip?lang=en").headers["content-type"] == "application/zip")
r = cl.post("/api/gamepc/test").json()
check("api: test reports an outdated agent", r["agent_outdated"] is True and r["host"] == "GAMEPC")
check("api: read-only actions", all(cl.get(u).status_code == 200 for u in (
    "/api/gamepc/status", "/api/gamepc/processes", "/api/gamepc/logs", "/api/gamepc/dumps",
    "/api/gamepc/logs/ev-system")))
check("api: changing actions", all(cl.post(u).status_code == 200 for u in (
    "/api/gamepc/kill-game", "/api/gamepc/kill/1234", "/api/gamepc/restart", "/api/gamepc/restart-cancel")))
r = cl.post("/api/gamepc/kill/4")
check("api: protected process -> 422 with message", r.status_code == 422 and "beschermd" in r.json()["detail"])
check("api: bad ids never reach the game PC", cl.post("/api/gamepc/kill/1;reboot").status_code == 400
      and cl.get("/api/gamepc/logs/..%2f..%2fx").status_code in (400, 404)
      and cl.post("/api/gamepc/dumps/ABC/fetch").status_code == 400)
r = cl.post("/api/gamepc/dumps/d-0011223344556677/fetch").json()
check("api: dump fetched to the server", r["name"] == "forzahorizon6.exe.42.dmp" and r["size"] == 100
      and r["local"][0]["name"] == r["name"])
d = cl.get("/api/gamepc/dumps/local/forzahorizon6.exe.42.dmp")
check("api: dump download", d.status_code == 200 and d.content.startswith(b"MDMP"))
check("api: dump download refuses other paths", cl.get("/api/gamepc/dumps/local/..%2fconfig.json").status_code in (400, 404)
      and cl.get("/api/gamepc/dumps/local/.x.part").status_code == 400)
h = cl.get("/api/gamepc/history").json()["items"]
check("api: history of changing actions", [x["action"] for x in h][:4] == ["dump", "kill", "kill", "restart-cancel"]
      and h[0]["ok"] and not h[1]["ok"], [x["action"] for x in h])
check("api: forget host key", cl.post("/api/gamepc/hostkey/forget").json()["hostkey"] is None)
calls.clear()
r = cl.get("/api/gamepc/aiworker").json()
check("api: AI worker state with the game PC address", r["installed"] and r["url"] == "http://gamepc.example:7860"
      and not r["in_use"] and "token" not in json.dumps(r).lower())
r = cl.post("/api/gamepc/aiworker", json={"mode": "always", "hours": "22-08"})
check("api: AI worker switch goes to the agent", r.status_code == 200 and
      ("aiworker-mode", "always") in calls and ("aiworker-hours", "22-08") in calls, calls)
check("api: AI worker bad switch refused", cl.post("/api/gamepc/aiworker", json={"mode": "on"}).status_code == 400
      and cl.post("/api/gamepc/aiworker", json={"hours": "25-01"}).status_code == 400
      and cl.post("/api/gamepc/aiworker", json={}).status_code == 400)
r = cl.post("/api/gamepc/aiworker/use", json={"on": True}).json()
api_store = G.Store(Ctx.DATA)
check("api: use as AI worker sets address and key", r["in_use"] and Ctx.ai.url == "http://gamepc.example:7860"
      and Ctx.ai.token == api_store.aiworker_token() and r["prev_url"] == "http://ai.example:7860")
r = cl.post("/api/gamepc/aiworker/use", json={"on": False}).json()
check("api: back to the previous AI worker, without the key", not r["in_use"] and Ctx.ai.url == "http://ai.example:7860"
      and Ctx.ai.token == "")
G.Conn.run = real_run

# ------------------------------------------------------------------ 4. end to end: real sshd + agent
SSHD = shutil.which("sshd") or ("/usr/sbin/sshd" if os.path.exists("/usr/sbin/sshd") else None)
KEYGEN = shutil.which("ssh-keygen")
if not (SSHD and PWSH and KEYGEN):
    print("SKIPPED end-to-end (needs sshd, ssh-keygen and pwsh)")
else:
    e2e = Path(tempfile.mkdtemp(prefix="modlab_gamepc_e2e_"))
    os.chmod(e2e, 0o755)
    st2 = G.Store(e2e / "data")
    pub2 = st2.public_key()
    for n in ("hostkey", "hostkey2"):
        subprocess.run([KEYGEN, "-q", "-t", "ed25519", "-N", "", "-f", str(e2e / n)], check=True)
    (e2e / "dumps").mkdir()
    dump_bytes = os.urandom(1_700_001)
    (e2e / "dumps" / "sleep.4242.dmp").write_bytes(dump_bytes)
    (e2e / "game").mkdir()
    (e2e / "game" / "fh6_ziploader.log").write_text("loaded 3 mods\n" + "x" * 600_000 + "\nlast line ✓\n")
    agentdir = e2e / "agent"
    agentdir.mkdir()
    shutil.copy(ADDON / "modlab-gamepc.ps1", agentdir)
    (agentdir / "config.json").write_text(json.dumps({"games": ["sleep"], "game_dirs": [str(e2e / "game")],
                                                      "log_files": [], "dump_dirs": [str(e2e / "dumps")]}))
    ak = e2e / "authorized_keys"
    forced = f"{PWSH} -NoProfile -NonInteractive -File {agentdir}/modlab-gamepc.ps1"

    def keys(src):
        ak.write_text(f'from="{src}",restrict,command="{forced}" {pub2}\n')
        os.chmod(ak, 0o600)

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    def start_sshd(hostkey):
        cfg = e2e / "sshd_config"
        cfg.write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {e2e / hostkey}\nAuthorizedKeysFile {ak}\n"
                       f"StrictModes no\nPasswordAuthentication no\nKbdInteractiveAuthentication no\nUsePAM no\n"
                       f"PidFile {e2e}/sshd.pid\nPermitRootLogin prohibit-password\nAllowTcpForwarding no\n")
        if os.geteuid() == 0:
            os.makedirs("/run/sshd", exist_ok=True)
        p = subprocess.Popen([SSHD, "-D", "-e", "-f", str(cfg)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                return p
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("sshd does not start: " + p.stderr.read(2000).decode(errors="replace"))

    keys("127.0.0.1")
    sshd = start_sshd("hostkey")
    st2.save(host="127.0.0.1", port=port, user=getpass.getuser(), allow_from="127.0.0.1")
    game = subprocess.Popen(["sleep", "300"])
    threading.Thread(target=game.wait, daemon=True).start()   # reap it, so it does not linger as a zombie
    try:
        conn = lambda: G.Conn(st2)  # noqa: E731
        r = conn().run("ping")
        fp = subprocess.run([KEYGEN, "-l", "-E", "sha256", "-f", str(e2e / "hostkey.pub")], capture_output=True,
                            text=True).stdout.split()[1]
        check("e2e: ping through the forced command", r.get("agent_version") == G.AGENT_VERSION, r)
        check("e2e: host key pinned, same fingerprint as ssh-keygen", st2.config()["hostkey"]["sha256"] == fp,
              (st2.config()["hostkey"], fp))
        r = conn().run("status")
        check("e2e: status sees the game", [p["name"] for p in r["running"]] == ["sleep"], r.get("running"))
        r = conn().run("processes")
        me = [p for p in r["items"] if p["name"] == "pwsh"]
        check("e2e: processes, the agent itself is protected", r["count"] > 3 and me and all(p["protected"] for p in me))
        logs = conn().run("logs")["items"]
        check("e2e: logs from the game folder", [x["label"].endswith("fh6_ziploader.log") for x in logs] == [True]
              and "path" not in logs[0], logs)
        r = conn().run("log", logs[0]["id"])
        check("e2e: log tail (512 KB, utf-8)", r["truncated"] and r["text"].endswith("last line ✓\n")
              and len(r["text"].encode()) <= 512 * 1024, (r.get("truncated"), r.get("text", "")[-30:]))
        check("e2e: unknown log id refused", raises(lambda: conn().run("log", "f-0000000000000000"), 422))
        dl = conn().run("dumps")["items"]
        check("e2e: dumps listed, game dump marked", len(dl) == 1 and dl[0]["game"] and dl[0]["size"] == len(dump_bytes))
        buf = io.BytesIO()
        h = conn().run("dump", dl[0]["id"], sink=buf)
        check("e2e: dump downloaded byte for byte", h["size"] == len(dump_bytes) and buf.getvalue() == dump_bytes)
        check("e2e: kill pid 1 refused (protected)", raises(lambda: conn().run("kill", "1"), 422))
        r = conn().run("kill-game")
        time.sleep(0.3)
        check("e2e: kill-game closes the game", game.poll() is not None and r["killed"][0]["name"] == "sleep", r)
        r = conn().run("aiworker")
        check("e2e: AI worker not installed", r["installed"] is False and r["mode"] == "idle", r)
        check("e2e: AI worker switch refused when not installed", raises(lambda: conn().run("aiworker-mode", "off"), 422))
        aiw = agentdir / "aiworker"
        (aiw / "tmp").mkdir(parents=True)
        shutil.copy(ADDON / "modlab-aiworker.ps1", aiw)
        (aiw / "tmp" / "state.json").write_text(json.dumps({"running": False, "reason": "gaming"}))
        conn().run("aiworker-mode", "always")
        conn().run("aiworker-hours", "22-08")
        r = conn().run("aiworker")
        check("e2e: AI worker switch written to mode.json", r["installed"] and r["mode"] == "always"
              and r["hours"] == "22-08" and r["state"]["reason"] == "gaming"
              and json.loads((aiw / "mode.json").read_text()) == {"mode": "always", "hours": "22-08"}, r)
        conn().run("aiworker-hours", "all")
        check("e2e: AI worker hours cleared", json.loads((aiw / "mode.json").read_text())["hours"] == "")
        # the guard itself, one round: game 'sleep' runs, so mode idle must not start the worker
        game2 = subprocess.Popen(["sleep", "120"])
        threading.Thread(target=game2.wait, daemon=True).start()
        (aiw / "config.json").write_text(json.dumps({"port": 7999, "token": "x" * 40, "games": ["sleep"]}))
        (aiw / "mode.json").write_text(json.dumps({"mode": "idle", "hours": ""}))
        g = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(aiw / "modlab-aiworker.ps1"), "-Once"],
                           capture_output=True, text=True, timeout=120)
        gs = json.loads((aiw / "tmp" / "state.json").read_text())
        game2.kill()
        check("e2e: guard keeps the worker off while a game runs", g.returncode == 0 and gs["reason"] == "gaming"
              and gs["running"] is False and gs["games_running"] == ["sleep"], (g.stderr[-400:], gs))
        (aiw / "mode.json").write_text(json.dumps({"mode": "off", "hours": ""}))
        subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(aiw / "modlab-aiworker.ps1"), "-Once"],
                       capture_output=True, text=True, timeout=120)
        gs = json.loads((aiw / "tmp" / "state.json").read_text())
        check("e2e: guard: switch off", gs["reason"] == "off" and not gs["want"], gs)

        r = conn().run("kill-game")
        check("e2e: kill-game without a game", r["killed"] == [] and r["message"] == "no game was running")

        # no free shell: whatever ModLab (or an attacker with ModLab's key) sends, only the agent runs
        import paramiko
        t = paramiko.Transport(socket.create_connection(("127.0.0.1", port), timeout=5))
        t.start_client(timeout=5)
        t.auth_publickey(getpass.getuser(), st2.key())
        outs = []
        for cmd in ("id", "status; id", "powershell -c whoami", "kill $(id -u)"):
            ch = t.open_session()
            ch.exec_command(cmd)
            ch.shutdown_write()
            outs.append(ch.makefile("rb").read().decode(errors="replace"))
            ch.recv_exit_status()
        try:   # an interactive shell is the agent too (and it refuses an empty request)
            ch = t.open_session()
            ch.invoke_shell()
            ch.shutdown_write()
            outs.append(ch.makefile("rb").read().decode(errors="replace"))
        except paramiko.SSHException:
            outs.append('{"ok":false}')
        t.close()
        uid = str(os.getuid())
        check("e2e: forced command, no free shell",
              all(json.loads(o.strip().splitlines()[0])["ok"] is False for o in outs)
              and not any(f"uid={uid}" in o for o in outs), outs)

        # key only from ModLab's address
        keys("192.0.2.10")
        check("e2e: key refused from another address", raises(lambda: conn().run("ping"), 403))
        keys("127.0.0.1")

        # another host key = refused until forgotten
        sshd.terminate(); sshd.wait()
        sshd = start_sshd("hostkey2")
        check("e2e: changed host key refused", raises(lambda: conn().run("ping"), 409))
        st2.save(hostkey=None)
        check("e2e: after forgetting, the new key is pinned", conn().run("ping")["ok"]
              and st2.config()["hostkey"]["sha256"] != fp)
    finally:
        sshd.terminate()
        game.kill()

print()
if fails:
    print(f"{len(fails)} FOUT: " + ", ".join(fails))
    sys.exit(1)
print("alle game-pc-tests geslaagd")
