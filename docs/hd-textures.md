# HD textures (GTA Trilogy DE)

*GTA Trilogy → HD textures* makes game textures larger and sharper with AI upscaling and installs them as one pak of
their own in `~mods`.

## How a pack works

A pack is a **recipe**: the list of textures and the scale. ModLab ships the recipe only, never images
from the game. The images come from one of three sources:

| Source | What happens |
| --- | --- |
| **Create locally** | ModLab reads each texture from your own game paks and upscales it through the AI worker (`upscaler/`, Real-ESRGAN). Resumable: finished images are kept. |
| **Download link** | If you set a link, *Create or download* fetches a ready-made pack zip from there instead. |
| **Import** | Upload a pack zip by hand. |

A pack zip holds `manifest.json` (with the pack id) and `images/*.png`. ModLab only takes images whose names are in the
recipe. *Export* turns your finished images into such a zip, for example to keep them on your own storage.

## Installing

*Install in the game* writes every texture that has an image at its new size (same pixel format,
package header updated) into `960-ModLab-HDTextures_P.pak` in `~mods`. A backup is made first and the game must be
closed. The colours stay those of the game: ModLab takes out the small shift that the AI model adds, puts fine grain back
where it was flattened, and copies every size that the game already had. *Turn off* renames the pak to `.off`; *Remove* deletes it (with a backup).

## The first pack

*San Andreas HD · part 1* covers the 1,638 smallest colour textures of San Andreas (256 px or less), upscaled four
times. Masks, normal maps and signs with text are left out: an AI upscaler does not make distorted letters readable
and can upset material lighting. The frames of the health bar and of dialog boxes stay as they are too: the game takes
the width of those borders from the size of the texture, so a larger one gives a thick black edge.

## View distance

The games load the world in blocks: full detail close by, a coarse version with blurry textures further away. No option
in the graphics menu changes that. *3× view distance in all games* makes the full version load three times as far in San
Andreas, Vice City and GTA III. Each game also has its own button, and the same buttons undo it.

ModLab sets one line, `gta.worldcomp.distmult=3.0`, in the file the games have for this:
`Documents\Rockstar Games\<game>\Config\WindowsNoEditor\CustomSettings.ini`. The rest of the file stays as it is, and a
copy from before the change is kept in `gta/viewdistance` in ModLab's data folder. Undo brings back the value from before.

- Start each game once before you use this: the game makes the file. Close the game before you change it.
- ModLab must be able to see the `Users` folder, so share the whole drive.
- It takes more memory and can cost frames per second. If a game stutters or crashes, undo it for that game.
- Tested in San Andreas; not yet in Vice City and GTA III.

## Vehicles

Vehicles are not in the packs with larger textures (San Andreas HD 1 and HD 2 do hold small vehicle textures). Under
*Vehicles*, pick a game and *Show vehicles*, tick the ones you want and press *Make chosen vehicles*. ModLab upscales
their textures 4x (up to 512 px) or 2x (up to 1024 px) into the pack *your own picks*, which you install like any pack.
Textures that a pack already made are not made again, and textures that another mod replaces are skipped. *Shared* holds
the wheels, lights, glass and dirt that many vehicles use.

## Which AI model was used

The model is the one chosen for the worker on the *AI* page. ModLab keeps it per image and shows it next to the pack.

## Choosing the AI worker

ModLab can keep two AI workers, for example one on the game PC and one on an AI server. Set both addresses on the *AI*
page. *FH6 Textures* and *GTA HD textures* then each show a list to choose the worker for that game. The choice also
applies to a running task, from the next texture on. Workers on different machines can work at the same time.

### Model and tile size

Choose the model and tile size of each worker on the *AI* page. ModLab remembers both per worker and sets them again
before every upscale, so a restart of the worker does not bring back its default model. Smaller tiles use less video
memory; try 256 on a card with 8 or 12 GB. If the chosen model is missing on a worker, the task stops with a message
instead of using another model. Setting the tile size needs an updated worker.
