# Template for the mods repository (jbogaert-labs/modlab-mods)

ModLab's **Mod catalog** publishes mods as GitHub Releases in a separate public repository and reads its catalog
from there. This folder is the starting content of that repository.

## Set up once

1. Create the public repository `jbogaert-labs/modlab-mods` (any name works: set it in ModLab under
   *Mod catalog → GitHub login*, or `MODLAB_MODS_REPO` in `.env`). Tick *Add a README* so it has a `main` branch.
2. Copy `.github/` from this folder into it (`.github/workflows/catalog.yml` and `.github/scripts/build_index.py`).
   The workflow rebuilds `index.json` and the `README.md` gallery on every release; it only uses the repository's own
   `GITHUB_TOKEN`.
3. Give ModLab a way to publish (pick one):
   - **Release app** (recommended): in the organisation settings, *GitHub Apps → the release app → Configure*, add
     `modlab-mods` to its repositories. It needs *Contents: read and write*. In ModLab enter the app ID and the
     private key (PEM) on the Mod catalog page, or set `MODLAB_RELEASE_APP_ID` and `MODLAB_RELEASE_APP_KEY_FILE`
     (path to the PEM inside the container, e.g. `/data/catalog/release-app.pem`) in `.env`.
   - **Fine-grained token**: only this repository, only *Contents: read and write*. On the page or as
     `MODLAB_GITHUB_TOKEN`.
   - **Nothing**: use *Download bundle* in ModLab and upload the files yourself (*Releases → Draft a new release*, tag
     `<id>-v<version>`, attach every file from the zip, *Publish*).

No secrets go into any repository: the key or token stays in ModLab's `.env` or encrypted in its data folder.

## What a release looks like

| Asset | What |
|---|---|
| `<id>-<version>.zip` | `manifest.json`, `README.txt`, `mod/` (files for the game), `sources/` (source PNGs), `screenshots/` |
| `manifest.json` | same manifest plus `bundle` (name, size, sha256 of the zip) |
| `screenshot-*.jpg/png` | the screenshots, shown in the release notes, the README and ModLab |

The manifest lists every file with its sha256, the game, the version, the licence and sources, and install rules
(for example `gta:sa:mods`: put `970-ModLab-Map_P.pak` in `~mods` of GTA San Andreas DE).
