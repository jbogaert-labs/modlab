"""WAV lezen/schrijven en snelle meetwaarden (spelonafhankelijk, audiocore). PCM16 mono, standaard 48 kHz."""
import wave

import numpy as np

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
