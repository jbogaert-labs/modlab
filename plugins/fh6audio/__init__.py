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
  mycars     Mijn auto's: per auto de builds, wat er in de game staat, controles en back-ups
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
PARTS = ("workshop", "workbench", "recsearch", "sounds", "autoaudio", "audiosim", "radio", "fxsounds", "mycars")

# menu via /api/fh6audio/menu, getoond door ui/fh6-audio-menu.js: MAIN staat altijd in de balk, MENU achter 'Meer'
# (tests/test_fh6audio_plugin.py: elke pagina bestaat en laadt het menu)
MAIN = [
    ("/fh6-mycars.html", "Mijn auto's", "My cars"),
    ("/fh6-audio.html?new=1", "Nieuwe mod", "New mod"),
]
MENU = [
    ("tools", "Gereedschap", "Tools", [
        ("/fh6-sounds.html", "Alle auto's en motorgeluiden", "All cars and engine sounds"),
        ("/fh6-fxsounds.html", "Effectgeluiden", "Effect sounds"),
        ("/fh6-radio.html", "Radio", "Radio"),
        ("/fh6-autoaudio.html", "Automatische audiomod", "Automatic audio mod"),
        ("/fh6-audiosim.html", "Simulator", "Simulator"),
    ]),
    ("banks", "Banken en bestanden", "Banks and files", [
        ("/engine-workbench.html", "Werkbank", "Workbench"),
        ("/review.html", "Bank nakijken", "Bank review"),
        ("/audio-library.html", "Bibliotheek", "Library"),
        ("/automod.html", "Automod (oud)", "Automod (old)"),
    ]),
    ("setup", "Instellen", "Setup", [
        ("/fh6-audio.html?step=link", "Koppeling met de game-pc", "Connection to the gaming PC"),
        ("/fh6-audio.html?view=all", "Alle stappen onder elkaar", "All steps on one page"),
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
        def page(p):
            return {"href": p[0], "nl": p[1], "en": p[2]}
        return {"name": NAME, "main": [page(p) for p in MAIN],
                "menu": [{"id": g, "nl": nl, "en": en, "pages": [page(p) for p in items]} for g, nl, en, items in MENU]}
