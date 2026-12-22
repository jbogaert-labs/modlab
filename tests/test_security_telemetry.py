"""Security test: the telemetry UDP port and the public live telemetry (ML-05, ML-17).

    python tests/test_security_telemetry.py

- a packet with NaN is dropped and never stops the listener (real UDP socket);
- packets from other addresses are ignored when the game PC is known;
- a stream of new CarOrdinals keeps memory and the number of ride files bounded;
- /api/tele/live without a session only answers the game PC and never shows its address.
"""
import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_fh6_telemetry2 import packet  # noqa: E402
from plugins import fh6_handling as H  # noqa: E402
from plugins import fh6_telemetry2 as T2  # noqa: E402
from plugins.telemetry_source import Allow  # noqa: E402

fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


TMP = Path(tempfile.mkdtemp(prefix="modlab_sectel_"))
nan_raw, _ = packet(CurrentEngineRpm=float("nan"))
inf_raw, _ = packet(Speed=float("inf"))
check("parse_packet drops NaN and infinity", H.parse_packet(nan_raw) is None and H.parse_packet(inf_raw) is None)

# ------------------------------------------------------------------ real UDP listener
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
tel = H.Telemetry(TMP / "tel", port)
tel.start()
time.sleep(0.3)
tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
tx.sendto(nan_raw, ("127.0.0.1", port))
raw_ok, _ = packet()
for _ in range(20):
    tx.sendto(raw_ok, ("127.0.0.1", port))
    time.sleep(0.005)
time.sleep(0.5)
st = tel.status()
check("after a NaN packet the listener keeps running", st["listening"] and tel.thread.is_alive(), st)
check("the 20 valid packets after it are counted", st["packets"] == 20 and st["bad_packets"] == 1, st)


class Deny:
    def allowed(self, ip):
        return False

    def describe(self):
        return {"filter": "env", "addresses": 1}


tel.allow = Deny()
for _ in range(5):
    tx.sendto(raw_ok, ("127.0.0.1", port))
time.sleep(0.4)
st = tel.status()
check("packets from an address that is not the game PC are ignored and counted",
      st["packets"] == 20 and st["ignored"] == 5 and st["ignored_from"] == "127.0.0.1", st)

# ------------------------------------------------------------------ allow list
os.environ["MODLAB_TELEMETRY_FROM"] = "192.0.2.10,198.51.100.0/24"
a = Allow(TMP)
check("MODLAB_TELEMETRY_FROM: listed address and network allowed",
      a.allowed("192.0.2.10") and a.allowed("198.51.100.77") and not a.allowed("203.0.113.5"))
check("loopback is always allowed", a.allowed("127.0.0.1") and a.allowed("::1"))
os.environ.pop("MODLAB_TELEMETRY_FROM")
(TMP / "source.json").write_text(json.dumps({"server": "192.0.2.44"}))
a = Allow(TMP)
check("without the variable: the SMB server of the game source is the game PC",
      a.allowed("192.0.2.44") and not a.allowed("203.0.113.5") and a.describe()["filter"] == "gamepc")
# a name instead of an address: closed while it cannot be resolved, then its last known address
from plugins import telemetry_source as TS  # noqa: E402
dns = {}
TS._resolve = lambda name: [TS.ipaddress.ip_network(x) for x in dns.get(name, [])]
(TMP / "source.json").write_text(json.dumps({"server": "gamepc.example"}))
a = Allow(TMP)
check("name without an address: only loopback is accepted",
      not a.allowed("192.0.2.44") and a.allowed("127.0.0.1") and a.describe() ==
      {"filter": "gamepc", "addresses": 0, "unresolved": ["gamepc.example"]}, a.describe())
dns["gamepc.example"] = ["192.0.2.44"]
a.refresh()
check("name resolved: its address is accepted", a.allowed("192.0.2.44") and not a.describe()["unresolved"])
dns.clear()
a.refresh()
check("name lost again: the last known address stays, others do not",
      a.allowed("192.0.2.44") and not a.allowed("203.0.113.5") and a.describe()["unresolved"] == ["gamepc.example"])
os.environ["MODLAB_TELEMETRY_FROM"] = "pc.example, 192.0.2.10"
a = Allow(TMP)
check("MODLAB_TELEMETRY_FROM with an unknown name: the listed address keeps working",
      a.allowed("192.0.2.10") and not a.allowed("203.0.113.5") and a.describe()["unresolved"] == ["pc.example"])
os.environ.pop("MODLAB_TELEMETRY_FROM")
(TMP / "source.json").unlink()
check("nothing known: every sender accepted (as before)", Allow(TMP).allowed("203.0.113.5"))

# ------------------------------------------------------------------ bounded state
tel2 = H.Telemetry(TMP / "tel2", 0)
for i in range(500):
    raw, _ = packet(CarOrdinal=100000 + i)
    tel2.feed(raw, "x")
check("a stream of new CarOrdinals keeps at most MAX_CARS car entries", len(tel2.cars) <= H.MAX_CARS, len(tel2.cars))

os.environ.update(MODLAB_DATA=str(TMP / "data"), MODLAB_TELEMETRY_PORT="0", MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"),
                  MODLAB_TELEMETRY_FROM="192.0.2.10", MODLAB_AUTH_INSECURE="0", MODLAB_PROXY_SECRET="test-proxy-secret")
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

t2 = modlab.C.telemetry2
for i in range(300):
    _, p = packet(CarOrdinal=200000 + i)
    t2.feed(p, H.derive(p), 1000.0 + i * 0.01)
sess = [f for f in (TMP / "data").rglob("sessions/*.json")]
check("300 one-packet rides with different cars write no ride files", len(sess) == 0, len(sess))
old = T2.MAX_SESSIONS
T2.MAX_SESSIONS = 3
sd = t2.dir / "sessions"
sd.mkdir(parents=True, exist_ok=True)
for i in range(6):
    (sd / f"2026010{i}_000000.json").write_text("{}")
t2.prune_sessions()
check("stored ride files are capped (oldest removed)",
      sorted(f.name for f in sd.glob("*.json")) == ["20260103_000000.json", "20260104_000000.json", "20260105_000000.json"])
T2.MAX_SESSIONS = old

# ------------------------------------------------------------------ public live telemetry
modlab.C.telemetry.allow = Allow(TMP / "data")
anon = TestClient(modlab.app, client=("203.0.113.9", 1234))
gamepc = TestClient(modlab.app, client=("192.0.2.10", 1234))
r1, r2 = anon.get("/api/tele/live"), gamepc.get("/api/tele/live?raw=1")
check("live telemetry without a session: refused for other addresses", r1.status_code == 403, r1.status_code)
check("live telemetry: the game PC reads it", r2.status_code == 200, r2.status_code)
hdr = getattr(__import__("plugins.auth", fromlist=["x"]), "PROXY_HEADER", None)
if hdr:   # proxy mode with a shared secret: a request through the proxy counts as signed in
    r3 = anon.get("/api/tele/live", headers={hdr: "test-proxy-secret"})
    check("live telemetry through the proxy (shared secret) is allowed", r3.status_code == 200, r3.status_code)
# no game PC known yet: strangers get nothing, the menu in the game keeps working
os.environ.pop("MODLAB_TELEMETRY_FROM")
T = modlab.C.telemetry
T.allow = Allow(TMP / "data")
lan = TestClient(modlab.app, client=("192.0.2.50", 1234))
here = TestClient(modlab.app, client=("127.0.0.1", 1234))
codes = lambda: [x.get("/api/tele/live").status_code for x in (anon, lan, here)]  # noqa: E731
check("no game PC known, no telemetry yet: only this machine", T.allow.source == "none" and codes() == [403, 403, 200], codes())
T.feed(raw_ok, "192.0.2.50")
check("no game PC known: also the address that the telemetry comes from", codes() == [403, 200, 200], codes())
T.feed(raw_ok, "8.8.8.8")
wan = TestClient(modlab.app, client=("8.8.8.8", 1234))
check("a sender on the internet cannot read", wan.get("/api/tele/live").status_code == 403)
T.feed(raw_ok, "::ffff:192.0.2.50")
check("the same address written as IPv6 counts too", lan.get("/api/tele/live").status_code == 200)
(TMP / "data" / "source.json").write_text(json.dumps({"server": "gone.example"}))
T.allow = Allow(TMP / "data")
check("name of the game PC not found: only this machine", codes() == [403, 403, 200], codes())
(TMP / "data" / "source.json").unlink()
os.environ["MODLAB_TELEMETRY_FROM"] = "*"
T.allow = Allow(TMP / "data")
check("MODLAB_TELEMETRY_FROM=*: open for everyone, by choice", codes() == [200, 200, 200], codes())
check("live telemetry never shows the game PC address", "from" not in r2.json()["status"], r2.json()["status"])

tx.close()
print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
