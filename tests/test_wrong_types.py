"""A value of the wrong type in a JSON request gives a readable 400, never a 500 with a stack trace."""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="modlab_types_"))
for d in ("media/Audio", "media/Cars", "media/UI/Textures", "mediapc"):
    (TMP / "game" / d).mkdir(parents=True)
(TMP / "game/forzahorizon6.exe").write_bytes(b"MZ")
os.environ.update(MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1", MODLAB_INSTANCE_LOCK="off", MODLAB_TELEMETRY_PORT="0",
                  MODLAB_DATA=str(TMP / "data"), MODLAB_GAME_REF=str(TMP / "game"),
                  MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
os.chdir(ROOT)

from fastapi.testclient import TestClient  # noqa: E402

import app as modlab  # noqa: E402

SRC = "media/Cars/TST.zip"
CASES = [
    ("ai/config", {"window": "abc"}), ("ai/config", {"plugins": [1]}),
    ("audio-library/compare", {"group": [None]}),
    ("automod/build", {"name": 5}),
    ("backupall/plan", {"sections": [[1]]}), ("backupall/start", {"sections": 5}),
    ("banks", {"source": "abc"}),
    ("branding/keys", {"clear": 5}),
    ("branding/splash/stage", {"key": []}), ("branding/splash/unstage", {"key": []}),
    ("branding/splash/install", {"keys": [[1]]}), ("branding/splash/uninstall", {"keys": 5}),
    ("branding/texture/stage", {"src": 5}), ("branding/texture/unstage", {"src": [1]}),
    ("branding/video/stage", {"names": 5}), ("branding/video/unstage", {"names": 5}),
    ("branding/video/install", {"names": 5}), ("branding/video/uninstall", {"names": 5}),
    ("fh6/menu/config", {"key": []}),
    ("game/slow-climb-fix", {"vehicles": ["x"]}),
    ("gta/handling/sa/edits", {"factor": "abc"}), ("gta/handling/sa/edits", {"preset": [1]}),
    ("gta/handling/sa/edits", {"global": "abc"}), ("gta/handling/sa/edits", {"cars": {"a": 1}}),
    ("gta/hdtex/tex/forget", {"game": []}), ("gta/hdtex/tex/upscale", {"game": "sa", "path": 5}),
    ("gta/hdtex/vehicles/make", {"game": []}),
    ("gta/relief/sa/make", {"relief": []}), ("gta/relief/sa/toggle", {"enabled": "x"}),
    ("handling/pack/browse", {"path": 5}),
    ("hud/buttons/stage", {"items": [None]}), ("hud/tint/stage", {"items": ["x"]}),
    ("hud/install", {"items": ["x"]}), ("hud/uninstall", {"items": [1]}), ("hud/unstage", {"items": 5}),
    ("map/stage", {"seasons": 5}), ("map/install", {"seasons": [[1]]}), ("map/uninstall", {"seasons": 5}),
    ("parts/wheels/unswap", {"target": 5}),
    ("quickstart/undo", {"names": 5}),
    ("reshade/game/config", {"dir": 5}), ("reshade/generate", {"active": "abc"}), ("reshade/generate", {"active": [{}]}),
    ("reshade/ini", {"path": 5}), ("reshade/mkdir", {"path": [1]}), ("reshade/mkdir", {"path": "\0"}),
    ("reshade/parseini", {"text": 5}), ("reshade/parseini", {"text": "abc"}),
    ("settings/plan/preview", {"plan": ["x"]}), ("settings/plan/apply", {"plan": [None]}),
    ("sounds/assign", {"levels": 5}), ("sounds/assign", {"types": [[1]]}), ("sounds/reset", {"codes": 5}),
    ("source/browse", {"path": 5}),
    ("textures/stage", {"src": 5}), ("textures/stage", {"src": SRC, "path": 5}), ("textures/unstage", {"src": SRC, "paths": 5}),
    ("textures/install", {"src": [1]}), ("textures/uninstall", {"src": SRC, "paths": 5}), ("textures/batch", {"src": 5}),
    ("tirefx/apply", {"manual": "abc"}),
    ("workbench/build", {"name": 5}), ("workbench/compare", {"banks": 5}),
    ("workbench/validate", {"bank_id": 5}), ("workbench/validate", {"channel": 5}),
    ("fxvalues/recipe", {"name": "\ud800x"}), ("quickstart/blank", {"upload": "\ud800x"}),
]


def test_wrong_types():
    c = TestClient(modlab.app, raise_server_exceptions=False)
    wrong = []
    for path, body in CASES:
        r = c.request("PUT" if path == "ai/config" else "POST", "/api/" + path, content=json.dumps(body),
                      headers={"content-type": "application/json"})
        if r.status_code != 400 or not r.json().get("detail"):
            wrong.append((path, body, r.status_code, r.text[:120]))
    assert not wrong, "\n".join(map(str, wrong))
    assert c.get("/api/reshade/files", params={"path": "\0"}).status_code == 400


if __name__ == "__main__":
    test_wrong_types()
    print("ok", len(CASES), "requests")
