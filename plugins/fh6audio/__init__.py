"""Plugin FH6 Audio: alles voor geluidsmods in Forza Horizon 6, op één plek.

Opbouw
  audiocore/           spelonafhankelijke kern (toerental, cycli, hersynthese, granules, wav, MS-ADPCM, FMOD-banks);
                       herbruikbaar voor andere games (zie audiocore/README.md, brug: plugins/audio_core.py)
  vendor/fh6synth/     FH6-rekenwerk en CLI: EngineSynth-zip en -xml, in-game afwerking (RST-doelwaarden),
                       game-emulator (sim.py)
  plugins/fh6audio/    deze plugin: de webonderdelen van FH6 Audio

Onderdelen (elk houdt zijn eigen API-paden en ID, zodat bestaande jobs, builds en links blijven werken):
  workshop   FH6 Audio stap voor stap: bron, auto, opnames, analyseren & knippen, hersynthese, bouwen, installeren
             (ID fh6_audio, oude modulenaam plugins.fh6_audio)
  workbench  motorgeluid-werkbank: banken importeren, vergelijken, review, build/export (audio_workbench)
  recsearch  opname zoeken (YouTube/Freesound, score per rol)
  autoaudio  automatische audiomod (zoeken, knippen, bouwen, proefrun)
  audiosim   audiomod-simulator (bank offline afspelen, vergelijken, bijsturen)
  sounds     geluid per auto (ModularCar-xml)
  fxsounds   effectgeluiden (FMOD-banks: BOV, backfire, toeter, ...)
  radio      Universal Radio
  ai_audio   AI-voorstellen voor motorgeluid (gebruikt door de AI-assistent)

De oude namen plugins/fh6_audio.py, audio_workbench.py, fh6_autoaudio.py, ... verwijzen door naar hier.
Het menu (zelfde op alle audiopagina's) staat in MENU en wordt door ui/fh6-audio-menu.js getoond.
"""
from __future__ import annotations

import importlib

ID = "fh6audio"
NAME = "FH6 Audio"
OPS = []

# volgorde = registratievolgorde (workshop eerst: die zet de game-bron die sounds en anderen gebruiken)
PARTS = ("workshop", "workbench", "recsearch", "sounds", "autoaudio", "audiosim", "radio", "fxsounds")

# menu: (groep, nl, en, [(pagina, nl, en)]); via /api/fh6audio/menu getoond door ui/fh6-audio-menu.js
# (tests/test_fh6audio_plugin.py: elke pagina bestaat en laadt het menu)
MENU = [
    ("make", "Mod maken", "Make a mod", [
        ("/fh6-audio.html", "Stap voor stap", "Step by step"),
        ("/fh6-autoaudio.html", "Automatisch", "Automatic"),
        ("/fh6-audiosim.html", "Simulator", "Simulator"),
    ]),
    ("cars", "Per auto & effecten", "Per car & effects", [
        ("/fh6-sounds.html", "Geluid per auto", "Sound per car"),
        ("/fh6-fxsounds.html", "Effectgeluiden", "Effect sounds"),
        ("/fh6-radio.html", "Radio", "Radio"),
    ]),
    ("banks", "Banken & bestanden", "Banks & files", [
        ("/engine-workbench.html", "Werkbank", "Workbench"),
        ("/review.html", "Review", "Review"),
        ("/automod.html", "Automod (oud)", "Automod (old)"),
        ("/audio-library.html", "Bibliotheek", "Library"),
    ]),
]


def parts():
    return [importlib.import_module(f"plugins.fh6audio.{p}") for p in PARTS]


def register(app, C):
    """Registreer alle onderdelen. Elk onderdeel komt ook los in C.plugins (eigen ID en OPS, zoals voorheen)."""
    mods = parts()
    for m in mods:
        m.register(app, C)
    C.plugins.extend(mods)

    @app.get("/api/fh6audio/menu")
    def fh6audio_menu():
        return {"name": NAME, "menu": [{"id": g, "nl": nl, "en": en,
                                        "pages": [{"href": h, "nl": a, "en": b} for h, a, b in items]}
                                       for g, nl, en, items in MENU]}
