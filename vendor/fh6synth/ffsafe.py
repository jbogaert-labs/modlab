"""Staat in audiocore/ffsafe.py (spelonafhankelijke audiokern); zo werkt `import ffsafe` ook met alleen vendor/fh6synth
in sys.path."""
import _audiocore

_audiocore.alias(__name__)
