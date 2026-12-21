"""Test voor plugins/unreal_engine.py met een nagebootste Docker Engine-API op een unix-socket.

    python tests/test_unreal.py
"""
import json
import os
import socketserver
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STATE = {"images": {}, "containers": {}, "calls": [], "auth": None}


def frame(text, stream=1):
    b = text.encode()
    return bytes([stream, 0, 0, 0]) + len(b).to_bytes(4, "big") + b


class FakeDocker(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def address_string(self):
        return "unix"

    def send(self, code, obj=None, raw=None, ctype="application/json"):
        body = raw if raw is not None else (json.dumps(obj).encode() if obj is not None else b"")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n)) if n else {}

    def do_GET(self):
        p = self.path.split("?")[0].replace("/v1.41", "")
        STATE["calls"].append(("GET", p))
        if p == "/version":
            return self.send(200, {"Version": "27.0", "Os": "linux", "Arch": "amd64"})
        if p == "/info":
            return self.send(200, {"Runtimes": {"runc": {}, "nvidia": {}}})
        if p.startswith("/images/") and p.endswith("/json"):
            name = p[len("/images/"):-len("/json")]
            im = STATE["images"].get(name)
            return self.send(200, im) if im else self.send(404, {"message": "No such image"})
        if p.startswith("/containers/") and p.endswith("/json"):
            name = p.split("/")[2]
            if name == "selfhost":
                return self.send(200, {"Mounts": [{"Source": "/srv/modlab/data", "Destination": os.environ["MODLAB_DATA"]}]})
            c = STATE["containers"].get(name)
            return self.send(200, c) if c else self.send(404, {"message": "No such container"})
        if p.endswith("/logs"):
            return self.send(200, raw=frame("hallo uit de container\n"), ctype="application/octet-stream")
        if p.startswith("/exec/") and p.endswith("/json"):
            return self.send(200, {"ExitCode": 0})
        self.send(404, {"message": "onbekend " + p})

    def do_POST(self):
        p = self.path.replace("/v1.41", "")
        b = self.body()
        STATE["calls"].append(("POST", p, b))
        if p.startswith("/images/create"):
            STATE["auth"] = self.headers.get("X-Registry-Auth")
            STATE["images"]["modlab/ue4-cook:4.26"] = {"Id": "sha256:" + "a" * 64, "Size": 5e10, "Created": "x"}
            body = b"".join(json.dumps(x).encode() + b"\r\n" for x in
                            [{"status": "Pulling from modlab/ue4-cook", "id": "4.26"}, {"status": "Download complete", "id": "l1"}])
            return self.send(200, raw=body)
        if p.startswith("/containers/create"):
            name = p.split("name=")[1]
            STATE["containers"][name] = {"Config": {"Image": b["Image"], "Labels": b["Labels"]},
                                         "State": {"Status": "created"}, "HostConfig": b["HostConfig"]}
            return self.send(201, {"Id": "c1"})
        if p.endswith("/start") and p.startswith("/containers/"):
            STATE["containers"][p.split("/")[2]]["State"]["Status"] = "running"
            return self.send(204)
        if p.startswith("/containers/") and "/stop" in p:
            STATE["containers"][p.split("/")[2]]["State"]["Status"] = "exited"
            return self.send(204)
        if p.endswith("/exec"):
            STATE["exec_cmd"] = b["Cmd"]
            return self.send(201, {"Id": "e1"})
        if p.startswith("/exec/") and p.endswith("/start"):
            return self.send(200, raw=frame("LogInit: SmokeTest\nSuccess - 0 error(s)\n"), ctype="application/octet-stream")
        self.send(404, {"message": "onbekend " + p})

    def do_DELETE(self):
        p = self.path.replace("/v1.41", "")
        STATE["calls"].append(("DELETE", p))
        STATE["containers"].pop(p.split("/")[2].split("?")[0], None)
        self.send(204)


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def wait_job(c):
    for _ in range(100):
        j = c.get("/api/unreal/job").json()
        if j["state"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("taak bleef lopen")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_unreal_"))
    sock = str(tmp / "docker.sock")
    srv = Server(sock, FakeDocker)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    game = tmp / "game"
    (game / "media/Audio").mkdir(parents=True)
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(game), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"), MODLAB_DOCKER_SOCK=sock, HOSTNAME="selfhost", MODLAB_UNREAL="1")
    import plugins.unreal_engine as U
    U.SOCK = sock
    from fastapi.testclient import TestClient
    import app as modlab
    modlab.C.docker = U.Docker(sock)
    c = TestClient(modlab.app)

    st = c.get("/api/unreal/status").json()
    assert st["socket"] and st["docker"]["version"] == "27.0" and st["gpu_runtime"], st
    assert st["image"] is None and st["container"] is None and len(st["steps"]) == 5
    assert st["host_work"] == "/srv/modlab/data/unreal/work", st["host_work"]
    # starten zonder image: duidelijke fout
    r = c.post("/api/unreal/start")
    assert r.status_code == 404 and "ue4-cook" in r.json()["detail"], r.text
    # image, editor en werkmap komen nooit uit de webpagina (anders: eigen image + hostroot = root op de host)
    for bad in ({"image": "attacker/pwn:latest"}, {"editor": "/pwn"}, {"host_work": "/."}, {"user": "0:0"},
                {"image": "BAD IMAGE; rm"}, {"editor": "/x/../../bin/sh"}):
        r = c.post("/api/unreal/config", json={**bad, "gpu": False})
        assert r.status_code == 400 and "compose.unreal.yaml" in r.json()["detail"], (bad, r.text)
    assert "attacker" not in (tmp / "data/unreal/config.json").read_text() if (tmp / "data/unreal/config.json").exists() else True
    # een oud config.json met zulke waarden wordt genegeerd
    (tmp / "data/unreal/config.json").write_text(json.dumps({"image": "attacker/pwn", "editor": "/pwn",
                                                             "host_work": "/.", "gpu": False}))
    cfg = c.get("/api/unreal/status").json()["config"]
    assert cfg["image"] == U.DEFAULT_IMAGE and cfg["editor"] == U.DEFAULT_EDITOR and cfg["host_work"] == "", cfg
    # dezelfde (vaste) waarden terugsturen mag, zoals een oude pagina doet
    assert c.post("/api/unreal/config", json={"image": U.DEFAULT_IMAGE, "gpu": True}).json()["gpu"] is True
    assert "attacker" not in (tmp / "data/unreal/config.json").read_text()
    # downloaden met token: token gaat mee in de header en wordt niet bewaard
    r = c.post("/api/unreal/pull", json={"username": "me", "token": "geheim123"})
    assert r.status_code == 200, r.text
    j = wait_job(c)
    assert j["state"] == "done" and any("Download complete" in x for x in j["lines"]), j
    assert STATE["auth"] and "geheim123" not in (tmp / "data/unreal/config.json").read_text()
    assert "geheim123" not in json.dumps(c.get("/api/unreal/status").json())
    # starten: container met label, werkmap en GPU
    r = c.post("/api/unreal/start")
    assert r.status_code == 200, r.text
    ct = STATE["containers"]["modlab-unreal"]
    assert ct["State"]["Status"] == "running" and ct["Config"]["Labels"] == {U.LABEL: "1"}
    assert ct["HostConfig"]["Binds"] == ["/srv/modlab/data/unreal/work:/work"]
    assert ct["HostConfig"]["DeviceRequests"][0]["Driver"] == "nvidia"
    # beperkt: geen capabilities, no-new-privileges, geen netwerk, geen root
    hc = ct["HostConfig"]
    assert hc["CapDrop"] == ["ALL"] and hc["SecurityOpt"] == ["no-new-privileges"] and hc["NetworkMode"] == "none"
    create = [x for x in STATE["calls"] if x[0] == "POST" and x[1].startswith("/containers/create")][-1][2]
    assert create["User"] == "10001:10001" and create["Image"] == U.DEFAULT_IMAGE, create
    # een container van vóór deze beperkingen wordt opnieuw gemaakt
    hc.pop("CapDrop")
    STATE["containers"]["modlab-unreal"]["State"]["Status"] = "running"
    assert c.post("/api/unreal/start").status_code == 200
    assert STATE["containers"]["modlab-unreal"]["HostConfig"]["CapDrop"] == ["ALL"]
    ct = STATE["containers"]["modlab-unreal"]
    # testen: vaste opdracht, uitvoer komt in de taak
    r = c.post("/api/unreal/test")
    assert r.status_code == 200, r.text
    j = wait_job(c)
    assert j["state"] == "done" and "Success - 0 error(s)" in j["lines"], j
    assert STATE["exec_cmd"][0] == U.DEFAULT_EDITOR and "-run=SmokeTest" in STATE["exec_cmd"]
    assert "hallo uit de container" in c.get("/api/unreal/logs").json()["logs"]
    # vreemde container met dezelfde naam wordt niet aangeraakt
    STATE["containers"]["modlab-unreal"]["Config"]["Labels"] = {}
    assert c.post("/api/unreal/remove").status_code == 409
    STATE["containers"]["modlab-unreal"]["Config"]["Labels"] = {U.LABEL: "1"}
    assert c.post("/api/unreal/stop").status_code == 200 and ct["State"]["Status"] == "exited"
    assert c.post("/api/unreal/test").status_code == 409  # draait niet meer
    assert c.post("/api/unreal/remove").status_code == 200 and "modlab-unreal" not in STATE["containers"]
    # zonder MODLAB_UNREAL=1 (alleen de socket van compose.update.yaml): de plugin doet niets
    os.environ["MODLAB_UNREAL"] = "0"
    n = len(STATE["calls"])
    for path in ("/api/unreal/pull", "/api/unreal/start", "/api/unreal/test", "/api/unreal/stop"):
        assert c.post(path, json={}).status_code == 503, path
    st = c.get("/api/unreal/status").json()
    assert st["enabled"] is False and st["socket"] is False and len(STATE["calls"]) == n, STATE["calls"][n:]
    os.environ["MODLAB_UNREAL"] = "1"
    # zonder socket: plugin meldt het netjes
    modlab.C.docker = U.Docker(str(tmp / "nope.sock"))
    st = c.get("/api/unreal/status").json()
    assert st["socket"] is False and st["error"] is None
    assert c.post("/api/unreal/start").status_code == 503
    assert c.get("/unreal.html").status_code == 200
    srv.shutdown()
    print("OK   unreal: status, vaste image/editor/werkmap, beperkte container, uit zonder MODLAB_UNREAL=1, instellingen, downloaden (token niet bewaard), starten, testen, logs, stoppen, verwijderen")
    print("alles OK")


if __name__ == "__main__":
    main()
