"""Verhuisd naar audiocore/msadpcm.py (spelonafhankelijke audiokern); deze naam blijft werken."""
import _audiocore

_audiocore.alias(__name__)
