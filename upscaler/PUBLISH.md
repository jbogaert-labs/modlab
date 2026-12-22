# ModLab-AI-worker als publieke image

Image: `ghcr.io/jbogaert-labs/modlab-ai-worker:<versie>` (altijd een vaste tag, nooit `latest`; gebruik `1.1.0` of nieuwer,
want `1.0.0` is van vóór ModLab 1.23 en vraagt geen sleutel).
Draaien zonder build: [`compose.yml`](compose.yml). Geen geheimen, interne adressen of hostnamen in image of compose;
alles via env-variabelen met neutrale standaardwaarden (zie de kop van `compose.yml`).

## Publiceren (eenmalig per versie)

Dit project heeft geen GitHub Actions, dus publiceren gebeurt met de hand op een machine met Docker en internet. Een
GPU is niet nodig om te bouwen, en de lopende worker wordt niet geraakt.

1. Maak een GitHub-token (classic) met de rechten `write:packages` en `read:packages`:
   GitHub → Settings → Developer settings → Personal access tokens.
2. Voer dit uit in de map `upscaler/` van de repo:
   ```
   GHCR_USER=<je GitHub-gebruiker> GHCR_TOKEN=<token> ./publish.sh 1.1.0
   ```
   Het script bouwt de image, logt in op ghcr.io, pusht de vaste tag en toont de digest.
3. De eerste keer is het pakket privé. Ga naar GitHub → de organisatie → Packages → `modlab-ai-worker` →
   Package settings → Change visibility → **Public**. Via het label `org.opencontainers.image.source` hangt het pakket
   al aan deze repo.
4. Controleer zonder inloggen met `docker pull ghcr.io/jbogaert-labs/modlab-ai-worker:1.1.0`.

Een nieuwe versie maak je met `./publish.sh 1.1.1`; zet daarna `WORKER_VERSION` in `.env` op die versie.

## Draaien

```
# .env naast compose.yml: WORKER_VERSION, AI_WORKER_TOKEN en (ModLab op een andere machine) WORKER_BIND
mkdir -p models && docker compose -f compose.yml up -d
curl http://<host>:7860/health
```

`/health` geeft `version`, `device` (`cuda` = GPU gezien), `audio` (opschonen beschikbaar) en `auth` (sleutel aan).
Staat er `"device": "cpu"`, dan ziet de container de GPU niet: controleer `NVIDIA_LIB_DIR` en `/dev/nvidia*`.

Sleutel (verplicht sinds ModLab 1.23): zet `AI_WORKER_TOKEN` op de worker en dezelfde waarde als
`MODLAB_AI_WORKER_TOKEN` in ModLab. Zonder sleutel start de worker niet, tenzij `AI_WORKER_ALLOW_NO_KEY=1` (alleen als
niets anders dan ModLab de poort kan bereiken). `/health` zonder sleutel zegt alleen of de worker draait en welke versie.
De poort is standaard alleen bereikbaar vanaf de host zelf. Draait ModLab op een andere machine, zet dan `WORKER_BIND` op
het LAN-adres van deze host (een poort die Docker publiceert, gaat langs de firewall van de host) en zet de worker niet open naar het internet, ook niet met een sleutel.

De worker gebruikt zelf geen Ollama: ModLab praat met Ollama en met de worker apart. Daarom staat er geen `OLLAMA_URL`
in deze compose.

| Env | Standaard | Wat |
| --- | --- | --- |
| `WORKER_VERSION` | leeg | image-tag, verplicht (`1.1.0` of nieuwer) |
| `WORKER_PORT` | `7860` | poort (host en container) |
| `AI_WORKER_TOKEN` | leeg | sleutel, verplicht (zonder: de worker start niet) |
| `AI_WORKER_ALLOW_NO_KEY` | leeg | `1` = toch starten zonder sleutel |
| `AI_WORKER_MAX_MB` | `200` | grootste upload in MB |
| `WORKER_BIND` | `127.0.0.1` | adres waarop de poort gepubliceerd wordt |
| `AI_WORKER_GPU` | `0` | `CUDA_VISIBLE_DEVICES` |
| `NVIDIA_DEVICE` | `/dev/nvidia0` | GPU-apparaat van de host |
| `NVIDIA_LIB_DIR` | `/usr/lib/x86_64-linux-gnu` | driver-bibliotheken van de host |
| `NVIDIA_SMI` | `/usr/bin/nvidia-smi` | nvidia-smi van de host |
| `MODELS_DIR` | `./models` | eigen modellen (alleen-lezen) |
| `UPSCALE_TILE` | `512` | tegelgrootte bij opschalen |
