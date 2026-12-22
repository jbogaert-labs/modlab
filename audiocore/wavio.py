"""WAV lezen/schrijven en snelle meetwaarden (spelonafhankelijk, audiocore). PCM16 mono, standaard 48 kHz."""
import json
import os
import shutil
import subprocess
import tempfile
import wave

import numpy as np

import ffsafe

SR = 48000


def read_pcm16(p, block=1 << 20):
    """PCM16-WAV als float32 -1..1 (meerdere kanalen: gemiddelde). Ronde 9 (1.9): in stukken van `block` frames
    ingelezen en omgezet, dus zonder de ruwe bytes en een tweede kopie van de hele opname (15 min: piek 173 i.p.v.
    ~430 MB); dezelfde waarden als in één keer."""
    with wave.open(str(p), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("geen PCM16")
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.empty(n, np.float32)
        i = 0
        while i < n:
            raw = w.readframes(min(int(block), n - i))
            if not raw:
                break
            v = np.frombuffer(raw, dtype="<i2").astype(np.float32)
            v /= 32768.0
            if ch > 1:
                v = v.reshape(-1, ch).mean(axis=1)
            x[i:i + len(v)] = v
            i += len(v)
    return (x if i == n else x[:i].copy()), sr


def _pcm16_info(p):
    """(sample rate, channels, frames) of a 16-bit PCM WAV, or None for anything else."""
    try:
        with wave.open(str(p), "rb") as w:
            return (w.getframerate(), w.getnchannels(), w.getnframes()) if w.getsampwidth() == 2 else None
    except (OSError, EOFError, wave.Error):
        return None


def _is_adpcm(p):
    """MS-ADPCM WAV (FH6 game sound): decoded by fh6synth itself."""
    with open(p, "rb") as f:
        head = f.read(4096)
    i = head.find(b"fmt ")
    return head[:4] == b"RIFF" and i > 0 and head[i + 8:i + 10] == b"\x02\x00"


def stream_mono(p, start=None, end=None, block=1 << 20):
    """Any recording as float32 mono 48 kHz on the int16 scale, reading only in blocks: the memory needed is the result
    itself (0.19 MB per second of audio), never the raw file or a float64 copy next to it. start/end in seconds.

    16-bit WAV at 48 kHz is read directly (exact sample values); everything else goes through ffmpeg, which mixes to
    mono and resamples while streaming. Raises when that is not possible (no ffmpeg, unreadable file, MS-ADPCM)."""
    a = int(start * SR) if start else 0
    b = int(end * SR) if end else None
    info = _pcm16_info(p)
    if info and info[0] == SR:
        _, ch, n = info
        a = min(a, n)
        n = max(0, (n if b is None else min(b, n)) - a)
        x, i = np.empty(n, np.float32), 0
        with wave.open(str(p), "rb") as w:
            w.setpos(a)
            while i < n:
                raw = w.readframes(min(int(block), n - i))
                if not raw:
                    break
                v = np.frombuffer(raw, dtype="<i2").astype(np.float32)
                if ch > 1:
                    v = v.reshape(-1, ch).mean(axis=1)
                x[i:i + len(v)] = v
                i += len(v)
        return x if i == n else x[:i].copy()
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg ontbreekt")
    if _is_adpcm(p):
        raise ValueError("MS-ADPCM")
    # rematrix_maxval=1: the mono mix is the average of the channels; for float output ffmpeg would make it 3 dB louder
    to_mono = f"aresample={SR}:ochl=mono:rematrix_maxval=1"
    step = 60 * SR  # grow by a minute at a time (realloc), so there is never a second copy of the recording
    x, i, skip = np.empty(step, np.float32), 0, a
    want = None if b is None else max(0, b - a)
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", *ffsafe.INPUT, "-i", str(p), "-vn", "-af", to_mono,
                                 "-c:a", "pcm_f32le", "-f", "f32le", "-"], stdout=subprocess.PIPE, stderr=err)
        eof = stopped = False
        try:
            while True:
                if want is not None and i >= want:
                    stopped = True  # the rest of the file is not needed
                    break
                raw = proc.stdout.read(int(block) * 4)
                v = np.frombuffer(raw[:len(raw) // 4 * 4], dtype="<f4")
                if not len(v):
                    eof = True
                    break
                if skip:
                    k = min(skip, len(v))
                    skip, v = skip - k, v[k:]
                if want is not None:
                    v = v[:want - i]
                while i + len(v) > len(x):
                    x.resize(len(x) + step, refcheck=False)
                np.multiply(v, 32768.0, out=x[i:i + len(v)])
                i += len(v)
        finally:
            if not eof:
                proc.kill()
            proc.stdout.close()
            code = proc.wait()
        if code and not stopped:
            err.seek(0)
            raise RuntimeError(err.read(300).decode("utf-8", "replace") or f"ffmpeg: {code}")
    x.resize(i, refcheck=False)
    return x


def duration(p):
    """Length in seconds of any recording (WAV header, otherwise ffprobe), or None when unknown."""
    try:
        with wave.open(str(p), "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except (OSError, EOFError, wave.Error):
        pass
    try:
        r = subprocess.run(["ffprobe", "-v", "error", *ffsafe.INPUT, "-show_entries", "format=duration", "-of", "json",
                            str(p)], capture_output=True, timeout=20)
        d = float(json.loads(r.stdout)["format"]["duration"])
        return d if d > 0 else None
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def memory_limit_mb():
    """Memory this process may use in MB: the container limit (cgroup v2 or v1) or, when lower or without a limit, the
    memory of the machine. None when neither can be read (not Linux)."""
    got = []
    for f in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(f) as h:
                got.append(int(h.read()) / 2 ** 20)  # "max" (no limit) is not a number
        except (OSError, ValueError):
            continue
    try:
        got.append(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 20)
    except (AttributeError, OSError, ValueError):
        pass
    try:  # in an LXC container /proc/meminfo shows the memory of the container, sysconf that of the host
        with open("/proc/meminfo") as h:
            got.append(int(next(ln for ln in h if ln.startswith("MemTotal:")).split()[1]) / 1024)
    except (OSError, ValueError, StopIteration, IndexError):
        pass
    return min(got) if got else None


def write_pcm16(p, x, sr=SR):
    y = np.clip(np.nan_to_num(x), -1.0, 1.0)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((y * 32767.0).astype("<i2").tobytes())


def arr_metrics(x, sr):
    if x.size == 0:
        return {"playable": False, "dur": 0.0}
    rms = float(np.sqrt(np.mean(x * x))) + 1e-9
    peak = float(np.max(np.abs(x)))
    edge = abs(float(x[0]) - float(x[-1])) / rms
    thr = max(1e-5, 0.01 * peak)
    act = np.abs(x) > thr
    head = int(np.argmax(act)) if act.any() else x.size
    tail = int(x.size - 1 - np.argmax(act[::-1])) if act.any() else 0
    return {"playable": True, "sr": sr, "dur": round(x.size / sr, 3),
            "peak": round(peak, 3), "rms": round(rms, 4), "dc": round(float(x.mean()), 4),
            "loop_click": round(edge, 2), "clipped": bool(peak > 0.999),
            "head_ms": round(head / sr * 1000, 1),
            "tail_ms": round((x.size - 1 - tail) / sr * 1000, 1)}


def wav_metrics(p):
    try:
        x, sr = read_pcm16(p)
    except Exception as e:
        return {"playable": False, "error": f"{type(e).__name__}: {e}"}
    return arr_metrics(x, sr)
