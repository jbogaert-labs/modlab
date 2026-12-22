# Reference

*English · [Nederlands](reference.nl.md)*

Details for advanced users and developers: what each tool does, how ModLab is built, running from source and behind a reverse proxy.

## What it does

ModLab puts a set of modding tools behind one web page. The start page has two cards: the **Forza Horizon 6 modding
tool** (`ui/fh6.html`, all FH6 tools below) and **ReShade**. Every page is available in Dutch and English: use the
NL/EN button at the top right (the choice is stored per browser in `localStorage['modlab-lang']`).

The detailed feature descriptions are in the [Dutch reference](reference.nl.md#wat-het-doet). In short:

- **FH6 Audio** (one plugin: `plugins/fh6audio/`, page `ui/fh6-audio.html` with the same menu on every audio page,
  `ui/fh6-audio-menu.js`): everything for sound in FH6. *Make a mod*: step by step (`workshop.py`: recording, RPM
  curve, cut Idle/Acc/Dec or resynthesis, build the MS-ADPCM zip + EngineSynth xml, install with a backup including
  `zipmanifest.user.xml`), automatic (`autoaudio.py`, with recording search `recsearch.py`) and the simulator
  (`audiosim.py`). *Per car & effects*: sound per car (`sounds.py`), effect sounds in FMOD banks (`fxsounds.py`),
  radio (`radio.py`). *Banks & files*: workbench, review, old automod and library (`workbench.py`). The FH6-specific
  build (EngineSynth, in-game finish, game emulator) is the CLI tool `vendor/fh6synth`.
- **audiocore** (`audiocore/`, bridge `plugins/audio_core.py`): the game-independent audio core that FH6 Audio uses
  and other games can reuse: RPM tracking, cycle analysis, resynthesis, granules (alignment, sound model, sweeps,
  loops), wav i/o, MS-ADPCM, FMOD/FSB5 banks, Freesound. See `audiocore/README.md`.
- **Back up everything** (`plugins/fh6_backup.py`), **Crash log /
  roll back** (`plugins/fh6_crashlog.py`) and **Mod manager & health check** (`plugins/fh6_mods.py`).
- **Handling** (`plugins/fh6_handling.py`): live telemetry and tuning advice, surface grip and force feedback editor,
  pack a car.
- **Game settings, weather, sky & time, lights, tyre smoke, HUD, quick start, map, liveries, textures, logos &
  loading screens, parts, pause menu addon**: one plugin each in `plugins/fh6_*.py` with a page in `ui/`.
- **ReShade** (`plugins/reshade.py`, `plugins/reshade_ingame.py`): preset builder, INI editor, live preview and
  in-game testing. *Download all effects* in the editor (`plugins/reshade_packs.py`) shows the list from the
  ReShade installer ("Select effect packages to install") and downloads the ticked packages from GitHub to
  `data/reshade/shaders/<package>/`, so the editor knows every effect. Nothing changes on the game PC.
  *Example presets* loads one of the presets in `reshade/` (listed in `reshade/examples.json`) and can tick the
  packages it needs.
- **FH6 Menu** (experimental, offline only; `plugins/fh6_menu.py`, add-on in `addons/fh6-menu/`): an in-game mod menu
  as a ReShade add-on (F2) with live telemetry, an automatic address finder with pointer chains, teleport and
  freezing values. Installing asks you to confirm a ban warning; it only writes its own files next to ReShade. No
  credits, cars or garage, and nothing that bypasses anti-cheat.
- **GTA satellite map** (`plugins/gta_satmap.py`, recording in `addons/gta-menu`): F2 › *Record satellite map* flies a
  top-down camera over a grid (from the `satmap` line in `modlab-gta-menu.txt`, `SATMAP` in `plugins/gta_menu.py`) and
  saves one cropped screenshot per tile in `Gameface/Binaries/Win64/modlab-satmap/`. The map page fetches them, measures
  the grid step from the overlap (phase correlation, median of all neighbour pairs) and stitches the middle of every
  tile into `data/gta/satmap/<game>/satmap.jpg`. Test: `python tests/test_gta_satmap.py`, `addons/gta-menu/test.sh`.
- **ModLab satellite maps** (`plugins/gta_ownmap.py`, pictures in `assets/gta-maps/`): GTA Map › *ModLab satellite map*
  installs a finished satellite map for GTA III, Vice City or San Andreas as `970-ModLab-Map_P.pak`. The pak is built on
  the server from the picture and the game's own radar files: the sea plane and one land model get the picture (radar
  and pause menu), the other land models are emptied. No map pak from anyone else is used. Test:
  `python tests/test_gta_ownmap.py`. *Sharp map (AI)* makes a far sharper version with the AI worker: the picture
  is upscaled in blocks of 896 px (model `4x-PBRify_UpscalerV4.pth` when the worker has it; resumable, waits when
  the worker is away) and cut into 3 x 3 tiles of 8192 px (San Andreas 4 x 4) in `data/gta/map/sharp/<game>/`. Each
  tile goes on its own land model with its own texture that clamps at its edges; install uses them unless *use the
  sharp map* is unticked. Tiles in `assets/gta-maps/<game>/<row>_<col>.jpg` are used when ModLab made none. API:
  `GET/POST/DELETE /api/gta/map/{game}/own/sharp`, `POST .../own/sharp/stop`, `POST .../own/install` with `sharp`. *Download ready-made* fetches the tested tiles
  from the `gta-sharp-maps-1` release (pinned sha256; `POST .../own/sharp/download` without `url`). Tiles can also come
  from a zip: upload
  (`POST .../own/sharp/import`), a download link to your own storage (`POST .../own/sharp/download`, public
  addresses only) or another ModLab's export (`GET .../own/sharp/export`).
- **Oodle** (`plugins/oodle.py`): the GTA Trilogy DE base paks are compressed with Oodle. `plugins/ue4pak.py` unpacks
  those entries with the official Oodle library, which ModLab is not allowed to ship: on first use it downloads
  `liboo2corelinux64.so.9` (Oodle 2.9.10, arm64: `liboo2corelinuxarm64.so.9`) from the OodleUE mirror on GitHub,
  checks the sha256 and keeps it in `/data/tools/oodle`. Without internet: put the file there yourself or point
  `MODLAB_OODLE_LIB` at it; `MODLAB_OODLE_DOWNLOAD=0` turns the download off. GTA handling reads `handling.cfg` with
  it automatically (and again after a game update); uploading by hand stays as a fallback. GTA Sound uses it for
  sounds stored with Oodle; if the library is not available, those sounds show as *Oodle (library not available)*.
- **GTA bank from recording** (`plugins/gta_bankrec.py`): fills every sample of a GTA Trilogy engine bank (e.g.
  `GENRL/PORSCHE_P`, optionally `_D` too) from one recording of a real car. The RPM is tracked with
  `audiocore.rpmtrack` (idle, on throttle, off throttle), each part is split into engine cycles and
  `gta_bankfit` builds the samples at the pitches of the originals; GTA Sound encodes them. *Make automatically*
  uses the search and scoring rules of the FH6 automatic audio mod (YouTube, stock, right model) and needs no file.
  Replacements only reach the game after *Install* in GTA Sound. Uploads are kept for one day in
  `/data/gta/bankrec`. *Adjust the sound* filters each made sample before it is stored: a low shelf below 220 Hz
  (*more bass*), a cut of spectral peaks that stand more than 6 dB above the other harmonics within ±35 %
  (*tame whine*; circular for loops) and extra gain for the idle and off-throttle samples.
  *Pops and crackles* adds short filtered-noise bursts with a low thump to off-throttle samples (`gta_bankfit.crackle`),
  on top of the engine level. The GTA V automod uses the same steps for a bank rebuilt from a `.awc`, plus an
  *engine layer* weight next to the exhaust layer (`engine_mix`, 0–1).
  In San Andreas the number of a sample fixes its use (`gta_bankfit.sa_role`): in `_P`, `S_000` is acceleration,
  `S_001` the top gear and `S_002` lifting off; in `_D`, `S_000` is revving and `S_001` idle, also for the car you
  drive. So acceleration climbs until the sample ends (the game shifts there), `X_Start` runs at the engine speed of
  `X_Loop`, lifting off always uses the off-throttle recording.
  Every engine sample gets the loudness of the original as the ear weighs it (A-weighting, `gta_audio.level_engine`).
- **GTA own sound per car** (`plugins/gta_audioslots.py`, `addons/gta-audio`): San Andreas links each vehicle model to
  a player (`_P`) and dummy (`_D`) engine bank in a table inside the game's memory, so many cars share one bank (the
  Admiral shares `GENRL/MERC_P` with the Sentinel, taxi and police cars). ModLab can give a car one of the nine engine
  banks that ship with the game but are used by no vehicle (`COUPE`, `DODGE`, `FORD_T`, `HONDA`, `MONSTER`, `PADDY`,
  `SALOON`, `SPORT`, `ATV`); that slot is then filled like any bank. *Install slots* puts `modlab_gta_audio.dll`, the
  CLEO Redux script `modlab-gta-audio[mem][dll].js` and the list `modlab-gta-audio.txt` in
  `Gameface/Binaries/Win64/CLEO` (with a backup). At game start the script points those models at their slot, only
  when the table still holds the expected original banks. The executable is never changed. Table data (from
  gta-reversed, layout checked on the Definitive Edition) is in `plugins/gta_audio_sa_banks.json`. Experimental.
- **GTA engine synth** (`addons/gta-engine`, `plugins/gta_engine_pack.py`): replaces the engine sound of a car in San
  Andreas instead of its samples. Not yet tested in the game; ModLab cannot install it yet. Three parts:
  - `engine_core.h`, plain C++17 without Windows or game calls. It reads a pack (`.mle`: settings of the engine and
    gearbox, then layers of 16-bit recordings with the position, length and engine speed of each engine cycle), works out
    engine speed, gear and load, and mixes the layers in phase. A game that reports its own engine speed can pass it in.
  - `modlab_gta_engine.cpp`, the DLL: plays the synth through WASAPI in its own thread, reads the keyboard, and fades out
    when it hears nothing from the script for 0.2 s or the game is not in front. Packs are `modlab-engine\<model>.mle`.
    While its sound output works, it points the cars in `modlab-engine-mute.txt` at a silent engine bank, in the same
    table in memory as *GTA own sound per car*. When the output fails or the player presses F10, the old banks return for
    cars that appear from then on. If the game ends right after the DLL starts working, the next start skips it once.
    Log: `modlab-gta-engine.log`. Throttle and brake come from the game, the keyboard (W, S and the arrow keys, by place, so also Z on AZERTY) and the controller's triggers
    (XInput). When none of them shows throttle although the car keeps accelerating, the synth works it out from the speed.
  - `cleo/modlab-gta-engine.js`, the CLEO Redux script: passes speed, model, throttle, brake, health, camera and
    "in the air" every frame. It only reads. Commands that the game version does not know are skipped.
  `test/render.cpp` renders a drive (`.csv`) to sound on a PC without the game. `tests/test_gta_engine.py` tests packs,
  synth and script with generated recordings. The repository holds no recordings from games or videos.
- **GTA sound pack** (`plugins/gta_soundpack.py`, `ui/gta-soundpack.html`): inventory of all sounds of San Andreas,
  read only. Banks are grouped by their name from the original game. Sample rate, channels, length and loop come from
  the sound files: a background job, started per group, reads them once from the base pak and keeps them in
  `data/gta/soundpack/sa/scan.json`, also when it is stopped; the next run continues, and a game update starts it
  again. An unreadable sound is listed with the reason and does not stop the rest. Files without sound of their own are
  counted apart: `Bank_*` and `PAK_*` are lists, and `S_001` next to `S_001_Start`/`S_001_Loop` is a cue. Voices and radio are marked as staying original. Which `SCRIPT` banks hold speech is inferred from their names: only
  the banks in `SCRIPT_FX` count as effects. The names next to the sound numbers (`plugins/gta_sa_sounds.json`) come from
  the original game and only show when the number of sounds matches. API: `GET /api/gta/soundpack/sa/inventory`,
  `GET .../bank?bank=`, `POST .../scan` (`group`, `fresh`), `POST .../scan/cancel`, `GET .../report.json|md`.
  Tests: `python tests/test_gta_soundpack.py`, `python tests/test_ui_gta_soundpack.py`.
- **GTA V automod: cook kit** (`plugins/gta_cookkit.py`, `plugins/ue4asset.py`, `plugins/gta5/fbx.py`,
  `addons/unreal/`): builds `ModLab-cook/<car>/` next to the game: UE 4.26 project `Gameface`, `modlab/car.fbx` on the
  original skeleton (bone names, hierarchy and material slots read from the cooked `SKR_<car>(_skel)` files), textures,
  `vehicle.json`, `cook.bat`/`cook.ps1` (import with `cook_vehicle.py`, cook WindowsNoEditor `-unversioned`, UnrealPak
  with `../../../Gameface/Content/...` paths into `out/`). The automod installs `out/*.pak` through Replace cars.
  Cooking must run on Windows: DirectX (PCD3D_SM5) shaders cannot be compiled by the Linux editor.
  Test: `python tests/test_gta_cookkit.py`.
  *Helper* (`addons/unreal/helper/`): `install-helper.bat` copies the helper to `%LOCALAPPDATA%\ModLab\helper` and
  starts it at logon; it writes `<game>/ModLab-cook/helper.txt` every 5 s and cooks a kit when ModLab puts
  `request.txt` in it, with only its own copy of the project and scripts; status in `out/state.txt`, `out/done.txt`.
- **GTA mod menu** (experimental; `plugins/gta_menu.py`, add-on in `addons/gta-menu/`): F2 opens a mod menu used with
  the arrow keys (spawn any vehicle, player, weapons, world, teleport); F1 the cheat menu. The add-on queues commands
  and a CLEO Redux script (`CLEO/modlab-menu[mem][dll].js`) runs them with the game's script commands. Needs the ASI
  loader and CLEO Redux (`plugins/gta_prereq.py` installs both). Single player only.
- **AI assistant** (`plugins/ai_*.py`): Ollama or a cloud API on the AI server, with a queue and a GPU window.
- **Admin** (`ui/admin.html`): *About & updates* (`plugins/self_update.py`) shows the current and latest version, the
  changelog of every newer release (GitHub releases), the sponsor buttons and an **Update** button with a live log.
  The button works when ModLab runs the GitHub image and has the Docker socket (`compose.update.yaml`): a helper
  container from ModLab's own image pulls the new image, recreates the container with the same settings and rolls
  back if the new one does not keep running. Built yourself, no socket or ClusterForge (`MODLAB_INSTALL=clusterforge`
  or a `clusterforge` label): the page shows the commands and the button stays off. *Crash log* (`plugins/crashlog.py`):
  unexpected server errors, 500 responses and JavaScript errors of the pages in `data/crashlog/crashlog.jsonl`
  (secrets masked, no query strings), view, export, clear, switch off, and a pre-filled bug report on GitHub. Test:
  `python tests/test_admin.py`.

ModLab never writes game files without a backup first, and refuses to install while `forzahorizon6.exe` is running.

### Turning on FH6 telemetry

In FH6: Settings → HUD and Gameplay → Data Out = On, IP = the machine running ModLab, port 5685
(`MODLAB_TELEMETRY_PORT`, 0 = off). `compose.yaml` opens UDP 5685; if the server has a firewall, allow UDP 5685
from the game PC.

## Zip method 22 (original game zips)

The EngineSynth zips in FH6's `media` folder use zip method 22. That is not ordinary compression but Forza's own
encryption. ModLab deliberately does not extract it and shows a clear message. Ways to work:

1. the same engine from `mediapc` (mod versions are ordinary Deflate zips; the game gives `mediapc` priority);
2. an existing mod zip as the base;
3. only the car's XML files plus your own recordings.

Ordinary zip methods (Stored, Deflate, Deflate64, BZip2, LZMA, Zstandard) are read (`vendor/fh6synth/ziputil.py`).

## Architecture

```
/srv/modlab/
├── app.py              # FastAPI: jobs, uploads, plugin registration, security headers, static UI
├── plugins/            # one module per tool (register(app, C)); plugins/fh6audio/ = FH6 Audio in one plugin
├── audiocore/          # game-independent audio core (RPM, resynthesis, granules, codecs), /app/audiocore
├── ui/                 # static frontend; i18n.js + i18n-en.js = Dutch/English
├── vendor/fh6synth/    # FH6 audio CLI tool (EngineSynth), copied into the container as /app/tools/fh6synth
├── tests/              # python tests/smoke_test.py and tests/test_*.py
├── Dockerfile
├── compose.yaml        # also used by the one-line installers (prebuilt image)
├── docs/               # install.sh, install.ps1, install guides
└── data/               # runtime (gitignored): modlab.db, uploads/, jobs/, banks/, reshade/, audio-library/
```

## Installing from source (git checkout)

The container starts as root only to make `./data` writable for its app user (uid 10001), then drops root.
A `data` folder that Docker created as root therefore works without a manual `chown`.

```bash
# 1. Secrets
echo 'FREESOUND_API_KEY=your_key' > /srv/modlab/.env
chmod 600 /srv/modlab/.env

# 2. Build & start
cd /srv/modlab
MODLAB_VERSION=$(git describe --always --dirty) docker compose up -d --build
docker compose logs --tail 20
```

Optional: `MODLAB_GAME_REF=/path/to/game` (read-only) if the game folder is mounted locally instead of via SMB.

ReShade effects for the effect list: open the ReShade editor and click *Download all effects*. Shader folders
you put in `data/reshade/shaders/<name>/` yourself keep working next to the downloaded packages.

## Running locally without Docker

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # ffmpeg must be installed
MODLAB_DATA=./data .venv/bin/uvicorn app:app --port 8000
.venv/bin/python tests/smoke_test.py                                   # quick self-test
```

## Behind Nginx Proxy Manager + Authentik

ModLab has a built-in login (`MODLAB_AUTH=local`, the default: password plus authenticator code, sessions of 7 days,
`MODLAB_SESSION_HOURS` changes that). Behind NPM with Authentik you can keep both, or let Authentik do the login alone
with `MODLAB_AUTH=off`. The in-game FH6 menu reads `/api/tele/live` without a login (only live telemetry);
`MODLAB_AUTH_PUBLIC` (comma-separated paths) changes that list. Over HTTPS the session cookie is marked `Secure`
automatically (also via `X-Forwarded-Proto`); `MODLAB_COOKIE_SECURE=1` forces it.

The container listens on port 8000 on all interfaces, so NPM can reach it from another CT or VM. That also means every
device that can reach port 8000 reaches ModLab without passing NPM. With the built-in login that is fine; with
`MODLAB_AUTH=off` it is not, so proxy mode needs a shared secret:

- `.env`: `MODLAB_AUTH=off` and `MODLAB_PROXY_SECRET=<long random value>` (for example `openssl rand -hex 32`);
- NPM, Advanced tab of the proxy host: `proxy_set_header X-ModLab-Proxy-Secret "<same value>";`
- without the header ModLab answers 403; without `MODLAB_PROXY_SECRET` it answers 503 with this explanation.
  `MODLAB_AUTH_INSECURE=1` turns the check off, only for a port nothing but the proxy can reach.

Also recommended in both modes:

- `MODLAB_ALLOWED_HOSTS=modlab.example.org,<IP of the CT>`: ModLab only answers those host names, which stops DNS
  rebinding (a website pointing its own name at ModLab's address);
- `MODLAB_TRUSTED_PROXIES=<IP of NPM>`: the login brake then sees the real client address instead of NPM's;
- publish port 8000 only where the proxy needs it: `127.0.0.1:8000:8000` when NPM runs on the same host
  (`MODLAB_PORT=127.0.0.1:8000`), otherwise a firewall rule that only lets NPM in.

Proxy Host in NPM:

- Forward Hostname/IP: the IP address of the CT or machine running ModLab, port `8000`, scheme `http`;
- SSL: Let's Encrypt certificate, Force SSL on;
- connect Authentik as for your other services (forward auth via the outpost, Advanced tab);
- in the same Advanced tab, for long build jobs and audio playback:

```nginx
proxy_read_timeout 3600s;
proxy_buffering off;
```

Uploads up to 2 GB work with NPM's default setting (`client_max_body_size 2000m`). Do not open port 8000 directly in
your router: from outside, everything goes through NPM and Authentik.

### Security headers

ModLab sends its own security headers, so a standalone installation without NPM is protected too:
`Content-Security-Policy` (scripts and styles only from ModLab itself, `frame-ancestors 'self'`, `object-src 'none'`),
`X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
`Permissions-Policy` (no camera, microphone, location, payment, USB) and `Cross-Origin-Opener-Policy: same-origin`.
A header the proxy already set is left alone. `MODLAB_CSP` replaces the CSP; `MODLAB_SECURITY_HEADERS=0` turns them
all off. TLS/HSTS belongs to the proxy, not to ModLab.

**Requests from other sites (CSRF).** Behind Authentik the browser also sends the login cookie when a page on another
site posts a form to ModLab. ModLab therefore refuses every writing request (POST, PUT, DELETE) that a browser marks as
coming from another site (`Sec-Fetch-Site: cross-site` or `same-site`, or an `Origin` that is not the ModLab host).
ModLab's own pages, `curl`, scripts and the AI worker keep working. `MODLAB_ALLOWED_ORIGINS` (comma-separated, for
example `https://tools.example.com`) allows extra origins; `MODLAB_CSRF_CHECK=0` turns the check off.

**Upload limit.** `/api/uploads` accepts files up to `MODLAB_MAX_UPLOAD_MB` (default 4096 MB); larger files get a 413
and leave nothing behind on disk.

**API documentation.** The interactive API pages (`/docs`, `/redoc`) and `/openapi.json` are off by default, because
they list every route to anyone who can reach ModLab. Set `MODLAB_API_DOCS=1` to turn them on, for example on a test
installation or for an API scan.

**security.txt.** `/.well-known/security.txt` (RFC 9116) points to the private vulnerability report form of the
repository.

## Updating (your data stays)

Your data (banks, jobs, recordings, settings, `modlab.db`) is in `./data` next to `compose.yaml`. That folder is
not in git and stays in place when you update:

```bash
cd /srv/modlab
git fetch origin && git checkout main && git pull
MODLAB_VERSION=$(git describe --always --dirty) docker compose up -d --build
```

`MODLAB_VERSION` sets the version/commit shown at the top right of every page (and in `/api/version`). Without it the
build still works, but the UI shows "version unknown".

### Screenshots for docs/GitHub

Open a page with `?mask=1` (e.g. `/fh6-backup.html?mask=1`): IP addresses, `smb://` and `\\server\share` paths and
domain names are replaced on screen by sample values, and saving/installing is disabled in that mode. Nothing changes
in the real configuration. `?mask=0` turns it off again (the choice is kept per browser).

## Development

Test UI changes without a rebuild:

```yaml
# in compose.yaml under volumes:
volumes:
  - ./data:/data
  - ./ui:/app/ui:ro
```

Then `docker compose restart modlab` is enough.

Adding a plugin: create `plugins/<name>.py` with `ID`, `NAME`, `OPS` and a `register(app, C)` function, and add it to
the import list in `app.py`. New Dutch text on a page with `data-auto` needs an entry in `ui/i18n-en.js`; server
messages can also send an `*_en` field.

