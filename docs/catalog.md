# Mod catalog

*Home → Mod catalog* publishes your own mods as GitHub Releases, shows them as a catalog with previews, and installs
and removes them, always with a backup of the original.

## Publish

1. Make a **draft**. *From GTA Map* fills in everything: the installed `970-ModLab-Map_P.pak` from `~mods` (or what is
   staged), the map textures as PNG, and screenshots ModLab makes from the map: an overview, three detail crops at
   full size and, when the carrier is still there, the map before the mod. Add in-game screenshots or other files
   with *Upload*. An *empty draft* is for other mods.
2. Fill in name, version (`x.y.z`), description, licence and sources. What goes on GitHub is best written in English.
   Tick *Contains files of the game itself* when the mod carries (modified) game files.
3. *Check and publish* lists what is missing. *Publish on GitHub* creates release `<id>-v<version>` in the mods
   repository with:
   - `<id>-<version>.zip`: `manifest.json`, `README.txt`, `mod/`, `sources/`, `screenshots/`;
   - `manifest.json`: name, game, version, description, licence, sources, install rules, sha256 of every file and of
     the zip;
   - every screenshot as its own asset (shown in the release notes, the repository README and ModLab).

   Publishing again needs a higher version. Without a GitHub login, *Download bundle* gives the same files plus the
   release notes to upload yourself.

### GitHub login

Publishing uses the organisation's release app (app ID + private key) or a fine-grained token with only
*Contents: read and write* on the mods repository. Enter it on the page (stored encrypted in the data folder, never
shown again) or in `.env`:

| Variable | What |
|---|---|
| `MODLAB_MODS_REPO` | mods repository, default `jbogaert-labs/modlab-mods` |
| `MODLAB_RELEASE_APP_ID` + `MODLAB_RELEASE_APP_KEY_FILE` | release app ID and the path of its PEM inside the container |
| `MODLAB_GITHUB_TOKEN` | fine-grained token instead of the app |

Setting up the mods repository (index workflow, README gallery): see `addons/modlab-mods/README.md`.

## Catalog

The catalog reads `index.json` of the mods repository (made by its workflow), or the releases themselves. *Install*
downloads the zip, checks the sha256 of the zip and of every file, backs up what is in the game now (also "did not
exist") and then writes the mod. *Remove* restores that backup; if the file was changed after the install (for example
by installing a new map in GTA Map), ModLab asks first. The game must be closed. Supported targets: a pak in `~mods`
of GTA III, Vice City or San Andreas (Definitive Edition).

## Bundle for AI chat

*Bundle for AI chat* (on this page and in GTA Map, step 4) downloads a zip with the map texture at full size and at
2048 px, the screenshots, the manifest and a task text (`TASK.md` or `OPDRACHT.md`, in the language of the page). Give
it to a separate chat to make the map more realistic; put the result back in GTA Map as your own map image.
