"""satmap (game-onafhankelijke satellietlook): herkenning, naadloze textuur, bibliotheek met nagebootste bron.

    python tests/test_satmap.py
"""
import io
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plugins import satmap as S  # noqa: E402


def fake_fetch(z, x, y):
    """Nep-luchtfoto: groen 'bos' met korrel, deterministisch per tegel (geen netwerk in de tests)."""
    r = np.random.default_rng((x, y))
    base = np.array([60, 110, 50]) if (x + y) % 2 else np.array([120, 130, 100])
    a = (base + r.normal(0, 10, (256, 256, 3))).clip(0, 255).astype(np.uint8)
    b = io.BytesIO()
    Image.fromarray(a).save(b, "JPEG")
    return b.getvalue()


def main():
    # herkenning
    px = np.array([[[0.19, 0.29, 0.29], [0.20, 0.40, 0.15], [0.75, 0.80, 0.30], [0.80, 0.80, 0.80], [0.95, 0.95, 0.97]]],
                  np.float32)
    w = S.classify(px)
    assert w["water"][0, 0] > 0.6, "grauwe zee is water"
    assert w["forest"][0, 1] > 0.6, "donkergroen is bos"
    assert w["field"][0, 2] > 0.5, "geelgroen is veld"
    assert w["town"][0, 3] > 0.5, "lichtgrijs is stad"
    assert w["snow"][0, 4] > 0.5, "wit is sneeuw"
    assert np.allclose(sum(w.values()), 1, atol=1e-4)
    print("OK   herkenning (water, bos, veld, stad, sneeuw)")
    # bibliotheek
    with tempfile.TemporaryDirectory() as d:
        spots = {c: [(35.0, 139.0)] for c in S.CLASSES}
        lib = S.Library(Path(d), fetch=fake_fetch, spots=spots)
        try:
            lib.ensure()
        except RuntimeError as e:
            assert "geen bruikbare" in str(e)
        assert (Path(d) / "forest.npz").is_file(), "bosstukjes gevonden"
        print("OK   bibliotheek: alleen stukjes die bij de klasse passen")
        # naadloos: twee buurtegels vormen samen hetzelfde beeld als één grote tegel
        lib.p = {c: np.load(Path(d) / "forest.npz")["p"].astype(np.float32) / 255 for c in S.CLASSES}
        green = np.zeros((64, 128, 3), np.uint8) + np.array([50, 100, 45], np.uint8)
        whole = S.render(green, 0, 0, lib)
        left, right = S.render(green[:, :64], 0, 0, lib), S.render(green[:, 64:], 64, 0, lib)
        diff = np.abs(np.concatenate([left, right], 1).astype(int) - whole.astype(int))
        assert diff[:, 8:-8].mean() < 6, f"tegels sluiten aan (gem. verschil {diff.mean():.1f})"
        assert whole.std() > 1.0, "er zit echte structuur in"
        print("OK   textuur naadloos over tegelgrenzen, met structuur")
    print("alle satmap-tests geslaagd")


if __name__ == "__main__":
    main()
