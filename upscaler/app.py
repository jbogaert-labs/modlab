"""ModLab-AI-worker (ex-upscaler): kleine GPU-service voor een AI-server met NVIDIA-GPU, beheerd vanuit ModLab (/ai.html).

Configuratie (env): WORKER_PORT (7860), AI_WORKER_TOKEN (vereist op alles, als 'Authorization: Bearer <token>';
zonder sleutel start de worker alleen met AI_WORKER_ALLOW_NO_KEY=1), AI_WORKER_MAX_MB (grootste upload, 200),
UPSCALE_TILE, UPSCALE_MODEL, DEMUCS_MODEL, CUDA_VISIBLE_DEVICES. /health zonder sleutel geeft alleen ok/versie.

Contract met ModLab (plugins/fh6_textures.py):
  GET  /health                       -> 200 {"ok": true, "model": ..., "device": ...}
  POST /upscale  (multipart)         -> PNG
       image: PNG (RGB; ModLab schaalt alfa zelf)
       scale: 2 of 4
  GET  /models                       -> {"models": [bestanden in /models], "current": ...}
  POST /model   {"name": ...}        -> ander model kiezen (wordt bij de volgende taak geladen)
  POST /unload                       -> model uit het videogeheugen halen (VRAM vrij voor gamen of Ollama)
  POST /audio/clean (multipart)      -> WAV (zelfde lengte/samplerate/kanalen)
       audio: WAV/FLAC; voice: 1/0 (stemmen eruit, Demucs); denoise: 0..1 (ruis, spectrale gating die motortonen spaart)
       header X-Steps: JSON-lijst met wat er gedaan is (zie audio_clean.py)
Het model (standaard Real-ESRGAN x4plus) wordt met spandrel geladen; bij scale 2 wordt het x4-resultaat met Lanczos
gehalveerd. Grote texturen gaan in tegels door de GPU zodat 8-12 GB VRAM genoeg is.
NIET GETEST in deze vorm: eerst proberen met één texture.
"""
from __future__ import annotations

import io
import os
import threading

import numpy as np
import torch
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from PIL import Image
from spandrel import ModelLoader

import audio_clean as AC

MODEL_DIR = os.environ.get("UPSCALE_MODEL_DIR", "/models")
MODEL_PATH = os.environ.get("UPSCALE_MODEL", os.path.join(MODEL_DIR, "RealESRGAN_x4plus.pth"))
MODEL_EXT = (".pth", ".safetensors", ".pt", ".ckpt")
TILE = int(os.environ.get("UPSCALE_TILE", "512"))
TILE_MIN, TILE_MAX = 128, 1024
PAD = 16
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

VERSION = os.environ.get("WORKER_VERSION", "dev")
TOKEN = os.environ.get("AI_WORKER_TOKEN", "").strip()
MAX_BYTES = int(float(os.environ.get("AI_WORKER_MAX_MB", "200")) * 2**20)
MAX_SIDE = 2048
Image.MAX_IMAGE_PIXELS = 8192 * 8192    # decompressiebom: Pillow weigert grotere beelden al bij het openen
if not TOKEN and os.environ.get("AI_WORKER_ALLOW_NO_KEY", "") != "1":
    raise SystemExit("AI_WORKER_TOKEN is not set. Set a key (ModLab sends it as 'Authorization: Bearer <key>'), or "
                     "set AI_WORKER_ALLOW_NO_KEY=1 for a worker that nothing but ModLab can reach.")

app = FastAPI(title="ModLab AI-worker", version=VERSION)


def _authorized(request) -> bool:
    if not TOKEN:
        return True
    import hmac
    got = request.headers.get("authorization", "")
    return hmac.compare_digest(got.encode(), ("Bearer " + TOKEN).encode())


@app.middleware("http")
async def _auth(request, call_next):
    """Alles behalve /health vraagt de sleutel (constante tijd); te grote verzoeken worden vóór het lezen geweigerd."""
    from fastapi.responses import JSONResponse
    if request.url.path != "/health" and not _authorized(request):
        return JSONResponse({"detail": "sleutel ontbreekt of klopt niet (AI_WORKER_TOKEN)"}, status_code=401)
    try:
        n = int(request.headers.get("content-length") or 0)
    except ValueError:
        n = 0
    if n > MAX_BYTES + 2**20:
        return JSONResponse({"detail": f"verzoek groter dan {MAX_BYTES >> 20} MB (AI_WORKER_MAX_MB)"}, status_code=413)
    return await call_next(request)


def _read_limited(f) -> bytes:
    data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"bestand groter dan {MAX_BYTES >> 20} MB (AI_WORKER_MAX_MB)")
    return data
_model = None
_lock = threading.Lock()   # één taak tegelijk op de GPU
_busy = False
_demucs = AC.Demucs(DEVICE, os.environ.get("DEMUCS_MODEL", "htdemucs"))


def model():
    global _model
    if _model is None:
        m = ModelLoader().load_from_file(MODEL_PATH)
        m = m.to(DEVICE).eval()
        if DEVICE == "cuda" and m.supports_half:
            m = m.half()
        _model = m
    return _model


@torch.inference_mode()
def run(img: Image.Image) -> Image.Image:
    m = model()
    s = m.scale
    a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    x = torch.from_numpy(a).permute(2, 0, 1).unsqueeze(0).to(DEVICE)
    if next(m.model.parameters()).dtype == torch.float16:
        x = x.half()
    _, _, h, w = x.shape
    out = torch.zeros((1, 3, h * s, w * s), dtype=x.dtype, device=DEVICE)
    for y0 in range(0, h, TILE):
        for x0 in range(0, w, TILE):
            y1, x1 = min(y0 + TILE, h), min(x0 + TILE, w)
            ya, xa = max(y0 - PAD, 0), max(x0 - PAD, 0)
            yb, xb = min(y1 + PAD, h), min(x1 + PAD, w)
            r = m(x[:, :, ya:yb, xa:xb])
            out[:, :, y0 * s:y1 * s, x0 * s:x1 * s] = r[:, :, (y0 - ya) * s:(y0 - ya + y1 - y0) * s,
                                                        (x0 - xa) * s:(x0 - xa + x1 - x0) * s]
    o = out.squeeze(0).float().clamp(0, 1).permute(1, 2, 0).cpu().numpy()
    return Image.fromarray((o * 255 + 0.5).astype(np.uint8))


def unload():
    global _model
    _model = None
    _demucs.unload()
    if DEVICE == "cuda":
        torch.cuda.empty_cache()


@app.get("/health")
def health(request: Request):
    ok = os.path.isfile(MODEL_PATH)
    if not _authorized(request):   # zonder sleutel: geen details over GPU, model of lopende taken
        return {"ok": ok, "version": VERSION, "auth": True}
    out = {"ok": ok, "version": VERSION, "auth": bool(TOKEN), "model": os.path.relpath(MODEL_PATH, MODEL_DIR),
           "device": DEVICE, "loaded": _model is not None, "tile": TILE,
           "busy": _busy, "gpu": torch.cuda.get_device_name(0) if DEVICE == "cuda" else None,
           "audio": _has_audio(), "audio_loaded": _demucs.model is not None}
    if DEVICE == "cuda":
        free, total = torch.cuda.mem_get_info()
        out.update({"vram_free_mb": free // 2**20, "vram_total_mb": total // 2**20})
    return out


def _has_audio():
    try:
        import demucs  # noqa: F401
        import soundfile  # noqa: F401
        return True
    except ImportError:
        return False


@app.post("/audio/clean")
def audio_clean(audio: UploadFile = File(...), voice: int = Form(1), denoise: float = Form(0.5)):
    """Opname opschonen (sync: draait in een thread, /health blijft vrij)."""
    global _busy, _model
    import json
    import soundfile as sf
    try:
        info = sf.info(io.BytesIO(raw := _read_limited(audio.file)))
        if info.frames > info.samplerate * 900:      # vóór het decoderen
            raise HTTPException(400, "maximaal 15 minuten per opname")
        data, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=False)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "geen leesbaar audiobestand (wav/flac)")
    if len(data) > sr * 900:
        raise HTTPException(400, "maximaal 15 minuten per opname")
    if not 0 <= denoise <= 1:
        raise HTTPException(400, "denoise tussen 0 en 1")
    with _lock:
        _busy = True
        try:
            if voice and _model is not None:  # één model tegelijk in het VRAM
                _model = None
                if DEVICE == "cuda":
                    torch.cuda.empty_cache()
            out, steps = AC.clean(data, sr, bool(voice), denoise, _demucs if voice else None)
        except torch.cuda.OutOfMemoryError:
            unload()
            raise HTTPException(503, "CUDA out of memory: te weinig vrij VRAM (andere processen op de GPU?)")
        except ValueError as e:
            raise HTTPException(400, str(e))
        finally:
            _busy = False
    buf = io.BytesIO()
    sf.write(buf, out, sr, subtype="PCM_16", format="WAV")
    return Response(buf.getvalue(), media_type="audio/wav", headers={"X-Steps": json.dumps(steps, ensure_ascii=True)})


@app.get("/models")
def models():
    names = []
    for d, _, files in os.walk(MODEL_DIR):  # ook /models/extra (volume met eigen modellen)
        names += [os.path.relpath(os.path.join(d, f), MODEL_DIR) for f in files if f.lower().endswith(MODEL_EXT)]
    return {"models": sorted(names), "current": os.path.relpath(MODEL_PATH, MODEL_DIR)}


@app.post("/model")
def set_model(body: dict):
    global MODEL_PATH
    name = str(body.get("name") or "")
    path = os.path.realpath(os.path.join(MODEL_DIR, name))
    if not path.startswith(os.path.realpath(MODEL_DIR) + os.sep) or not name.lower().endswith(MODEL_EXT) \
            or not os.path.isfile(path):
        raise HTTPException(404, "model niet gevonden in " + MODEL_DIR)
    with _lock:
        MODEL_PATH = path
        unload()
    return {"current": name}


@app.post("/tile")
def set_tile(body: dict):
    """Tile size until the next restart; ModLab keeps the choice and sets it again. Smaller tiles need less VRAM."""
    global TILE
    n = body.get("tile")
    if not isinstance(n, int) or isinstance(n, bool) or not TILE_MIN <= n <= TILE_MAX:
        raise HTTPException(400, f"tile: {TILE_MIN} - {TILE_MAX}")
    with _lock:
        TILE = n
        if DEVICE == "cuda":
            torch.cuda.empty_cache()
    return {"tile": TILE}


@app.post("/unload")
def do_unload():
    with _lock:
        unload()
    return {"loaded": False}


@app.post("/upscale")
def upscale(image: UploadFile = File(...), scale: int = Form(2)):  # sync: draait in een thread, /health blijft vrij
    if scale not in (2, 4):
        raise HTTPException(400, "scale moet 2 of 4 zijn")
    data = _read_limited(image.file)
    try:
        img = Image.open(io.BytesIO(data))      # leest alleen de kop: afmetingen controleren vóór het decoderen
    except Exception:
        raise HTTPException(400, "geen geldige afbeelding")
    if max(img.size) > MAX_SIDE:
        raise HTTPException(400, "maximaal 2048 px per zijde aan de invoer")
    try:
        img.load()
    except Exception:
        raise HTTPException(400, "geen geldige afbeelding")
    global _busy
    with _lock:
        _busy = True
        try:
            if _demucs.model is not None:  # één model tegelijk in het VRAM
                _demucs.unload()
                if DEVICE == "cuda":
                    torch.cuda.empty_cache()
            out = run(img)
        except torch.cuda.OutOfMemoryError:
            unload()  # VRAM vrijgeven; ModLab zet de taak terug in de wachtrij
            raise HTTPException(503, "CUDA out of memory: te weinig vrij VRAM (andere processen op de GPU?)")
        finally:
            _busy = False
    want = (img.width * scale, img.height * scale)
    if out.size != want:
        out = out.resize(want, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png")
