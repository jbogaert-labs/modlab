"""Brug van de plugins naar audiocore/: de spelonafhankelijke audiokern van ModLab.

audiocore/ is bewust geen Python-pakket maar een map met losse modules die elkaar plat importeren (`import
analysis`), zoals de fh6synth-CLI ze ook gebruikt. Deze brug zet de map in sys.path en geeft de modules als
attributen, zodat elke plugin (FH6, GTA, ...) hetzelfde module-object krijgt:

    from plugins import audio_core as AC
    AC.resynth.analyze(x, cyl)          # klank per toerental meten
    AC.granular.rebuild_sweep(...)      # sweep/loops uit motorcycli
    from plugins.audio_core import wavio

Modules: analysis, rpmtrack (toerental), resynth (hersynthese), granular (granules, uitlijning, klankmodel, loops),
wavio (wav in/uit), ffsafe (veilige ffmpeg-invoer), msadpcm (codec), fmod_fsb5 / fmod_bank (FMOD-banks), freesound, spectacle (plofjes/knetters).
Zie audiocore/README.md.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = ("analysis", "rpmtrack", "resynth", "granular", "wavio", "msadpcm", "fmod_fsb5", "fmod_bank", "freesound",
           "spectacle", "ffsafe", "fireline", "slowclimb")


def path() -> Path:
    for p in (os.environ.get("MODLAB_AUDIOCORE"), ROOT / "audiocore", "/app/audiocore"):
        if p and (Path(p) / "rpmtrack.py").is_file():
            return Path(p).resolve()
    raise ImportError("audiocore niet gevonden (zet MODLAB_AUDIOCORE naar de map audiocore van ModLab)")


def ensure() -> Path:
    p = path()
    if str(p) not in sys.path:
        sys.path.append(str(p))
    return p


def __getattr__(name):
    if name in MODULES:
        ensure()
        return importlib.import_module(name)
    raise AttributeError(name)


ensure()
