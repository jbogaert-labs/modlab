"""Verhuisd naar audiocore/resynth.py (spelonafhankelijke audiokern); deze naam blijft werken."""
import _audiocore

_audiocore.alias(__name__)
