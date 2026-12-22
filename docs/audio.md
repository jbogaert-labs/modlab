# Audio mods

*English · [Nederlands](audio.nl.md)*

ModLab builds engine sound mods for Forza Horizon 6. Everything for sound is one plugin, **FH6 Audio**: one card on
the Forza Horizon 6 page, and the same menu at the top of every audio page:

| Make a mod | Per car & effects | Banks & files |
|---|---|---|
| Step by step · Automatic · Simulator | Sound per car · Effect sounds · Radio | Workbench · Review · Automod (old) · Library |

First set the game source (SMB share or local folder): see [Windows & SMB](windows.md).

## FH6 Audio (step by step)

1. **Game, files & cars**: connect the game folder. ModLab reads the car list when you save it; after a game update,
   click **Scan car list**.
2. **Car & base mod**: pick the car whose engine you want to change, or start from an existing mod zip.
3. **Find audio**: upload your own recordings, or search Freesound and YouTube. *Recording search* scores the results.
4. **Analyse & cut**: ModLab detects the RPM curve and cuts Idle, Acc (on throttle) and Dec (off throttle) pieces.
5. **Bank review**: listen to the loops and compare them with the original.
6. **Build mod**: builds the EngineSynth zip and XML. **Install** puts it in the game folder with a backup first;
   **Download** gives you the files to copy yourself.

Built mods stay under *Saved mods & sources*: compare, rebuild with other settings or install again without cutting
again.

![RPM curve of a recording with the idle, acceleration and deceleration parts](assets/screenshots/rpm-curve.png)

## The other parts

- **Sound per car**: give each car its own engine sound, with CSV export/import.
- **Automatic audio mod** *(Experimental)*: searches, scores, cuts and builds a complete sound set in one go.
- **Audio mod simulator** *(Experimental)*: plays a bank offline next to the recording.
- **Resynthesis** *(Experimental)*, in *Analyse & cut*: ModLab measures the sound of one engine cycle per RPM from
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

For developers: the game-independent part (RPM tracking, resynthesis, granules, wav, MS-ADPCM, FMOD banks) is in
`audiocore/`, so other games can reuse it; FH6 Audio itself is `plugins/fh6audio/` + `vendor/fh6synth/`.
