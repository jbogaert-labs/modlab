"""ffmpeg/ffprobe only open plain media files (audiocore/ffsafe.py).

A file whose content is an HLS playlist or an ffconcat list used to make ffmpeg open the URLs/paths listed inside
it (server-side request to any host, or reading files outside the data folder). Checks the API endpoints and the
helpers that feed ffmpeg directly, and that normal audio still works.

    python tests/test_ffmpeg_input.py
"""
import http.server
import io
import os
import sys
import tempfile
import threading
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_ffin_"))
os.environ["MODLAB_DATA"] = str(TMP / "data")
os.environ["MODLAB_TOOL"] = str(ROOT / "vendor" / "fh6synth")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402
from plugins import gta_audio  # noqa: E402
from plugins.audio_core import fmod_bank, ffsafe  # noqa: E402

client = TestClient(modlab.app)
fails = []


def check(cond, msg):
    print(("ok  " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


# Local HTTP server that records every request: a playlist pointing here must never be fetched.
hits = []


class Rec(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Rec)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"


def upload(name, data):
    r = client.post("/api/uploads", files={"file": (name, data)})
    assert r.status_code == 200, r.text
    return r.json()["path"]


def sine_wav(seconds=0.5, rate=48000):
    t = np.arange(int(seconds * rate)) / rate
    pcm = (np.sin(2 * np.pi * 220 * t) * 8000).astype("<i2").tobytes()
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return b.getvalue()


HLS = (f"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10.0,\n{URL}/hls-segment.ts\n#EXT-X-ENDLIST\n").encode()
CONCAT = b"ffconcat version 1.0\nfile /etc/hostname\n"

# ---- the options themselves
check("-protocol_whitelist" in ffsafe.INPUT and "file,pipe,fd" in ffsafe.INPUT, "only local protocols (file, pipe, fd)")
fmts = set(ffsafe.FORMATS.split(","))
check(not fmts & {"hls", "concat", "dash", "image2", "tee", "lavfi"}, "no playlist/list demuxers on the whitelist")
check({"wav", "mp3", "ogg", "flac", "mov", "matroska", "f32le", "s16le"} <= fmts, "normal audio/video containers allowed")

# ---- API endpoints that run ffmpeg/ffprobe on a file from the data folder
hls = upload("evil.m3u8", HLS)
r = client.get("/api/audio/stream", params={"path": hls, "start": 0, "end": 1})
check(r.status_code == 400, "audio/stream: HLS playlist refused (400)")
r = client.get("/api/audio/stream", params={"path": hls})
check(r.status_code == 400, "audio/stream (whole file): HLS playlist refused")
r = client.get("/api/audio/info", params={"path": hls})
check(r.status_code == 400, "audio/info (ffprobe): HLS playlist refused")
conc = upload("list.ffconcat", CONCAT)
r = client.get("/api/audio/info", params={"path": conc})
check(r.status_code == 400, "audio/info: ffconcat list refused")

# ---- helpers that pipe data into ffmpeg
try:
    gta_audio.decode(HLS, 48000)
    check(False, "gta_audio.decode: HLS playlist refused")
except Exception:
    check(True, "gta_audio.decode: HLS playlist refused")
try:
    fmod_bank.ffmpeg_pcm(HLS)
    check(False, "fmod_bank.ffmpeg_pcm: HLS playlist refused")
except Exception:
    check(True, "fmod_bank.ffmpeg_pcm: HLS playlist refused")
check(hits == [], f"no request reached the local HTTP server ({hits})")

# ---- normal audio still works
wav = upload("tone.wav", sine_wav())
r = client.get("/api/audio/info", params={"path": wav})
check(r.status_code == 200 and abs(r.json().get("dur", 0) - 0.5) < 0.05, "audio/info on a normal WAV")
r = client.get("/api/audio/stream", params={"path": wav, "start": 0, "end": 0.25})
check(r.status_code == 200 and r.content[:4] == b"RIFF", "audio/stream cut from a normal WAV")
x = gta_audio.decode(sine_wav(), 48000)
check(x.shape[0] > 20000, "gta_audio.decode on a normal WAV")
check(len(fmod_bank.ffmpeg_pcm(sine_wav())) > 40000, "fmod_bank.ffmpeg_pcm on a normal WAV")

srv.shutdown()
print("\n" + ("ALLE TESTS GESLAAGD" if not fails else f"{len(fails)} FOUT(EN)"))
sys.exit(1 if fails else 0)
