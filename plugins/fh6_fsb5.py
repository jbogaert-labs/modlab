"""Verhuisd naar audiocore/fmod_fsb5.py (spelonafhankelijke audiokern); deze naam blijft werken."""
import sys

from plugins import audio_core as _AC

sys.modules[__name__] = _AC.fmod_fsb5
