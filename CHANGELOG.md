# Changelog

All notable changes to ModLab are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- **Steering wheel for San Andreas** (experimental): *GTA Trilogy › Steering wheel*. Drive with a real wheel and pedals, on the
  game PC or on the PC on which you stream the game. ModLab hands out a small program for Windows and for Linux; nothing is
  installed. It finds your wheel, pedals and handbrake step by step, and the keyboard keeps working. Needs the driving model
  of *More mods*. Force feedback is not available yet: it is still being tested on real wheels.
- **Steering wheel for every other game** (experimental): ModLab Wheel can also act as an Xbox controller, for Forza Horizon and
  other games without an add-on of ModLab. Steering, gas and brake have no steps, and Moonlight passes the controller on when you
  stream. Linux needs no driver; a Windows PC with the wheel needs the free driver ViGEmBus. No force feedback in this mode.
- **More mods for San Andreas** (experimental): eighteen new mods on *GTA Trilogy › More mods*. Paks are made from your own game.
  - *Driving model*: your car gets weight, with tyres that slip, springs that move and an engine with gears, for 133 cars and
    lorries like their real examples. Six sliders on the page set grip, steering, brakes, springs, drifting and engine.
  - *Thicker tyre smoke*: more smoke behind tyres that spin or slide, and it hangs in the air longer.
  - *Shorter spray*: water behind the tyres on a wet road is a short splash instead of a cloud.
  - *Visible muzzle flash*: the flame of a shot shows at 20 or 30 frames per second too.
  - *Softer shore*: water runs out on the beach with wet sand, foam and small waves instead of a hard edge.
  - *Grass and sand without repeats*: no more pattern of tiles in grass, sand, earth and rock. Streets stay as they are.
  - *Sharp car mirrors*: twice as sharp and twice as far. Set Car Reflections in the game to the highest level.
  - *Mirror housings in body colour*: for dozens of cars that have grey or chrome ones, also after a respray.
  - *Better engine blocks*: metal with relief and shine under the bonnet, also on top of an HD texture pack.
  - *Natural eyes*: off-white, with an iris of a natural size and hardly any shine, for CJ and people in the street.
  - *Hair with single hairs*: the hair of about 200 people is drawn again on your own server, without a graphics card.
    It takes 10 to 30 minutes; the page shows how far it is.
  - *Police difficulty*: a bar under the stars, officers on the map, and easy, normal or realistic rules for hiding.
  - *Speed cameras and fines*: speeding and red lights cost money, to be paid in the F2 menu, and
    the photo of the camera is shown with the fine. Unpaid fines bring an officer to
    the door, a wheel clamp and a tow truck. ModLab finds the places in the road network of your own game.
  - *Prison*: arrested with four stars or more, CJ goes behind bars in a short film, and pays bail or serves his time.
  - *Corrupt officer*: makes fines disappear for money, gets greedier and may betray you.
  - *Bounty hunters*: the richer and more notorious you are, the more often they come.
  - *Shady business*: drug labs and a weed farm, heists on armoured trucks, smuggling between the three cities, and a race through
    San Andreas. The F2 menu shows every place on the map.
  - *Mobile phone*: an old phone on the P key. Call two friends who walk along, ride along and shoot back, buy weapons, pay fines and
    the officer, and have supplies brought to your labs.
- **GTA engine synth: a real sound for every car.** One click makes engine sounds for 154 cars, bikes, lorries and buses in San
  Andreas from 57 free recordings on Freesound. Your own server downloads them; ModLab only has the recipes. Listen to each
  car first, leave out the ones you want to keep as they are, and make your own sound for a single car as before.
- **GTA engine synth: exhaust pops and flames.** 25 sports cars get recorded pops at gear changes and after lifting off at
  high revs, with a short flame from the exhaust. Both have a switch.
- **GTA mod menu (F2)**: the *Police* menu shows fines, difficulty, the officer and the bounty, the *Money* menu shows labs, planners and dealers, and messages appear at the top of
  the screen. Put the newest menu in the game for these mods.

### Changed
- **GTA engine synth**: 24 cars around you are heard at the same time instead of six. The sound follows the car
  smoothly at 20 or 30 frames per second, and stays quiet in cutscenes and the pause menu. Put the sounds in the game again to get it.
- **GTA HD textures** keep the colours of the game. The AI model makes pale surfaces a little lighter or pinker and flattens
  fine grain; ModLab now puts both back when it installs a pack. Install a pack again to get it, without upscaling again.

### Fixed
- **GTA engine synth**: a game that was closed or crashed soon after the start no longer costs the engine sound of the next one. After
  three crashes in a row the sound waits and says so on the screen; F10 switches it on. A car whose sound file is damaged
  keeps the sound of the game instead of falling silent.
- **GTA HD textures**: some walls and windows turned black from a distance. The smaller sizes now come straight from the game.
- **San Andreas from the Epic Games Store**: that store has another build of version 1.0.112.48699928, with the same code at
  other places. Build mode, tougher police, fighting styles, cracks in walls, DLSS quality, the film look, the silent bumps
  and the menu step that updates CJ's body did nothing there; now they know both builds. The other mods find
  their places by themselves and already worked. Install the mods again to get it.

## [1.27.0] - 2026-12-27

### Added
- **More mods for San Andreas** (experimental): *GTA Trilogy › More mods* puts seven mods in San Andreas - The Definitive
  Edition, all in one go or one by one, with a backup, on/off and removal for each. The files of the game do not change.
  - *Build mode*: walls, floors, stairs and roofs while you play, with windows and doors where you want them.
  - *Tougher police*: faster police, more units and roadblocks, more gun damage, and the army after half a minute with
    six stars. Missions keep the original numbers.
  - *Fighting styles*: K chooses boxing, kickboxing, karate, taekwondo or MMA with bare fists.
  - *Cracks in walls*: walls crack where you drive into them, with dust and sparks.
  - *Dry under bridges*: no more rain under bridges, in tunnels and under roofs.
  - *New blood*: darker pools and footprints instead of a bright red spot.
  - *Clean screen*: Shift+H hides the HUD and the map for photos.
- **Picture menu in San Andreas (F3)**: weather, DLSS, film look, night and wet roads in one menu, for the mods that you put
  in the game with ModLab. The keys of those mods keep working, except F3 of DLSS, which now opens this menu.
- **GTA speedometer** (experimental): a round dial with speed, engine speed and gear at the bottom right while you drive in
  San Andreas - The Definitive Edition. For a car with a sound of the engine synth the needle follows what you hear; for
  other vehicles ModLab works it out from the speed. km/h or mph, with the size to choose, also in the F2 menu. Installed as a ReShade add-on,
  with a backup, on/off and one button to remove it. Install the engine sounds and the GTA Menu again to link them.

### Changed
- **GTA weather**: clear nights without clouds, a slider for the stars, mist in the morning, lightning that lights up the
  street, and smoother changes of the sky. Install the weather again to get it.
- **GTA mod menu (F2)**: lines for build mode, fighting styles, police and cracks in walls appear when those mods run.
- **Car crashes in the new effect sounds** (*GTA Trilogy › New effect sounds*) are now a heavy blow, metal and folding sheet
  metal instead of breaking glass. You hear glass only when a window really breaks. Install the sounds again to get them.
- **Signing in**: after 10 wrong codes from the authenticator app, signing in to that account waits a minute, and longer
  each time, whatever address the tries came from. Signing in with a right code clears the count.
- **Game PC**: the key of the AI worker on the game PC is kept encrypted in ModLab's settings, like the other keys.
  Nothing has to be installed again.

### Fixed
- **GTA mod menu: changing CJ's muscle and fat could crash San Andreas.** Building his body makes the game finish everything
  that is still loading at once, which the engine does not always survive. The menu now waits until nothing has been
  loading for half a second. His body changes a moment later than before.
- **The health bar of San Andreas keeps its normal thickness** with *San Andreas HD · part 1*. The pack also enlarged the
  frame of the bar, and the game then drew a thick black edge with a thin red line inside. The frames of the bar and of
  dialog boxes are no longer in the pack. Install the pack again to get the normal bar back.
- **Login**: the pages and ModLab agree on who is signed in when the browser sends the session cookie twice, which
  happens when another site on the same domain uses the same cookie name.

### Removed
- **GTA light** for San Andreas - The Definitive Edition. It could make the picture flicker. If you installed it, the GTA
  Trilogy page still shows a *Light* card that removes it from the game, with a backup.

## [1.26.0] - 2026-12-23

### Added
- **GTA weather for GTA III and Vice City** (experimental), next to San Andreas. Vice City has the climate and light of
  Miami, GTA III those of New York. Choose the game on the *GTA weather* page; each game has its own backup and restore.
- **GTA light** (experimental): deeper shadows, a stronger sun, sunlight that bounces off walls and streets, and shadow
  where cars, feet and plants touch the ground in San Andreas - The Definitive Edition. It switches on light that the
  engine has but the game leaves off; it is not hardware ray tracing. Three modes, of which *Lite* is for slower PCs. F8
  changes the mode while playing. Installed as a ReShade add-on, with a backup, on/off and one button to restore.
- **New effect sounds for the GTA Trilogy.** *GTA Trilogy › New effect sounds* replaces the thin weapons, collisions,
  bullet impacts and explosions of San Andreas (109 sounds), Vice City (77) and GTA III (69) with fuller ones. Listen to
  the original and the new sound, choose the groups you want and install them in one click, with a backup and a button
  that brings the original sounds back. All sounds were made from CC0 recordings; the page lists the sources.
- **GTA relief and shine.** Many roads and walls of San Andreas are completely flat, so light does little on them. The new
  page *Relief and shine* makes relief and roughness for some 1,500 textures of streets and buildings from the colour
  textures of your own game, without AI, and puts them in one pak in `~mods`. The strength of both is adjustable with a
  preview. It works next to the HD packs, with backup, on/off and removal.
- **GTA wet roads** (experimental): streets in San Andreas - The Definitive Edition reflect cars, lamps and buildings in the
  rain. The game already has a wet layer, but one that hardly reflects; ModLab makes it smoother. Two modes, *Wet* and
  *Mirror*. F7 changes the mode while playing. Installed as a ReShade add-on, with a backup, on/off and one button to restore.
- **GTA night** (experimental): lamps, neon and headlights in San Andreas - The Definitive Edition get a soft, wider glow at
  night. Beams of light in the air are an extra choice, in a lite and a full version. F5 changes the mode while playing.
  Installed as a ReShade add-on, with a backup, on/off and one button to restore.
- **New explosions for GTA San Andreas DE.** *GTA Trilogy › New explosions* gives vehicle, small and large explosions a
  fireball that really moves, sharp smoke that breaks up into shreds, a flash, a shock wave, more sparks and more debris.
  ModLab makes them from the files of your own game, in one pak with a backup and a button that brings the originals back.
- **Real skin and clothes for GTA San Andreas DE.** *GTA Trilogy › Real skin and clothes* makes CJ and the people in the
  street look less like plastic: light enters the skin, skin gets a soft shine and pores, and clothes shine less. ModLab
  makes it from the files of your own game, in one pak with a backup and a button that brings the originals back.
- **Grass, leaves and water for GTA San Andreas DE.** *GTA Trilogy › Grass, leaves and water* puts 2.5 times as much grass
  in the game (or 1.5 times, or as much as before), lets sunlight shine through grass and leaves, and gives the water finer
  waves and sharper reflections. ModLab makes it from the files of your own game, in one pak with a backup and a button that
  brings the originals back.
- **GTA DLSS** (experimental): DLAA for San Andreas - The Definitive Edition. DLSS on *Quality* normally renders 67% of the
  screen; a ReShade add-on makes that 80% or 100% (DLAA). It starts with the size of the game, and F3 changes it while
  playing. DLAA is heavy: 42 to 45 fps on an RTX 3080 Ti in 4K. The same page replaces `nvngx_dlss.dll` by a newer version that
  you download from NVIDIA, after checking the signature, and puts the old one back. Only for game version 1.0.112.48699928;
  Vice City and GTA III are not supported.
- **GTA rain and thunder**: new sound for showers and thunderstorms in San Andreas - The Definitive Edition. Light and heavy
  rain follow the weather of the game, in a car you hear it on the roof, and thunder cracks nearby or rolls in the distance.
  The game's own rain and thunder are silent meanwhile. Shift+F6 switches between the two. With a volume, a backup, on/off
  and one button to restore. All sounds are computed by ModLab, without recordings.
- **No more crash sound when you walk into a car in San Andreas.** The game plays nearly the whole crash at every touch.
  A small CLEO Redux script that comes with the new collision sounds stops that; crashes between cars stay the same.
- **GTA film look** (experimental): contrast like a film, and colours and exposure that follow the hour of the day in San
  Andreas - The Definitive Edition: warmer at sunrise and sunset. The night stays that of the game, unless you choose otherwise. A soft distance is included, off until
  you choose it, and not yet tested in the game. F4 and Shift+F4 switch them while playing, Ctrl+F4 saves screenshots to
  compare. Installed as a ReShade add-on, with a backup, on/off and one button to restore.
- **GTA view distance.** One button on the *HD textures* page makes San Andreas, Vice City and GTA III load the full
  version of the world three times as far, so that things in the distance are no longer coarse and blurry. It can be
  undone per game or everywhere. Tested in San Andreas; not yet in Vice City and GTA III.
- **GTA HD textures per vehicle.** *Vehicles* on the *HD textures* page lists every vehicle of the game. Choose one or
  more and ModLab upscales all their textures into your own picks. Wheels, lights, glass and dirt that many vehicles
  share are one entry. Textures that a pack already made are not made again, and vehicles replaced by a mod are skipped.
- **GTA engine synth: new tyre sound.** San Andreas squeals with one short loop at one pitch, as loud as the engine. The
  synth now installs a lower and fuller squeal for every car in the game. For the car you drive it also plays the tyres
  itself: a bite when the rubber lets go, then a squeal with a growl under it that grows the longer you slide, and drops
  as you slow down. It hears hard braking, slides and wheelspin. `tyres=` in `modlab-engine.ini` sets that
  volume (0 to 200). Install the engine sounds again to get it.
- **Backup and restore of ModLab's own data** with one command: settings, login, projects, banks and the database, also
  while ModLab runs. A restore checks every byte of the backup first and keeps what was there. Sound builds made after the backup
  stay in the lists. See the *Backups* page of the docs.

### Changed
- **GTA weather: Classic Lighting goes off by itself** while our weather is on. Your setting in the game is kept and
  applies again when you switch our weather off with F9. Put the weather in the game again to get this.
- **GTA weather: a real sky by day.** The painted dome of the game makes way for the physical sky of the engine, with the air
  of the earth and a sun that really sets. Sun, sky, clouds and distance now change colour together. The sun keeps
  lighting the clouds until it is down, where the game put its own sun out earlier in the evening. At night the stars and
  the moon of the game stay. The overlay has a switch and a slider for the brightness.
- **GTA weather: better clouds.** Clouds at sunset are soft gold with blue-grey shade instead of bright orange, and
  the dusk is no longer purple. A slider draws the clouds sharper, without blocky edges, which costs some frames per
  second. After loading a game the sky has the colours of that hour at once.
  Sliders set the size, height and ragged edges of the clouds. Shift+F9 saves a picture with and one without our weather.
  Sky and clouds are tested in San Andreas; not yet in Vice City and GTA III.
- **Vehicles are no longer part of the HD packs** San Andreas HD 3 part 3, Vice City HD 1, HD 2 and HD 3 part 1, and
  GTA III HD 1 to 3. Vehicle images you already made with these packs move to your own picks when you make that vehicle.
  San Andreas HD 1 and HD 2 stay as they are.
- **Storage finds everything that takes space**: YouTube recordings, cut-out parts, caches that ModLab makes again by
  itself, and folders of jobs that are no longer in the list. What a build still uses stays marked as used. Telemetry
  recordings and full backups of the game now have a delete button.
- **FH6 Audio: the list of preferred YouTube channels starts empty** on a new install. An existing install keeps its list.

### Fixed
- **FH6 Weather: a failed install no longer costs the original file.** When writing stopped halfway, the half-written
  `WeatherManager.ppr` could later be taken for the original (with *use current version as new basis*), so *Remove* put
  Weergod's own file back instead of the game's. ModLab now records what it is about to write, puts the basis back right
  away when a write fails, and never takes its own half-installed file for the original.
- **Small page fixes on the GTA and FH6 pages** (web scan): the labels of the FH6 dashboard stay readable while no data
  comes in; the GTA menu page asks the prerequisites status once instead of three to six times; the view distance
  button has its text before the data is loaded; following an HD texture job survives a longer interruption; FH6
  audio simulation and automatic audio no longer start another round after a job has ended; the file field of FH6
  Quick start and the checkboxes of FH6 Weather have labels.
- **FH6 map: the original stays the original.** After a map installed *in place*, switching to the normal way could make
  ModLab save its own map as the original. The game file is now put back first, and a map that ModLab wrote is never
  taken for the original. After a game update, installing in place asks whether the new version becomes the original,
  and *Original* no longer puts the old version over it.
- **GTA engine synth: a better idle from YouTube.** ModLab could choose three seconds of a car that was just started: very
  even, but too fast, and short enough to hear it repeat. The number of engine cycles now counts, an idle that runs faster
  than that of the other videos loses points, and when only the idle is missing, videos about a cold start or idle are
  measured first. Within one video the idle of the warm engine is preferred too. An idle that is still too fast plays up
  to 15% slower. The synth now uses all cycles of an idle instead of only the slowest few: in a simulated idle of the same
  car, 36% of the cycles came back almost the same within three seconds, down from 82%. Sounds you already made stay as they are.
- **GTA engine synth: the right generation.** With *BMW M4 F82* as name, a video titled *2021 BMW M4* could still supply
  the pull. A model year in the title now counts when there is no generation code, and the generation in the name you give
  decides.
- **zipmanifest: a line in a comment no longer counts.** When the line of a mod was commented out in
  `zipmanifest.user.xml`, ModLab updated that line and reported success while the game did not load the mod. The mod now
  gets its own line and comments stay as they are.
- **A backup that cannot be read is no longer called gone.** When the connection dropped while removing a light, weather
  or pause menu mod, ModLab offered to forget the mod although the backup still existed. It now asks to try again.
- **Wrong input gives a readable answer.** Some 60 more API addresses answered a value of the wrong type with error 500
  and an entry in the crash log. They now answer 400 and say which value is wrong.
- **Web server.** Requests that are far too large are refused right away, stopping ModLab no longer waits for a
  download that is still running, and an unexpected error or a page that does not exist gives a readable answer in both
  languages. The manual has a corrected example for Nginx Proxy Manager.
- **Pages on a bad connection, a phone or a keyboard.** A dropped request is tried again, so following a job goes on; a
  double click sends once; no connection gives a readable message. Pages fit on a phone of 360 pixels, the before/after
  line in the ReShade pages works by touch, and the cards on the start page work with the keyboard. Names from files are
  shown as plain text everywhere. The ReShade editor says so when a save is refused and always shows the newest preset.
- **GTA mod menu: the camera follows the new car.** Spawning a vehicle and getting in while you were already in one left
  the camera on the old car until you got out and in again. The new car also appears in front of where you are now, not
  where you were when its model started loading.
- **GTA mod menu: spawning a vehicle could crash the game.** The menu forced the model to load at once, which the engine
  of the Definitive Edition does not always survive. It now waits until the game has loaded the vehicle, or nitro, itself.
- **GTA HD textures showed the wrong AI model.** Each pack named RealESRGAN, whatever model the AI worker used. ModLab
  now keeps the model per image and shows that; for images made before this version the model is unknown.
- **Database.** At rest everything is in `modlab.db`, so a copy of the data folder is complete. A damaged database gives a
  clear message at start and `/api/health` reports it. Before an update changes the tables, ModLab makes a copy.
- **A second ModLab on the same data folder** stops before it touches any file.
- **ModLab keeps answering while another program uses the database**, and a finished job no longer stays on *running*,
  also when the disk is full. A project zip that cannot be unpacked ends as failed. The same job sent twice, such as with a double click, runs once.
- **AI tasks that wait go on after a restart.** A task whose AI server drops out tries again with a growing pause and
  stops after 8 attempts, a cancelled task never starts, and a long queue keeps every waiting task.
- An account file that cannot be read is reported with what to do, and stays as it is.
- **Older sound builds no longer disappear from the lists.** Saved mods, comparing, installing and the recordings used
  before showed only the last 100 to 200 jobs. Every build now stays in the list.
- **A recording cleaned by the AI worker can be the source of a build again.** ModLab refused it.
- **Reset of the login works again.** After `docker compose exec modlab python -m plugins.auth reset`, ModLab could not
  read its own login files and nobody could sign in. A server where this happened repairs itself when it starts.
- **Shared folder window**: the fields no longer overlap, a wrong password or share name is explained in plain
  words, and a wrong password is also noticed while ModLab is still connected.
- **Game PC scripts**: they first show what they change and ask whether to go on, say so when they are started from
  inside the zip, and the uninstallers speak Dutch and English. An OpenSSH server that ModLab installed no longer keeps
  running after *uninstall*.
- The start page says to use mods offline only and to make a backup first.

## [1.25.0] - 2026-12-23

### Added
- **GTA weather** (experimental): our own weather for San Andreas - The Definitive Edition. The colours of the sky, sun,
  clouds and haze come from a calculation of real daylight, without the green and orange glow of some weather types, and
  the order of the weather is chosen per region. F9 compares it with the weather of the game, and ReShade has sliders for
  it. Installed as a ReShade add-on, with a backup, on/off and one button to restore.
- **Light theme.** Every page can be dark, light or like the system. Each visitor chooses with the button at the top
  right; ModLab stays dark until you choose.
- **House style** on the Admin page: an accent colour, a background picture (which can be switched off without losing
  it) and a logo, for everyone and on the login page. Links and borders are adjusted per theme so that they stay
  readable. Nothing changes until you set something.

### Changed
- **GTA engine synth: better sounds from YouTube.** *Make a sound* measures every pull, lift-off and idle in six to ten
  videos and uses the calmest and longest parts, instead of the first part of two videos. A pack now has a second pull
  from another recording as engine layer and several pieces of one idle, and does not mix generations with another engine
  when the titles tell them apart. On a BMW M4 the level steps between engine cycles at idle went from 4.3 to 0.9 dB and at
  full throttle from 2.2 to 0.9 dB, measured in a simulated drive. Sounds you already made stay as they are; make them
  again to use this. It takes a few minutes per car.
- **One explanation when no game PC is set up.** Pages that read the game files say once that the game PC must be set up
  first, with a link to do so, also on *Sound per car*. They no longer send requests that can only fail, and no longer
  repeat the same error in every panel.
- **A session ends after 48 hours without use**, next to the existing limit of 7 days. `MODLAB_SESSION_IDLE_HOURS`
  changes it, 0 turns it off.
- **GTA engine synth: less drone at top speed.** In some recordings one low tone outweighs the rest, which a car that
  holds its speed turns into a drone. New sounds bring that tone down and the higher tones up. The last gear is also
  longer, so the engine turns at about 70 to 75% of its highest speed when the car goes flat out: right below the highest
  speed a recording has only a few engine cycles, and those kept repeating.
- **Documentation** is published more reliably with a release: a deployment that fails at first is tried once more.
- **Checks on GitHub** run less often for the same change. A new push or merge stops the older run of a pull request, a
  run that has started on `main` always finishes, every job has a time limit, and dependency updates come as one pull
  request per kind.
- **README**: the local AI project is now called HomeNeuron.

### Fixed
- **GTA engine synth:** every car on the page now shows which videos its sound was made from. That list was never
  filled.
- **A failed install is undone.** When the game PC goes away halfway, FH6 mods, light mods, light colours per car, FH6
  weather, the pause menu tab and handling are put back as they were. If that is not possible either, ModLab remembers
  the half-installed mod and *Disable* or *Remove* restores it later. Restoring checks the backup before it overwrites
  anything, and can be repeated after an error.
- **Remove works when the backup is gone.** ModLab says so and offers to forget the mod; it used to stay "installed"
  forever.
- **A game update is noticed.** ModLab no longer builds lights and weather on the game file from before the update.
- **`zipmanifest.user.xml`** is edited in one place: empty or self-closing files work and entries are no longer doubled.
- **A restart or an error during a task** no longer leaves automatic audio, the audio simulation and "own copy per car" on
  "running". Engine banks from an older version are converted in a separate folder, so a failed conversion keeps the
  bank.
- **Self-update** puts the old version back when any step fails, waits for the health check, recognises a restart loop,
  finds its own container with a custom `hostname` or host networking, and does not stay "running" when the helper
  stops.
- **State files** are written in one step, so a full disk or a stop halfway no longer empties them. The car list has one
  lock for the scan, installing and own copies.
- **One ModLab per data folder**: a second one on the same folder stops with an explanation instead of marking the tasks
  of the first one as interrupted.
- **Uploads and mod checks** no longer block the rest of ModLab while they run.
- **AI**: a slow worker or Ollama gives a clear message instead of an error 500, an upscale task waits for its input
  image, a worker without the audio part refuses to clean recordings, and answers with a backslash before a quote are
  read.
- **FH6 Settings**: fields that happen to be 1 accept decimals, files keep their Windows encoding, and with several
  Windows users you choose which configuration is yours.
- **FH6 Crash log** reports that the game PC cannot be reached instead of "no crashes".
- **ModLab's own crash log** leaves out expected answers (502, 503 and 504).
- **Workbench**: installing a cloned engine changes only its own levels in the car file and keeps the file's encoding
  and line endings. The `install.ps1` in a build restores correctly from a relative path.
- **Mod catalog**: creating a draft with an existing id asks first, the saved app key stays when only the app id
  changes, and downloaded bundles are removed after installing.
- **Game PC script**: the chosen SSH port is also set in `sshd_config`, user names with a space work, and uninstalling
  turns the firewall rules back on that the installer switched off.
- **Values of the wrong type** in a request give a readable error 400 instead of an error 500.
- **Smaller fixes**: one damaged file no longer breaks the list of rides or banks, sounds that were reinstalled with the
  same size play the new version, loading screen videos are copied without filling the memory, restoring audio reports
  skipped files, live telemetry works after clearing, the ReShade base folders cannot be deleted, a setup code with an
  accented letter is refused normally, and messages that stayed Dutch are now translated.
- **Themes added by a reverse proxy** load on every page: eight pages had no closing `</head>` tag, the place where such
  a proxy adds its style sheet.

### Security
- **Live telemetry without a login** is only given to the game PC. When no game PC is set up yet, only the machine ModLab
  runs on and the local address that sends the telemetry get an answer, so the in-game menu keeps working.
- **Login cookie behind HTTPS**: ModLab now also goes by the address in the browser, so the cookie is `Secure` behind a
  proxy that does not pass on the protocol. The installers set `MODLAB_COOKIE_SECURE=1` when you install with
  `MODLAB_HTTPS=1`. Signing in over plain http on the local network keeps working.
- A test guards that no `GET` request changes game files or settings.

## [1.24.0] - 2026-12-22

### FH6 Audio
- **A slow pull in a high gear sounds smooth.** Builds no longer force the granular sweep from the start of the
  lift-off sweep (`GranularBalanceMin` stays 0) and blend between loops and sweep at 934/1150 rpm/s, so a slow rpm rise
  plays the loops instead of a sweep that runs ahead and jumps back. Confirmed in the game on the Porsche 911 GT3 '21.
  The old behaviour is still available with `force_sweep`.
- **No pops in loops.** Overrun pops and crackles are added to the lift-off sweep only; a 1–2 s loop repeated them on a
  fixed rhythm.
- **Every build checks a slow climb** (250 rpm/s): it warns when the sweep is forced or when the loops do not reach the
  real rev limiter. The automatic audio mod passes the limiter to the build, so a sweep that is too short itself can no
  longer approve the loops.
- **Cycle-to-cycle unrest** of the top loops is measured (90th percentile and share of cycles above 3 dB) and shown as a
  warning. Thresholds are based on four builds, so it only warns.
- **Source checks in the automatic audio mod:** the rpm of every cut is checked against the firing line of the
  recording; cuts with a wrong rpm label or heavy clipping are only used as a last resort; a pull is cut where the rpm
  falls back (gear change or limiter); an idle with a regular beat (music) or shorter than 2 s is only a fallback.
- **Sources are levelled** before mixing, grains with clipped samples are left out, and the build warns about level jumps
  of more than 6 dB between neighbouring grains from 5000 rpm, a thin lift-off and an idle with too few cycles.
- **Adjust an existing mod** (`POST /api/game/slow-climb-fix`): applies the slow-climb settings to the bank xml's of your
  own mods only when their loops reach the rev limiter and are steady; otherwise it says to rebuild. Dry run by default,
  one backup per car, with a series tag in the backup label.
- **`checks.json` per build** (`jobs/<build>/cfg/checks.json`): every check as data with a fixed id, step, level and
  Dutch and English text, for pages that show the state of a car.

### Installation
- **The installers show the setup code** that the first visit asks for, and say that you need an authenticator app. Both
  installers now also take over the time zone of the machine instead of always writing `Europe/Brussels`.
- **Clear message when the image cannot be downloaded.** The installed `compose.yaml` no longer has a `build:` section,
  so Compose does not advise building from source in a folder without source code.
- **`.env.example`** for installing by hand; the README already linked to it.
- **README and guide**: what the game folder needs (mod loader, ReShade), where it is with Steam and the Xbox app, and
  why to use mods offline only. The steps for the shared folder follow the window on the start page, and that window now
  says to share a folder instead of a whole drive.
- **English reference** describes every Forza Horizon 6 tool, like the Dutch one, and starts with the rules they all
  follow (backups, no writes while the game runs, no decryption).
- **Start page: warning when Forza Horizon 6 has no mod loader** (`wevtapi.dll` and `zipmanifest.user.xml`), because
  engine sounds and other zip mods do not load without it, with a link to where to get it.
- **Requirements**: 512 MB RAM is meant for everything except audio analysis; 2 GB is recommended for engine sounds.
- **New screenshots** with example data in the READMEs and the guide: sound per car, the RPM curve of a recording,
  handling, textures, backups and the phone view.
- **English interface**: words that were still Dutch on the Handling, Backup and FH6 Audio pages are translated.
- **The installers show the address only once ModLab answers.** If it does not answer within two minutes, they stop and
  say how to read the log.
- **Uninstalling** is described for the game PC and the server, and so are a minimal Debian and Proxmox LXC.
- **Image tags** exist with and without `v` (`v1.24.0` and `1.24.0`) from the next release on.
- **Security policy** in this repository. It says plainly that the review behind 1.23.0 was AI-assisted and that no human
  third party has audited the project yet.

### Performance
- **Audio analysis needs up to 70 % less memory.** Every recording is now read in blocks and converted while streaming,
  not only 16-bit WAV files at 48 kHz. The RPM curve of a 15-minute stereo WAV at 44.1 kHz peaks at about 0.4 GB
  instead of 1.4 GB, with the same result. Cutting a part out of a long recording no longer loads the whole file.
- **The memory budget for audio analysis follows the machine.** Without `MODLAB_ANALYSIS_MB`, ModLab uses what the
  container or machine has left next to ModLab itself (at most 2000 MB, as before), so on a small server long
  recordings wait for each other instead of running out of memory. The length of MP3, FLAC, video and other formats is
  now known up front, so short ones no longer reserve the whole budget.
- **"Connect and find games" stops once your games are found.** It looks in likely folders first (Games, Steam, Epic,
  Forza, GTA), also finds games in the default Steam and Epic library folders, and shows how many folders it has
  searched. On a shared drive with 1600 other folders that takes a handful of folders instead of 1500. *Search all
  folders* continues when a game is missing from the list.
- **Pages ask the game PC the same thing far less often.** Folder listings are remembered for 5 seconds and shared by
  all requests; everything ModLab itself writes, renames or removes clears them at once. Opening FH6 Map takes 26
  round trips to the game PC instead of 150, Weather 28 instead of 136. Answers that needed the game PC carry a
  `Server-Timing` header, so the network tab of the browser shows how long that part took.
- **A full back-up is two to three times as fast.** It needs 6 round trips to the game PC per file instead of 19, and
  files of 8 MB and more are copied by the game PC itself. All sizes are still checked, now at the end.
- **The car list scan only reads what changed.** Files with the same size and date as in the previous scan are skipped,
  the others are read six at a time: 2 s instead of 8 s for 691 cars at 2.5 ms delay per request, and 0.4 s for the
  next scan. The list of back-ups only reads the manifests that are new or changed.
- **Pages and data are compressed.** Sound per car sends 43 kB instead of 1 MB. The browser keeps scripts until the next
  update, and the English dictionary only loads in English.
- **Less background traffic.** The Handling page asks for telemetry four times per second only while the game sends data
  (every 2 seconds otherwise, never in a hidden tab), and the start page only refreshes the jobs while one is running.
  `compose.yaml` limits the container log to 30 MB.
- Downloading a build as `mediapc.zip` no longer keeps the whole mod in memory, and when GitHub does not answer the mod
  catalog waits a minute before it tries again.

### Added
- **Adjust existing mods from My cars.** Tick one or more cars to remove the jumps at slow acceleration from mods that
  are already in the game. ModLab checks every car first, asks for the limiter where it is unknown and remembers it, and
  makes one backup per car before writing.
- **FH6 Audio: My cars, with one page per car.** A list shows every car with its own engine sound: whether it is in the
  game, with which upgrades you hear it, how far the acceleration sound reaches and whether the build needs attention.
  Several cars can be restored at once. Each car has its own page with five steps (Recording, Cut, Build, Listen, In
  the game) that show one at a time, with the checks and backups of that car only. `GET /api/fh6audio/cars` and
  `GET /api/fh6audio/cars/{code}` return the same overview without reading the gaming PC.
- **Own engine sound for cars in San Andreas** *(experimental; tried in the game with two cars, traffic not yet)*.
  The new page *Engine synth* makes a sound per car from YouTube or your own recording, plays a preview in the browser and
  puts it in the game: with a warning first about what goes silent, a backup, on/off and one button that restores
  everything. Underneath is a new engine synth, apart from the sound system of the game: it plays recordings one engine cycle at a
  time at the right engine speed, with separate layers for engine, exhaust and intake, each on throttle, off throttle and
  idling. It works out engine speed and gears from the road speed, throttle and brake, and adds gear changes, kickdown,
  pops, misfires on a damaged car, distance and the view from inside. A layer can hold several recordings; the synth stays
  in one of them while the revs climb slowly, so the sound does not flutter between them. The six
  nearest cars in traffic with a sound of their own are played too. The synth (`addons/gta-engine/engine_core.h`) knows
  nothing of the game, so it can serve other games later; a CLEO Redux script and `modlab_gta_engine.dll` connect it to San
  Andreas. Sound packs can also be made from the engine recordings of a GTA V mod or from a bank built for Forza Horizon 6
  (`plugins/gta_engine_pack.py`).
- **GTA Menu: record in-game sound for audio mods** *(experimental; tested in San Andreas)*. The F2 mod menu of
  GTA III, Vice City and San Andreas (Definitive Edition) gets the same *Record sound* section as the FH6 menu. The
  CLEO Redux bridge now also reports, while in a vehicle, its speed, model, damage and the throttle and brake buttons
  (0-255; Vice City only pressed or not), and the recording's `.csv` holds these next to position and heading. ModLab
  lists and analyses the recordings per game (`GET /api/gta/menu/recordings/{game}`,
  `POST /api/gta/menu/recordings/{game}/analyze`) per speed band, with on- and off-throttle taken from the throttle
  button (controller, or the default W/S and arrow keys), or from the change in speed when neither was measured. The recorder is
  shared by both menus (`addons/common/modlab_audio_rec.h`).
- **FH6 Menu: record in-game sound for audio mods** *(experimental; sound recording tested in the game, speed and rpm
  stay empty until the menu has found their addresses)*. *Start recording* in the
  *Live* tab records the sound of FH6 only (WASAPI process loopback; falls back to all PC sound on older Windows) to
  `modlab-audio\rec_<date_time>.wav`, with a `.csv` next to it holding the telemetry every 33 ms on the same clock
  (position, speed, RPM when found, acceleration, and the game's Data Out when it sends it). Silence is padded so the
  sound and telemetry stay in sync; recordings stop after 10 minutes. ModLab lists them
  (`GET /api/fh6/menu/recordings`) and analyses one (`POST /api/fh6/menu/recordings/analyze`): loudness and spectral
  centroid per RPM band (or speed band without RPM), separately for on-throttle and off-throttle, plus findings for
  silences while driving, clipping, loudness jumps between neighbouring bands and the off-throttle level. With `ref`
  it compares two recordings band by band, for example the stock sound against an audio mod.
- **FH6 Menu: ModLab telemetry** *(experimental, not yet tested in the game)*. When the game sends no Data Out, the
  menu now builds Data Out packets itself from the addresses found in the Finder and sends them over UDP to ModLab
  (about 30 per second, same port as Data Out, 5685 by default). Position comes from the found position address; speed
  from the speed address or, without one, from the movement over the last 0.2 s; RPM from the RPM address (0 when not
  found yet). Heading, yaw rate, longitudinal and lateral acceleration and distance travelled are derived from the
  position. Everything in ModLab that runs on Data Out (Telemetry, Handling, map) works with these packets. Packets
  from the menu are marked in the padding byte; whenever the game itself sends Data Out, ModLab uses the game's packets
  and ignores the menu's. A checkbox in the *Live* tab turns it off; `dataout 0` in `modlab-fh6-menu.txt` does the
  same.
- **FH6 Menu: record your own satellite map** *(experimental)*. Two new tabs:
  - **Camera** finds the free camera of Drone mode in memory: a first search takes every float triple within 250 m of
    the car, then you refine by flying up (*Higher*), down (*Lower*) or hovering (*Same*). *Test +30 m* lifts a
    candidate for two seconds so you can see which one moves the view; *Use as camera* keeps it for this session.
  - **Map** records a grid of top-down screenshots: per tile the car is held above the camera (out of view, so the world
    streams in around it), the camera is held over the tile, and after a settle time a screenshot without ReShade
    effects is cropped, scaled and saved as `modlab-satmap\tile_<row>_<col>.bmp` next to the add-on, with
    `satmap.txt` describing the grid. Tiles go in a snake order so neighbours are always close; *Continue* skips
    tiles that already exist and the menu key stops a recording. *Test around me* records 3 x 3 tiles first.
- **FH6 Menu: find the car position without telemetry.** Some game builds never send Data Out, so the automatic
  position search had nothing to compare against. *Position without telemetry* in the Finder tab takes every float
  triple that looks like a world position while you stand still, then you refine by driving and stopping (*Moved*) or
  staying put (*Stood still*). *Moved* also keeps only the largest group that moved the same distance in the same
  direction (the car and everything attached to it), so traffic and other movers drop out in one round. With 64 or
  fewer left, *Test* holds half of them 15 m higher for 1.5 s and you answer
  whether the car went up; the last one is saved as the position and the pointer scan starts. The Camera and Map tabs
  use this position as well.
  If no candidate moves the car (they are copies that follow the position), *Use as reference* keeps one of them:
  the position can then be read by the Camera and Map tabs, and without Data Out the menu feeds that copy to the
  automatic position search as stand-in telemetry, so *Find position automatically* can still look for the real
  address.
  The menu remembers the last valid car position, because such a copy can read 0 in Drone mode.
  *Use as reference* first watches all copies for two seconds while you stand still and only picks one that stays
  constant and agrees with the others; scratch buffers whose values jump between objects are skipped.
- **FH6 Menu: find the drone camera automatically.** *Find automatically* in the Camera tab needs no flying: with the
  drone hovering, the menu runs the first search and a few *Same* rounds by itself, then closes for a moment and lifts
  half of the candidates 30 m for a few frames while comparing a small greyscale screenshot before and after. Whichever
  half makes the view jump is kept, so the camera is found in about log2(n) steps and then checked once more on its
  own. *Continue automatically* does the same with the candidates you already narrowed down by hand. The menu key
  stops the search.
- **FH6 Menu: memory searches skip GPU-shared memory.** Write-combined and uncached pages are no longer read: they
  hold no game values and reading them made a full search take minutes. The position search without telemetry shows
  a progress bar.
- **FH6 Menu: camera and map without the car position.** *Without the car position* in the Camera tab runs the same
  moved/stood-still search on the drone itself (fly sideways, hover) and hands the candidates to the automatic
  screenshot test. With only the camera known, *Test around me* records around the drone and leaves the car where it
  is, so a map can be made even when no position address can be found.
- **FH6 Menu: record with the drone, without touching memory** *(experimental: in testing the FH6 drone stopped climbing
  a few metres above the ground, too low for a usable map)*. *Record with the drone* in the Map tab flies the
  drone by itself from a fixed start point: it holds the movement keys (by scancode, so the same physical keys on
  QWERTY and AZERTY; arrows optional) in rows back and forth, tracks how far the view moved by comparing small
  greyscale frames, and takes a photo each time it moved far enough. `dronemap.txt` stores the measured pixel offset
  of every photo for stitching. When the view stops moving (edge of drone range) it turns to the next row or stops.
  *Test keys* holds forward for one second. After each move it taps space to stabilise the drone (can be switched off).
  *Find ascend key* tries the usual keys, the mouse wheel and mouse buttons one by one and detects the one that makes the view zoom out; the recording
  then climbs first for a set number of frames. The FH6 key hints are hidden with Backspace during the recording.
  Tracking now searches coarse-to-fine, so faster drone moves are followed.
- **FH6 Menu: ascend with a virtual controller.** FH6 has no keyboard or mouse binding to make the drone climb. With
  the open-source [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases) driver installed, *Ascend with virtual
  controller (RT)* plugs in a virtual Xbox 360 controller and holds the right trigger during the climb. The menu talks
  to the bus directly (same protocol as ViGEmClient, MIT), loads `setupapi.dll` only on first use and keeps the
  controller plugged in until the game exits. Without the driver the recording stops with a clear message, and
  *Find ascend key* skips it. While a trigger is held the controller keeps reporting small changes, so the game does
  not switch back to keyboard input after the menu's own key presses; the climb starts after the HUD key is released
  and now lasts 600 frames (~20 s) by default.
- **FH6 Menu: drone recording log.** `modlab-satmap\drone.log` records the settings at start, every tracking step
  (shift, stuck counter, held key and whether the view zooms in or out), the climb, every photo and why the recording
  stopped, so a recording can be checked afterwards against a video.
- **FH6 Menu: trigger test buttons.** *RT 2 s* and *LT 2 s* hold a trigger of the virtual controller for two seconds,
  to check by hand whether the drone climbs or has reached its height limit.
- **FH6 Menu page: ViGEmBus check.** The page shows whether the ViGEmBus driver is present on the game PC (read through
  the share) and links the official installer when it is missing.
- **FH6 Menu: the camera is kept per game version.** *Use as camera* now starts the pointer scan, so the camera address
  is saved with the other addresses and works again after a restart.
- **Choose the AI worker per game.** ModLab can keep two AI workers, for example the game PC and an AI server, and
  *FH6 Textures* and *GTA HD textures* each choose which one they use. Workers on different machines can work at the
  same time. Existing addresses are taken over: an address set in FH6 Textures, or the worker that was in use before
  the game PC took over, becomes the second worker.
- **Model and tile size per AI worker.** A worker started with its default model again after every restart. ModLab now
  remembers the model chosen on the *AI* page for each worker, and a new tile size setting, and sets both again before
  each upscale. Smaller tiles need less video memory. The tile size needs an updated worker; the model does not.
- **FH6 Textures waits for the AI worker** when it is away during a whole-car upscale (a game started, outside its
  hours) instead of skipping those textures, and the task can be stopped.
- **Audio mods, wrong source recording**: search results that name another generation of the same model (an RS5 B9 V6
  for the 2011 V8, for example) now rank lower and get a warning badge. Audi RS3, RS4, RS5 and RS6 generations were added.
- **Audio mods, rpm estimated too low**: a build now warns when the recording stops far below the rev range of the
  car's bank, which usually means the rpm scale is off by a factor of 2 or 3.
- **GTA HD textures: one texture at a time.** Search the game's colour textures, see the original next to the
  upscaled result and upscale a single texture 2x or 4x whenever you like, also while a pack is being made. Picks go
  into a per-game pack *your own picks* (`969-ModLab-HDTextures-Own_P.pak`), installed like any other pack.
- **GTA sound pack, inventory of San Andreas.** A new page lists every sound of San Andreas by group (engines, weapons,
  collisions, footsteps and more) with sample rate, channels, length, loops, the vehicles that use an engine bank and
  what is already replaced. Reading starts per group and can be stopped and continued, and the result can be downloaded as JSON or
  Markdown. Read only; voices and radio are marked as staying original.

### Changed
- **FH6 Audio menu**: *My cars*, *New mod* and *More* instead of ten links, also on phones. Rare settings on the car
  page are folded in, the connection to the gaming PC has its own screen, and *All steps on one page* keeps the old
  long page.
- **ReShade example presets renamed** to *ModLab Clean* and *ModLab RT*, with matching file names. The effects and values
  are the same, and a preset you already put in a game keeps working.
- **AI: the minutes of the GPU window start empty** instead of an example that looked like a setting. A window you saved
  stays as it is.
- **Form fields have names for screen readers**, clicking the text in front of a field focuses it, and every browser tab
  is titled "ModLab · page". The version next to the language switch is easier to read.
- **The car list is read right after you save the FH6 folder.** Before, the sound pages stayed empty until you pressed
  *Scan car list* on another page.
- **Recent work on the start page** shows the name of the mod or file, what was done, when and the result, 10 rows at a
  time, instead of up to 100 rows with ids and internal names.
- **A first visit follows the browser language:** Dutch for a Dutch browser, English for everyone else. The choice you
  make with NL/EN still wins.
- **Admin** shows a short message when GitHub cannot be reached, and the ClusterForge warning only on a ClusterForge
  install. The last texts that stayed Dutch in English are translated.
- **ModLab works on a phone.** Every page fits the screen, form fields no longer make an iPhone zoom in, the audio menu
  is one line, and wide tables (Sound per car, Backup all, AI, Review, FH6 Addon, Weather God and
  others) show one card per row. On Sound per car a tap on a car scrolls to its editor. FH6 Audio no longer lists the
  internal names of all plugins.
- **GTA HD textures skip textures that another mod replaces** (for example a car from a GTA V automod), both when
  making and when installing a pack, so no GPU time goes into textures the game never shows. Search marks them with
  the mod's name and can show the mod's version next to the original.
- **GTA engine banks are levelled as the ear hears them** (A-weighting) instead of by plain signal level, so a deep idle
  is no longer much quieter than driving. Pops and crackles stand out above the engine and no longer turn it down.
- **The update button** pulls the new image by its digest and gives the new container the permissions of the current
  `compose.yaml`. The button does not change your own `compose.yaml`: run the install command once for that.
- **Sign-in limit**: counted per user name and client address, and the count goes down by itself after a wait. Behind
  a reverse proxy, `MODLAB_TRUSTED_PROXIES` now also takes networks such as `192.0.2.0/24`; ModLab writes a hint to
  the log when it is missing.
- **Telemetry**: when the name of the game PC cannot be resolved, only its last known address is accepted, and the
  handling page says so.
- **AI worker keys belong to one address.** `MODLAB_AI_WORKER_TOKEN` is used for the worker it was set up with; for
  another address you enter the key on the AI page, which also shows which key each worker uses.
- **The update button checks where the image comes from**: it only installs an image that the release workflow on
  GitHub built.
- **AI worker**: its compose files publish the port on this host only. When ModLab runs on another machine, set `WORKER_BIND`
  to the LAN address of the worker's host. `compose.yml` asks for `WORKER_VERSION` (1.1.0 or newer).
- **An invalid `MODLAB_SECRET_KEY`** is reported in the log and on the Updates page; ModLab uses its own key file
  then.
- **Storage** (Admin page): uploads and jobs together have a limit (`MODLAB_MAX_STORAGE_GB`, default 200) and unused
  uploads and old jobs can be cleaned up.

### Fixed
- **GTA San Andreas engine banks follow what the game uses each sample for.** The engine note no longer drops before a
  gear change, the start of the top gear runs at the same engine speed as the loop after it, and lifting off always
  uses the off-throttle recording, so its pops and crackles are heard. With long samples, idle keeps running in banks
  whose original idle plays only once (such as ATV), and a car with its own bank is as loud as with its original one.
- **FH6 Menu: false colours in map photos.** The 10-bit back buffer is now detected by comparing how smooth
  neighbouring pixels are in both readings instead of by the alpha channel, which FH6 fills with arbitrary values.
- The saved key of one AI worker is no longer sent to another worker address. FH6 Textures with an address of its own
  sent the game PC's key there and was refused.
- A worker that refuses the key gives a clear message at once; GTA HD textures no longer waits for hours on it.
- **Is the game running?** ModLab reported Forza Horizon 6 and the GTA games as closed while they were running,
  because Windows lets a running `.exe` be opened for reading. The check now asks for write access (without
  writing anything), so the "close the game first" protection works.
- **Automatic audio mod**: a job could be missing from the list for a moment while its file was being saved.

## [1.23.0] - 2026-12-21

This release fixes the findings of a separate AI-assisted security review of 1.22.0. Read **Upgrade notes** before
updating: proxy mode (`MODLAB_AUTH=off`) and the AI worker now refuse to start or answer without a shared key.

### Upgrade notes
- **Proxy mode** (`MODLAB_AUTH=off`, behind Nginx Proxy Manager/Authentik): set `MODLAB_PROXY_SECRET` in `.env` and let
  the proxy send it as `X-ModLab-Proxy-Secret`. Without it every non-public request gets 503 with an explanation.
  `MODLAB_AUTH_INSECURE=1` restores the old behaviour for a port that only the proxy can reach. Also set
  `MODLAB_ALLOWED_HOSTS` (your domain) and `MODLAB_TRUSTED_PROXIES` (the proxy's address). The built-in login
  (`MODLAB_AUTH=local`, the default) needs none of this.
- **AI worker**: set `AI_WORKER_TOKEN` on the worker and the same key in ModLab (`MODLAB_AI_WORKER_TOKEN`, or saved with the worker address on the AI page). A worker without a key refuses to start
  unless `AI_WORKER_ALLOW_NO_KEY=1`.
- **Unreal Engine (GTA V automod)**: image, editor path, host folder and user are no longer set on the web page. Use
  `compose.unreal.yaml` (`MODLAB_UNREAL=1`, `MODLAB_UNREAL_IMAGE`, `MODLAB_UNREAL_EDITOR`, `MODLAB_UNREAL_HOST_WORK`,
  `MODLAB_UNREAL_USER`).
- **Stored secrets** (game PC share password, cloud AI key, authenticator secrets) are now encrypted with
  `MODLAB_SECRET_KEY` or `data/ai/secret.key`. Keep that key with your backups. Changing the server, share, user name
  or port of the game source asks for the password again; changing the cloud AI provider or address asks for the key
  again.
- **Telemetry**: Data Out packets are only accepted from the game PC (taken from the game source or game PC settings,
  or `MODLAB_TELEMETRY_FROM`).
- The container now runs with `no-new-privileges` and only the capabilities it needs; the app files are read-only for
  the app user.

### Security
- **Unreal Engine helper**: the Docker image, editor path and host folder could be set from the web page, which gave
  anyone with access to ModLab a way to start any container with any host folder. These now come from the environment
  only; the Unreal container runs without network, without capabilities, with `no-new-privileges` and as an
  unprivileged user (ML-01, ML-14).
- **Stored cross-site scripting**: file names from the game PC, mod zips, backups and project zips were placed in
  inline `onclick` handlers and could run as script. All handlers now pass names through one escaping helper; unusual
  names are refused or skipped at the source; the login page only follows same-origin `next` links (ML-03, ML-08).
- **Project zips** are built in a confined mode: paths must stay inside the project, motor and channel names are
  checked, the zip size and file count are limited, tools get a minimal environment and secret files under `data/`
  can no longer be read through file paths (ML-04, ML-13, ML-15).
- **Proxy mode** requires a shared secret from the proxy; host names are allow-listed; the login brake counts per
  user and address pair, decays over time and slows down every failed attempt (ML-02, ML-07).
- **Telemetry**: UDP packets from other addresses are ignored and counted, non-finite values are dropped, the car list
  and stored rides are bounded; the public live endpoint only answers the game PC or signed-in users (ML-05, ML-17).
- **Secrets at rest**: the game PC share password and authenticator secrets are encrypted; the cloud AI key is bound
  to its provider and address and only sent over HTTPS (ML-06, ML-13).
- **AI worker**: requires a key, limits upload size and image dimensions, and checks audio length before decoding;
  `/health` without a key only says that the worker is up (ML-10).
- **Outbound links**: GTA HD texture and branding downloads only go to public addresses, also after redirects (ML-11).
- **Supply chain**: the installer takes `compose.yaml` from the latest release; the release workflow, model download,
  GTA prerequisites (ASI Loader by sha256, ReShade by exact size) and Python dependencies are pinned; prebuilt
  add-ons are listed in `vendor/SHA256SUMS` and checked by the tests (ML-09, ML-12, ML-16).
- **Game PC**: GTA Trilogy restore refuses backup manifests that point outside the game folders; the game PC agent only
  uploads crash dumps of the game itself; ffmpeg decodes GTA banks with the protocol allow-list; a warning when the
  game source share is a whole drive (ML-18).

### Added
- **GTA HD textures for Vice City and GTA III**, cut into parts of at most about one night of AI work: small
  textures (256 px or less, x4), 512 px (x4) and 1024 px (x2; Vice City in two themed parts). Same rules as San
  Andreas: colour textures only, no normal maps, masks or signs with text. Packs are listed per game, San Andreas
  first.

- **GTA satellite map: Full HD and 4K recording.** A new *Resolution per tile* choice next to the quality keeps the
  whole square of the screen's short side for every tile (1080 or 2160 px) instead of 512 px, so a map has up to about
  3.5 times the detail. The camera comes down a little so every tile still shows the same ground. A tile is never
  enlarged beyond the screen. 4K tiles are about 14 MB each (about 6 GB for Vice City). Install the mod menu again from
  ModLab (GTA -> Mod menu) to update the add-on.
- **ModLab satellite maps: sharp maps in tiles.** When ModLab has a map as n x n pictures
  (`assets/gta-maps/<game>/<row>_<col>.jpg`), each picture goes on its own land model with its own 8192 px texture,
  so a map can be far sharper than one texture allows. The textures clamp at their edges, all tiles share the depth
  of the land, and the sea plane keeps the whole map as a background.
- **ModLab satellite maps: Sharp map (AI).** A new option under GTA Map › *ModLab satellite map* lets the AI worker
  upscale the map picture (PBRify model) and lays the result over the map in 3 x 3 tiles of 8192 px (San Andreas
  4 x 4), each on its own land model with its own texture. The radar and the pause menu map become 3 to 4 times
  sharper. It takes about 40 minutes per game on an NVIDIA card, can be stopped and resumed, and waits when the
  worker is away; the tiles take 70 to 150 MB on the server and the map pak becomes 450 to 770 MB. Tested in all three
  games. Untick *use the sharp map* to install the single picture as before. *Download ready-made* fetches the tested tiles (66 to 153 MB,
  release `gta-sharp-maps-1`, checked by sha256) instead of making them. The tiles can also be taken from a zip
  (upload, a download link to your own storage, or another ModLab's export), so they only have to be made once.

### Changed
- **GTA HD textures: San Andreas HD 3 is split into four packs** of about one night of AI work each, by theme:
  buildings, walls/roofs/roads, street props/vehicles/nature and interiors (`sa-hd-3-1` to `sa-hd-3-4`, paks 962 to
  965). Each part can be made and installed on its own.

### Fixed
- **FH6 Menu: the game closed itself right after start.** With the add-on loaded, Forza Horizon 6 exited within a second,
  without a crash dump. The add-on now does nothing at load time except register its ReShade events: its threads,
  memory reads and telemetry requests start the first time you open the menu, when the game is already running.
- Game PC installers: files no longer end up unreadable (even for administrators) after setting rights; existing installs are repaired on reinstall.
- **Game PC AI worker installer on a non-English Windows.** The scheduled task's account (LOCAL SERVICE) is now given
  by its SID instead of its English name, which does not exist on, for example, a Dutch or French Windows; there the
  installer stopped after placing the worker and the task was never created. Unexpected errors now keep the window
  open with the message instead of closing it.
- **GTA HD textures:** the job line now says *finished* once the last job is done, instead of looking as if it is
  still creating.

@

## [1.22.0] - 2026-12-20

### Added
- **GTA V automod: sound style for the rebuilt engine bank.** A GTA V sound has an engine layer (intake,
  supercharger) and an exhaust layer; played higher in San Andreas, the engine layer can sound like a shriek. New
  settings: *engine layer* level next to the exhaust, *exhaust rumble* (low shelf), *tame shriek* (peaks that stick
  out), *idle and off-throttle louder* and *pops and crackles* on off-throttle samples. Presets *as in the mod*,
  *full and calm* and *exhaust mod (FH6 style)*, which is the default on the page; the API keeps the old behaviour
  without these fields.
- **GTA Sound: pops and crackles** for *Whole bank from one recording* and *Make automatically*.
- **FH6 Menu: installs the right ReShade.** The standard ReShade build does not load custom add-ons, so the menu never
  appeared. The page now reads `ReShade.log`, shows whether the game has the standard build, and offers to install
  ReShade 6.8.0 *with full add-on support* (official download from reshade.me, the same one GTA Prerequisites uses) as
  `dxgi.dll`. The previous `dxgi.dll` is kept on the server and can be restored with one click; `ReShade.ini`, presets
  and shaders are left alone. The install plan of the menu warns when the standard build is detected.

- **GTA Map: ModLab satellite maps** for GTA III, Vice City and San Andreas. One button on the GTA Map page installs a
  real satellite map, made from top-down recordings in the game: haze removed, water redrawn, roads made clear from
  the game's own road network. It shows on the radar and on the pause menu map. ModLab builds the map pak on the server
  from the picture and the game's own radar files, so no map pak from another mod is needed or shipped. Installs as
  `970-ModLab-Map_P.pak` with a backup; another map pak that replaces the same models is switched off.

### Fixed
- **FH6 Menu could not be installed**: the add-on file (`vendor/fh6-menu/modlab_fh6_menu.addon64`) was never copied into
  the container image, so the FH6 Menu page always reported the add-on as missing. The Docker image now includes it.

## [1.21.0] - 2026-12-20

### Added
- **GTA Sound: long samples** *(experimental)* for *Whole bank from one recording*, *Make automatically* and the GTA V automod. The sound
  files are rebuilt instead of squeezed into the old ones: 44.1 kHz instead of mostly 18 kHz, and a held engine speed is
  a 6 second loop that moves a little instead of a loop of less than a second.
- **GTA HD textures: San Andreas HD 2 and HD 3.** Two more pack recipes (paths only, no game images): HD 2 takes the
  3,626 colour textures of 512 px to 2048 px (x4), HD 3 the 3,465 colour textures of 1024 px to 2048 px (x2, the most
  the game shows). Same selection rules as HD 1 (no signs, text, masks or normal maps). Each pack installs as its own
  pak (`961-` and `962-ModLab-HDTextures…_P.pak`); plan about 25 GB free on the ModLab server per pack while it is
  made and built.

### Changed
- **GTA HD textures: making a pack waits for the AI worker** instead of failing when it goes away for a while (a game
  started on the game PC, outside the worker's hours, the GPU window closed or the GPU busy). The job shows that it
  waits, tries again every minute for up to 24 hours and can still be stopped.

## [1.20.0] - 2026-12-20

### Added
- **Built-in login with password and authenticator app**. ModLab now asks everyone to sign in. After updating, the first
  visit asks for a one-time setup code from the container log (`docker compose logs modlab | grep "Setup code"`) and
  shows a QR code to create the account. Set `MODLAB_AUTH=off` in `.env` to keep relying on a login proxy such as
  Authentik. Forgot it? `docker compose exec modlab python -m plugins.auth reset`.
- **GTA Sound: Adjust the sound** for *Whole bank from one recording* and *Make automatically*: *more bass* (low
  shelf), *tame whine* (single tones that stick out above the other harmonics are lowered; loops stay seamless) and
  *idle and off-throttle louder*. Defaults are 4, 10 and 6 dB; set them to 0 for the recording as it is.
- **ReShade: example presets in the editor**. *📚 Example presets* loads a preset that ships with ModLab, shows which
  effect packages of the ReShade installer it needs and which of its effects are not on the server yet, and
  *Download this preset's packages* ticks exactly those packages in *Download all effects*. *→ game PC* suggests the
  preset's own file name. Only `.ini` files ship; the effects still come from the installer list.
- **ReShade: GTA San Andreas – Definitive Edition presets**: *ModLab Clean* (recommended; the FH6 look with Unreal
  Engine 4 depth settings, weaker sand-coloured fog and lower saturation, as SA already has blue distance fog) and
  *ModLab RT* (experimental), a heavy variant with subtle ray-marched global illumination, screen-space shadows and a
  faint floor sheen from Barbatos' MIT-licensed shaders. See `reshade/README.md` for the packages per preset.

- **GTA HD textures** *(San Andreas, experimental)*: texture packs that make game textures four times larger and sharper
  with AI upscaling, installed as one pak of their own in `~mods` with backup, on/off and removal. A pack is a recipe
  (which textures, scale and model); the images are created from your own game through the AI worker, downloaded from
  a link you set, or imported from a zip. ModLab itself ships no game images. The first pack covers the 1,640 smallest
  colour textures of San Andreas (256 px or less); signs with text are left out.
- **Unreal textures at a new size**: `ue4tex.rebuild()` writes a cooked Texture2D at any size in the same pixel format,
  with all mips and the package header (export size, bulk data offset) updated.
- **Game PC control: AI worker on the game PC.** `install-aiworker.bat` (in the installer zip) turns the Windows game
  PC's NVIDIA GPU into ModLab's AI worker for texture upscaling: a private, pinned Python with PyTorch and the same
  worker as the Linux image in `C:\ProgramData\ModLab\aiworker`, a firewall rule for the ModLab server only, a key
  ModLab generates, and a scheduled task (LOCAL SERVICE) that starts and stops the worker. A switch on the Game PC
  control page sets *Off*, *Only while not gaming* (default; the worker stops the moment a game starts) or *Always*,
  with an optional hour window, and *Use as ModLab's AI worker* points the AI settings at the game PC.
- **GTA V automod: trucks** *(experimental)*. A truck with two axles now fits the trucks of San Andreas with three
  (Roadtrain, Linerunner, Tanker, DFT-30 ...): the size follows the width, only the open frame behind the cab is made
  longer, the doors turn around their own hinges and the driver sits in the cab of the new model.

### Changed
- **ReShade: `FH6_ModLab_Clean.ini` updated to the current version** of the maintainer's FH6 preset (same effects and
  values; Lightroom is no longer active), with `TechniqueSorting` reduced to the 16 active effects and settings of
  disabled effects removed.

- The AI settings can keep a worker key next to the worker address (encrypted, never shown); it is forgotten when the
  address changes and wins over `MODLAB_AI_WORKER_TOKEN`.
- Game PC agent version 2 (new actions `aiworker`, `aiworker-mode`, `aiworker-hours`): download the installer zip
  again and run `install-gamepc.bat` or `install-aiworker.bat` to update it.
- **Readable vehicle names** in the target list of the GTA V automod, the car list, the engine sound list and the in-game
  menu of San Andreas: *Roadtrain (rdtrain)* instead of *Rdtrain*. The lists with a model choice are sorted by name.

### Fixed
- **FH6 Tire smoke: the real effect files are now understood.** `TireEffectsDefinitions.xml` and `BreakEffects.xml`
  store most values as four numbers in one attribute (`DustRGBDepth`, `GrassAmountSize`, `DepthAmountSizeAIQual`,
  ...). ModLab only recognised six loose fields and changed the wrong ones; it now edits the right component of each
  vector (colour, opacity, amount, size), has a new *Grass, leaves and crops* type, and treats start thresholds such as
  the minimum tyre temperature for smoke the other way round (lower threshold = more smoke). The *colour* preset is gone
  because the game's smoke colour comes from the surface, not from these files.
- **FH6 Sky & time: sliders now hit the real fields** of `TimeOfDay_Brio.ppr` (`Sun.LightingIntensity`,
  `Fog.Distant.Density`, `ConvolvedDiffuse.Intensity`, `Clouds.SunShadowIntensity`, `Stars.IntensityScale`, ...).
  Sky, ambient light and clouds changed nothing before. *Clouds* is now *Cloud shadows*, because that is what the file
  controls. Flat day-long curves are no longer changed by an hour-window slider such as *night*; the night presets
  change the night blocks as a whole instead.
- **FH6 HUD & buttons: recognition based on the real UI zips.** Buttons now come from `ControllerIcons.zip`
  (`Controller_A`, `Controller_LB`, ...), gauges from the `Speedo_*.zip` files, radar and reticle from the HUD folders.
  Broad words like *speed*, *boost* or *controller* anywhere in a name gave hundreds of false hits (skill perks, upgrade
  and steering-wheel icons, notifications); those are gone. Saved scans are redone once.
- **GTA Sound: filling a whole bank stopped with "no Ogg data"**: some banks hold a small asset without sound. It is
  skipped now, also when the GTA V automod fills a bank.
- **GTA Sound: *Install slots* did not work on the server**: the Docker image missed the DLL and the CLEO script.

## [1.19.0] - 2026-12-20

### Added
- **GTA V automod: the front of a car can be crushed**, also when the car of the game has no separate front bumper (such
  as the ZR-350). The nose then changes together with the windscreen, which breaks in a hard crash at the front.
- **GTA V automod: paint of the game or your own colour**. Cars and bikes were always red. The main and second paint now
  use the paint of the game by default, so they can get the colours of San Andreas and a respray. *Own fixed colour*
  next to the rotation gives one colour from a palette, with the same gloss. Bikes now also get the glass of the game.
- **GTA Handling: damage per car** (San Andreas): the new column *Damage* sets how sensitive a car is in a crash. Higher
  means dents and broken windows sooner, but the car also breaks down sooner.
- **GTA Sound: whole engine bank from one recording** *(experimental)*. Upload a recording of a real car (audio or
  video) and pick a bank such as `GENRL/PORSCHE_P`: ModLab follows the RPM, finds idle, on-throttle and off-throttle
  parts, splits them into engine cycles and rebuilds every sample of the bank at the pitches of the original (steady
  tones as seamless loops, ramps along the original). *Preview* shows what happens to each sample and changes nothing;
  *Apply* stores the replacements, and *Install* puts them in the game as before. The bank of the other cars (`_D`
  next to `_P`) can be filled at the same time.
- **GTA Sound: Make automatically** *(experimental)*. Enter the real car (make, model, engine) and the number of
  cylinders: ModLab searches YouTube for stock recordings with the same rules as the FH6 automatic audio mod (right
  model and version, no tuning, 1–15 min), scores the best two, picks the best idle, on-throttle and off-throttle
  parts and fills the bank with them. Nothing is written to the game until you install.
- **GTA Sound: own engine sound per car** *(experimental, San Andreas)*. San Andreas shares engine banks between cars,
  so replacing the Admiral's bank also changed the Sentinel, taxi and police cars. *Give own slot* now moves a car to
  one of nine engine banks that are in the game but used by no vehicle; fill that slot like any bank (own recording
  or *Make automatically*). *Install slots* adds a small CLEO Redux script to the CLEO folder (with a backup) that
  points those cars at their slot when the game starts. The game executable is not changed, and the script leaves the
  game alone if its table does not look as expected.

### Fixed
- **GTA V automod: flickering number plate**: GTA V cars can have several loose plates on the same spot. Only one is kept
  now, preferably the one with the mod's own picture, and that picture is used for the other plate as well.
- **GTA satellite map in GTA III and Vice City: the player sank below the map or drowned during a recording**: the
  (invisible) player is now put back above the current tile every 50 ms, in every game. GTA III cannot freeze him, and
  while the ground is still loading he could fall through it. After the recording he is only vulnerable again once he
  is back where he started. Install the mod menu again from ModLab (GTA -> Mod menu) to update the script.

## [1.18.0] - 2026-12-20

### Added
- **Game PC control** (Home → Game PC control): manage the Windows game PC over OpenSSH with a fixed set of actions:
  status, processes, force-close the game, close one process, restart (and cancel), game and Windows logs, and
  fetching crash dumps, with a history of every action. No free shell: ModLab's key only works for one Windows user,
  only from the ModLab server's address, and only starts the ModLab agent script (`from=`, `restrict`, `command=` in
  `authorized_keys`, `AllowUsers` in sshd, a firewall rule). The game PC's host key is pinned on first contact.
  `install-gamepc.bat` (download it as a zip from the page) installs Win32-OpenSSH from the official MSI (signature
  checked, no Windows optional features needed), the agent, the key and the firewall rule; `uninstall-gamepc.bat`
  removes them again. New settings `MODLAB_GAMEPC_HOST`, `_PORT`, `_USER` and `_ALLOW_FROM` in `.env`. See
  [docs/gamepc.md](docs/gamepc.md).
- **GTA V automod: cars that fit the game** (San Andreas). Cars of the Definitive Edition are larger than in GTA V and
  have fixed places for seats, doors and wheels. ModLab now scales the model and lines it up with the wheels of the car
  it replaces, hangs doors, bonnet, boot, bumpers, wings and windows on the right bones, puts the wheel of the mod into
  the separate wheel mesh of the game, uses the glass of the game for windows and makes damaged versions of the parts
  that can break: dents, a folded bonnet, a hanging bumper, scratches and broken glass. Bikes stay as they were. Make
  the cook kit again for cars you already built; the helper stays at version 7.

## [1.17.2] - 2026-12-20

### Fixed
- **GTA Sound: sounds stored with Oodle were not readable** (*Oodle (not readable)*, e.g. 161 of the 377 San Andreas
  engine sounds). Oodle is only the compression of the entry in the pak; the sound itself is the same Ogg Vorbis
  SoundWave. GTA Sound now unpacks these entries with the same Oodle library as GTA Handling, so they can be played
  and replaced like the others; the replacement is written uncompressed into the sound pak as before. If the library
  is not available, the list says so and ModLab tries again after five minutes.

## [1.17.1] - 2026-12-20

### Fixed
- **GTA V automod: 'Fatal error!' or a hang while loading with the cooked car**: the Definitive Edition stores two things
  differently from a stock Unreal 4.26. Parameters of material instances are binary instead of tagged properties (the
  game read random bytes as a texture reference and crashed), and models have no adjacency index buffer (the game read
  it as the next part of the model). ModLab now converts both when it installs the cooked pak; everything else in the
  pak stays the same. Tested in the game with a GTA V bike in place of the PCJ-600. Nothing to cook again: *Install
  cooked pak* is enough.

## [1.17.0] - 2026-12-20

### Added
- **Mod catalog** (*Home → Mod catalog*): publish your own mods as a GitHub Release in a public mods repository
  (default `jbogaert-labs/modlab-mods`), with the mod files, source PNGs, automatic screenshots and a manifest (name,
  game, version, description, licence and sources, sha256 of every file and of the zip). *From GTA Map* fills a draft
  with the installed `970-ModLab-Map_P.pak`, the map textures and screenshots made from the map. Publishing uses the
  organisation's release app or a fine-grained token (from `.env` or stored encrypted); without one, download the
  bundle and upload it yourself. The catalog lists the published mods with previews and installs them after checking
  every sha256, always backing up the original first; *Remove* restores it. `addons/modlab-mods` holds the workflow
  that builds the repository's `index.json` and README gallery.
- **Bundle for AI chat** (Mod catalog and GTA Map, step 4): a zip with the map texture (full size and 2048 px),
  screenshots, manifest and a task text, to have a separate chat make the map more realistic.
- **FH6 Audio: Load AI proposal**: a motor sound proposal from the AI assistant can now be loaded straight into the
  workbench (above *Sources per part*). It fills the source per part and role with the newest cut of the proposed
  recording, sets the peak and the idle gain, and fills the Acc/Dec levels for *Rebuild*. Recordings that have not
  been cut yet or are no longer in the session are listed.

## [1.16.7] - 2026-12-20

### Security
- ModLab refuses writing requests (POST, PUT, DELETE) that come from another website (CSRF). Behind Authentik the
  browser sends the login cookie along, so a foreign page could post uploads or forms to ModLab. ModLab's own pages,
  scripts and the AI worker are not affected. `MODLAB_ALLOWED_ORIGINS` and `MODLAB_CSRF_CHECK=0` are available.
- `/api/uploads` has an upper limit (`MODLAB_MAX_UPLOAD_MB`, default 4096 MB) and never uses `.` or `..` as file name.
- Old automod page: Freesound names, users and links (third-party text) were placed in the page as HTML. They are
  now escaped, and only `http(s)` links are used. Also escaped: telemetry recording names and AI audio assignments.

### Fixed
- **GTA V automod: wrong scale in the skeleton of the cooked car**: the model was written in metres with a
  mirrored axis, so Unreal put the conversion in the root bone (scale -100, 100, 100 and half a turn), while the game
  keeps its own skeleton (scale 1, centimetres). The FBX now uses Unreal's own units and axes, so the root bone
  stays at scale 1. Cook the car again after updating; the helper stays at version 7.
- Duplicate banks were not merged automatically at startup: the background task could start before a helper existed,
  so it stopped after removing the duplicates and before writing the aliases for the old bank ids.
- Audio streaming: a `Range: bytes=-N` request (the last N bytes, used by some players) returned the first N bytes.
- FH6 Map: the Dutch and English help text of *Find the problem* now say the same thing.
- **No game source set up**: 16 pages (Weather God, Lights, Map, Textures, Backup, Add-on and others) only showed
  *server and share are required*. Every page now shows one clear bar, in Dutch or English, with a link to set up
  the shared folder on the start page. The API answers 400 with the header `X-ModLab-Error: no-source`.
- **English**: parts of the explanations on Backup all, Sound per car, ReShade and Handling stayed Dutch (text that
  ran over more than one line). My own copies now shows server errors fully in English.
- Weather God and Sky & time: the chosen preset was dark text on a dark background.
- Livery planner: the status could read *done* without a result (state read after an older `meta.json`), and a
  status request during the final write could read a half-written file. Status is now read first and the file is
  replaced atomically.

## [1.16.6] - 2026-12-20

### Fixed
- **GTA V automod: game hung while loading with the cooked car**: the car brought its own materials, with shaders
  made by a stock Unreal 4.26; the Definitive Edition hangs on those while loading. The materials are now material
  instances of a material that is already in the game (`MI_Env_Base`, the one HD map mods use too): texture in
  *BaseColor*, colour in *ColorMult*, no shaders of their own. A stand-in with the same parameters lives only in the
  cook project and does not go into the pak. Glass is dark instead of see-through (that would need its own shader).
  Helper version 7: put the helper on the PC again, run `install-helper.bat` and cook again.

## [1.16.5] - 2026-12-20

### Fixed
- **GTA V automod: skeleton still in the pak**: the skeleton the import created did not always carry the expected
  name, so it was neither renamed to the game's path nor left out of the pak. ModLab now asks the model which skeleton
  and physics asset it uses, renames exactly those to the paths of the original car, and leaves every skeleton and
  physics asset out of the pak. `cook.log` lists all cooked files and what stayed out. Helper version 6: put the
  helper on the PC again, run `install-helper.bat` and cook again.

## [1.16.4] - 2026-12-20

### Fixed
- **GTA V automod: game froze when spawning the cooked car**: the pak also replaced the car's skeleton and physics
  asset. The game's animations and vehicle physics are built on its own skeleton, so a new one can hang the game. The
  pak now holds only the model, its materials and textures; the model uses the same bones and paths, so it fits the
  original skeleton. Helper version 5: put the helper on the PC again, run `install-helper.bat` and cook again.

## [1.16.3] - 2026-12-20

### Fixed
- **GTA V automod: still 'car has no bones'**: both FBX files were read, so the problem was in the scene itself. Every
  node now carries the properties Blender writes (among them `DefaultAttributeIndex`, without which the FBX SDK may not
  find a node's skeleton attribute), and the kit holds a third version with the bones under an `Armature` node, the way
  Blender exports a skeleton. The cook tries the three in turn and logs which one worked. Helper version 4: put the
  helper on the PC again and run `install-helper.bat`.

## [1.16.2] - 2026-12-20

### Fixed
- **GTA satellite map in Vice City: player drowned and the recording restarted in a loop**: during the recording the
  (invisible, frozen) player was put 2 m above the ground, which above the sea is the sea bed; Vice City's water lies
  higher than 0 m, so he drowned (*wasted*), was put back and drowned again. He is now parked at least 30 m up (frozen,
  so he does not fall). If the player still dies or gets busted, the recording stops with a clear message instead of
  starting over; carry on later with *Continue (skip existing tiles)*. Install the mod menu again from ModLab
  (GTA -> Mod menu) to update the script and the add-on.

## [1.16.1] - 2026-12-20

### Fixed
- **GTA V automod: 'car has no bones' when cooking**: Unreal 4.26 imported the model without its skeleton. The cook
  kit now holds the car as a binary FBX 7.4 written the way Blender writes it (the form Unreal reads most reliably),
  with the ASCII FBX (now with property templates and skeleton attributes like the FBX SDK writes them) as a fallback:
  the cook tries the binary one first and logs which one worked. Helper version 3: put the helper on the PC again and
  run `install-helper.bat`.
- **GTA mod menu (F2): game crash when giving a weapon**: forcing the weapon model to load made the Definitive Edition
  load the weapon blueprint outside the game thread (`AssembleReferenceTokenStream ... non-game thread`). Weapons are
  now left to the game's own streaming. Install the mod menu again from ModLab (GTA -> Mod menu) to update the script.
- **GTA mod menu (F2): name your saved spots**: after *Save current spot* you can type a name straight away (Enter =
  save, Esc = keep 'Spot 1'); *Ins* renames the selected spot.

## [1.16.0] - 2026-12-20

### Added
- **GTA satellite map: the sea like on a satellite photo**: when stitching, ModLab reads the game's own `water.dat`
  from the base pak (all seas, rivers and lakes) and combines it with the colour of the water in the capture, so
  beaches and quays stay land. With *Use as map image* the sea is then coloured turquoise along the coast and deep
  blue further out; waves stay visible, boats and piers stay as they are. Can be switched off (*colour the sea*). Stitch
  again after updating; no new recording needed. San Andreas and Vice City/III layouts of `water.dat` are supported.
- **GTA map: seamless edge**: the outer edge of the map texture stays the carrier's own (the map mod fades its edge into
  the colour of the water around the map), so the satellite map no longer ends in a hard line.

### Fixed
- **GTA V automod helper: Unreal Engine 4.26 not found**: an Unreal Engine 4.26 installed by the Epic Games Launcher
  outside Program Files (e.g. `C:\Users\<name>\Epic Games\UE_4.26`) was not found. One shared search (`find-ue.ps1`,
  used by the helper, `install-helper` and `cook.ps1`) now checks UE4_ROOT (process, user and machine), the path saved
  at install, the registry (HKLM/HKCU, 64- and 32-bit view), the launcher's `LauncherInstalled.dat` and the usual
  folders on every fixed drive. `cook.log`, `install-helper` and the ModLab status show where it looked. Helper
  version 2: put the helper on the PC again and run `install-helper.bat`.

## [1.15.2] - 2026-12-20

### Added
- **GTA map: your satellite capture straight onto an HD map mod**: with *Use as map image* ModLab now lays the
  capture onto the carrier's texture by itself. It looks for where roads and coastline coincide, so the aspect ratio
  and the part of the world no longer have to match (tested with the *San Andreas Satellite Map* pak: map 4096x4096
  and radar 4096x4136 both line up). Where the capture does not reach, the carrier's own image stays. A capture that
  does not fit the texture (a radar icon, another game) is refused with a clear message.
- **GTA map: map and radar in one go**: every texture of the carrier can be staged separately (choosing another
  texture keeps what is already staged) and *Install* puts all staged textures into the same pak.

### Fixed
- **GTA map: a normal map was picked as the map**: map mods with a relief texture (`_N`, purple-blue) had that
  one selected because it is the biggest. ModLab now skips normal maps when choosing and refuses to put a capture on one.
- **GTA satellite map: squares in the sea and a blue-green haze**: the water looks lighter straight below the camera
  than at the edge of the screen, so every tile left a light square in the sea. ModLab now measures that brightness
  pattern over all tiles and removes it, and corrects the colours automatically (levels per colour: the haze and the
  blue-green tint from 950 m of air go away). Can be switched off (*correct colours and squares in the sea*); just
  stitch again, no new recording needed.
- **GTA map: 'Use as map image' only with a real map carrier**: the carrier "from the game" only holds radar icons, so
  the map image ended up in one of them and nothing changed on the map. The page now explains that an HD map pak (a map
  mod that replaces the DE's 3D map with a plane with an image) is needed as carrier.

## [1.15.1] - 2026-12-19

### Fixed
- **GTA satellite map: rows shifted and a strip of loose tiles**: tiles from an earlier, bigger recording were still in
  the game folder and were stitched in ("-11 tiles missing"); ModLab now only uses the tiles of the current grid. The
  tiles also overlapped far too little in the DE (~5 %, so the step could not be measured reliably): the camera now
  hangs higher (SA 950 m, GTA III/VC 420 m) and ModLab uses more of the screen (85 %), for ~30-40 % overlap; pairs with
  almost no overlap are no longer trusted. Record again (not *Continue*) after updating.

## [1.15.0] - 2026-12-19

### Added
- **ModLab helper on the game PC** (Windows): put it on the PC from the GTA V automod page and double-click
  `install-helper.bat` once (no admin rights; it starts hidden at logon). After that *Put the model in the game* does
  everything from ModLab: ModLab writes the cook kit and a request, the helper cooks it with Unreal Engine 4.26 and
  ModLab installs the pak by itself (with backup, when the game is closed), with live status and log on the page. The
  helper only runs its own installed copy of the project and scripts (in `%LOCALAPPDATA%\ModLab\helper`), never a
  script from the shared folder; `cook.ps1` checks the paths and names in `vehicle.json`. Unreal Engine 4.26 itself
  still has to be installed once through the Epic Games Launcher.
- **GTA mod menu (F2): many more options** (based on what other trainers offer, only with the game's own script
  commands): my vehicle (flip upright, explode, delete, SA: nitro and open all doors, VC: open trunk); spawned vehicles
  are tracked (above 30 the oldest goes, *Clear spawned vehicles*); player (never tired, fast reload, police / everyone
  ignore me, more maximum health, money +1,000,000, suicide); SA stats (ripped, stamina and lung capacity, all driving
  and weapon skills max, reset body); weapons (all weapons, remove all weapons); world (freeze time, clear cars around
  me, put out fires, free resprays). Without model IDs, *Spawn vehicle* still offers the cars that have a spawn cheat.

## [1.14.0] - 2026-12-19

### Added
- **GTA V automod: model and textures really in the game** *(experimental, not yet tested in Unreal or in the game)*:
  *Make cook kit* puts a folder `ModLab-cook/<car>/` next to the game on the game PC with an Unreal Engine 4.26 project
  named `Gameface` (like the game), the GTA V model as FBX on the skeleton of the car it replaces, its textures, simple
  materials and `cook.bat`. Double-click `cook.bat` on Windows (Unreal Engine 4.26 from the Epic Games Launcher): it
  imports the model, cooks it for Windows (unversioned) and makes a pak with exactly the paths of the original car;
  *Install cooked pak* then installs it with a backup via Replace cars. Cooking happens on Windows because the game
  needs DirectX shaders, which the Linux editor (the Unreal container) cannot compile.
  - `plugins/ue4asset.py` reads the bone names, hierarchy and material slots of the original car from its cooked files
    (the native part after the unversioned properties), so the new model gets exactly the bones the game looks for.
  - `plugins/gta5/fbx.py` writes the FBX itself (no Blender needed); GTA V bones are matched to the classic names
    (cars and bikes), parts without a match hang on the body. Rotation 0/90/180/270° if the car ends up turned.
  - `plugins/gta_cookkit.py` builds the kit, `addons/unreal/` holds the project template, `cook.ps1` and
    `cook_vehicle.py` (Unreal Python).

### Fixed
- **Oodle: the real cause of "got 0 of 63488 bytes"**: for a file stored as one compressed block, the block size in a
  v10+ pak index is rounded down to steps of 2048 bytes (a 64,123-byte `handling.cfg` says 63,488). ModLab asked Oodle
  for exactly that many bytes, so Oodle refused. A single block now unpacks to the full file size. GTA handling, the
  model IDs of the mod menu and the cook kit read the base pak automatically again.
- **GTA satellite map came out in wild false colours**: the DE has a 10-bit back buffer, and the screenshot came back as
  raw R10G10B10A2 pixels. The add-on recognises that and converts to normal colours. Because the colours were wrong,
  the overlap could not be measured either ("overlap estimated"). Record again: ModLab now also throws away its copy of
  tiles from an earlier recording (`run` in `satmap.txt`), even when the files are the same size.

## [1.13.1] - 2026-12-19

### Fixed
- **Oodle still failed in 1.13.0** ("got 0 of … bytes", with a correct Kraken block): ModLab now gives the Oodle
  decoder its own memory (`OodleLZDecoder_MemorySizeNeeded`); the Oodle library from Unreal does not always have an
  allocator of its own. New check on the server: `python -c "from plugins import oodle; print(oodle.self_test())"`.
- **GTA prerequisites status gave a 500** when a file in the game folder could not be read (for example `dxgi.dll` in
  use by the running game): that game now gets an error line and the rest of the page keeps working.
- **GTA satellite map: the game crashed after 30-60 s** (`AssembleReferenceTokenStream ... called on a non-game thread`):
  the camera now flies the grid like a snake, so the next tile is always next to the previous one (no more jumps of
  kilometres at the end of a row), and the bridge no longer forces `LOAD_SCENE`. After a crash: start the game again and
  choose *Continue*, the tiles already taken are kept.
- **GTA satellite map was blurry on some tiles**: ModLab waits longer per tile (3 s at normal quality) so the game can
  load the sharp textures, and switches the ReShade effects off during the recording (depth of field and colour filters
  ended up on the map); they come back when the recording stops.

## [1.13.0] - 2026-12-19

### Added
- **GTA: real satellite map from the game** *(experimental, not yet tested in the game)*: new item *Record satellite map*
  in the F2 mod menu. The CLEO Redux bridge hangs the camera straight down above every tile of a grid (noon, sunny, no
  HUD, radar or traffic; San Andreas also with a narrow FOV), the add-on takes a screenshot per tile, crops the middle
  and writes `modlab-satmap/tile_<row>_<col>.bmp` next to the add-on. *Only around me* to test, *Continue* skips tiles
  that are already there, F2 or Esc stops. On the map page a new section fetches the tiles, measures the overlap between
  neighbours (phase correlation) and stitches them into one image (`plugins/gta_satmap.py`), to download or to use as
  map image. Quality test/normal/high sets the grid.

### Changed
- **GTA mod menu (F2) can be clicked** with the mouse, like the F1 menu, with a *Back* button. The arrow keys now come
  from ReShade's own input (like F1/F2), with the old way as fallback, so they also work when the game uses Raw Input.

### Fixed
- **Oodle**: if a block does not start exactly where the pak index says, ModLab finds the Oodle header right next to
  it; reads from the network share are completed when they come back short; a block from an older compressor is retried
  without 'fuzz safe'. The error now says where the block was and how it starts, so a remaining problem can be traced.

## [1.12.0] - 2026-12-19

### Added
- **Admin page** (`/admin.html`, linked from *Admin* on the start page):
  - **About & updates**: current and latest version, the changelog of every newer release, the two sponsor buttons
    (GitHub Sponsors, Buy me a coffee) and an **Update** button with a live update log. The button works when ModLab
    runs the image from GitHub and has the Docker socket (new optional `compose.update.yaml`): a helper container
    from ModLab's own image pulls the new image, recreates the container with the same settings and starts the
    previous version again if the new one does not keep running. Nothing typed on the page is run as a command.
    For an image you built yourself or without the socket the page shows the exact commands.
  - **ClusterForge**: a clear note to update through ClusterForge, never with the button (a container that replaces
    itself can damage the cluster); with `MODLAB_INSTALL=clusterforge` or a `clusterforge` label the button is off.
  - **Crash log**: unexpected server errors, 500 responses and JavaScript errors of the pages are kept in
    `data/crashlog` (passwords, tokens and keys masked, no query strings). View, export, clear, switch off, and
    *Report a bug on GitHub* with the version and the last error filled in.
- The start page shows when a new version is available.

### Changed
- **GTA handling is automatic again**: ModLab now reads `handling.cfg` straight from the game's base pak, also when it
  is compressed with Oodle. The first time, ModLab fetches the official Oodle library (Oodle 2.9.10 for Linux, the one
  FModel and repak use, ~700 kB) and checks its sha256; it is kept in `/data/tools/oodle`, so after that it works
  offline. After a game update, `handling.cfg` is read again by itself. Uploading the file by hand (FModel) is only
  needed when the server cannot reach the internet. New `plugins/oodle.py`; `plugins/ue4pak.py` reads Oodle entries.
  Options: `MODLAB_OODLE_LIB` (your own library) and `MODLAB_OODLE_DOWNLOAD=0` (no download).
- **GTA map: carrier from the game**: new button *Make carrier from the game* (runs once by itself when there is no
  carrier yet). ModLab collects the map and radar textures from the game's own paks (Oodle included) into a small
  uncompressed pak and uses that as carrier, so you no longer need someone else's map pak. Map paks compressed with
  Oodle can now be used as carrier too. A data mod such as a weapon.dat fix is refused with a clearer message.
  *Not yet tested in the game*: whether the game shows these textures on the map or radar.
- `docker-entrypoint.sh` keeps the group of a mounted Docker socket when it drops root, so the update button (and the
  Unreal plugin) can use the socket as the `app` user.

### Fixed
- **GTA mod menu: installing gave an Internal Server Error** in Docker: the image did not contain the CLEO Redux bridge
  script (`addons/gta-menu/cleo/modlab-menu.js`), so the F2 menu also showed "missing: bridge script". The Dockerfile
  now copies it, and a missing script gives a clear message instead of a 500.
- **GTA mod menu: model IDs are read again** from `vehicles.ide`/`default.ide`, which are compressed with Oodle (spawning
  any vehicle needs them). An old cached "compressed with Oodle" error is read again by itself.

## [1.11.1] - 2026-12-19

### Fixed
- The 1.11.0 release still contained the old GTA add-on (`vendor/gta-menu/modlab_gta_menu.addon64`) without the F2 mod
  menu, because the CI build could not overwrite the existing file. 1.11.1 ships the add-on built by CI.

## [1.11.0] - 2026-12-19

ModLab 1.11.0: GTA Trilogy DE gets a real mod menu (**F2**), used with the arrow keys. It runs its commands through the
game's own script commands with CLEO Redux, so it can spawn any vehicle, change the player, weapons, world and teleport.
*Experimental*, not yet tested in the game.

### Added
- **GTA mod menu (F2)** *(experimental, not yet tested in the game)* in the existing ReShade add-on
  (`addons/gta-menu`), next to the F1 cheat menu.
  - Arrow keys to move (hold to repeat), Enter or → to select, Backspace or ← to go back, PageUp/PageDown, Home/End,
    and a letter jumps to the next item starting with it.
  - **Spawn vehicle**: every vehicle of the game, with its model ID read from `vehicles.ide` / `default.ide` in the
    base pak (trains left out), optionally getting in right away. **My vehicle**: repair, indestructible, boost (not
    in GTA III), random colour. **Player**: health, armour, wanted level, never wanted, invincible, money.
    **Weapons** (the model is loaded first), **World** (time, weather, traffic, pedestrians, slow motion),
    **Teleport** (up 5 m, save spots, Del deletes) and the cheats.
  - The add-on puts commands in a queue; a small CLEO Redux script (`addons/gta-menu/cleo/modlab-menu.js`, installed
    as `CLEO/modlab-menu[mem][dll].js`) reads it through the Dylib plugin, runs the game's script commands and reports
    position, health and wanted level back. Only commands the game supports are used (checked against the Sanny
    Builder command lists in the test).
  - Without an active bridge the menu says so and does not queue anything.
- **CLEO Redux** (1.5.1 x64 portable, from the official GitHub release, sha256 checked) as a new prerequisite:
  `cleo_redux64.asi` and its plugins go into `Gameface/Binaries/Win64`, with a backup. The mod menu page shows per game
  whether the ASI loader, CLEO Redux and the bridge script are in place.
- Tests: `addons/gta-menu/test.sh` (C++ menu logic without Windows, and the bridge script with node),
  `tests/test_gta_modmenu.py`; the add-on is built and tested in CI (artifact `modlab-gta-menu`). The old Wine test is
  now `addons/gta-menu/test-wine.sh`.

### Changed
- The F1 cheat menu types cheats in its own Windows thread instead of `std::thread`, so the add-on builds with any
  MinGW thread model.

## [1.10.0] - 2026-12-19

ModLab 1.10.0: GTA Map gets its own satellite look for GTA III (Liberty City) and Vice City (Miami). Both are
*experimental* and not yet tested in the game; they need a map pak as a carrier, like the other GTA Map styles.

### Added
- **GTA Map: Liberty City style for GTA III** *(experimental, not yet tested in the game)*. Two new styles for
  GTA III (`liberty-city`, `liberty-city-kleur`, the default for that game) give the map a cool, grey New York look
  instead of the green-land satellite look: dark grey-blue water (also from black "classic radar" water), city
  blocks with grey roofs and cast shadows, some suburbs with gardens, docks with sheds and containers, parks,
  concrete for the airport, roads as asphalt. Its own recognition of the drawn map, so dark grey city no longer
  becomes forest. Procedural texture on world coordinates (seamless between tiles, scaled to a ~4 km map), optionally
  with the GSI aerial texture on top. The regular styles stay available. Code: `plugins/gta_map_gta3.py`, test:
  `tests/test_gta_map_gta3.py`.
- **GTA Map: Vice City satellite look** *(experimental, not yet tested in the game)*: two new styles for GTA Vice City,
  *Vice City satellite* and *Vice City satellite + aerial photo structure* (`plugins/gta_map_vc.py`). Instead of the
  Japanese aerial look it paints Miami: light turquoise water with sandbanks near the coast and deep blue further out
  (from the distance to the coast over the whole map, so tiles stay seamless), white beaches, palms and swamp near the
  water, golf courses, and pastel roofs with streets, trees and pools. Drawn by ModLab itself, nothing is downloaded
  (the photo variant adds the GSI structure on top). Only shown for Vice City. Still needs a Vice City map pak as
  carrier. Test: `tests/test_gta_map_vc.py`.

## [1.9.0] - 2026-12-19

ModLab 1.9.0: Forza Horizon 6 gets its own in-game mod menu (**FH6 Menu**), a ReShade add-on for offline play
with live telemetry, an automatic address finder, teleport and freezing values. The new part is *experimental*
and not yet tested in the game.

### Added
- **FH6 Menu** *(experimental, not yet tested in the game; offline use only)*: your own mod menu in Forza Horizon 6
  as a ReShade add-on (`addons/fh6-menu`, opens with F2). Installing asks you to confirm a ban warning; the page can
  also switch the menu off for online play.
  - **Live**: car, RPM, gear, speed and position from Data Out, fetched from ModLab (`/api/tele/live?raw=1`).
  - **Finder**: finds position, RPM and speed in memory by itself by comparing with the telemetry, tests the
    position (the car briefly goes up 15 m) and then looks for a pointer chain from `forzahorizon6.exe`, so the
    address also works after a restart. A custom float/int search covers values that are not in the telemetry.
    Found chains are saved per game version; after an update the Finder searches again.
  - **Teleport** (saved spots, up 5 m to get unstuck) and **Values** (read, write, freeze).
  - Deliberately not in the menu: credits, wheelspins, skill points, cars and garage, and nothing that bypasses
    anti-cheat or anti-debug.
- GitHub Actions workflow **Add-ons** builds and tests the add-on (artifact `modlab-fh6-menu`).

## [1.8.0] - 2026-12-18

ModLab 1.8.0: the ReShade editor downloads every effect package from the ReShade installer's list and
recognises many more effects.

### Added
- **ReShade editor: download all effects.** The new button *Download all effects* shows the same list as the
  ReShade installer ("Select effect packages to install": `EffectPackages.ini` in the `list` branch of
  crosire/reshade-shaders) and downloads the ticked packages from GitHub to the server, into
  `data/reshade/shaders/<package>/`, so the editor knows every effect without cloning repositories by hand. Nothing
  changes on the game PC.
  - Per package ModLab follows the rules of the installer: the `Shaders` folder (found in the installer's search
    order), the `Textures` folder, `DenyEffectFiles` left out, no add-ons. Deliberately different: without a `Textures`
    folder no loose images are taken, executable files are skipped, and one failing package does not stop the others.
  - If the branch in the list no longer exists (HTTP 404), ModLab tries the default branch of the repository and says
    so. In today's list 5 of the 46 packages point to a `master` branch that their repository no longer has.
  - Progress per package, stop, download again to update, remove a downloaded package. The list is kept on the server,
    so it still shows without internet. Each package gets a `modlab-package.json` (source, sha256 of the zip, date,
    effects); only folders with that file are replaced or removed, your own folders in `shaders/` are left alone.
  - Downloads only go to public https addresses, are limited in size, and are unpacked with checks on paths, links
    and size. Test: `tests/test_reshade_packs.py`.
  - With today's list: 46 packages, 514 effects, about 140 MB to download and 94 MB on the server.

### Changed
- **The ReShade editor recognises many more effects.** The `.fx` reader dropped an effect when a limit was written as
  `0.0f`, `1u` or `BUFFER_WIDTH`, when a tooltip contained `>` (qUINT), or when a preprocessor line stood between a
  technique and its annotation (OtisFX). Of the 514 effects in the installer's packages, 507 now show up in the editor
  instead of 382, including all of qUINT and nearly all of prod80. Labels and limits after a macro such as `__UNIFORM_SLIDER_INT1`
  and choice lists written as several strings are read correctly too.
- ReShade editor: the same `.fx` file in two folders is shown once (it also ended up twice in the preset), the pack
  filter applies as soon as you pick a pack, and texts from shader files are no longer inserted as HTML.

### Fixed
- ReShade editor: the default of a vector parameter was read wrong: `float3(1.0, 0.5, 0.25)` became `3, 1.0, 0.5`
  (the digit of `float3` counted as a value), and `.5` became `5`. An effect added in the editor therefore got wrong
  colours and positions in the preset until you changed them.

## [1.7.0] - 2026-12-18

ModLab 1.7.0: GTA Trilogy DE reads add-on cars of GTA V (**GTA V automod**). Upload a `dlc.rpf`, pick the car it
replaces, and ModLab puts its name, handling and engine sound on that car. The model is exported for Blender and
Unreal and is not converted yet. The new part is *experimental* and not yet tested in the game.

### Added
- **GTA V automod** *(experimental, not yet tested in the game)*, a new part of GTA Trilogy DE: upload the `dlc.rpf`
  of a GTA V add-on car (or the zip it comes in, or a loose `.awc` engine sound) and pick which car of the game it
  replaces.
  - ModLab reads the archive itself, without OpenIV: browse and extract the files, textures as PNG/DDS, sound as
    WAV, the model as `.glb` with a preview image. Only archives without encryption (like add-on mods) and GTA V
    Legacy.
  - Applies the name and description (car list and mod menu) and the top speed and mass (handling), and rebuilds
    the engine bank of the replaced car from the engine sound of the mod, sample by sample at the pitch and length
    of the original. The handling and sound paks can be installed right away. Which engine bank belongs to the
    replaced car is something you pick once; ModLab remembers it in the car list.
  - The model is exported with textures, bones and materials for Blender and Unreal. Cooking it into a car pak is
    not automated yet, so the model itself does not change in the game.
  - The format readers (`plugins/gta5/`) follow CodeWalker (dexyfex, MIT) as the reference. Test:
    `python tests/test_gta_automod.py` and `python tests/test_ui_gta_automod.py`.

## [1.6.0] - 2026-12-18

ModLab 1.6.0: GTA Trilogy DE gets a map with a satellite look (**GTA Map**), made with the same game-independent
satellite module as the FH6 map. It works with a map pak as a carrier. The new part is *experimental* and not yet
tested in the game.

### Added
- **GTA Map** *(experimental, not yet tested in the game)*, a new part of GTA Trilogy DE: give the map and the radar
  a satellite look, or put in your own map image. In the Definitive Edition the map is not a texture: the radar and
  the pause menu map are a camera pointing at 3D models of the map, coloured by materials. An image as the map
  therefore needs a pak that replaces those models with a textured plane (the way the HD map mods do), and ModLab
  cannot cook models. So GTA Map works with a **carrier**: a map pak you upload, or one that is already in `~mods`.
  ModLab finds the textures in it, shows them, and replaces only the pixels of the map texture, at the same size and
  in the same format, so models, materials and the texture's `.uasset` stay byte for byte the same.
  - The new pixels come from the same game-independent `satmap` module and aerial photo library as the FH6 map:
    *Satellite (photo)* (shape, roads and coast from the map, fine structure from real aerial photos, 国土地理院 /
    GSI Japan), *Satellite (colour)*, or *Own image* (the map or your own map image unchanged). Extra for drawn GTA
    maps: a darker sea and soft large-scale variation in the land.
  - Live preview of the whole map or a full-size crop, staging on the server (made in pieces with an overlap, so it is
    seamless), then install as its own pak (`970-ModLab-Map_P.pak`) with a backup, on/off and remove.
  - Other paks in `~mods` with the same files (the carrier itself, if it was installed) are switched off (`.off`),
    because otherwise it is not certain which one the game loads; removing the map switches them back on.
  - *How the map is built in your game* lists the radar and map assets in the game's own paks (models, materials,
    textures, with their compression).
  - A pak compressed with Oodle cannot be used as a carrier (no compression or zlib is fine). One map texture per
    carrier is replaced.
- `plugins/ue4tex.py`: reads cooked Unreal Engine 4 textures (Texture2D, UE 4.20–4.27: DXT1/3/5, BC4/5/7, BGRA8,
  RGBA8, G8; mips in the `.uexp` and the `.ubulk`) without needing the `.uasset`, and rewrites them at exactly the same
  size. Strict checks: anything that does not match the expected layout is refused. Checked against a real cooked
  4.27 texture (`tests/fixtures/ue4tex`, MIT, see `SOURCE.md` there). Test: `tests/test_gta_map.py`.

### Changed
- `plugins/ue4pak.py`: `write_pak(files, out=file)` can stream a large pak to a file (a value may be a function that
  returns the bytes, so only one file is in memory at a time) and `Pak.read(path, limit=…)` takes a size limit for
  large textures. Without the new arguments the output is byte for byte the same as before.

## [1.5.0] - 2026-12-18

ModLab 1.5.0: FH6 Audio makes its own engine sound from measured recordings (resynthesis), sounds better in high
gears, and is now one plugin with one menu on top of a game-independent audio core. New parts are *experimental* and
not yet tested in the game.

### Changed
- **FH6 Audio is one plugin with one menu.** On the Forza Horizon 6 page there is one *FH6 Audio* card (instead of six
  cards and a separate "more audio tools (older)" block), and every audio page has the same menu at the top:
  *Make a mod* (step by step, automatic, simulator), *Per car & effects* (sound per car, effect sounds, radio) and
  *Banks & files* (workbench, review, automod (old), library). In the code all FH6 audio parts are in
  `plugins/fh6audio/` and `app.py` loads one plugin; API paths, plugin IDs and saved builds stay the same, and the
  old module names (`plugins/fh6_audio.py`, `audio_workbench.py`, ...) still work.
- **New `audiocore/`: the game-independent audio core**, so other games (e.g. GTA) can reuse it: RPM tracking,
  cycle analysis, resynthesis, granules (`granular.py`: crank alignment, sound model, sweeps, loops, split off from
  `fh6synth/ingame.py`), wav i/o, MS-ADPCM, FMOD/FSB5 banks and Freesound. Plugins use it through
  `plugins/audio_core.py`; the fh6synth CLI finds it by itself (`/app/audiocore` in the container,
  `MODLAB_AUDIOCORE` elsewhere). `vendor/fh6synth/` keeps what is FH6-specific (EngineSynth zip and xml, in-game
  finish, game emulator). Test: `tests/test_fh6audio_plugin.py`.

### Fixed
- **FH6 Audio: engine sound in high gears (4th-6th).** Slow RPM rise sounded worse the higher the gear (1st best,
  5th/6th bad). In a high gear the game stays around the same few sweep granules and jumps between them at random.
  Two causes, both fixed in the build (`ingame.py`), for every new build:
  - granules from different recording parts started at a different crank angle, so those jumps did not join up:
    all granules now start at the same crank angle, with the seam at the quietest point of the cycle;
  - a short pull has only a handful of cycles per RPM range, which then repeated over and over: every real cycle is
    used once, the sweep is denser (0.1 % RPM per granule, max. 1200), and where the recording runs out of
    different cycles ModLab adds new ones from a sound model measured from the real cycles around them. Loops get
    the same filling.
  Measured with the emulator (`tests/test_slow_gear.py`): repetition 5th gear 80 % → 20 %, 6th 89 % → 31 %;
  cycle-to-cycle coherence 0.67 → 0.90 (recording itself ~0.95). Old behaviour: `ingame_opts`
  `{"align": false, "sweep_fill": false, "sweep_step": 0.0025}`. Rebuild existing mods to get this.

### Added
- **FH6 Audio: Resynthesis** *(experimental)*, in *Analyse & cut*. Instead of cutting, ModLab measures the recording:
  per RPM the sound of one engine cycle (level and phase per engine order) and how much cycles differ from each other.
  With that model it makes new, clean Acc and Dec sweeps and an idle over the RPM range you choose. Wind, voices and
  music average out, the RPM curve is refined phase-locked (errors of a few percent), RPMs the recording does not reach
  are filled in (up to ×1.6 above, ×0.6 below) while keeping the engine's order pattern and the exhaust/intake
  resonances in place, and an idle part of the recording is measured and merged. A self-check re-measures the result
  (score 0–100). The wavs go into the build as regular cuts. Also as `fh6synth resynth` and `POST /api/audio/resynth`
  (`vendor/fh6synth/resynth.py`, test `tests/test_resynth.py`).

## [1.4.0] - 2026-12-18

### Added
- **FH6 Map: *Satellite (photo)*** (new default style): shape, roads, rivers, coast and relief come from the game
  map; the fine structure (tree crowns, crop rows, roofs, ripples on the water) comes from real aerial photos
  (国土地理院 / GSI Japan seamless aerial photo, free to use with attribution). Only the finest zoom level is built;
  the coarser levels are made from it, so all tiles and levels line up. About 2.5 minutes per season to stage; the
  first time ModLab fetches ~250 small aerial pieces (~45 s).
- `plugins/satmap.py`: the satellite look as a **game-independent module** (land-cover recognition, line/road mask,
  seamless texture on global coordinates, aerial-photo library with a pluggable source), ready for other games' maps
  (e.g. GTA).
- FH6 Map: style *Satellite (colour)* (stronger colour grade towards real satellite images, *realism* slider).

### Fixed
- FH6 Map: after installing *in place*, previews and staging read the already edited map from `media/`, so a new style
  was stacked on the old one. They now read the original kept on the server.

## [1.3.1] - 2026-12-18

### Fixed
- **FH6 map black / install failed with HTTP 500.** ModLab opened files on the game PC over SMB *exclusively*
  (smbprotocol's default without `share_access`), and FH6 Textures/Map keep zip handles open in a cache for previews.
  While ModLab held a map zip open, the game could not load it (black map, only roads), and replacing that zip failed
  (HTTP 500). Files are now opened shared (`share_access="rwd"`), cached handles close after 30 s of inactivity, and
  all cached handles are closed before ModLab replaces a map zip.

## [1.3.0] - 2026-12-18

ModLab 1.3.0: the shared folder (SMB) is set up from the start page, ModLab installs what mods need by itself, and
GTA Trilogy DE gets sound and a car list. New parts are *experimental* and not yet tested in the games.

### Added
- **Start page: shared folder on the game PC (SMB).** Status for all plugins (connected, Forza Horizon 6 found, GTA
  Trilogy DE found) and a *Set up* dialog: fill in the game PC, share, user and password, and ModLab finds the game
  folders on the share by itself (`/api/source/health`, `/api/source/detect`). Opens automatically when nothing is
  set up yet; GTA pages link to it.
- **GTA: requirements installed automatically** after a confirmation popup that shows file, source, size and
  license: *ReShade 6.8.0 with full add-on support* (needed for the mod menu; the regular ReShade skips add-ons) and
  *Ultimate ASI Loader* (MIT) as `version.dll`/`winmm.dll`/`dinput8.dll` next to ReShade's `dxgi.dll`. Downloaded from
  the official sources on request, with a backup on the game PC; ReShade presets stay. The mod menu's *Install* button
  installs the ReShade add-on build in the same step when it is missing.
- **GTA Sound:** listen to engine sounds and effects (Ogg Vorbis inside the game's sound files) and replace them with
  your own recording: trim, seamless loop, volume matched to the original, same sample rate, within the original size.
  Installed as one pak mod with backup and on/off. Sounds stored with Oodle cannot be read or replaced.
- **GTA Car list:** all cars of each game live from the share, with in-game name, *looks like* (real car), engine bank,
  and per car whether model/textures, sound and handling are stock or modified (with a warning when two paks replace
  the same car). Names are shared with the mod menu.

### Fixed
- The mod menu did not load: the regular ReShade build skips custom add-ons ("limited add-on functionality"). ModLab now
  installs the add-on build (see above).

## [1.2.0] - 2026-12-18

ModLab 1.2.0: a new main plugin for **GTA The Trilogy – The Definitive Edition**, an optional **Unreal Engine** plugin,
and a new way to install the FH6 map. Everything new is *experimental* and not yet tested in the games.

### Added
- **GTA Trilogy DE** (new main plugin, GTA III, Vice City and San Andreas). Uses the same SMB share as Forza Horizon 6,
  with its own path to the Trilogy folder. Every write makes a backup first in `ModLab-backups/gta-trilogy` on the game
  PC, with restore.
  - **Handling & top speed:** edit `handling.cfg` per car or for all cars and install it as a small pak mod in
    `Content/Paks/~mods` (same pak format as existing working data mods), with on/off. Levels from *Beginner (arcade)*
    to *Pro (sim)*. Top speed can be entered in real km/h (GTA value = km/h × 0.6, adjustable). The game stores
    `handling.cfg` with Oodle compression, which ModLab cannot unpack: upload it once per game (exported with FModel).
  - **Trainer & mod menu:** installs a trainer or ASI mod menu you upload, with backup, on/off and a check against the
    game exe. Never overwrites the game exe or ReShade's `dxgi.dll` (an ASI loader gets another name instead). Cheat
    code list per game.
  - **Replace cars:** installs ready-made car paks, reads which car they replace (`SKR_<name>`), checks that the car
    exists in the chosen game, warns about other paks replacing the same car, and can put the real top speed into the
    handling. ModLab ships no models.
  - **Mod menu (F1):** ModLab's own in-game menu as a ReShade add-on (`addons/gta-menu`, built with MinGW). Tabs with
    all cheat codes (click = the menu types the code; no memory patches) and all cars of the game, with description,
    which pak replaces them and *Spawn* for cars that have a spawn cheat. Data file written by ModLab per game.
  - `plugins/ue4pak.py`: reads Unreal Engine 4 paks (v3–v11, uncompressed or zlib) and writes small v3 paks.
- **Unreal Engine (optional)**, new main plugin: ModLab starts its own Unreal container through the Docker socket of the
  host (separate `compose.unreal.yaml`) to cook models later. Image download (GitHub token used once, not stored),
  start/stop, logs and a headless editor test. The image stays light: the Unreal Editor is never part of ModLab.
  GTA Trilogy DE uses UE 4.26; official Epic images exist from 4.27, so the page explains how to build a 4.26 image.
- **FH6 Map:** experimental *in place* mode: replaces the original `Map_Brio_<season>.zip` in `media/` itself (original
  kept on the server and the game PC; *Original* writes it back byte for byte). Reason: the ZipLoader loads a zip with
  the same name as an original zip after the original, which most likely causes the black map. Works with Test 1,
  Test 2 and *Install*.

### Fixed
- `tests/test_fh6_map.py` expected an older status format.

## [1.1.0] - 2026-12-17

### Fixed
- English interface, everywhere: text from the server (errors, status lines, explanations and advice from all
  plugins and the fh6synth audio builder) and text that pages build themselves was often still Dutch. About 1,600
  sentences were added to `ui/i18n-en.js` (e.g. the tuning sheet, handling advice, surface parameters, audio build
  warnings and the RPM analysis). Pages with their own word lists also translate server text that looks Dutch,
  including short labels such as *Banden*, without touching text that is already English.
- Job logs and other server logs (start page, audio build, Automatic audio mod, HUD, crash log, logos & loading
  screens, handling) are now translated too; timestamps and `[part]` prefixes stay as they are.
- Text with several lines (e.g. the build summary on the engine workbench) keeps its line breaks in English.
- Files the server makes follow the chosen language: the printable tuning sheet and its CSV, the readme in the
  handling zip (`README.txt` / `LEESMIJ.txt`), the source list in the mediapc zip and the diff headers in the handling
  preview.
- FH6 Map: the in-game map stayed black, even after switching back to *Original*. *Original* only removed what ModLab
  had recorded itself, so loose tiles from earlier attempts (or an empty `Map_Brio_<season>` folder), a map zip set
  from the Textures page and `zipmanifest.user.xml` lines pointing to a missing zip stayed behind, and the game kept
  loading them. *Original* now cleans up every map file in `mediapc` (with a backup on the game PC), and installing
  the map as a zip removes stray loose tiles first. The page warns when such leftovers are found.

### Added
- Sentence templates in the translation dictionary: a key with `{}` stands for any text (a name, path or another
  message), e.g. `"{} niet gevonden": "{} not found"`; long messages are also translated part by part.
- `plugins/i18n_server.py`: the same translation on the server side, for files the server makes. The language comes
  from `?lang=` or the `modlab-lang` cookie that the pages now set.
- `tests/test_i18n.py`: checks that every Dutch text in the server code has an English translation and that the
  server and the browser translate exactly the same way.
- FH6 Map: *Map black in the game? Find the problem*, with two tests that each need one game start: the original tiles
  byte for byte (tests the zip, the manifest and the loader) and the original tiles re-encoded without a style (tests
  the texture encoder).

## [1.0.0] - 2026-12-14

First public release.

### Added
- One-line installers: `install.sh` for Linux (amd64/arm64) and `install.ps1` for Windows (Docker Desktop with WSL 2).
  Running the same command again updates ModLab; your `.env` and `data` folder are never overwritten.
- Prebuilt image `ghcr.io/jbogaert-labs/modlab` for amd64 and arm64.
- Forza Horizon 6 tools: engine audio (recording search, analysis, building, automatic audio mod, simulator), sound per
  car, handling and telemetry, game settings, weather, sky & time, lights, tyre smoke, HUD, quick start, map,
  liveries, textures, logos & loading screens, parts, pause-menu addon, radio, mod manager with health check, backup
  and crash log. Every tool makes a backup on the game PC before it writes anything.
- ReShade: preset builder, INI editor, live preview and in-game testing.
- AI assistant: local Ollama or a cloud API, with a queue, a GPU window and a pause button for gaming.
- Dutch and English user interface.
- Requirements based on measurements (about 170 MB RAM and 1.8 GB disk at rest).
- *Admin → About & updates* on the start page, with links to sponsor the project.
- *Experimental* label on plugins that are not stable yet.
- Licensed under the GNU AGPL-3.0.
