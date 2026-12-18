"""Brug naar audiocore/: de spelonafhankelijke audiokern van ModLab (toerental, cyclusanalyse, hersynthese,
granules, MS-ADPCM, FMOD/FSB5, Freesound). fh6synth is het FH6-deel (EngineSynth-zip, xml, game-emulator).

Waar staat audiocore?  MODLAB_AUDIOCORE, anders twee mappen hoger (repo: vendor/fh6synth -> audiocore/,
container: /app/tools/fh6synth -> /app/audiocore), anders /app/audiocore.

alias(__name__): een oude fh6synth-module (bv. rpmtrack) die naar audiocore verhuisd is, laadt het bestand uit
audiocore onder dezelfde naam. Zo blijft `import rpmtrack` met alleen vendor/fh6synth in sys.path werken (tests,
oude scripts), en is er maar één module-object, wie hem ook eerst laadt.
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def path():
    for p in (os.environ.get('MODLAB_AUDIOCORE'), os.path.join(HERE, '..', '..', 'audiocore'), '/app/audiocore'):
        if p and os.path.isfile(os.path.join(p, 'rpmtrack.py')):
            return os.path.abspath(p)
    raise ImportError('audiocore niet gevonden (zet MODLAB_AUDIOCORE naar de map audiocore van ModLab)')


def ensure():
    p = path()
    if p not in sys.path:
        sys.path.append(p)   # achteraan: een module die al op een eerder pad staat, wint (geen dubbele kopie)
    return p


def alias(name):
    p = ensure()
    spec = importlib.util.spec_from_file_location(name, os.path.join(p, name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ensure()
