"""Security test: project zips stay in their folder, secrets stay out of reach (ML-04, ML-06 SMB, ML-13, ML-15).

    python tests/test_security_files.py

1. fh6synth build --confine (what ModLab uses for a project zip): absolute paths, '..', an 'out' from config.json and
   unsafe engine or channel names are refused; nothing is written outside the project folder.
2. via the app: a project zip whose config.json points at data/auth/state.json or /proc/self/environ fails and copies
   nothing; an 'out' pointing elsewhere is ignored; a zip that unpacks too large is refused; tools get no secrets
   from the environment.
3. safe_path refuses the folders and files that hold secrets.
4. the SMB password and the TOTP secret are encrypted on disk; old plain values keep working; the stored SMB password
   is not sent to a changed server, share, port or user.
"""
import io
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TOOL = ROOT / "vendor" / "fh6synth" / "fh6synth.py"
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


TMP = Path(tempfile.mkdtemp(prefix="modlab_secfiles_"))
SECRET = TMP / "outside" / "secret.txt"
SECRET.parent.mkdir()
SECRET.write_text("TOPSECRET")


def cfg(**kw):
    c = {"name": "Test_V8", "cylinders": 8, "channels": {"Exh": {"Acc": {"sweep": "acc.wav"}, "Dec": {"sweep": "dec.wav"}}}}
    c.update(kw)
    return c


def build(c, *extra):
    d = Path(tempfile.mkdtemp(dir=TMP))
    (d / "config.json").write_text(json.dumps(c))
    r = subprocess.run([sys.executable, str(TOOL), "build", "config.json", "--confine", *extra], cwd=d,
                       capture_output=True, text=True, timeout=120)
    return d, r


# ------------------------------------------------------------------ 1. fh6synth --confine
for label, c in [
    ("absolute car xml", cfg(car={"engine_xml": str(SECRET)})),
    ("'..' car xml", cfg(car={"engine_xml": "../outside/secret.txt"})),
    ("absolute template", cfg(template_xml=str(SECRET))),
    ("absolute sweep", cfg(channels={"Exh": {"Acc": {"sweep": str(SECRET)}, "Dec": {"sweep": "d.wav"}}})),
    ("engine name with a path", cfg(name="../../x")),
    ("engine name with markup", cfg(name="<img src=x>")),
    ("channel name with a path", cfg(channels={"../Exh": {"Acc": {"sweep": "a.wav"}, "Dec": {"sweep": "d.wav"}}})),
]:
    d, r = build(c)
    check(f"fh6synth --confine refuses {label}", r.returncode != 0 and "Weigering" in (r.stdout + r.stderr),
          (r.returncode, (r.stdout + r.stderr)[-200:]))
    check(f"fh6synth --confine: nothing copied for {label}",
          not any("TOPSECRET" in p.read_text(errors="ignore") for p in d.rglob("*") if p.is_file()))
d, r = build(cfg(out=str(TMP / "elsewhere")))
check("fh6synth --confine ignores 'out' from config.json", not (TMP / "elsewhere").exists())

# ------------------------------------------------------------------ 2. via the app
DATA = TMP / "data"
os.environ.update(MODLAB_DATA=str(DATA), MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"), MODLAB_TELEMETRY_PORT="0",
                  MODLAB_SECRET_KEY="", MODLAB_GITHUB_TOKEN="ghp_dummy_token_for_test", MODLAB_PROJECT_MAX_MB="1")
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

c = TestClient(modlab.app)
c.__enter__()      # keeps the event loop running, so background jobs (asyncio tasks) finish
(DATA / "auth").mkdir(exist_ok=True)
(DATA / "auth" / "state.json").write_text('{"users": {"admin": {"pw": "HASH-SECRET"}}}')
pid = next(p["ID"] for p in c.get("/api/plugins").json() if any(o["id"] == "build_project" for o in p["OPS"]))


def run_project(conf, extra_files=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("config.json", json.dumps(conf))
        for n, data in (extra_files or {}).items():
            z.writestr(n, data)
    up = c.post("/api/uploads", files={"file": ("project.zip", b.getvalue())}).json()
    jid = c.post("/api/jobs", json={"plugin": pid, "op": "build_project", "params": {"project": up["path"]}}).json()["id"]
    for _ in range(600):
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] not in ("queued", "running"):
            return j, DATA / "jobs" / jid
        time.sleep(0.1)
    raise AssertionError("job bleef lopen")


for label, path in (("login state", str(DATA / "auth" / "state.json")), ("process environment", "/proc/self/environ")):
    j, jd = run_project(cfg(car={"engine_xml": path}))
    leaked = [p for p in jd.rglob("*") if p.is_file() and p.name != "log.txt"
              and ("HASH-SECRET" in p.read_text(errors="ignore") or "ghp_dummy" in p.read_text(errors="ignore"))]
    check(f"project zip: {label} is not copied into the job", j["status"] == "failed" and not leaked, (j["status"], leaked))
j, jd = run_project(cfg(out=str(TMP / "planted")))
check("project zip: 'out' outside the job is ignored", not (TMP / "planted").exists())
j, jd = run_project(cfg(), {"big.bin": b"\0" * (2 << 20)})
check("project zip: unpacking more than MODLAB_PROJECT_MAX_MB is refused",
      j["status"] == "failed" and "te groot" in j["log"], j["log"][-200:])
check("tools get a minimal environment without secrets",
      "MODLAB_GITHUB_TOKEN" not in modlab.tool_env() and "MODLAB_SECRET_KEY" not in modlab.tool_env()
      and "PATH" in modlab.tool_env())

# ------------------------------------------------------------------ 3. safe_path
for rel in ("auth/state.json", "source.json", "gamepc/id_ed25519", "ai/secret.key", "catalog/settings.json"):
    f = DATA / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_text("x")
    try:
        modlab.C.safe_path(str(f))
        ok = False
    except Exception as e:  # noqa: BLE001
        ok = getattr(e, "status_code", 0) == 400
    check(f"safe_path refuses {rel}", ok)
(DATA / "uploads").mkdir(exist_ok=True)
(DATA / "uploads" / "a.wav").write_bytes(b"RIFF")
check("safe_path still accepts uploads", modlab.C.safe_path(str(DATA / "uploads" / "a.wav")).endswith("a.wav"))
r = c.post("/api/automod/build", json={"name": "X", "cylinders": 8, "car_xml": str(DATA / "auth" / "state.json")})
check("automod build cannot copy the login state into a job", r.status_code == 400, r.status_code)

# recordings that the AI worker cleaned (ai/audio-clean) are the only thing in data/ai that may be the source of a build
AI, CLEAN = DATA / "ai", DATA / "ai" / "audio-clean"
GOOD = "rec_ai_" + "0a" * 10 + ".wav"
(CLEAN / "sub").mkdir(parents=True, exist_ok=True)
(AI / "images").mkdir(exist_ok=True)
(CLEAN / GOOD).write_bytes(b"RIFFcleaned")
check("safe_path accepts a cleaned recording", modlab.C.safe_path(str(CLEAN / GOOD)) == str((CLEAN / GOOD).resolve()))


def refused(path, **kw):
    try:
        modlab.C.safe_path(str(path), **kw)
        return False
    except Exception as e:  # noqa: BLE001
        return getattr(e, "status_code", 0) == 400


for rel in ("config.json", "queue.json", "secret.key", GOOD, f"images/{GOOD}", f"audio/{GOOD}", f"audio-clean2/{GOOD}",
            f"audio-clean/sub/{GOOD}", "audio-clean/other.wav", "audio-clean/config.json", "audio-clean/secret.key",
            "audio-clean/rec_ai_" + "0a" * 10 + ".part"):
    f = AI / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_text("x")
    check(f"safe_path refuses ai/{rel}", refused(f))
check("safe_path refuses the folder with cleaned recordings itself", refused(CLEAN, must_be_dir=True))
for rel in ("../secret.key", "../config.json", f"../{GOOD}", f"sub/../../{GOOD}", "../../auth/state.json",
            "../../../outside/secret.txt"):
    f = CLEAN / rel
    check(f"dots: audio-clean/{rel} exists and is refused", os.path.exists(f) and refused(f))
check("dots that end at a cleaned recording are fine", not refused(CLEAN / "sub" / ".." / GOOD))
for n, target in enumerate((AI / "secret.key", AI / GOOD, DATA / "auth" / "state.json", SECRET)):
    link = CLEAN / f"link_ai_{n:020x}.wav"
    link.symlink_to(target)
    check(f"link: a cleaned name that points to {target.name} in {target.parent.name} is refused", refused(link))
(CLEAN / "out").symlink_to(AI, target_is_directory=True)
check("link: a folder link out of audio-clean is refused", refused(CLEAN / "out" / GOOD))


def build_from(path):
    src = {"path": str(path)}
    return c.post("/api/automod/build", json={"name": "G_V8NM_BMW_S54_Race_1", "cyl": 8,
                                              "sources": {"Acc": dict(src), "Dec": dict(src)}})


r = build_from(CLEAN / GOOD)
jid = r.json().get("id") if r.status_code == 200 else ""
check("a build takes a cleaned recording as its source", jid
      and (modlab.C.JOBS / jid / "cfg" / "acc_sweep.wav").read_bytes() == b"RIFFcleaned", (r.status_code, r.text[:200]))
for f in (AI / "secret.key", CLEAN / "../secret.key", CLEAN / f"link_ai_{0:020x}.wav"):
    r = build_from(f)
    check(f"a build refuses {f.name} ({'dots' if '..' in str(f) else 'link' if f.is_symlink() else 'direct'})",
          r.status_code == 400, r.status_code)

# ------------------------------------------------------------------ 4. secrets at rest + SMB password bound to its server
r = c.post("/api/source", json={"mode": "smb", "server": "gamepc.lan", "share": "games", "username": "modlab",
                                "password": "SmbPass-123"})
raw = (DATA / "source.json").read_text()
check("SMB password is encrypted on disk", r.status_code == 200 and "SmbPass-123" not in raw and "enc:v1:" in raw, raw)
check("SMB password stays hidden in the API", "SmbPass-123" not in json.dumps(c.get("/api/source").json()))
for change in ({"server": "evil.example"}, {"port": 4455}, {"share": "C$"}, {"username": "administrator"}):
    r = c.post("/api/source/test", json=change)
    check(f"stored SMB password not used after a change of {list(change)[0]}", r.status_code == 400, (r.status_code, r.text[:120]))
r = c.post("/api/source", json={"server": "evil.example"})
check("saving another server without the password is refused", r.status_code == 400)
r = c.post("/api/source", json={"game_path": "Games/FH6"})
check("changing only the game folder keeps the stored password", r.status_code == 200 and c.get("/api/source").json()["has_password"])
# old plain value still works and is encrypted on the next save
d = json.loads((DATA / "source.json").read_text())
d["password"] = "OldPlain-1"
(DATA / "source.json").write_text(json.dumps(d))
c.post("/api/source", json={"game_path": "Games/FH6"})
raw = (DATA / "source.json").read_text()
check("old plain SMB password is encrypted on the next save", "OldPlain-1" not in raw and "enc:v1:" in raw)
from plugins.secretstore import Box  # noqa: E402
check("the encrypted value still opens to the old password", Box(DATA).open(json.loads(raw)["password"]) == "OldPlain-1")
# a key added later through MODLAB_SECRET_KEY keeps the values from the file key readable
from cryptography.fernet import Fernet  # noqa: E402
os.environ["MODLAB_SECRET_KEY"] = Fernet.generate_key().decode()
check("values stay readable after MODLAB_SECRET_KEY is added", Box(DATA).open(json.loads(raw)["password"]) == "OldPlain-1")
from plugins import secretstore  # noqa: E402
from plugins.ai_core import SecretBox  # noqa: E402
os.environ["MODLAB_SECRET_KEY"] = ""
check("empty MODLAB_SECRET_KEY: no notice", c.get("/api/update/status").json()["secret_key"] == "empty")
ai = SecretBox(DATA / "ai").enc("cloud-key")
for bad in ("my own password", "abc", "é" * 32):
    os.environ["MODLAB_SECRET_KEY"] = bad
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = Box(DATA).open(json.loads(raw)["password"]), SecretBox(DATA / "ai").dec(ai)
        Box(DATA)
    check(f"invalid MODLAB_SECRET_KEY {bad[:6]!r}: values from the key file stay readable", r == ("OldPlain-1", "cloud-key"), r)
    check("  ... one warning in the log, without the value", out.getvalue().count("WARNING") == 1 and bad not in out.getvalue())
    check("  ... and the page gets to know", c.get("/api/update/status").json()["secret_key"] == "invalid")
os.environ["MODLAB_SECRET_KEY"] = Fernet.generate_key().decode()
check("a valid key set later: AI keys from the key file stay readable", SecretBox(DATA / "ai").dec(ai) == "cloud-key")
check("valid key: no notice", secretstore.env_key_state() == "ok")
os.environ["MODLAB_SECRET_KEY"] = ""

print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
