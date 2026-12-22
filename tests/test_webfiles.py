"""Web pages sent economically (plugins/webfiles.py): gzip for text only, scripts kept by the browser until they change.
Run: python tests/test_webfiles.py"""
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fastapi import FastAPI  # noqa: E402
from fastapi.responses import FileResponse, Response, StreamingResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from plugins.webfiles import THEME, GzipText, UiFiles  # noqa: E402

TMP = Path(tempfile.mkdtemp())
(TMP / "ui").mkdir()
(TMP / "ui" / "index.html").write_text('<p>é</p><script src="/a.js" data-auto></script><script>var x=1</script>' + "x" * 2000, "utf-8")
(TMP / "ui" / "a.js").write_text("// one\n" * 500)
(TMP / "x.wav").write_bytes(b"RIFF" * 1000)
(TMP / "x.txt").write_text("regel\n" * 100_000)
app = FastAPI()
app.add_middleware(GzipText)


@app.get("/api/big")
def big():
    return {"items": ["same text"] * 5000}


@app.get("/api/small")
def small():
    return {"a": 1}


@app.get("/api/live")
def live():
    return StreamingResponse((f"line {i}\n" * 300 for i in range(3)), media_type="text/plain")


@app.get("/api/file/{name}")
def file(name: str, dl: int = 0):
    return FileResponse(TMP / name, filename=name if dl else None)


@app.get("/api/done")
def done():
    return Response(b"\x1f\x8b" + b"0" * 2000, media_type="text/plain", headers={"content-encoding": "x"})


app.mount("/", UiFiles(str(TMP / "ui")), name="ui")
c = TestClient(app)


def test_gzip():
    r = c.get("/api/big")
    plain = c.get("/api/big", headers={"accept-encoding": "identity"})
    assert r.headers["content-encoding"] == "gzip" and "Accept-Encoding" in r.headers["vary"]
    assert r.json() == plain.json() and "content-encoding" not in plain.headers
    assert int(r.headers["content-length"]) * 20 < int(plain.headers["content-length"])
    t = c.get("/api/file/x.txt")  # sent in several pieces
    assert t.headers["content-encoding"] == "gzip" and t.text == "regel\n" * 100_000 and t.headers["etag"].startswith("W/")
    for url in ("/api/small", "/api/live", "/api/file/x.wav", "/api/file/x.txt?dl=1"):
        r = c.get(url)
        assert r.status_code == 200 and "content-encoding" not in r.headers, url
    assert c.get("/api/live").text.count("line") == 900
    part = c.get("/api/file/x.txt", headers={"range": "bytes=0-1999"})
    assert part.status_code == 206 and "content-encoding" not in part.headers and len(part.content) == 2000
    head = c.head("/a.js")
    assert head.status_code == 200 and "content-encoding" not in head.headers
    print("OK   gzip for pages, scripts and JSON; not for small answers, streams, audio, downloads and parts")


def test_scripts():
    r = c.get("/")
    v = re.search(r'<script src="/a\.js\?v=(\w{12})" data-auto></script><script>var x=1</script>', r.text)
    assert v and r.headers["cache-control"] == "no-cache" and r.text.startswith("<p>é</p>"), r.text[:200]
    js = c.get(f"/a.js?v={v[1]}")
    assert js.text.startswith("// one") and "immutable" in js.headers["cache-control"]
    for url in ("/a.js", "/a.js?v=old"):
        assert c.get(url).headers["cache-control"] == "no-cache", url
    again = c.get("/", headers={"if-none-match": r.headers["etag"]})  # weak: this answer was compressed
    assert again.status_code == 304 and not again.content
    assert c.get("/a.js", headers={"if-none-match": js.headers["etag"].removeprefix("W/")}).status_code == 304
    (TMP / "ui" / "a.js").write_text("// two\n" * 501)
    r2 = c.get("/", headers={"if-none-match": r.headers["etag"]})
    assert r2.status_code == 200 and v[1] not in r2.text, "a changed script gets a new address"
    assert c.get("/nope.html").status_code == 404 and c.get("/index.html").text == r2.text
    print("OK   scripts kept with the version in their address, pages checked on every visit")


def test_no_source():
    (TMP / "ui" / "game.html").write_text('<script src="/i18n.js" data-auto></script><script src="/a.js"></script>')
    ready = [False]
    a = FastAPI()
    a.mount("/", UiFiles(str(TMP / "ui"), source_ready=lambda: ready[0]))
    t = TestClient(a)
    r = t.get("/game.html")
    assert re.fullmatch(r'<link rel="stylesheet" href="/theme\.css"><script src="/theme\.js\?v=\w{12}"></script>'
                        r'<script src="/i18n\.js\?v=\w{12}" data-auto data-no-source></script>'
                        r'<script src="/a\.js\?v=\w{12}"></script>', r.text), r.text
    ready[0] = True
    r2 = t.get("/game.html", headers={"if-none-match": r.headers["etag"]})
    assert r2.status_code == 200 and "data-no-source" not in r2.text, "set up: the page is sent again"
    print("OK   pages say that no game PC is set up yet")


def test_head():
    """A theme added by a reverse proxy goes in front of </head>: each page has one, right after what belongs in it."""
    for p in sorted((ROOT / "ui").glob("*.html")):
        head, *rest = re.split(r"</head>", re.sub(r"(?s)<(script|style|title)\b.*?</\1>", "", p.read_text("utf-8")))
        assert len(rest) == 1, f"{p.name}: {len(rest)} closing head tags"
        other = set(re.findall(r"<([a-z][\w-]*)", head.lower())) - {"html", "head", "meta", "link", "base"}
        assert not other, f"{p.name}: {other} before </head>"
    print("OK   every page closes its head")


def test_app():
    os.environ.update(MODLAB_DATA=str(TMP / "data"), MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1", MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    import app as modlab
    m = TestClient(modlab.app)
    for p in sorted((ROOT / "ui").glob("*.html")):
        r = m.get("/" + p.name)
        assert r.status_code == 200 and not re.search(r'<script[^>]*src="/[^"?]*\.js"', r.text), p.name
        assert re.sub(r"(\.js)\?v=\w{12}", r"\1", r.text.replace(THEME, "", 1).replace(" data-no-source>", ">")) == p.read_text("utf-8"), p.name
    r = m.get("/i18n-en.js")
    assert r.headers["content-encoding"] == "gzip" and r.num_bytes_downloaded * 2 < len(r.content)
    print("OK   every page of ModLab")

    import io
    import zipfile
    d = modlab.JOBS / "0123456789ab"
    (d / "out" / "mediapc" / "Audio").mkdir(parents=True)
    (d / "out" / "mediapc" / "Audio" / "x.zip").write_bytes(b"PK" * 5000)
    (d / "out" / "zipmanifest_snippet.txt").write_text("<Zip/>")
    modlab.C.newjob("0123456789ab", "p", "o", [])
    r = m.get("/api/jobs/0123456789ab/mediapc.zip")
    assert r.status_code == 200 and 'filename="modlab_0123456789ab_mediapc.zip"' in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert sorted(z.namelist()) == ["mediapc/Audio/x.zip", "zipmanifest_snippet.txt"] and z.testzip() is None
    assert not list(modlab.DATA.glob(".mediapc-*")), "temporary file removed"
    assert [j["id"] for j in m.get("/api/jobs").json()] == ["0123456789ab"]
    print("OK   mediapc.zip through a file, job list")


if __name__ == "__main__":
    test_gzip()
    test_scripts()
    test_no_source()
    test_head()
    test_app()
    print("all OK")
