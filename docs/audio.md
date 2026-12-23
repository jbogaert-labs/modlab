# Audio mods

*English · [Nederlands](audio.nl.md)*

ModLab builds engine sound mods for Forza Horizon 6. Everything for sound is one plugin, **FH6 Audio**: one card on
the Forza Horizon 6 page, and the same menu at the top of every audio page:

| Always visible | Behind *More* |
|---|---|
| My cars · New mod | Tools: All cars and engine sounds, Effect sounds, Radio, Automatic audio mod, Simulator · Banks and files: Workbench, Bank review, Library, Automod (old) · Setup: Connection to the gaming PC, All steps on one page |

First set the game source (SMB share or local folder): see [Windows & SMB](windows.md). ModLab reads the car
list when you save it; after a game update, click *Scan car list* under *More › Connection to the gaming PC*.

## My cars

The list shows every car with its own engine sound: whether it is in the game, with which upgrades you hear it, how far
the acceleration sound reaches and its status (*OK*, *Adjust*, *Rebuild* or *Not checked*). Tick several cars to undo
their last change in the game at once. *Open* shows the page of the car.

Without the limiter of a car ModLab only shows up to which rpm the sound runs. *Adjust* removes the jumps you hear when
accelerating slowly in mods that are already in the game: tick the cars, enter the limiter where it is missing (ModLab
remembers it) and look at the check per car. ModLab only writes after you confirm, with a backup per car. A mod whose
recording stops too early has to be rebuilt instead. Restore an adjustment under *Backup all*.

## One page per car

Choose *New mod* and pick a car, or open one from the list. Every car has the same five steps, one at a time:

1. **Recording**: get the base sound from the game, then let ModLab search, paste a YouTube link, search Freesound or
   upload your own recording. *Recording search* scores the results. Recordings from your preferred channels score
   higher; that list starts empty, add YouTube channels with *Edit* under *Recommended for this car*.
2. **Cut**: ModLab detects the RPM curve and cuts Idle, Acc (on throttle) and Dec (off throttle) pieces.
3. **Build**: choose with which upgrades you hear the sound and build. Rare options are behind *More settings*.
4. **Listen**: switch between two builds while playing. Here you also compare with the original and rebuild with other
   settings, without cutting again.
5. **In the game**: puts the build in the game folder with a backup first, downloads the files to copy yourself, and
   restores earlier changes.

*Checks* at the bottom of a step shows what ModLab found in the build. *More › All steps on one page* shows
everything below each other, for all cars.

![RPM curve of a recording with the idle, acceleration and deceleration parts](assets/screenshots/rpm-curve.png)

## The other parts

- **Sound per car**: give each car its own engine sound, with CSV export/import.
- **Automatic audio mod** *(Experimental)*: searches, scores, cuts and builds a complete sound set in one go.
- **Audio mod simulator** *(Experimental)*: plays a bank offline next to the recording.
- **Resynthesis** *(Experimental)*, in *Cut*: ModLab measures the sound of one engine cycle per RPM from
  the recording and makes new, clean Acc/Dec sweeps and an idle with it. Wind, voices and music drop out, and RPMs
  the recording does not reach are filled in. The result goes into the build like a normal cut.
- **AI processing** (optional): removes voices and background noise from recordings through the AI worker.

ModLab refuses to install while the game is running. Close the game first.

![Sound per car with the engine sound of every car](assets/screenshots/sound-per-car.png)

## GTA San Andreas

The page **GTA Trilogy › Sound pack** shows every sound of San Andreas (Definitive Edition) by group: engines, weapons,
collisions, footsteps and more. Open a group and click *Read* for the length, sample rate and loops; you can stop and
continue later, and download the result as a report. It only reads, so nothing in the game changes. Replacing sounds happens in
**GTA Sound**; voices and radio stay original.

The page **GTA Trilogy › New effect sounds** replaces weapons, collisions, bullet impacts and explosions with fuller
sounds, in San Andreas, Vice City and GTA III. Every row has the original and the new sound to compare. Tick the groups
you want and click *Put in the game*; *Original sounds back* removes them again. Reload clicks, melee hits and bullets on
people stay original. A sound that you replaced yourself in GTA Sound keeps your version.

For developers: the game-independent part (RPM tracking, resynthesis, granules, wav, MS-ADPCM, FMOD banks) is in
`audiocore/`, so other games can reuse it; FH6 Audio itself is `plugins/fh6audio/` + `vendor/fh6synth/`.
