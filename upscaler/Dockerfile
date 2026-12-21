# ModLab-AI-worker: AI-opschaling van texturen (Real-ESRGAN) en opschonen van opnames (Demucs + ruisonderdrukking).
# Publieke image: ghcr.io/jbogaert-labs/modlab-ai-worker:<versie> (zie PUBLISH.md). Geen geheimen of adressen in de image:
# alles via env-variabelen (zie compose.yml).
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime@sha256:c8268a92a69bd500f8be0e665b2630ee006dadaf7bfbc24249141b15ff622755
ARG VERSION=dev
LABEL org.opencontainers.image.title="modlab-ai-worker" \
      org.opencontainers.image.description="ModLab AI worker: Real-ESRGAN texture upscaling and engine-recording cleanup (Demucs) on an NVIDIA GPU" \
      org.opencontainers.image.source="https://github.com/jbogaert-labs/modlab" \
      org.opencontainers.image.version="${VERSION}"
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TORCH_HOME=/models/torch \
    WORKER_VERSION=${VERSION} WORKER_PORT=7860 UPSCALE_TILE=512
# torch/torchaudio uit de image vastzetten, zodat demucs geen andere torch-versie binnenhaalt
RUN pip freeze | grep -iE '^(torch|torchaudio|torchvision)==' > /tmp/pin.txt && \
    pip install -c /tmp/pin.txt fastapi==0.168.3 "uvicorn[standard]==0.58.0" python-multipart==0.0.37 pillow==13.0.0 \
        spandrel==0.4.0 demucs==4.0.1 soundfile==0.12.1 scipy==1.14.1
ADD --checksum=sha256:4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1 \
    https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth /models/RealESRGAN_x4plus.pth
# Demucs-gewichten (htdemucs, ~80 MB) al bij het bouwen ophalen: de worker hoeft daarna niet online
RUN python -c "from demucs.pretrained import get_model; get_model('htdemucs')"
WORKDIR /app
COPY app.py audio_clean.py ./
# Run without root: the worker only reads the baked-in models and writes to /tmp.
RUN useradd --system --uid 10001 --create-home worker
USER 10001
EXPOSE 7860
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('WORKER_PORT','7860'),timeout=4)" || exit 1
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${WORKER_PORT:-7860}"]
