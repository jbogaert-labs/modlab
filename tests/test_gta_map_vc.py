"""Test voor GTA Kaart, Vice City: plugins/gta_map_vc.py (Miami-satellietlook) en de haken in plugins/gta_map.py.

    python tests/test_gta_map_vc.py

Geen game, geen netwerk en geen gamebestanden: een zelfgetekende Vice City-achtige kaart (zee, vasteland met moeras,
baai met eilandjes, strandeiland, golfbaan), een zelfgemaakte drager-pak met ViceCity-paden en een
luchtfoto-bibliotheek met zelfgemaakte stukjes. De endpoints worden direct aangeroepen via een mini-router (geen
TestClient nodig). Of het er in de game zo uitziet, test dit niet."""
import asyncio
import io
import os
import sys
import tempfile
import types
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from plugins import gta_map as M  # noqa: E402
from plugins import gta_map_vc as VC  # noqa: E402
from plugins import satmap as S  # noqa: E402
from plugins import ue4pak  # noqa: E402
from plugins import ue4tex as X  # noqa: E402
from test_gta_map import cooked_texture, fake_library  # noqa: E402

VCUI = "Gameface/Content/ViceCity/UI/Radar/"
SEA, LIGHT_SEA = (78, 126, 168), (120, 200, 205)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("ok ", msg)


def vc_map(size=1024):
    """Getekende Vice City-achtige kaart. Coördinaten op een raster van 1024."""
    s = size / 1024
    P = lambda pts: [(x * s, y * s) for x, y in pts]  # noqa: E731
    img = Image.new("RGB", (size, size), SEA)
    d = ImageDraw.Draw(img)
    d.polygon(P([(0, 40), (520, 20), (560, 300), (500, 620), (540, 1000), (0, 1024)]), fill=(150, 148, 144))  # stad
    d.polygon(P([(0, 40), (150, 40), (170, 500), (120, 1024), (0, 1024)]), fill=(70, 105, 60))              # moeras
    d.rectangle(P([(260, 380), (380, 470)]), fill=(52, 110, 50))                                              # park
    d.polygon(P([(760, 60), (840, 50), (900, 960), (820, 980)]), fill=(160, 155, 150))                        # eiland
    d.polygon(P([(860, 52), (880, 52), (940, 960), (900, 962)]), fill=(214, 196, 150))                        # strand
    d.ellipse(P([(610, 380), (720, 520)]), fill=(120, 190, 60))                                               # golf
    d.ellipse(P([(640, 700), (700, 760)]), fill=(156, 152, 148))
    d.rectangle(P([(960, 300), (1024, 360)]), fill=LIGHT_SEA)                                                 # licht water
    for k in range(8):
        d.line(P([(180, 100 + 110 * k), (500, 100 + 110 * k)]), fill=(232, 232, 232), width=max(1, int(3 * s)))
    d.line(P([(530, 250), (780, 240)]), fill=(232, 232, 232), width=max(1, int(4 * s)))                     # brug
    return img


def region(a, x0, y0, x1, y1, size):
    f = a.shape[0] / size
    return a[int(y0 * f):int(y1 * f), int(x0 * f):int(x1 * f)].reshape(-1, a.shape[-1]).astype(np.float32)


def test_presets():
    check({"vice-satelliet", "vice-satelliet-foto"} <= set(M.PRESETS), "Vice City-stijlen staan bij gta_map.PRESETS")
    vc, sa = M.game_presets("vc"), M.game_presets("sa")
    check(list(vc)[:2] == ["vice-satelliet", "vice-satelliet-foto"] and "satelliet-foto" in vc,
          "Vice City: eigen stijlen eerst, de algemene erachter")
    check(not any(n.startswith("vice") for n in sa) and list(sa)[0] == "satelliet-foto",
          "San Andreas: geen Vice City-stijlen, volgorde ongewijzigd")
    o = M.style_opts({"preset": "vice-satelliet", "water": 5}, "vc")
    check(o["palette"] == "vc" and o["water"] == 1 and o["photo"] == 0, "style_opts: palette blijft, schuiven begrensd")
    check(M.style_opts({"preset": "vice-satelliet-foto"}, "vc")["photo"] > 0, "variant met luchtfoto-structuur")
    for name, p in VC.PRESETS.items():
        check(set(M.LIMITS) <= set(p), f"{name}: alle schuiven van de pagina hebben een waarde")


def test_classify():
    sw = {name: np.full((4, 4, 3), c, np.float32) / 255 for name, c in {
        "sea": SEA, "light_sea": LIGHT_SEA, "beach_white": (238, 236, 228), "sand": (214, 196, 150),
        "palms": (52, 110, 50), "golf": (120, 190, 60), "city": (150, 148, 144), "pastel": (230, 190, 200)}.items()}
    want = {"sea": "water", "light_sea": "water", "beach_white": "sand", "sand": "sand", "palms": "green",
            "golf": "lawn", "city": "town", "pastel": "town"}
    for name, cls in want.items():
        w = VC.classify(sw[name])
        best = max(w, key=lambda k: float(w[k].mean()))
        check(best == cls and abs(sum(float(x.mean()) for x in w.values()) - 1) < 1e-3, f"classify: {name} -> {cls}")
    # waarom een eigen look: satmap ziet wit strand als sneeuw, en de gewone stijl maakt licht turquoise water donker
    old = M.look(np.full((8, 8, 3), LIGHT_SEA, np.uint8), 0, 0, None, M.style_opts({"preset": "satelliet-kleur"}))
    check(float(S.classify(sw["beach_white"])["snow"].mean()) > 0.5 and old.mean() < 110,
          "de gewone satellietlook past niet: wit strand wordt sneeuw, licht turquoise water wordt donker")


def test_look():
    size = 1024
    src = np.asarray(vc_map(size))
    o = M.style_opts({"preset": "vice-satelliet"}, "vc")
    plain = M.style_opts({"preset": "satelliet-kleur"})
    check(VC.prepare(src, plain) is plain, "prepare: andere stijlen komen ongewijzigd terug")
    p1, p2 = VC.prepare(src, o), VC.prepare(src, o)
    check("_vc" in p1 and p1["_vc"] is p2["_vc"] and "_vc" not in o, "prepare: overzicht gecachet, stijl zelf ongewijzigd")
    ctx = p1["_vc"]
    check(ctx["W"] == size and float(ctx["to_land"].max()) > 100 and float(ctx["to_sea"].max()) > 100,
          "overzicht: afstand tot de kust in meters")
    out = M.look(src, 0, 0, None, p1, 1.0)
    check(out.shape == src.shape and np.array_equal(out, M.look(src, 0, 0, None, p1, 1.0)), "look: vaste uitkomst")
    near = region(out, 566, 290, 574, 310, size)         # water net naast de stad (kust bij x ~ 560)
    far = region(out, 630, 560, 670, 630, size)          # midden in de baai, ver van elke kust
    check(near[:, 1].mean() > far[:, 1].mean() + 25 and near[:, 1].mean() > near[:, 0].mean() + 60,
          f"water bij de kust licht turquoise (G {near[:, 1].mean():.0f} tegen {far[:, 1].mean():.0f} ver weg)")
    check(far[:, 2].mean() > far[:, 1].mean() > far[:, 0].mean(), "open zee blijft blauw")
    beach = region(out, 890, 300, 905, 600, size)
    check(beach.mean() > 200 and beach[:, 0].mean() > beach[:, 2].mean(), "strand: licht en warm")
    city = region(out, 200, 150, 480, 350, size)
    srcc = region(src, 200, 150, 480, 350, size)
    hues = S._hsv(city[None] / 255)[0][0]
    check(city.std(0).mean() > srcc.std(0).mean() + 15 and float(((hues > 300) | (hues < 30)).mean()) > 0.1,
          "stad: daken in verschillende (pastel)kleuren")
    golf = region(out, 640, 420, 690, 480, size)
    check(golf[:, 1].mean() > golf[:, 0].mean() + 30 and golf[:, 1].mean() > 120, "golfbaan: licht groen")
    plain_sea = src.copy()
    plain_sea[300:360, 960:] = SEA
    ref = M.look(plain_sea, 0, 0, None, VC.prepare(plain_sea, o), 1.0)
    light, dark = region(out, 975, 310, 1020, 350, size), region(ref, 975, 310, 1020, 350, size)
    check(light[:, 1].mean() > dark[:, 1].mean() + 8 and light.mean() > dark.mean() + 8,
          f"licht turquoise op de kaart wordt ondieper water (G {light[:, 1].mean():.0f} tegen {dark[:, 1].mean():.0f})")
    flat = M.look(src, 0, 0, None, {**p1, "water": 0.0}, 1.0)
    check(np.abs(region(flat, 960, 600, 1020, 700, size) - region(src, 960, 600, 1020, 700, size)).mean() < 12,
          "schuif 'water' op 0: de kleur van het water uit de kaart blijft")


def test_seamless():
    with tempfile.TemporaryDirectory() as d:
        lib = fake_library(Path(d))
        big = np.asarray(vc_map(1024).resize((M.TILE + 300, M.TILE + 200)))
        for name in ("vice-satelliet", "vice-satelliet-foto"):
            o = M.style_opts({"preset": name}, "vc")
            whole = M.render_all(big, lib, o, 1.0)
            ref = M.look(big, 0, 0, lib, VC.prepare(big, o), 1.0)
            d0 = np.abs(whole.astype(int) - ref.astype(int))
            check(d0.mean() < 1.0, f"{name}: in stukken = in één keer (gem. verschil {d0.mean():.2f})")
            a = whole.astype(int)
            seam = np.abs(a[:, M.TILE] - a[:, M.TILE - 1]).mean()
            near = np.mean([np.abs(a[:, x] - a[:, x - 1]).mean() for x in range(M.TILE - 40, M.TILE + 40) if x != M.TILE])
            check(seam < near * 1.6 + 1, f"{name}: geen naad tussen de stukken ({seam:.2f} tegen {near:.2f})")
        o = M.style_opts({"preset": "vice-satelliet-foto"}, "vc")
        a = M.look(big[:512, :512], 0, 0, lib, VC.prepare(big, o), 1.0).astype(int)
        b = M.look(big[:512, :512], 0, 0, None, VC.prepare(big, o), 1.0).astype(int)
        check(np.abs(a - b).mean() > 0.5, "luchtfoto-structuur komt erbij met de foto-variant")
    # overzicht 'hele kaart': verkleind beeld, zonder prepare, moet op de grote kaart lijken
    src = np.asarray(vc_map(2048))
    o = M.style_opts({"preset": "vice-satelliet"}, "vc")
    full = Image.fromarray(M.render_all(src, None, o, 1.0)).resize((256, 256), Image.BOX)
    small = Image.fromarray(src).resize((1024, 1024), Image.LANCZOS)
    ov = Image.fromarray(M.look(np.asarray(small), 0, 0, None, M.overview_opts(o), 1.0, zoom=2.0)).resize((256, 256), Image.BOX)
    diff = np.abs(np.asarray(full).astype(int) - np.asarray(ov).astype(int)).mean()
    check(diff < 12, f"overzicht lijkt op de volledige kaart (gem. verschil {diff:.1f})")


def test_scale_and_detection():
    check(VC.gsi_scale(4096, 4096) == 1.0 and VC.gsi_scale(2048, 2048) == 2.0 and VC.gsi_scale(8192, 8192) == 0.5,
          "schaal: Vice City is ~4 km breed, luchtfoto-pixels per kaartpixel volgen de texturegrootte")
    check(M.ROOT_RE.match("gameface/content/vicecity/UI/x.uasset") and M.CONTENT["ViceCity"] == "vc",
          "pakpaden onder Gameface/Content/ViceCity horen bij vc (hoofdletters maken niet uit)")
    E = types.SimpleNamespace
    ents = [E(path=VCUI + "SM_Radar_VC_Land.uexp", usize=5000, method=""),
            E(path=VCUI + "SM_Radar_VC_Land.uasset", usize=100, method=""),
            E(path="Gameface/Content/ViceCity/UI/Frontend/PauseMap_VC.uasset", usize=50, method="Oodle"),
            E(path="Gameface/Content/ViceCity/UI/Frontend/T_Bitmap.uasset", usize=50, method=""),
            E(path="Gameface/Content/ViceCity/Maps/ViceCity.umap", usize=900, method="")]
    sc = M.scan_index(ents)
    check(sc["count"] == 2 and sc["kinds"] == {"model": 1, "anders": 1}, "scan: radar en pauzekaart van Vice City gevonden")


class Router:
    """Genoeg van FastAPI om register() te draaien en de functies direct aan te roepen."""

    def __init__(self):
        self.routes = {}

    def get(self, p, **k):
        return lambda f: self.routes.setdefault(("GET", p), f)

    def post(self, p, **k):
        return lambda f: self.routes.setdefault(("POST", p), f)

    def delete(self, p, **k):
        return lambda f: self.routes.setdefault(("DELETE", p), f)


class Upload:
    def __init__(self, name, data):
        self.filename, self._b = name, io.BytesIO(data)

    async def read(self, n=-1):
        return self._b.read(n)


def call(f, *a, **k):
    try:
        r = f(*a, **k)
        return asyncio.run(r) if asyncio.iscoroutine(r) else r
    except Exception as e:
        if hasattr(e, "status_code"):
            return {"status": e.status_code, "detail": e.detail}
        raise


def test_api():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtamap_vc_"))
    app = Router()
    M.register(app, types.SimpleNamespace(DATA=tmp / "data"))
    R = lambda m, p: app.routes[(m, "/api/gta/map/{k}" + p)]  # noqa: E731
    st = call(R("GET", "/status"), "vc")
    check(list(st["presets"])[0] == "vice-satelliet" and st["error"], "status vc: Vice City-stijl eerst (zonder game: foutmelding, geen crash)")
    check(not any(n.startswith("vice") for n in call(R("GET", "/status"), "sa")["presets"]), "status sa: geen Vice City-stijlen")

    tex, ubulk = cooked_texture(vc_map(256), "PF_B8G8R8A8")
    icon, _ = cooked_texture(Image.new("RGBA", (32, 32), (255, 0, 0, 255)), "PF_B8G8R8A8", mips=False)
    pak = ue4pak.write_pak({
        VCUI + "SM_RadarMap_VC.uasset": b"mesh" * 30, VCUI + "SM_RadarMap_VC.uexp": os.urandom(3000) + X.TAG,
        VCUI + "T_RadarMap_VC.uasset": bytes(713), VCUI + "T_RadarMap_VC.uexp": tex, VCUI + "T_RadarMap_VC.ubulk": ubulk,
        VCUI + "T_RadarIcon.uasset": bytes(713), VCUI + "T_RadarIcon.uexp": icon})
    r = call(R("POST", "/carrier"), "sa", Upload("vc-map_P.pak", pak))
    check(r.get("status") == 400 and "Vice City" in r["detail"], "Vice City-drager geweigerd voor San Andreas")
    c = call(R("POST", "/carrier"), "vc", Upload("vc-map_P.pak", pak))
    check(c["games"] == ["vc"] and c["selected"].endswith("T_RadarMap_VC.uexp") and len(c["textures"]) == 2,
          "drager voor vc: game herkend, grootste texture als kaart gekozen")

    style = '{"preset":"vice-satelliet"}'
    for view in ("all", "0.7,0.5"):
        r = call(R("GET", "/preview.png"), "vc", view=view, style=style, image="", max=768)
        img = np.asarray(Image.open(io.BytesIO(r.body)).convert("RGB"))
        check(r.media_type == "image/png" and img.shape[0] > 0, f"voorbeeld {view} met Vice City-stijl")
    sea = img[img[..., 2] > img[..., 0] + 40]
    check(len(sea) and sea[:, 1].mean() > sea[:, 0].mean() + 50, "voorbeeld: water is turquoise/blauw")

    r = call(R("POST", "/stage"), "vc", {"preset": "vice-satelliet"})
    check(r.get("started"), "klaarzetten gestart")
    import time
    job = app.routes[("GET", "/api/gta/map/job")]
    for _ in range(600):
        j = job()
        if not j.get("running"):
            break
        time.sleep(0.05)
    check(j.get("state") == "klaar", f"klaargezet ({j.get('error')})")
    st = call(R("GET", "/status"), "vc")
    check(st["staged"]["style"]["preset"] == "vice-satelliet" and "_vc" not in st["staged"]["style"],
          "klaargezette stijl bewaard zonder het overzicht")
    r = call(R("GET", "/staged.png"), "vc", max=256)
    out = np.asarray(Image.open(io.BytesIO(r.body)).convert("RGB"))
    check(out.shape[:2] == (256, 256) and not np.array_equal(out, np.asarray(vc_map(256))),
          "klaargezette texture is de nieuwe kaart, zelfde maat")


if __name__ == "__main__":
    test_presets()
    test_classify()
    test_look()
    test_seamless()
    test_scale_and_detection()
    test_api()
    print("ALLES OK")
