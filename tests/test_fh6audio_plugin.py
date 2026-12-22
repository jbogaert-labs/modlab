"""Opbouw FH6 Audio: python tests/test_fh6audio_plugin.py

  * audiocore/ is spelonafhankelijk: geen import van plugins, fh6synth-modules of FH6-bestandsformaten;
  * oude namen (plugins.fh6_audio, plugins.audio_workbench, ..., plugins.fh6_fsb5, vendor/fh6synth/rpmtrack, ...)
    geven hetzelfde module-object als de nieuwe plek;
  * app.py laadt FH6 Audio als één plugin; de onderdelen houden hun ID (jobs, /api/run) en hun API-paden;
  * /api/fh6audio/menu: elke pagina bestaat en laadt ui/fh6-audio-menu.js; de FH6-hub heeft één FH6 Audio-kaart.
"""
import ast
import importlib
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
fails = []


def check(cond, name, extra=""):
    print(("OK   " if cond else "FOUT ") + name + (f"  ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ------------------------------------------------------------------ core
core = ROOT / "audiocore"
FH6 = {"core", "ingame", "sim", "channels", "carindex", "ziputil", "zipmanifest", "refcompare", "spectacle_xml",
       "buildsrc", "fh6synth", "_audiocore", "plugins"}
bad = []
for f in sorted(core.glob("*.py")):
    for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
        bad += [f"{f.name}: {m}" for m in mods if m.split(".")[0] in FH6]
check(not bad, "audiocore importeert niets van FH6 of de plugins", "; ".join(bad))
check((core / "README.md").is_file(), "audiocore/README.md")

from plugins import audio_core as AC  # noqa: E402
for m in AC.MODULES:
    check(hasattr(AC, m) and (core / f"{m}.py").is_file(), f"audio_core.{m}")

# ------------------------------------------------------------------ oude namen
OLD = {"fh6_audio": "workshop", "audio_workbench": "workbench", "fh6_autoaudio": "autoaudio",
       "fh6_audiosim": "audiosim", "fh6_recsearch": "recsearch", "fh6_sounds": "sounds", "fh6_fxsounds": "fxsounds",
       "fh6_radio": "radio", "ai_audio": "ai_audio"}
for old, new in OLD.items():
    a = importlib.import_module(f"plugins.{old}")
    b = importlib.import_module(f"plugins.fh6audio.{new}")
    check(a is b, f"plugins.{old} -> plugins.fh6audio.{new}")
from plugins import fh6_fsb5, fh6_fmodbank  # noqa: E402
check(fh6_fsb5 is AC.fmod_fsb5 and fh6_fmodbank is AC.fmod_bank and fh6_fmodbank.F is fh6_fsb5, "FMOD-modules: oude namen")
sys.path.insert(0, str(ROOT / "vendor" / "fh6synth"))
import rpmtrack, resynth, ingame, granular  # noqa: E402,E401
check(rpmtrack is AC.rpmtrack and resynth is AC.resynth, "fh6synth/rpmtrack en resynth = audiocore (één module-object)")
check(ingame.rebuild_sweep is granular.rebuild_sweep and ingame.IngameError is granular.GranularError,
      "ingame gebruikt audiocore/granular")
from plugins.fh6audio import recsearch, radio  # noqa: E402
check(recsearch.KNOWN_FILE.is_file(), "recsearch: lijst bekende video's gevonden")
check(radio.BUNDLED_DIR.is_dir(), "radio: meegeleverde pakketten gevonden")

# ------------------------------------------------------------------ app
os.environ.update(MODLAB_DATA=tempfile.mkdtemp(), MODLAB_TELEMETRY_PORT="0")
import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
src = (ROOT / "app.py").read_text()
check(not re.search(r"from plugins import[^\n]*\b(fh6_audio|audio_workbench|fh6_autoaudio|fh6_audiosim|fh6_recsearch|"
                    r"fh6_sounds|fh6_fxsounds|fh6_radio)\b", src) and "fh6audio" in src,
      "app.py laadt alleen de plugin fh6audio")
ids = [p.ID for p in app.C.plugins]
for i in ("fh6audio", "fh6_audio", "audio_workbench", "fh6_recsearch", "fh6_sounds", "fh6_autoaudio", "fh6_audiosim",
          "fh6_radio", "fh6_fxsounds"):
    check(ids.count(i) == 1, f"plugin-ID {i} één keer in C.plugins")
paths = {r.path for r in app.app.routes}
for pth in ("/api/audio/resynth", "/api/workbench/rebuild", "/api/autoaudio/start", "/api/audiosim/start",
            "/api/fxsounds/list", "/api/fh6audio/menu"):
    check(any(p == pth for p in paths), f"route {pth}")
c = TestClient(app.app)
r = c.get("/api/plugins")
check(r.status_code == 200 and any(p["ID"] == "fh6_audio" and p["OPS"] for p in r.json()), "/api/plugins: fh6_audio met OPS")
menu = c.get("/api/fh6audio/menu").json()
pages = [p["href"] for p in menu["main"]] + [p["href"] for g in menu["menu"] for p in g["pages"]]
check(len(menu["main"]) == 2 and len(pages) == 13 and len(set(pages)) == 13, f"menu: 2 vaste keuzes en 11 achter 'Meer' ({len(pages)})")
for p in pages:
    html = (ROOT / "ui" / p.lstrip("/").partition("?")[0]).read_text(encoding="utf-8")
    check('src="/fh6-audio-menu.js"' in html, f"{p} laadt het menu")
    check(html.count('href="/fh6.html"') <= 1, f"{p}: één link terug naar de FH6-hub")
check(all(g["nl"] and g["en"] and all(x["nl"] and x["en"] for x in g["pages"]) for g in menu["menu"] + [{"nl": "-", "en": "-", "pages": menu["main"]}]), "menu NL en EN")
hub = (ROOT / "ui" / "fh6.html").read_text(encoding="utf-8")
check(hub.count('class="plugin-card audio-hub"') == 1 and all(f'href="{p}"' in hub for p in pages),
      "FH6-hub: één FH6 Audio-kaart met alle onderdelen")
for p in ("/fh6-autoaudio.html", "/fh6-sounds.html", "/fh6-fxsounds.html", "/fh6-radio.html"):
    check(f'class="plugin-card" href="{p}"' not in hub, f"FH6-hub: geen losse kaart meer voor {p}")

print("\nALLES OK" if not fails else f"\n{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
