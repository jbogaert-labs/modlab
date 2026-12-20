"""Test voor GTA Kaart, GTA III: de Liberty City-look (plugins/gta_map_gta3.py) en de haak in plugins/gta_map.py.

    python tests/test_gta_map_gta3.py

Geen game, geen netwerk en geen gamebestanden: een zelfgetekende mini-kaart van Liberty City (drie eilanden, wegen,
park, haven, luchthaven, donker water), een zelfgemaakte kaart-pak als drager met GTA3-paden en een nagemaakte
luchtfoto-bibliotheek. plugins/gta_map.py importeert fastapi; zonder fastapi slaat de test dat deel over (of draai hem
met een nep-fastapi op PYTHONPATH)."""
import io
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_map_gta3 as L  # noqa: E402
from plugins import satmap as S  # noqa: E402
from plugins import ue4pak  # noqa: E402

try:
    from plugins import gta_map as M  # noqa: E402
except ModuleNotFoundError as e:       # geen fastapi
    M = None
    print("let op: plugins/gta_map.py niet te laden (" + str(e) + "): haak-tests overgeslagen")

GTA3_UI = "Gameface/Content/GTA3/UI/Radar/"
COL = {"water": (24, 38, 62), "black": (8, 9, 11), "land": (140, 140, 146), "road": (200, 200, 204),
       "park": (80, 130, 70), "dock": (130, 104, 80), "runway": (214, 214, 216), "beach": (200, 180, 120)}


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("ok ", msg)


def drawn_lc(size=512, water="water"):
    """Mini Liberty City zoals een getekende kaart: Shoreside Vale (west, luchthaven in het zuiden), Staunton Island
    (midden, Belleville Park) en Portland (oost, haven), wegen en twee bruggen over donker water."""
    s = size / 512
    img = Image.new("RGB", (size, size), COL[water])
    d = ImageDraw.Draw(img)
    P = lambda pts: [(x * s, y * s) for x, y in pts]          # noqa: E731
    d.polygon(P([(20, 60), (170, 40), (185, 300), (150, 470), (30, 480)]), fill=COL["land"])     # Shoreside Vale
    d.polygon(P([(215, 120), (330, 110), (340, 420), (225, 440)]), fill=COL["land"])            # Staunton Island
    d.polygon(P([(370, 90), (495, 80), (500, 330), (380, 350)]), fill=COL["land"])              # Portland
    d.rectangle(P([(40, 360), (150, 440)]), fill=COL["runway"])                                 # luchthaven
    d.rectangle(P([(250, 220), (300, 300)]), fill=COL["park"])                                  # Belleville Park
    d.rectangle(P([(440, 200), (498, 320)]), fill=COL["dock"])                                  # haven Portland
    d.polygon(P([(375, 330), (420, 326), (420, 346), (380, 350)]), fill=COL["beach"])
    for x in range(230, 330, 22):                                                               # stratenraster
        d.line(P([(x, 120), (x, 430)]), fill=COL["road"], width=max(1, int(2 * s)))
    for y in range(130, 430, 30):
        d.line(P([(222, y), (335, y)]), fill=COL["road"], width=max(1, int(2 * s)))
    for y in range(100, 340, 34):
        d.line(P([(372, y), (496, y)]), fill=COL["road"], width=max(1, int(2 * s)))
    d.line(P([(60, 80), (120, 330)]), fill=COL["road"], width=max(1, int(2 * s)))
    d.line(P([(180, 200), (220, 200)]), fill=COL["road"], width=max(1, int(3 * s)))             # brug
    d.line(P([(335, 160), (375, 160)]), fill=COL["road"], width=max(1, int(3 * s)))             # brug
    # heuvels in Shoreside Vale: zachte schaduw zoals een kaart met reliëf
    a = np.asarray(img).astype(np.float32)
    yy, xx = np.mgrid[0:size, 0:size] / s
    hill = np.exp(-(((xx - 90) / 40) ** 2 + ((yy - 140) / 50) ** 2)) * np.sin(xx / 6) * 18
    land = (np.abs(a - COL["land"]).sum(-1) < 3)[..., None]
    a = np.where(land, a + hill[..., None], a)
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def region(size, box):
    s = size / 512
    x0, y0, x1, y1 = box
    return slice(int(y0 * s), int(y1 * s)), slice(int(x0 * s), int(x1 * s))


# (x0, y0, x1, y1) in de 512-coördinaten van drawn_lc, binnen de vlakken (weg van randen en wegen)
SEA, CITY, PARK, DOCK, RUNWAY = (190, 10, 210, 100), (300, 135, 318, 155), (258, 230, 292, 290), \
    (450, 210, 490, 310), (55, 370, 135, 430)


def fake_library(folder):
    folder.mkdir(parents=True, exist_ok=True)
    r = np.random.default_rng(5)
    for cls in S.CLASSES:
        p = r.normal(110, 28, (6, S.PATCH, S.PATCH, 3)).clip(0, 255).astype(np.uint8)
        np.savez_compressed(folder / f"{cls}.npz", p=p)
    lib = S.Library(folder)
    lib.load()
    return lib


def opts(name="liberty-city", **kw):
    o = {**L.PRESETS[name], "preset": name, "engine": "gta3", "side": 2048}
    o.update(kw)
    return o


def test_classify():
    a = np.asarray(drawn_lc(512)).astype(np.float32) / 255
    w = L.classify(a)
    check(abs(sum(w.values()) - 1).max() < 1e-3, "gewichten tellen op tot 1")
    want = {"water": SEA, "town": CITY, "park": PARK, "industry": DOCK, "paved": RUNWAY}
    for cls, box in want.items():
        check(float(w[cls][region(512, box)].mean()) > 0.8, f"herkenning: {cls}")
    # klassieke radarkleuren: zwart water is water, een dunne zwarte weg op land niet
    b = drawn_lc(512, water="black")
    ImageDraw.Draw(b).line([(300, 135), (300, 160)], fill=(8, 9, 11), width=2)
    wb = L.classify(np.asarray(b).astype(np.float32) / 255)
    check(float(wb["water"][region(512, SEA)].mean()) > 0.8, "zwart water (klassieke radar) is water")
    check(float(wb["water"][137:158, 299:302].mean()) < 0.35, "een dunne zwarte weg in de stad is geen water")
    # de gewone satmap-herkenning ziet donkergrijze stad als bos: daarom een eigen look voor GTA III
    dark_city = np.full((8, 8, 3), 0.33, np.float32)
    check(float(S.classify(dark_city)["forest"].mean()) > 0.5 and float(L.classify(dark_city)["town"].mean()) > 0.9,
          "donkergrijze stad: satmap zegt bos, Liberty City-look zegt stad")
    cool_land = np.tile(np.array([0.45, 0.47, 0.52], np.float32), (8, 8, 1))
    check(float(L.classify(cool_land)["water"].mean()) < 0.2, "koel blauwgrijs land is geen water")


def test_look():
    src = np.asarray(drawn_lc(512))
    with tempfile.TemporaryDirectory() as d:
        lib = fake_library(Path(d))
        out = L.look(src, 0, 0, lib, opts(), 2.0)
    col = L.look(src, 0, 0, None, opts("liberty-city-kleur"), 2.0)
    check(out.shape == src.shape and out.dtype == np.uint8, "look geeft hetzelfde formaat terug")
    sea, city, park, run = (out[region(512, b)].astype(np.float32) for b in (SEA, CITY, PARK, RUNWAY))
    check(sea.mean() < 45 and sea[..., 2].mean() > sea[..., 0].mean() + 5, "water: donker grijsblauw")
    cm = city.reshape(-1, 3).mean(0)
    check(70 < cm.mean() < 140 and cm.max() - cm.min() < 15, f"stad: grijs (gem. {cm.round()})")
    check(city.std() > 8, f"stad: daken met structuur (spreiding {city.std():.1f})")
    pm = park.reshape(-1, 3).mean(0)
    check(pm[1] > pm[0] + 5 and pm[1] > pm[2] + 5 and pm.mean() < 100, "park: gedempt donker groen")
    check(run.mean() > city.mean() and run.std() < city.std(), "luchthaven: lichter en vlakker dan de stad")
    check(not np.array_equal(out, col) and col[region(512, CITY)].std() > 4, "kleurstijl zonder luchtfoto's werkt ook")
    # wegen worden asfalt (donkerder dan de lichtgrijze weg op de kaart)
    check(out[140:150, 230 + 0:232].mean() < src[140:150, 230:232].mean() - 40, "wegen worden donker asfalt")
    same = L.look(src, 0, 0, None, opts(grade=0.0, saturation=1.0, contrast=1.0, brightness=1.0))
    check(np.array_equal(same, src), "grade 0 en neutrale schuiven: pixels ongemoeid")
    # schaal: zelfde kaart als texture van 8192 px heeft fijnere daken per pixel dan van 1024 px
    big = L.look(src, 0, 0, None, opts("liberty-city-kleur", side=1024))
    small = L.look(src, 0, 0, None, opts("liberty-city-kleur", side=16384))
    cb, cs = big[region(512, CITY)].astype(float), small[region(512, CITY)].astype(float)
    check(cs.std() < cb.std(), "heel kleine pixels in meters: textuur middelt uit (geen ruis), grote: daken zichtbaar")
    # overzicht (verkleind, zoom): alleen gemiddelde kleuren, geen ruis
    ov = L.look(src[::4, ::4].copy(), 0, 0, None, opts("liberty-city-kleur", side=8192), 1.0, zoom=4.0)
    check(ov.shape == (128, 128, 3), "overzicht met zoom werkt")


def test_seamless():
    """Twee stukken naast elkaar op hun globale positie = één groot stuk (zoals gta_map.render_all, met rand)."""
    src = np.asarray(drawn_lc(1024))
    o = opts("liberty-city-kleur", side=1024)
    whole = L.look(src, 0, 0, None, o)
    pad, cut = 32, 512
    left = L.look(np.ascontiguousarray(src[:, :cut + pad]), 0, 0, None, o)[:, :cut]
    right = L.look(np.ascontiguousarray(src[:, cut - pad:]), cut - pad, 0, None, o)[:, pad:]
    joined = np.concatenate([left, right], 1).astype(int)
    diff = np.abs(joined - whole.astype(int))
    check(diff.mean() < 1.0 and diff[:, cut - 2:cut + 2].mean() < 3.0, f"naadloos (gem. verschil {diff.mean():.2f})")


def carrier_pak():
    """Mini kaart-pak voor GTA III: model, materiaal en een gecookte kaart-texture onder Gameface/Content/GTA3."""
    from tests.test_gta_map import cooked_texture, UASSET_SIZE
    from plugins import ue4tex as X
    uexp, ubulk = cooked_texture(drawn_lc(256), "PF_B8G8R8A8")  # zonder etcpak te maken
    files = {GTA3_UI + "SM_Radar_LC.uasset": b"mesh" * 40, GTA3_UI + "SM_Radar_LC.uexp": os.urandom(600) + X.TAG,
             GTA3_UI + "MI_RadarRender_LC.uasset": b"mat" * 30, GTA3_UI + "MI_RadarRender_LC.uexp": os.urandom(300) + X.TAG,
             GTA3_UI + "T_Radar_LC.uasset": bytes(UASSET_SIZE), GTA3_UI + "T_Radar_LC.uexp": uexp}
    if ubulk:
        files[GTA3_UI + "T_Radar_LC.ubulk"] = ubulk
    return files


def test_hook():
    if M is None:
        return
    ps = M.presets("gta3")
    check(list(ps)[:2] == ["liberty-city", "liberty-city-kleur"] and "satelliet-foto" in ps,
          "GTA III: eigen stijlen eerst, de gewone blijven kiesbaar")
    common = [n for n, p in M.PRESETS.items() if not p.get("for_game")]
    check(not any(n.startswith("liberty") for n in M.presets("vc")) and list(M.presets("sa")) == common,
          "Vice City en San Andreas: geen GTA III-stijlen, San Andreas alleen de gewone")
    o = M.style_opts({}, "gta3", 2048)
    check(o["preset"] == "liberty-city" and o["engine"] == "gta3" and o["side"] == 2048,
          "GTA III zonder keuze: Liberty City-stijl, met schaal")
    check(M.style_opts({})["preset"] == "satelliet-foto" and "engine" not in M.style_opts({"preset": "satelliet-foto"}, "gta3"),
          "gewone stijl bij GTA III: gewone look")
    for k in ("vc", "sa", None):
        try:
            M.style_opts({"preset": "liberty-city"}, k)
            raise AssertionError("Liberty City-stijl buiten GTA III")
        except Exception as e:
            assert getattr(e, "status_code", 0) == 400, e
    print("ok  Liberty City-stijl wordt buiten GTA III geweigerd")
    check(M.style_opts({"preset": "liberty-city", "photo": 9}, "gta3")["photo"] == 2, "schuiven begrensd")
    src = np.asarray(drawn_lc(512))
    o = M.style_opts({"preset": "liberty-city-kleur"}, "gta3", 512)
    check(np.array_equal(M.look(src, 0, 0, None, o), L.look(src, 0, 0, None, o)), "gta_map.look geeft door aan de GTA III-look")
    ov = M.overview_opts(M.style_opts({"preset": "liberty-city"}, "gta3", 4096))
    check(ov["photo"] == 0 and ov["engine"] == "gta3" and M.look(src, 0, 0, None, ov, 1.0, 8.0).shape == src.shape,
          "overzicht: zonder luchtfoto's, wel de GTA III-look")
    # render_all in stukken (naadloos) met de GTA III-look
    big = np.asarray(drawn_lc(512).resize((M.TILE + 200, M.TILE + 100)))
    o = M.style_opts({"preset": "liberty-city-kleur"}, "gta3", max(big.shape[:2]))
    whole = M.render_all(big, None, o, 1.0)
    ref = M.look(big, 0, 0, None, o, 1.0)
    d = np.abs(whole.astype(int) - ref.astype(int))
    check(d.mean() < 1.0, f"render_all in stukken = in één keer (gem. verschil {d.mean():.2f})")
    # drager met GTA3-paden
    pak = ue4pak.write_pak(carrier_pak())
    info = M.read_carrier(io.BytesIO(pak), len(pak))
    check(info["usable"] and info["games"] == ["gta3"], "drager met Gameface/Content/GTA3: herkend als GTA III")
    check(M.pick_texture(info["textures"]).endswith("T_Radar_LC.uexp"), "kaart-texture in de drager gekozen")
    tx = [{"path": "X/T_HDRadar_BC.uexp", "width": 4096, "height": 4136, "writable": True},
          {"path": "X/T_HDRadar_N.uexp", "width": 8192, "height": 8139, "writable": True}]
    check(M.pick_texture(tx) == "X/T_HDRadar_BC.uexp" and M.is_normal_map(tx[1]),
          "een (grotere) normal map wordt niet als kaart gekozen")
    ents = list(ue4pak.Pak(io.BytesIO(pak), len(pak)).entries.values())
    extra = [type("E", (), {"path": p, "usize": 10, "method": ""})() for p in (
        "Gameface/Content/GTA3/Maps/LibertyCity.umap", "Gameface/Content/GTA3/UI/Menus/PauseMap/WBP_PauseMap.uasset",
        "Gameface/Content/GTA3/UI/Menus/T_Bitmapfont.uasset")]
    sc = M.scan_index(ents + extra)
    paths = {x["path"].rsplit("/", 1)[-1] for x in sc["items"]}
    check({"SM_Radar_LC", "MI_RadarRender_LC", "T_Radar_LC", "WBP_PauseMap"} <= paths
          and "LibertyCity" not in paths and "T_Bitmapfont" not in paths,
          "scan: radar en pauzekaart van GTA III gevonden, level en 'Bitmap' niet")


def save_examples(out):
    """Voorbeeldbeelden om de look te beoordelen (niet nodig voor de test)."""
    out.mkdir(parents=True, exist_ok=True)
    src = drawn_lc(1024)
    src.save(out / "drawn.png")
    a = np.asarray(src)
    with tempfile.TemporaryDirectory() as d:
        lib = fake_library(Path(d))
        Image.fromarray(L.look(a, 0, 0, lib, opts(side=2048), 2.0)).save(out / "liberty-city.png")
    Image.fromarray(L.look(a, 0, 0, None, opts("liberty-city-kleur", side=2048))).save(out / "liberty-city-kleur.png")
    crop = np.asarray(drawn_lc(4096))[700:1724, 900:1924].copy()
    Image.fromarray(L.look(crop, 900, 700, None, opts("liberty-city-kleur", side=4096))).save(out / "crop-4096.png")
    Image.fromarray(crop).save(out / "crop-4096-drawn.png")


if __name__ == "__main__":
    test_classify()
    test_look()
    test_seamless()
    test_hook()
    if os.environ.get("GTA3_OUT"):
        save_examples(Path(os.environ["GTA3_OUT"]))
    print("ALLES OK" if M is not None else "ALLES OK (zonder de haak-tests: fastapi ontbreekt)")
