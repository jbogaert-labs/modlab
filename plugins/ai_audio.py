"""Verhuisd naar plugins/fh6audio/ai_audio.py (plugin FH6 Audio); deze naam blijft werken."""
import importlib
import sys

sys.modules[__name__] = importlib.import_module("plugins.fh6audio.ai_audio")
