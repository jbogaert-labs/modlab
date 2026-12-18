# Audio mods

*English · [Nederlands](audio.nl.md)*

ModLab builds engine sound mods for Forza Horizon 6. All audio tools are under **Forza Horizon 6** in ModLab.
First set the game source (SMB share or local folder): see [Windows & SMB](windows.md).

## FH6 Audio (step by step)

1. **Game, files & cars**: connect the game folder and scan the car list.
2. **Car & base mod**: pick the car whose engine you want to change, or start from an existing mod zip.
3. **Find audio**: upload your own recordings, or search Freesound and YouTube. *Recording search* scores the results.
4. **Analyse & cut**: ModLab detects the RPM curve and cuts Idle, Acc (on throttle) and Dec (off throttle) pieces.
5. **Bank review**: listen to the loops and compare them with the original.
6. **Build mod**: builds the EngineSynth zip and XML. **Install** puts it in the game folder with a backup first;
   **Download** gives you the files to copy yourself.

Built mods stay under *Saved mods & sources*: compare, rebuild with other settings or install again without cutting
again.

## Other audio tools

- **Sound per car**: give each car its own engine sound, with CSV export/import.
- **Automatic audio mod** *(Experimental)*: searches, scores, cuts and builds a complete sound set in one go.
- **Audio mod simulator** *(Experimental)*: plays a bank offline next to the recording.
- **Resynthesis** *(Experimental)*, in *Analyse & cut*: ModLab measures the sound of one engine cycle per RPM from
  the recording and makes new, clean Acc/Dec sweeps and an idle with it. Wind, voices and music drop out, and RPMs
  the recording does not reach are filled in. The result goes into the build like a normal cut.
- **AI processing** (optional): removes voices and background noise from recordings through the AI worker.

ModLab refuses to install while the game is running. Close the game first.
