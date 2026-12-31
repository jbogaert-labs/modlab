FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libsndfile1 libvorbis0a libogg0 tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --require-hashes -r requirements.txt
COPY vendor/fh6synth/ /app/tools/fh6synth/
# spelonafhankelijke audiokern (fh6synth en plugins/audio_core.py vinden hem in /app/audiocore)
COPY audiocore/ /app/audiocore/
COPY vendor/universal-radio/ /app/vendor/universal-radio/
COPY vendor/python_fsb5/ /app/vendor/python_fsb5/
# ModLab GTA-modmenu (ReShade-add-on, gebouwd uit addons/gta-menu met build.sh)
COPY vendor/gta-menu/ /app/vendor/gta-menu/
# FH6 Menu (ReShade add-on, built from addons/fh6-menu with build.sh): plugins/fh6_menu.py installs it in the game
COPY vendor/fh6-menu/ /app/vendor/fh6-menu/
# CLEO Redux-brugscript van het F2-modmenu (plugins/gta_menu.py zet het als CLEO/modlab-menu[mem][dll].js in de game)
COPY addons/gta-menu/cleo/ /app/addons/gta-menu/cleo/
# cookset voor de GTA V-automod (Unreal-project, cook.bat/cook.ps1, cook_vehicle.py): plugins/gta_cookkit.py
COPY addons/unreal/ /app/addons/unreal/
# game PC control: install script and agent that ModLab hands out as a zip (plugins/gamepc.py)
COPY addons/gamepc/ /app/addons/gamepc/
# Own engine sound per car in San Andreas: DLL (built by addons/gta-audio/build.sh) and CLEO Redux script
COPY vendor/gta-audio/ /app/vendor/gta-audio/
COPY addons/gta-audio/cleo/ /app/addons/gta-audio/cleo/
# Engine synth for San Andreas: DLL (built by addons/gta-engine/build.sh) and CLEO Redux script
COPY addons/gta-effects/cleo/ /app/addons/gta-effects/cleo/
COPY vendor/gta-engine/ /app/vendor/gta-engine/
COPY addons/gta-engine/cleo/ /app/addons/gta-engine/cleo/
# Weather for the GTA Trilogy: ReShade add-on (built by addons/gta-weather/build.sh) and CLEO Redux script
COPY vendor/gta-weather/ /app/vendor/gta-weather/
COPY addons/gta-weather/cleo/ /app/addons/gta-weather/cleo/
# Wet roads for San Andreas: ReShade add-on (built by addons/gta-wet/build.sh) and CLEO Redux script
COPY vendor/gta-wet/ /app/vendor/gta-wet/
COPY addons/gta-wet/cleo/ /app/addons/gta-wet/cleo/
# More mods for San Andreas: CLEO Redux scripts and their DLLs (built by addons/gta-mods/build.sh)
COPY vendor/gta-mods/ /app/vendor/gta-mods/
COPY addons/gta-mods/cleo/ /app/addons/gta-mods/cleo/
# Steering wheel for San Andreas: the program for the PC with the wheel, Windows and Linux (built by addons/gta-wheel/build.sh)
COPY vendor/gta-wheel/ /app/vendor/gta-wheel/
COPY assets/gta-wheel/ /app/assets/gta-wheel/
# Nights for San Andreas: ReShade add-on (built by addons/gta-night/build.sh) and CLEO Redux script
COPY vendor/gta-night/ /app/vendor/gta-night/
COPY addons/gta-night/cleo/ /app/addons/gta-night/cleo/
# Speedometer for San Andreas: ReShade add-on (built by addons/gta-dash/build.sh) and CLEO Redux script
COPY vendor/gta-dash/ /app/vendor/gta-dash/
COPY addons/gta-dash/cleo/ /app/addons/gta-dash/cleo/
# DLSS render size for San Andreas: ReShade add-on (built by addons/gta-dlss/build.sh) and CLEO Redux script
COPY vendor/gta-dlss/ /app/vendor/gta-dlss/
COPY addons/gta-dlss/cleo/ /app/addons/gta-dlss/cleo/
# Rain and thunder for San Andreas: DLL (built by addons/gta-ambience/build.sh), CLEO Redux script and sounds
COPY vendor/gta-ambience/ /app/vendor/gta-ambience/
COPY addons/gta-ambience/cleo/ /app/addons/gta-ambience/cleo/
COPY assets/gta-ambience/ /app/assets/gta-ambience/
# Film look for San Andreas: ReShade add-on (built by addons/gta-camera/build.sh) and CLEO Redux script
COPY vendor/gta-camera/ /app/vendor/gta-camera/
COPY addons/gta-camera/cleo/ /app/addons/gta-camera/cleo/
# the AI worker the game PC installer hands out (Game PC control > AI worker)
COPY upscaler/app.py upscaler/audio_clean.py /app/upscaler/
COPY plugins/ /app/plugins/
COPY app.py .
COPY ui/ /app/ui/
COPY reshade/ /app/reshade/
# satellite map pictures for GTA Map (plugins/gta_ownmap.py)
COPY assets/gta-maps/ /app/assets/gta-maps/
# new weapon, collision and explosion sounds for GTA Effect Sounds (plugins/gta_effects.py)
COPY assets/gta-effects/ /app/assets/gta-effects/
# fire and smoke pictures for GTA Explosions (plugins/gta_explosions.py)
COPY assets/gta-explosions/ /app/assets/gta-explosions/
# Cracks in walls and blood, calculated by addons/gta-mods/pictures.py (own work)
COPY assets/gta-mods/ /app/assets/gta-mods/
# the code stays owned by root and read-only for the runtime user: a bug that writes a file cannot change the UI or
# the Python code. The app only writes to /data, /tmp and its home folder.
RUN useradd -m -u 10001 app && chmod -R a+rX,go-w /app
# testronde 2 punt 3: de entrypoint maakt /data schrijfbaar voor app (10001) en draait de app daarna zonder root
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
# webcheck 9: versie/commit zichtbaar in de UI (docker compose geeft MODLAB_VERSION door, zie README)
ARG MODLAB_VERSION=
ENV MODLAB_VERSION=${MODLAB_VERSION}
# container health: the web server accepts connections (no HTTP call, so it also works with the login on)
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python","-c","import socket; socket.create_connection(('127.0.0.1', 8000), 3).close()"]
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8000","--no-server-header","--timeout-graceful-shutdown","5"]
