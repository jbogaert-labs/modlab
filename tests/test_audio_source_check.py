"""Verkeerde bron of verkeerd toerental herkennen voor er een audiomod van gebouwd wordt.

    python tests/test_audio_source_check.py

- zoekresultaten: een titel met een andere generatie van hetzelfde model zakt en krijgt een badge
- build: waarschuwing als de opname veel lager stopt dan de bank van de auto
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["MODLAB_DATA"] = tempfile.mkdtemp(prefix="modlab_src_") + "/data"
sys.path[:0] = [str(ROOT / "vendor" / "fh6synth"), str(ROOT)]
from fastapi.testclient import TestClient  # noqa: E402

import app as modlab  # noqa: E402
from plugins.fh6audio import autoaudio as A  # noqa: E402
from plugins.fh6audio import workbench as W  # noqa: E402

V6 = "NEW! RS5 Limo (640hp) | 0-250 km/h acceleration"


def test_generation():
    ctx = A.car_context(["audi"], "Audi RS5 2011", year=2011)
    assert ctx["gens"] == {"B8"}
    for title in (V6, "Audi RS5 B9 exhaust", "Audi RS5 Sportback 2.9 V6 sound"):
        assert A.generation_conflict(title, ctx), title
    for title in ("Audi RS5 4.2 V8 acceleration", "Audi RS5 B8.5 onboard", "Audi RS5 sound", "Audi R8 V10"):
        assert A.generation_conflict(title, ctx) is None, title


def test_prescore():
    c = TestClient(modlab.app)
    res = [{"id": "aaaaaaaaaaa", "title": V6, "channel": "Automann-TV", "dur": 200},
           {"id": "bbbbbbbbbbb", "title": "Audi RS5 4.2 V8 0-250 km/h acceleration", "channel": "Automann-TV", "dur": 200}]
    body = {"results": res, "role": "Acc", "model": "Audi RS5"}
    wrong, right = c.post("/api/recsearch/prescore", json={**body, "vehicle": "AUD_RS5_11"}).json()["results"]
    kinds = lambda r: [b["kind"] if "kind" in b else b for b in r["badges"]]  # noqa: E731
    assert wrong["score"] < right["score"] - 30, (wrong, right)
    assert "B10" in str(kinds(wrong)) + str(wrong["badges"]) and "generatie" not in str(right["badges"])
    # zonder (bekende) auto verandert er niets
    for veh in ("", "VW_Onbekend_22", "geen code"):
        r = c.post("/api/recsearch/prescore", json={**body, "vehicle": veh})
        assert r.status_code == 200 and "generatie" not in str(r.json()), veh


def test_range():
    n = W.sweep_range_note("Exh", "Acc", {"rpm_start": 1498, "rpm_end": 2229}, 8250)
    assert n.startswith("WAARSCHUWING Exh Acc") and "2229" in n and "8250" in n
    assert W.sweep_range_note("Exh", "Acc", {"rpm_start": 1500, "rpm_end": 7600}, 8250) is None
    assert W.sweep_range_note("Exh", "Dec", {"rpm_start": 7000, "rpm_end": 1300}, 8250) is None
    low = {"rpm_start": 1000, "rpm_end": 3000, "extra": [{"rpm_start": 3000, "rpm_end": 7800}]}
    assert W.sweep_range_note("Exh", "Acc", low, 8250) is None


if __name__ == "__main__":
    test_generation()
    test_prescore()
    test_range()
    print("OK: verkeerde generatie en te laag toerental worden gemeld")
