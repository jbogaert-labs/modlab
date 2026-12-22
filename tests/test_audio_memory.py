"""Memory of the audio analysis: every recording is read in blocks as float32 (audiocore/wavio.stream_mono), the
estimate works for every format and the budget follows the memory of the machine.
Run: python tests/test_audio_memory.py (needs ffmpeg)"""
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "vendor" / "fh6synth")]
os.environ.setdefault("MODLAB_DATA", tempfile.mkdtemp())

import core  # noqa: E402
from plugins.audio_core import wavio  # noqa: E402
from plugins.fh6audio import workshop as W  # noqa: E402

SR = 48000
TMP = Path(tempfile.mkdtemp())


def write(name, x, sr, ch=1, width=2):
    p = TMP / name
    with wave.open(str(p), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(width)
        w.setframerate(sr)
        if width == 2:
            raw = np.repeat((x * 32767).astype("<i2"), ch).tobytes()
        else:
            raw = np.repeat((x * (2 ** 23 - 1)).astype("<i4"), ch).view("u1").reshape(-1, 4)[:, :3].tobytes()
        w.writeframes(raw)
    return p


def tone(secs, sr):
    t = np.arange(int(secs * sr)) / sr
    return 0.4 * np.sin(2 * np.pi * 220 * t) + 0.1 * np.sin(2 * np.pi * 1730 * t + 1)


def test_same_values():
    p = write("a48.wav", tone(5, SR), SR, ch=2)
    x = wavio.stream_mono(p, block=7001)
    assert x.dtype == np.float32 and np.array_equal(x.astype(np.float64), core.load_audio(str(p)))
    for a, b in ((1.25, 3.5), (None, 2.0), (4.0, None), (4.0, 99.0), (6.0, 7.0)):
        assert np.array_equal(W.load_part(core, p, a, b), core.load_audio(str(p), a, b)), (a, b)
    print("OK   16-bit 48 kHz: exact values, whole file and parts")


def test_converted():
    for name, sr, ch, width in (("b44.wav", 44100, 1, 2), ("b44s.wav", 44100, 2, 2), ("b96.wav", 96000, 2, 3)):
        p = write(name, tone(70, sr), sr, ch, width)  # longer than one growth step of 60 s
        x, ref = wavio.stream_mono(p), core.load_audio(str(p))
        assert x.dtype == np.float32 and abs(len(x) - len(ref)) <= 2, (name, len(x), len(ref))
        n = min(len(x), len(ref)) - 2000
        err = np.sqrt(np.mean((x[2000:n] - ref[2000:n]) ** 2)) / np.sqrt(np.mean(ref ** 2))
        assert err < 1e-3, (name, err)
        part = wavio.stream_mono(p, 61.5, 63.0)
        assert np.array_equal(part, x[int(61.5 * SR):63 * SR]), name
    print("OK   other sample rates, stereo and 24-bit: same signal, parts cut at the exact sample")


def test_fallback_and_errors():
    bad = TMP / "bad.mp3"
    bad.write_bytes(b"not audio" * 100)
    for fn in (wavio.stream_mono, lambda p: W.load_curve_audio(core, p)):
        try:
            fn(bad)
        except Exception:  # noqa: BLE001
            continue
        raise AssertionError("an unreadable file must fail")
    assert wavio.duration(bad) is None and W.analysis_mb(bad) == W.GATE.budget
    print("OK   unreadable file: error, and it reserves the whole budget")


def test_estimate():
    p = write("c44.wav", tone(60, 44100), 44100)
    mp3 = TMP / "c.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), str(mp3)], check=True)
    assert 120 < W.analysis_mb(p) < 135 and 120 < W.analysis_mb(mp3) < 135, (W.analysis_mb(p), W.analysis_mb(mp3))
    assert W.analysis_mb(p, method="old") > W.analysis_mb(p) > W.analysis_mb(p, quick=True)
    print("OK   estimate by length for WAV and MP3")


def test_peak():
    """The whole point: loading a long 44.1 kHz recording may not cost much more than the result itself."""
    p = write("long.wav", np.tile(tone(10, 44100), 30), 44100, ch=2)  # 5 min, result 55 MB (before: > 400 MB)
    code = ("import sys,re;sys.path[:0]=[%r,%r]\nimport core\nfrom plugins.fh6audio import workshop as W\n"
            "def mb(k): return int(re.search(k+r':\\s+(\\d+)',open('/proc/self/status').read())[1])/1024\n"
            "b=mb('VmRSS'); x=W.load_curve_audio(core,sys.argv[1]); print(mb('VmHWM')-b)"
            % (str(ROOT), str(ROOT / "vendor" / "fh6synth")))
    if not Path("/proc/self/status").exists():
        return
    peak = float(subprocess.run([sys.executable, "-c", code, str(p)], check=True, capture_output=True, text=True).stdout)
    assert peak < 110, peak
    print(f"OK   loading 5 min of 44.1 kHz stereo peaks at {peak:.0f} MB")


def test_budget():
    old_env, old_fn = os.environ.pop("MODLAB_ANALYSIS_MB", None), wavio.memory_limit_mb
    try:
        assert wavio.memory_limit_mb() > 100
        for have, want in ((512, 256), (2048, 1348), (16000, 2000), (None, 2000)):
            wavio.memory_limit_mb = lambda have=have: have
            assert W._budget_mb() == want, (have, W._budget_mb())
        wavio.memory_limit_mb = lambda: 2048
        for env, want in (("900", 900), ("", 1348), ("x", 1348), ("10", 256)):
            os.environ["MODLAB_ANALYSIS_MB"] = env
            assert W._budget_mb() == want, env
    finally:
        wavio.memory_limit_mb = old_fn
        os.environ.pop("MODLAB_ANALYSIS_MB", None)
        if old_env is not None:
            os.environ["MODLAB_ANALYSIS_MB"] = old_env
    print("OK   budget: from the setting, otherwise from the memory of the machine")


if __name__ == "__main__":
    test_same_values()
    test_converted()
    test_fallback_and_errors()
    test_estimate()
    test_peak()
    test_budget()
    print("all OK")
