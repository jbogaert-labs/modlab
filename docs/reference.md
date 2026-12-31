# Reference

*English · [Nederlands](reference.nl.md)*

Details for advanced users and developers: what each tool does, how ModLab is built, running from source and behind a reverse proxy.

## What it does

ModLab puts a set of modding tools behind one web page. The start page has a card per part: Forza Horizon 6, GTA
Trilogy, ReShade, the AI assistant, game PC control, the mod catalog and Unreal Engine. Every page is available in Dutch
and English: use the NL/EN button at the top right (the choice is stored per browser).

Each entry says what the tool does first and names the code and its test at the end. Tools marked *experimental* are not
confirmed in the game yet.

### Rules every Forza Horizon 6 tool follows

- Files in the game's own `media/` folder are never overwritten. ModLab writes its own version in `mediapc/`, which the
  game prefers. The one exception is the experimental *in place* mode of Map, which keeps the original and writes it back.
- Before each write there is a backup, on the game PC in `ModLab-backups/` next to the game folder or, for *Sound per car*,
  on the ModLab server. Every tool can put back what was there.
- Nothing is written while `forzahorizon6.exe` is running.
- Encrypted files (such as `gamedbRC.slt`, which holds the real car data, prices and PI) are not decrypted. ModLab shows
  them as not readable.
- New zips are added to `zipmanifest.user.xml`, because the mod loader only loads zips from that list.
- *My own copies* lists everything ModLab placed in the game, per kind.

### Forza Horizon 6: sound

**FH6 Audio** is one plugin with one menu on every audio page: *My cars*, *New mod* and *More* (sound per car, effect
sounds, radio, automatic audio mod, simulator, workbench, bank review, library, old automod and the connection to the
gaming PC).
Code: `plugins/fh6audio/`, menu `ui/fh6-audio-menu.js`. The game-independent part (RPM tracking, cycle analysis,
resynthesis, granules, wav, MS-ADPCM, FMOD banks, Freesound) is in `audiocore/`, so other games can use it too.

- **My cars**: the list of cars with their own engine sound and one page per car with five steps: Recording, Cut,
  Build, Listen, In the game. `GET /api/fh6audio/cars` and `/api/fh6audio/cars/{code}` combine the builds, the installs
  with their backups, the car list and the stored checks (`jobs/<id>/cfg/checks.json`), without reading the gaming PC.
  Code: `mycars.py`, `ui/fh6-mycars.html`, `ui/fh6-audio-steps.js`.
- **The five steps**: pick a recording (your own wav, Freesound or YouTube), analyse the RPM curve, cut Idle, Acc and Dec
  pieces, build loops and granules, compare with the original and install, including `zipmanifest.user.xml`. *Dec louder
  (dB)* in the Cut step (default +6) makes the off-throttle sound louder than in the original balance, where it is about 3 dB
  below on-throttle and hard to hear; 0 keeps the original balance. An existing build can be rebuilt with another value.
  Code: `workshop.py`, `workbench.py`, `plugins/fh6_cars.py` and the command line tool `vendor/fh6synth`.
- **Recording search** (step Recording): search terms per role (Acc, Idle, Dec) with the model of the car. Results get a first
  score from title, channel and length, with badges such as onboard, music, talking, aftermarket exhaust and Doppler.
  Tuned cars lose points: 20 for a stage 1-3 tune, a remap, E85 or more power in the title than the factory figure, and
  30 for another exhaust; *also aftermarket* turns that off. *Recommended for this car* shows reviewed videos and the
  recordings of earlier builds. Preferred channels raise the first score; the list starts empty on a new install and you
  fill it with *Edit* on that card. An install from before keeps its list. After the download each role gets a score and the best piece as a proposal; *Apply and
  cut* uses it at once. The button for gentle acceleration (1000-3500 rpm) helps with turbo cars, where full-throttle
  recordings often only start to be usable around 3700 rpm. Code: `recsearch.py`; tests: `tests/test_fh6_recsearch.py`,
  `tests/test_ui_recsearch.py`.
- **Long recordings** (up to 30 minutes) are analysed in the background with a progress bar. Heavy analyses share a memory
  budget and wait for each other above it: the memory of the machine minus 700 MB, at most 2000 MB, or the value of
  `MODLAB_ANALYSIS_MB`.
- **Sound per car**: a table of all cars with their Engine, Exhaust and Intake sound per upgrade level, plus Backfire,
  TurboBOV, GearCrack and Limiter. *Assign uniquely* gives each car its own combination within the same engine type, with a
  fixed seed so the result can be repeated; cars you set by hand stay as they are. Only changed files are written to
  `mediapc/Audio/ModularCars`. Export and import as CSV to apply it again after a game update. Code: `sounds.py`; test:
  `tests/test_fh6_sounds.py`.
- **Radio**: installs the mod **FH6 Universal Radio** (by g0ldyy, GPLv3): your own station through Streamer Mode with
  YouTube links, internet radio, your own music, Spotify and Jellyfin, with a dashboard on port 8420 of the game PC.
  Version 1.1.10 is included unchanged in `vendor/universal-radio/`, with its licence and source link; upload a newer
  release zip on the page. A `version.dll` of another mod is only replaced after you confirm, and your settings in
  `fh6-radio/config.toml` stay. Code: `radio.py`; test: `tests/test_fh6_radio.py`.
- **Effect sounds**: horn, blow-off valve, backfire, gear crack and limiter from the FMOD banks. Keep the original, use your
  own recording or take a sound from another bank of the game. Code: `fxsounds.py`; test: `tests/test_fh6_fxsounds.py`.
- **Car search**: the search box in Sound per car, Handling, Textures and the car list matches every word against the car
  code, the make (AUD = Audi) and the engine names: `audi r8`, `nissan`, `v10`. Code: `ui/carsearch.js`; test:
  `tests/test_carsearch.py`.

### Forza Horizon 6: driving and telemetry

- **Handling**: live telemetry through the official Data Out (UDP) with tuning advice, an editor for grip and steering
  feel per surface (`NatalSurfaceTypes.xml`) and force feedback per wheel, and *Pack and install* for a car folder. Shows
  the difference with what the game uses now before it writes. *Per car* lists the cars with their own zip or engine xml in
  `mediapc`. *Tuning sheet* gives advice per car for the game's tuning menu (tyres, alignment, anti-roll bars, springs,
  damping, aero, brakes, differential, final drive) with the reason, exported as CSV, JSON or a printable page; it changes
  no game files. Code: `plugins/fh6_handling.py`, `fh6_handling_overview.py`, `fh6_tuning.py`; tests:
  `tests/test_fh6_handling.py`, `tests/test_fh6_handling_game.py`.
- **Telemetry 2.0**: a phone dashboard (revs with shift light, gear, speed, pedals, G-forces, tyres, lap and delta), rides
  with the driven line and CSV export, laps from a race or over your own start/finish line in free roam, the difference to
  your best lap over the same distance, and the line on the map tiles after you match 2-3 points. Changes no game files.
  Code: `plugins/fh6_telemetry2.py`, `ui/fh6-telemetry.html`, `ui/fh6-dash.html`; test: `tests/test_fh6_telemetry2.py`.
- **Parts & tuning**: the *rim swapper* (experimental) gives rim X the model of rim Y, for looks only, installed or as a
  package to place yourself. *Parts per car* reads `Manifest.xml` from the car zip. The *tune calculator* gives starting
  values from weight, balance, drivetrain, goal and the slider ranges of the game. Code: `plugins/fh6_parts.py`; test:
  `tests/test_fh6_parts.py`.
- **FH6 Menu** *(experimental, offline only)*: an in-game mod menu as a ReShade add-on (F2) with live telemetry, a finder
  for the addresses of position, RPM and speed with pointer chains, teleport, and reading, writing and freezing values.
  Installing asks you to confirm a ban warning, and the menu can be switched off (`.off`) for online play. It only writes
  its own files next to ReShade. No credits, wheelspins, cars or garage, and nothing that bypasses anti-cheat. Code:
  `plugins/fh6_menu.py`, `addons/fh6-menu/`; tests: `tests/test_fh6_menu.py`, `addons/fh6-menu/test.sh`.

### Forza Horizon 6: looks

- **Textures**: view textures (`.swatchbin`) from unencrypted zips, mainly `media/Cars/<car>.zip` and
  `media/WeatherTextures.zip`. Export as PNG, replace with your own PNG or upscale 2x/4x (Lanczos, or AI through the GPU
  container in `upscaler/`), also for a whole car. ModLab writes the texture back in its own format (BC7, BC5, BC4, BC3,
  BC1, R8 or RGBA8) with new mip levels. *Upscale all* first shows a plan with the number, size and extra video memory.
  Loose car textures are not confirmed in the game yet: use *Trial: put only this one in the game* first. Xbox textures and
  encrypted zips are only recognised. Code: `plugins/fh6_textures.py`, `fh6_textures_format.py`; test:
  `tests/test_fh6_textures.py`.
- **Paint jobs**: a library of all vinyl shapes and decals from `media/Livery`, to download. The *vinyl planner* turns a
  picture into ellipses and rectangles, with a step list to build it yourself in the game's editor and a checklist mode; it
  puts nothing in the running game. *Own decals* (experimental) replaces a decal texture. Your own vinyl groups and
  liveries are in the encrypted save or online, so ModLab cannot read them. Code: `plugins/fh6_livery*.py`; test:
  `tests/test_fh6_livery.py`.
- **Logos & loading screens**: replace the splash screen, interface pictures and loading videos. Through the API
  (`POST /api/branding/library/upload {"upload": path}`) only a path in the container under `/data` works, as
  `POST /api/uploads` returns it. Code: `plugins/fh6_branding.py`; test: `tests/test_fh6_branding.py`.
- **HUD and button icons**: finds button and HUD textures by name, replaces Xbox buttons with PlayStation-style icons drawn
  for ModLab, and colours the HUD and gauges. Code: `plugins/fh6_hud.py`; test: `tests/test_fh6_hud.py`.
- **Lights**: brightness per lamp group, LED or bulb behaviour, blink rate and emergency brake light for all cars
  (`DefaultLightControllers.xml`), and colour and strength of the headlights and tail lights per car (experimental; from
  `LightPresets.bin` in the car zip). Code: `plugins/fh6_lights.py`, `fh6_lights_build.py`, `fh6_lightpresets.py`; test:
  `tests/test_fh6_lights.py`.
- **Tyre smoke & spray**: more or less, longer, larger or coloured smoke, dust, spray, snow, mud and debris. The file
  format is not documented, so ModLab recognises values by name and place; presets are factors on the original and do not
  add up. Code: `plugins/fh6_tirefx.py`; test: `tests/test_fh6_tirefx.py`.

- **Map**: another look for the world map per season and a car as the player icon on the minimap. The map is installed as a
  full zip with a line in `zipmanifest.user.xml`. Code: `plugins/fh6_map.py`; test: `tests/test_fh6_map.py`.
- **Effects (PopcornFX)** *(experimental)*: change numbers in exhaust flames, backfire, sparks and rain, or replace an effect
  with another one from the game. Code: `plugins/fh6_fxvalues.py`; test: `tests/test_fh6_fxvalues.py`.

### Forza Horizon 6: weather, settings and menus

- **Weather God**: visible lightning, thunder, rain and wind, the chance of each weather type per season and special storms
  (experimental), through `WeatherManager.ppr` and `StormEffects.xml`. Can also install a weather mod from a zip unchanged.
  Code: `plugins/fh6_weergod.py`, `fh6_weergod_build.py`, `fh6_ppr.py`; test: `tests/test_fh6_weergod.py`.
- **Sky & time** *(experimental)*: sky, fog, sun, moon and clouds over the day (`TimeOfDay_Brio.ppr`), with presets, sliders
  that show how many fields they touch, and your own rules. Whether the game loads a `.ppr` from `mediapc` is not confirmed
  yet. Code: `plugins/fh6_lucht.py`, `fh6_lucht_build.py`; test: `tests/test_fh6_lucht.py`.
- **Game settings**: the graphics menu and hidden values (field of view per camera, mirrors, cubemaps) and the plain XML
  files for weather, time and rendering. Edits single values, so layout and comments stay. *Presets*: Realistic, Spectacle,
  Clear view, Cinematic, Lighter on the PC, and your own. *AI help*: describe a problem in plain language; the model
  proposes changes from X to Y with an explanation, ModLab checks them, and nothing changes until you confirm. Code:
  `plugins/fh6_settings.py`, `fh6_settings_presets.py`, `ai_settings.py`; tests: `tests/test_fh6_settings.py`,
  `tests/test_fh6_settings_presets_ai.py`.
- **Quick start**: replaces the intro videos with an empty Bink 2 video (made once with RAD Video Tools and uploaded) or the
  shortest video of the game. Code: `plugins/fh6_quickstart.py`; test: `tests/test_fh6_quickstart.py`.
- **Pause menu add-on**: your own tab (up to 10 tiles) and pages (up to 9 cards each) in the pause menu, on top of the
  Season Changer mod, which must be in `mediapc/`. Cards change season, weather, time and traffic only outside a network
  session. Can also install a menu mod from a zip unchanged; `.dll` and `.exe` files are refused. Code:
  `plugins/fh6_addon.py`, `fh6_addon_build.py`; test: `tests/test_fh6_addon.py`.

### Forza Horizon 6: backups and mod health

- **Backup all**: a full copy of `mediapc/Audio/EngineSynth`, `mediapc/Audio/ModularCars` and `zipmanifest.user.xml`
  (optionally the car zips in `media/Cars`, about 17 GB) with a sha256 list. Restore first makes a backup of the current
  state and puts back only the files that changed. Code: `plugins/fh6_backup.py`; test: `tests/test_fh6_backup.py`.
- **Crash log**: game crashes with error code and module, next to what ModLab changed just before, and one button to undo
  everything since a chosen moment. Code: `plugins/fh6_crashlog.py`; test: `tests/test_fh6_crashlog.py`.
- **Mod manager & health check**: a read-only check of `mediapc/` and `zipmanifest.user.xml`: broken XML or `.ppr` files,
  lines that do not match their zip, zips without a line, missing zips, empty files, leftovers and conflicts between mods.
  Installs community mods from a zip unchanged, on/off/remove, with a backup of what was there. Never writes to `media/`
  and never installs `.exe`, `.dll` or scripts. Code: `plugins/fh6_mods.py`; test: `tests/test_fh6_mods.py`.

### ReShade

**Preset builder** with an INI editor, live preview and in-game testing. *Download all effects* shows the list of the
ReShade installer and downloads the packages you tick from GitHub to `data/reshade/shaders/<package>/`, so the editor knows
every effect; nothing changes on the game PC. A package that fails does not stop the rest, and your own folders stay.
*Example presets* loads a preset from `reshade/` and ticks the packages it needs. Code: `plugins/reshade.py`,
`reshade_ingame.py`, `reshade_packs.py`; tests: `tests/test_reshade_packs.py`, `tests/test_reshade_examples.py`.

### AI assistant (optional)

Settings per tool (ReShade, engine sound, textures): on or off, provider (a local **Ollama** server, or a cloud API from
Anthropic or an OpenAI-compatible service), model and a fixed instruction. A cloud key is stored encrypted and only its
last four characters are shown.

- All AI jobs go through one **queue** with one GPU job at a time and a **GPU window**: always, between two times, certain
  minutes of each hour, or never, plus a pause button for gaming. Before a worker job ModLab checks the free video memory
  (2500 MB by default) and waits when there is too little. When the AI server is off, jobs can wait for it.
- **ReShade generator**: a description becomes a new preset or a changed copy, with a diff. The model picks from a small
  set of effects and ModLab keeps the values within their limits.
- **Engine sound**: a description becomes search terms, a recording per role and a mix, saved as a plan.
- **Clean recordings**: *AI processing* removes voices (Demucs) and noise while building. The build uses a cleaned copy and
  the original stays.
- **Textures**: upscaling through the AI worker in `upscaler/`. To set it up: `upscaler/DEPLOY.md`.

Code: `plugins/ai_*.py`, `ui/ai.html`; test: `tests/test_ai_assistant.py`.

### GTA Trilogy: Definitive Edition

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
- **GTA engine synth** (`plugins/gta_engine.py`, `ui/gta-engine.html`, `addons/gta-engine`, `plugins/gta_engine_pack.py`):
  replaces the engine sound of a car in San Andreas instead of its samples.
  - *Every car at once* needs one click. `plugins/gta_engine_library.json` has recipes for 154 cars, bikes, lorries and buses:
    which of 57 free recordings on Freesound (CC0 or CC BY) make up each of 41 voices, where every engine cycle starts, and the
    engine speeds, gears, pitch and level of each car. The repository holds no sound of them. ModLab downloads the previews
    (70 MB, no account needed), cuts the voices (`plugins/gta_engine_library.py`), keeps those in `data/gta/engine/voices` and
    deletes the downloads. When a recording cannot be reached, the other voices are still made and a new click fetches only what
    is missing. The gears follow the top speed of each car in your own game. Untick a car to keep the sound of the game; a sound you
    made for a car always wins. The page lists the makers and licences: name them when you share the finished packs.
  The steps for a sound of your own:
  1. *Make a sound*: choose a car of the game and give the name of the real car. ModLab searches YouTube with the same
     rules as *Bank from recording*, or uses a recording you upload. It fetches six videos of 20 seconds or more, and up to ten while a part or
     enough idle is missing (videos with an idle or cold start in the title first), cuts every pull, lift-off and idle in them into engine cycles and measures those (`plugins/gta_engine_pick.py`):
     how alike neighbouring cycles are, level jumps, range, clipping, and whether the engine speed fits the firing line. The
     calmest and longest parts win: one long pull, a second pull from another recording as engine layer, a lift-off, and
     several pieces of one idle, preferably of a warm engine and with enough cycles not to hear them repeat. Generations with another engine are not mixed when the titles tell them apart. The log
     names the parts it chose. Expect a few minutes. Without an off-throttle part, a dull copy of the on-throttle part stands in for it.
  2. *Listen and adjust*: a preview of a short drive in the browser, and per car idle and highest engine speed, top speed,
     gears, volume and pops. Packs are kept in `data/gta/engine`; ones that are only in the game are taken over.
  3. *Put in the game*: shows which cars lose the engine sound of the game, then makes a backup and writes the DLL, the
     script, the packs, the list of cars and `980-ModLab-EngineSilence_P.pak`, which makes one engine bank that no vehicle
     uses silent and replaces the two skid sounds of tyres on asphalt (`GENRL/VEHICLE_GEN/S_024` and `S_025`) for every
     car, unless you replaced those yourself. *Switch off* and F10 leave these two in place. If writing fails halfway, everything is put back. *Switch off* renames the script to `.off`; *Restore
     everything* removes all files after a backup and keeps the sounds in ModLab. Needs CLEO Redux (`GTA Menu` installs it).
  API: `GET /api/gta/engine/sa`, `POST .../make`, `GET .../job`, `POST .../job/cancel`, `GET .../demo.wav?model=`,
  `POST .../settings`, `.../remove`, `.../install` (`dry_run`), `.../toggle`, `.../restore`, `.../library/make`,
  `.../library/set` (`on`, or `model` and `use`), `GET .../library/credits`. Tests:
  `python tests/test_gta_engine_page.py`, `python tests/test_ui_gta_engine.py`. Parts of the add-on:
  - `engine_core.h`, plain C++17 without Windows or game calls. It reads a pack (`.mle`: settings of the engine and
    gearbox, then layers of 16-bit recordings with the position, length and engine speed of each engine cycle), works out
    engine speed, gear and load, and mixes the layers in phase. A game that reports its own engine speed can pass it in.
  - `modlab_gta_engine.cpp`, the DLL: plays the synth through WASAPI in its own thread, reads the keyboard, and fades out
    when it hears nothing from the script for a third of a second or the game is not in front. It is silent in the pause menu, in
    cutscenes and while the screen fades. Values glide between two frames, so 20 frames per second give no steps. Packs are
    `modlab-engine\<model>.mle`; a line in `modlab-engine-cars.txt` gives a car a shared voice with its own settings instead.
    A car whose pack cannot be read keeps the sound of the game.
    While its sound output works, it points the cars in `modlab-engine-mute.txt` at a silent engine bank, in the same
    table in memory as *GTA own sound per car*. When the output fails or the player presses F10, the old banks return for
    cars that appear from then on. After three starts in a row that ended in a crash the sound waits, says so on the
    screen, and F10 switches it on. `on=0` in `modlab-engine.ini` keeps it off.
    Log: `modlab-gta-engine.log`. Throttle and brake come from the game, the keyboard (W, S and the arrow keys, by place, so also Z on AZERTY) and the controller's triggers
    (XInput). When none of them shows throttle although the car keeps accelerating, the synth works it out from the speed.
  - *Pops of sports cars*: 25 sports cars have real exhaust pops: one or two at every change up at full throttle, and a crackle
    that dies out after lifting off at high revs. `vendor/gta-engine/pops.pcm` holds 32 of them, cut from
    [sound 457733](https://freesound.org/people/Jonas_Jocys/sounds/457733/) by Jonas_Jocys (CC BY 4.0, edited), and is built
    into the DLL. `cleo/modlab-gta-flames.js` shows a short flame at the exhaust with a hard pop: the muzzle flash of the game,
    without fire or damage. Both can be switched off on the page (`pops=0` and `flames=0` in `modlab-engine.ini`).
  - `tyres.h`, also plain C++17: the tyres of the car the player drives, with or without a sound pack. Slip is worked out
    from how hard the car loses speed (9 to 18 m/s²) how fast it moves sideways and how
    hard it leaves from a standstill; level follows slip, pitch follows speed, and a long slide gets fuller. It cannot tell the surface, so a slide on grass sounds like rubber too. The recording is
    `vendor/gta-engine/tyres.pcm`, 8 s made from [sound 71739](https://freesound.org/people/audible-edge/sounds/71739/)
    on Freesound (CC0), and is built into the DLL. `tyres=` in `modlab-engine.ini` sets the volume (0 to 200);
    installing again sets it back to 100.
  - `cleo/modlab-gta-engine.js`, the CLEO Redux script: passes speed, speed sideways, model, throttle, brake, health, camera and
    "in the air" every frame. It also finds the 24 nearest driven
    cars with a sound within 90 m, from the list of vehicles in memory (both builds of version 1.0.112) or by searching; the DLL plays those with distance, Doppler shift and the `traffic`
    volume of `modlab-engine.ini`. It only reads. Commands that the game version does not know are skipped.
  `test/render.cpp` renders a drive (`.csv`) to sound on a PC without the game. `tests/test_gta_engine.py` tests packs,
  synth and script with generated recordings. The repository holds no recordings from games or videos;
  the only recordings are the tyres (CC0) and the pops (CC BY 4.0).
- **GTA weather** (`plugins/gta_weather.py`, `ui/gta-weather.html`, `addons/gta-weather`): replaces the weather of
  GTA III, Vice City and San Andreas with our own. The page installs the ReShade add-on `modlab_gta_weather.addon64` next to
  `dxgi.dll` after a backup, switches it off and on (`.off` behind the name) and removes it. No file of the game changes.
  Needs ReShade and CLEO Redux (`GTA Menu` installs it). The standard version of ReShade skips add-ons in the folder, so the script `CLEO/modlab-gta-weather[mem][dll].js` loads this one.
  - *Colours*: `tools/sky_table.py` calculates daylight scattered in a clear, hazy, foggy, cloudy or dusty atmosphere
    (air, particles and ozone, with multiple scattering) for every half hour, and writes `sky_table.h`. The add-on writes
    those colours over the ones the game has just worked out for the sky, fog, sun, clouds and ambient light, at the
    brightness that the game has at that moment, a little lower in sunny weather. The log `modlab-weather.log` has both,
    per hour of the game. Everything moves smoothly when the weather changes.
  - *Classic Lighting* has its own green sky light and orange sun, so the add-on switches it off while our weather is on,
    with the function that the options menu uses. The setting of the player is not changed and applies again after F9.
  - *Sky*: the levels of the game have the physical sky of Unreal Engine in them, behind a dome with two painted colours. By
    day the add-on hides that dome and gives the sky the air of the earth, so that sun, sky, clouds and distance get their
    colour together from the height of the sun. The lamp of the game never comes below 30 degrees, so the add-on tells
    the sky the real height of the sun: a low sun lights sky and clouds at sunrise and sunset, and the shadows stay those of the game. At night the dome is back, for the stars and the moon. *Real sky* in the
    overlay switches this off, *Brightness of the sky* sets how light it is.
  - *Clouds*: the game draws real 3D clouds. The sliders *Size*, *Height* and *Ragged edges of the clouds* change their shape
    (1 = as the game has them), in the layer and the material of the clouds; a material that the add-on does not know is
    left alone. They are drawn at a quarter of the resolution. The slider *Sharpness of the clouds* sets the engine variables
    `r.VolumetricRenderTarget.Mode` and `r.VolumetricCloud.ViewRaySampleMaxCount` for sharper edges, which costs some
    frames per second; 0 leaves them to the game. The lamp of the sun also lights the clouds, so at sunset it is gold and
    not deep orange, and pink dusk no longer turns the sky purple.
  - *Order*: at every full hour the add-on chooses the next weather type, by region and hour of the day. Vice City has the
    climate and light of Miami, GTA III those of New York; GTA III has no fog, because the game itself makes clouds of it. Weather that a
    mission, a cheat or the F2 menu holds is left alone. Rain and lightning are those of the game.
  - *ReShade*: `AdaptiveFog.fx` follows the haze and `PD80_01B_RT_Correct_Color.fx` stops removing colour casts, only
    while playing. With the ReShade window open the values of the preset return, so they are never saved in it.
  - *In the game*: F9 switches it off and on, Shift+F9 has ReShade save a picture with and one without it from the same spot, and a short text on the screen tells which weather you see; *Home > Add-ons > ModLab weather* has the sliders. Settings:
    `modlab-weather.ini`, log: `modlab-weather.log`, both next to the add-on. Functions of the game are found by byte
    pattern; when one is missing or not unique, the add-on does nothing and says so.
  - *After a crash*: when the game ends within a minute after loading, the next start goes without the add-on once.
  API: `GET /api/gta/weather/{gta3|vc|sa}`, `POST .../install` (`dry_run`, `lang`), `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_weather.py`, `python tests/test_ui_gta_weather.py`, `addons/gta-weather/test.sh [LibertyCity.exe ViceCity.exe SanAndreas.exe]`.
  Byte patterns and the layout of the colours come from [SkyGfxDE](https://github.com/RAZORRZR0/SkyGfxDE) (MIT).
- **GTA light** (`plugins/gta_light.py`, `ui/gta-light.html`): no longer offered, because it could make the picture flicker. The
  page only takes the add-on of ModLab 1.26.0 out of San Andreas, after a backup. The GTA page shows its card only while the
  add-on is still in the game. API: `GET /api/gta/light/sa`, `POST .../restore`. Tests: `python tests/test_gta_light.py`,
  `python tests/test_ui_gta_light.py`.
- **GTA relief and shine** (`plugins/gta_relief.py`, `plugins/gta_relief_maps.py`, `ui/gta-relief.html`): makes normal maps
  (`_N`) and roughness (green of `_P`) for roads and buildings of San Andreas from the colour textures (`_BC`), and adds the
  parameters `Normal` and `PackedTexture` to material instances without them. Work files are in `gta/relief` in the data
  folder, the result is `964-ModLab-Relief_P.pak` in `~mods`. API: `GET /api/gta/relief/sa`, `.../job`,
  `.../preview.jpg` (`relief`, `shine`, `after`), `POST .../make` (`relief`, `shine`: 0 to 2), `.../stop`, `.../install`
  (`dry_run`), `.../toggle`, `.../restore`, `.../clear`. Tests: `python tests/test_gta_relief.py`,
  `python tests/test_ui_gta_relief.py`.
- **Steering wheel for San Andreas** (experimental; `plugins/gta_wheel.py`, `ui/gta-wheel.html`, `addons/gta-wheel`): drive with a
  real wheel and pedals. *ModLab Wheel* runs on the PC that the wheel is plugged into: the game PC, or the PC on which the game is
  streamed. It is one program without an installer, for Windows (a window, DirectInput) and Linux (a terminal, evdev).
  - *Setting up*: the driver turns the wheel and presses gas, brake and handbrake; the program finds which axis is which, also with
    pedals on their own plug, backwards pedals or two pedals on one axis. A Moza works without setting up.
  - *Network*: small UDP packets on port 47790, 250 a second while driving (`protocol.h`). The driving model
    (`addons/gta-mods/handling`) only listens when `CLEO/modlab-wheel.ini` holds `from = <address>`, and only to that address.
    With two PCs each side needs the address of the other. After 0.25 s without packets the keyboard drives.
  - *Wheel or keyboard*: whichever was used last. A wheel that only lies there sends nothing.
  - *Every other game* (`pad.h`): the program makes a virtual Xbox 360 controller: the left stick steers without steps, the triggers
    are gas and brake, A is the handbrake, B and X change gear. Linux uses uinput, Windows the driver ViGEmBus, which the user
    installs. Moonlight passes the controller on, so the PC that runs the game needs nothing new. Nothing goes to San Andreas
    meanwhile. A wheel left alone for 10 s counts as a stick at rest. A slider skips the dead zone of a game. No force feedback.
    Tested against made-up drivers, not yet against the real ones.
  - *Force feedback*: built, with a limit, a guard for a rim that is thrown round, and pushes that end by themselves after
    0.1 s. It is locked in the programs that ModLab hands out (`FORCE_FEEDBACK` in `version.h`) until it has been proven on real wheels.

  API: `GET /api/gta/wheel/sa`, `POST .../on` (`address`, empty = the game PC), `POST .../off`, `GET /api/gta/wheel/program/{windows|linux}`.
  Tests: `python tests/test_gta_wheel.py`, `python tests/test_ui_gta_wheel.py`, and `test.sh`, `test-linux.sh` and `test-wine.sh` in `addons/gta-wheel`.
- **More mods for San Andreas** (experimental; `plugins/gta_mods.py`, `ui/gta-mods.html`, `addons/gta-mods`): twenty-five mods on one
  page, to install, update, switch off (`.off` behind the name) and remove together or one by one, always after a backup.
  No file of the game changes. Blood, smoke, spray, flame, shore, ground, mirrors, engines, eyes and hair work without CLEO Redux, the rest needs it;
  build mode, the five police mods with stars, fines, prison and hunters, shady business and the phone also need the mod menu (F2).
  - *Build mode* (`modlab-gta-build.js`): walls, floors, stairs and roofs on a grid, made of fence panels that the game has.
    Switched on in F2, where the keys can be changed too. Everything is cleared in missions and before a save is loaded.
  - *Driving model* (`modlab-gta-handling.js`, `modlab_gta_handling.dll`): works out the player's car or lorry in steps of 2 ms,
    with tyres, springs, engine and gears after its real example. Other vehicles and unexpected states go to the game's own model.
    The script also makes the numbers of the game heavier in memory, for traffic too; F2 switches both. Six sliders on the page (-5 to
    5) are kept in `CLEO/modlab-gta-handling.ini`, which the DLL reads when the game starts.
  - *Tougher police* (`modlab-gta-police.js`): faster police, more units and roadblocks, 30% more gun damage and an army after
    half a minute with six stars. Every number is the original one while a mission runs.
  - *Police difficulty* (`modlab-gta-wanted.js`): a bar under the stars, officers on the map while the player is wanted, and three
    levels for how much a crime counts and how long hiding takes. The game keeps the stars; the script only moves the points behind them.
  - *Speed cameras and fines* (`modlab-gta-cameras.js`, `modlab-gta-cameras.json`): `plugins/gta_roads.py` works out the places from the
    road network in the user's own game (`data/paths/NODES*.DAT`) and writes them to the JSON file: seven crossings with traffic lights
    and up to six straight roads per city, and eight roads outside. A fine is paid in F2 within a day of the game. After that
    it is half as much again, and an officer, a wheel clamp and a tow truck follow; the car is bought back at the police station.
    The photo next to the fine comes from a ReShade add-on (`modlab_gta_flash.addon64`): the camera of the game stands at the roadside for a
    few frames while the last picture stays on the screen. Without room for a camera it is what the player sees; F2 switches it off.
  - *Prison* (`modlab-gta-prison.js`): who is arrested with four stars or more goes to the cell of that city's police station, in a film of
    about ten seconds. Then the bail (4,000 to 15,000) is paid, or twelve hours go by when there is too little money.
  - *Corrupt officer* (`modlab-gta-officer.js`): lets the fines of the cameras disappear for a monthly payment, asks for more and can betray
    the player. *Bounty hunters* (`modlab-gta-hunters.js`): come more often the more money and stars the player has or had.
    These five do nothing in missions, put nothing in a save and keep their numbers in `modlab-gta-keep.ini` next to the mod menu.
  - *Shady business* (`modlab-gta-business.js`): labs, heists, smuggling and a race, each with its own switch in F2 > Money, which also
    shows the places on the map. Everything starts on a circle on the ground: standing there tells the offer, four seconds take it, stepping
    off and on gives the next one. A lab turns supplies into 20 boxes in 16 minutes, the farm in 32; they are sold to three buyers by van, for
    more in another city, and a gang may attack a full lab. A heist costs a stake (10,000 or 100,000) and pays five times as much; the
    stake comes back when a mission starts before the first truck is open. Prices change every day of the game. What the player owns is in
    `modlab-gta-keep.ini`, not in the save.
  - *Mobile phone* (`modlab-gta-phone.js`, `modlab_gta_phone.addon64`): P takes it out. The ReShade add-on draws the phone, makes the beeps and hears
    the keys; the script does everything in the game. *Call*: two friends come from out of sight, walk along, get in the car, shoot back at who
    hurts CJ or them, and are gone before a mission starts or the game can save. *Police* and *Supplies* show what the cameras, the officer and the
    labs keep in the mod menu, and send them the same orders as F2; supplies cost what they cost on the ring. *Weapons* cost more than in the shop.
    The picture (`assets/gta-mods/phone.png`, drawn by `addons/gta-mods/phone/picture.py`) goes along as `CLEO/modlab-gta-phone.rgba`.
  - *Fighting styles* (`modlab-gta-fight.js`): K chooses boxing, kickboxing, karate, taekwondo or MMA, in combinations of moves that
    the game has. The own style is kept in the save and put back inside buildings, so save in a house before removing the mod.
  - *Cracks in walls* (`modlab-gta-impact.js`, `modlab_gta_impact.dll`, `956-ModLab-Impact_P.pak`): a crack, dust and sparks where a
    vehicle hits a wall. `CLEO/modlab-gta-impact.ini` sets how many, how long and from which speed.
  - *Dry under bridges* (`modlab-gta-shelter.js`, `modlab_gta_shelter.dll`): the script looks for a roof above and around the camera
    and the DLL tells the rain of the game where it ends.
  - *New blood* (`993-ModLab-Blood_P.pak`): darker pools and footprints. *Clean screen* (`modlab-gta-hud.js`): Shift+H hides the HUD.
  - *Thicker tyre smoke*, *Shorter spray* and *Visible muzzle flash* (`983-ModLab-TireSmoke_P.pak`, `-WheelSpray_P`, `-MuzzleFlash_P`):
    the effect of the user's own game with a few other numbers (how many particles, how long, how large). Another effect than expected is refused.
  - *Softer shore* and *Grass and sand without repeats* (`985-ModLab-Shore_P.pak`, `985-ModLab-Ground_P.pak`; `plugins/gta_scenery.py`):
    extra instructions in the pixel shaders of the water and of six ground materials. The instructions are ModLab's own and stand in the
    plugin as text; `ue4shader.Program` puts them in. `gta_scenery_shaders.json` lists, by hash, where they go in each shader and which registers
    hold what. A shader that is not in the list means another version of the game: then nothing is written. The shore wins from the water of `984-ModLab-Nature_P.pak`.
  - *Sharp car mirrors* (`951-ModLab-Mirrors_P.pak`): pictures of 1024 instead of 512 pixels, sight of 100 m instead of 50 m, and glass that shows the
    picture without a tint. The live picture needs the highest level of Car Reflections in the game.
  - *Mirror housings in body colour* (`790-ModLab-MirrorHousings_P.pak`; `plugins/gta_mirrors.py`): the triangles around the glass of an outside mirror move to
    a section with the paint of the car. The shape stays, and the list of damaged parts moves along. Replaced cars (`800-ModLab-Car-*`) win.
  - *Better engine blocks* (`972-ModLab-Engines_P.pak`): the engine in the parts picture that most cars share becomes metal with relief. Every other part of
    that picture is copied. It starts from the picture of the highest pak in `~mods`, so install an HD pack for vehicles first.
  - *Natural eyes* (`971-ModLab-Eyes_P.pak`; `plugins/gta_looks.py`): the shared eye materials of CJ, people in the street and most characters get a
    new picture and hardly any shine. The iris keeps its colour and gets a real size (1.06 cm); how large the eyeball is, was measured per material.
  - *Hair with single hairs* (`971-ModLab-Hair_P.pak`): works out the direction of the hair from the colour and the normal map of the game, and
    draws hairs along it in the same colours (2048 pixels, relief 1024). Where there is no clear direction, such as short curly hair, a band or skin, the
    picture stays. Uses up to four processor cores, about 0.5 GB of memory per core and 2 GB of free space in the data folder, goes on in the background and writes to
    the game only at the end. `GET .../job` tells how far it is.
  - *Paks*: made on the spot from the materials and textures of the user's own game and the pictures in `assets/gta-mods`, which
    `addons/gta-mods/pictures.py` calculates. ModLab holds no files of the game.
  - *Safety*: scripts and DLLs check the version of the game first and do nothing with another one.
  API: `GET /api/gta/mods/sa`, `POST .../install` (`ids`, `dry_run`), `.../toggle` (`ids`, `enabled`), `.../settings` (`id`,
  `values`), `.../remove` (`ids`). Tests: `python tests/test_gta_mods.py`, `python tests/test_gta_looks.py`, `python tests/test_gta_scenery.py`, `python tests/test_gta_roads.py`, `python tests/test_ui_gta_mods.py`, `addons/gta-mods/test.sh`.
- **GTA wet roads** (`plugins/gta_wet.py`, `ui/gta-wet.html`, `addons/gta-wet`): makes streets in San Andreas reflect in the
  rain. The page installs the ReShade add-on `modlab_gta_wet.addon64` after a backup, chooses the mode, switches it off and on
  and removes it. Needs ReShade and CLEO Redux, like the weather. No file of the game changes.
  - The game has one decal over the whole map (`BP_WetRoads`) and shows it while it rains, only with *Visuals* on the third or
    fourth setting. The add-on hooks the function that updates it and changes the roughness, metallic, specular and lowest
    opacity of its material. How wet the roads are, and how fast they dry, stays with the game.
  - *In the game*: F7 changes the mode, Shift+F7 saves a screenshot of every mode from the same spot, and *Home > Add-ons >
    ModLab wet roads* has a slider for the strength. Settings: `modlab-wet.ini`, log: `modlab-wet.log`.
  - The function is found by byte pattern and the material by its numbers. When one is not as expected, nothing changes.
    After a crash right after loading, the next start goes without the add-on once.
  API: `GET /api/gta/wet/sa`, `POST .../install` (`dry_run`, `mode`, `lang`), `.../mode`, `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_wet.py`, `python tests/test_ui_gta_wet.py`, `addons/gta-wet/test.sh [SanAndreas.exe]`.
- **GTA night** (`plugins/gta_night.py`, `ui/gta-night.html`, `addons/gta-night`): a wider glow around lamps, neon and
  headlights in San Andreas at night, and beams of light as a choice. The page installs the ReShade add-on
  `modlab_gta_night.addon64` after a backup, chooses the mode, switches it off and on and removes it. Needs ReShade and CLEO
  Redux, like the weather. No file of the game changes.
  - *Glow*: the engine draws its bloom in six sizes; the wide ones weigh more at night. It works on everything bright, so also on
    fire. *Beams*: volumetric fog, which the game leaves off. The lite version uses a coarser grid.
  - Both fade in from 19:30 to 21:00 and out from 5:30 to 7:00. By day, and in the mode of the game, the numbers are those of the game.
  - *In the game*: F5 changes the mode, Shift+F5 saves a screenshot of every mode from the same spot, and *Home > Add-ons >
    ModLab night* has a slider for the strength. Settings: `modlab-night.ini`; log with the frame rate per mode: `modlab-night.log`.
  - Functions are found by byte pattern. When one is not as expected, nothing changes. After a crash right after loading, the
    next start goes without the add-on once.
  API: `GET /api/gta/night/sa`, `POST .../install` (`dry_run`, `mode`, `lang`), `.../mode`, `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_night.py`, `python tests/test_ui_gta_night.py`, `addons/gta-night/test.sh [SanAndreas.exe]`.
- **GTA speedometer** (`plugins/gta_dash.py`, `ui/gta-dash.html`, `addons/gta-dash`): a round dial with speed, engine speed and
  gear in San Andreas. The page installs the ReShade add-on `modlab_gta_dash.addon64` after a backup, sets unit and size,
  switches it off and on and removes it. Needs ReShade and CLEO Redux, like the weather. No file of the game changes.
  - *Engine speed and gear*: from the engine synth when it plays the car (`modlab_engine_dash` in `modlab_gta_engine.dll`).
    Otherwise the same drivetrain model works them out from the road speed, with one set of numbers each for cars, motorbikes and
    trucks. Boats, aircraft, trains and bicycles only show the speed.
  - *In the game*: *F2 > Speedometer* and *Home > Add-ons > ModLab speedometer*. The dial fades out on foot, in cutscenes and in
    the pause menu. Settings: `modlab-dash.ini`; log: `modlab-dash.log`.
  API: `GET /api/gta/dash/sa`, `POST .../install` (`dry_run`, `mph`, `size`, `lang`), `.../settings` (`mph`, `size` 60 to 160),
  `.../toggle`, `.../restore`. Tests: `python tests/test_gta_dash.py`, `python tests/test_ui_gta_dash.py`, `addons/gta-dash/test.sh`.
- **GTA DLSS** (`plugins/gta_dlss.py`, `ui/gta-dlss.html`, `addons/gta-dlss`): the render size of DLSS in San Andreas, and the
  file of DLSS itself. Only for San Andreas 1.0.112.48699928 (both its builds, also that of the Epic Games Store), not for Vice City and GTA III.
  - *Add-on*: the game asks its built-in DLSS plugin in every frame how much of the screen to render. For *Quality* the answer is
    67% of the width and height. The ReShade add-on `modlab_gta_dlss.addon64` changes that one number in memory to 80% or
    100% (DLAA). No hooks, and no file of the game changes. It needs ReShade and CLEO Redux, like the weather.
  - *In the menu of the game* DLSS must be on *Quality*. With another mode, or with DLSS off, the add-on does nothing.
  - *Speed*: DLAA renders 2.2 times as many pixels as Quality, 80% renders 1.4 times as many. New installs start with Quality.
    F3 opens the picture menu of ModLab for the mode (without that menu it changes the mode), and the last choice is kept in `modlab-dlss.ini`. The log `modlab-dlss.log` has the
  - *Safety*: the add-on compares the code of the game first, and stops when something else changes the same number. After
    a crash right after loading, the next start goes without it once.
  - *`nvngx_dlss.dll`*: ModLab does not include or download this file, because the
    [licence of NVIDIA](https://github.com/NVIDIA/DLSS/blob/main/LICENSE.txt) does not allow handing it out separately.
    Download it from [NVIDIA](https://github.com/NVIDIA/DLSS/tree/main/lib/Windows_x86_64/rel) and choose it on the page. ModLab
    accepts only that name, checks the signature of NVIDIA (`plugins/authenticode.py`) and shows the version and SHA-256
    before anything changes. Files of other DLSS parts, such as `nvngx_dlssnr.dll`, are refused. Every replacement makes a backup
    and can be undone, also after several replacements.
  API: `GET /api/gta/dlss/sa`, `POST .../install` (`dry_run`, `mode`, `lang`), `.../mode`, `.../restore`, `.../dll` (form: `file`,
  `dry_run`), `.../dll/restore`. Tests: `python tests/test_gta_dlss.py`, `python tests/test_ui_gta_dlss.py`,
  `addons/gta-dlss/test.sh [SanAndreas.exe]`.
- **GTA rain and thunder** (`plugins/gta_rain.py`, `ui/gta-rain.html`, `addons/gta-ambience`, `assets/gta-ambience`): new sound for
  rain and thunder in San Andreas. The page installs a DLL, a CLEO Redux script and eleven sounds in the `CLEO` folder after a
  backup, sets the volume, switches the sound off and on and removes everything. Needs CLEO Redux. No file of the game changes.
  - The DLL reads the strength of the rain and the moment of the thunder from the game and plays its own sounds through Windows.
    In the memory of the game it turns down the volume of two sound events, rain and thunder; they come back when the layer stops
    or is switched off. The places are found by byte pattern and the volume table by its values: when one is not as expected,
    it is left alone.
  - *In the game*: Shift+F6 switches rain and thunder. Settings: `modlab-ambience.ini`, log: `modlab-gta-ambience.log`. After a
    crash right after loading, the next start goes without the layer once.
  - The same DLL can play sounds of the surroundings (city, sea, wind; F6). ModLab does not install any; lines for them that are
    already in `modlab-ambience/scene.txt` stay.
  API: `GET /api/gta/rain/sa`, `POST .../install` (`dry_run`, `volume`), `.../volume`, `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_rain.py`, `python tests/test_ui_gta_rain.py`, `python tests/test_gta_ambience.py`.
- **GTA film look** (`plugins/gta_camera.py`, `ui/gta-camera.html`, `addons/gta-camera`): film contrast, colours and
  exposure per hour of the day in San Andreas, and an optional soft distance. The page installs the ReShade add-on
  `modlab_gta_camera.addon64` after a backup, chooses the two effects, switches it off and on and removes it. Needs ReShade
  and CLEO Redux. No hooks, and no file of the game changes.
  - The add-on writes the film curve, white balance, gain, exposure and vignette in the post-process volume of the game
    itself, with its own values for day and golden hour. The night keeps the values of the game, unless `night=1`. At strength 0 the values of the game return.
  - *Soft distance* is the distance blur of the engine. It is off after a new installation.
  - *In the game*: F4 switches the look, Shift+F4 the soft distance, Ctrl+F4 saves three screenshots to compare, and *Home >
    Add-ons > ModLab camera* has the sliders. Settings: `modlab-camera.ini`, log with the frame rate: `modlab-camera.log`.
  - The addresses are found by byte pattern. When one is missing, the add-on does nothing and says so. After a crash right
    after loading, the next start goes without it once.
  API: `GET /api/gta/camera/sa`, `POST .../install` (`dry_run`, `film`, `soft`, `lang`), `.../settings`, `.../toggle`,
  `.../restore`. Tests: `python tests/test_gta_camera.py`, `python tests/test_ui_gta_camera.py`,
  `addons/gta-camera/test.sh [SanAndreas.exe]`.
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
- **GTA effect sounds** (`plugins/gta_effects.py`, `ui/gta-effects.html`, `assets/gta-effects`): ready-made weapons,
  collisions, bullet impacts and explosions for the three games. `assets/gta-effects/sounds.json` lists the sounds per
  game and group, and the CC0 recordings they were made from. Installing rebuilds the game's own sound files with the new
  Ogg and writes them to `982-ModLab-Effects_P.pak` in `~mods`, after a backup; the minigun also gets new cues, because
  those hold the lengths of its start and loop. GTA III and Vice City play one file per side without layers, so their
  sounds are complete mixes at the sample rate of the original. `volume` in `sounds.json` names sounds that play louder
  than a file at full scale can: for the car crashes the `Volume` in the SoundWave is doubled (+6 dB). The pak of GTA Sound (`990-`) loads later, so your own
  replacements win. In San Andreas the collisions come with a CLEO Redux script (`addons/gta-effects/cleo`): the game reads
  the start position of a crash sound, a percentage, as milliseconds, so every touch plays nearly all of it. The script
  lowers the weight of the surface "person" in the collision table from 20 to 2, only in the known game version: walking
  into a car is silent, sprinting gives a soft tap, and hitting somebody with a car sounds softer. API: `GET /api/gta/effects/{game}`, `GET .../sound.ogg?sound=`, `POST .../install` (`groups` or
  `remove`, `dry_run` on by default). Tests: `python tests/test_gta_effects.py`, `python tests/test_ui_gta_effects.py`.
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
  loader and CLEO Redux (`plugins/gta_prereq.py` installs both). In San Andreas F3 opens the picture menu with the weather, DLSS,
  film look, night and wet roads that ModLab put in the game. Lines for other mods show only when those run. Single player only.

### Admin

- **Admin** (`ui/admin.html`): *About & updates* (`plugins/self_update.py`) shows the current and latest version, the
  changelog of every newer release (GitHub releases), the sponsor buttons and an **Update** button with a live log.
  The button works when ModLab runs the GitHub image and has the Docker socket (`compose.update.yaml`): a helper
  container from ModLab's own image pulls the new image, recreates the container with the same settings and rolls
  back if the new one does not keep running. Built yourself, no socket or ClusterForge (`MODLAB_INSTALL=clusterforge`
  or a `clusterforge` label): the page shows the commands and the button stays off. *Crash log* (`plugins/crashlog.py`):
  unexpected server errors, 500 responses (not 502-504: the game PC is off or the AI is busy) and JavaScript errors of
  the pages in `data/crashlog/crashlog.jsonl` (secrets masked, no query strings), view, export, clear, switch off, and
  a pre-filled bug report on GitHub. Test: `python tests/test_admin.py`.
- **House style** (on the Admin page; `plugins/appearance.py`): an accent colour, a background picture and a logo, the
  same for every visitor and also on the login page. ModLab has one account, so whoever is signed in can change it; with
  `MODLAB_AUTH=off` that is everyone the proxy lets through. Pictures are PNG, JPEG or WebP (recognised by their first
  bytes, no SVG), up to 1 MB for the logo and 5 MB for the background, and can be read without signing in. Everything
  is stored in the database (table `appearance`), so it is in a backup of the `data` folder. Each part has its own
  button to go back to the default; without any choice ModLab looks as it always did.
- **Dark, light or like the system** (`ui/theme.js`): every visitor chooses with the button at the top right; the choice
  is kept in the browser and dark is the default. The dashboard for the phone (`fh6-dash.html`) is always black.
  Links and borders in the accent colour are made lighter or darker per theme until they reach a contrast of 4.5:1.
  In a page, write colours as `var(--token,#colour)`: `#colour` is the dark theme and `plugins/appearance.py` holds the
  light value of each token. Tests: `python tests/test_appearance.py`, `python tests/test_ui_theme.py`.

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
`MODLAB_SESSION_HOURS` changes that). A session that is not used for 48 hours also ends (`MODLAB_SESSION_IDLE_HOURS`,
0 = no limit). Behind NPM with Authentik you can keep both, or let Authentik do the login alone with `MODLAB_AUTH=off`.

The in-game FH6 menu reads `/api/tele/live` without a login (only live telemetry), and only the game PC gets an answer.
As long as ModLab does not know the game PC, that is the machine ModLab runs on and the local address the telemetry
comes from. `MODLAB_AUTH_PUBLIC` (comma-separated paths) changes which paths are open.

Over HTTPS the session cookie is marked `Secure`, also behind a proxy. `MODLAB_COOKIE_SECURE=1` does that too when
neither the browser nor the proxy says how the page was opened; the installer sets it with `MODLAB_HTTPS=1`. A page
opened over plain `http://` on your own network never gets a `Secure` cookie, because signing in would then fail.

The container listens on port 8000 on all interfaces, so NPM can reach it from another CT or VM. That also means every
device that can reach port 8000 reaches ModLab without passing NPM. With the built-in login that is fine; with
`MODLAB_AUTH=off` it is not, so proxy mode needs a shared secret:

- `.env`: `MODLAB_AUTH=off` and `MODLAB_PROXY_SECRET=<long random value>` (for example `openssl rand -hex 32`);
- NPM, Advanced tab of the proxy host: the header inside `location /`, as below. NPM does not pass it on when it is
  outside a `location`. If your Authentik snippet already has a `location /`, add only the `proxy_set_header` line there;
- without the header ModLab answers 403; without `MODLAB_PROXY_SECRET` it answers 503 with this explanation.
  `MODLAB_AUTH_INSECURE=1` turns the check off, only for a port nothing but the proxy can reach.

```nginx
location / {
  proxy_set_header X-ModLab-Proxy-Secret "<same value>";
  include conf.d/include/proxy.conf;
}
```

An Access List of NPM does not apply to a `location /` that you write yourself.

Also recommended in both modes:

- `MODLAB_ALLOWED_HOSTS=modlab.example.org,<IP of the CT>`: ModLab only answers those host names, which stops DNS
  rebinding (a website pointing its own name at ModLab's address);
- `MODLAB_TRUSTED_PROXIES=<IP of NPM>`: the login brake then sees the real client address instead of NPM's;
- publish port 8000 only where the proxy needs it: `127.0.0.1:8000:8000` when NPM runs on the same host
  (`MODLAB_PORT=127.0.0.1:8000`), otherwise a firewall rule that only lets NPM in.

Proxy Host in NPM:

- Forward Hostname/IP: the IP address of the CT or machine running ModLab, port `8000`, scheme `http`;
- SSL: Let's Encrypt certificate, Force SSL and HSTS on;
- leave *Cache Assets* off: ModLab tells the browser itself what it may keep, and NPM would also keep pictures from
  behind the login;
- connect Authentik as for your other services (forward auth via the outpost, Advanced tab);
- in the same Advanced tab, for long build jobs and audio playback:

```nginx
proxy_read_timeout 3600s;
proxy_buffering off;
proxy_request_buffering off;
```

Uploads up to 2 GB work with NPM's default setting (`client_max_body_size 2000m`); for larger files add
`client_max_body_size 4100m;` there. Do not open port 8000 directly in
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
and leave nothing behind on disk. Other requests may be 32 MB at most. Uploads and jobs together stay under `MODLAB_MAX_STORAGE_GB` (default 200, 0 = no
limit) and an upload leaves `MODLAB_MIN_FREE_MB` (default 1024) free on the disk; otherwise ModLab answers 507 and
deletes nothing. The Admin page removes unused uploads, YouTube recordings, cut pieces, old jobs and
files of the AI worker; `MODLAB_CLEANUP_DAYS` does that every day for
unused uploads and failed jobs older than that number of days (default 0 = off).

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

