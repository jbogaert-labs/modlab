<p align="center">
  <img src="docs/assets/logo.svg" alt="ModLab" width="96">
</p>

<h1 align="center">ModLab</h1>

<p align="center">
  <b>A modding workbench for Forza Horizon 6 on your own PC: engine sounds, handling, textures and mod health, with automatic backups.</b><br>
  English · <a href="README.nl.md">Nederlands</a>
</p>

<p align="center">
  <a href="https://github.com/jbogaert-labs/modlab/releases"><img src="https://img.shields.io/github/v/release/jbogaert-labs/modlab?include_prereleases" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/jbogaert-labs/modlab" alt="License"></a>
  <!-- Activated after the security test round:
  <a href="https://scorecard.dev/viewer/?uri=github.com/jbogaert-labs/modlab"><img src="https://api.scorecard.dev/projects/github.com/jbogaert-labs/modlab/badge" alt="OpenSSF Scorecard"></a>
  <a href="https://github.com/jbogaert-labs/modlab/actions/workflows/security.yml"><img src="https://github.com/jbogaert-labs/modlab/actions/workflows/security.yml/badge.svg" alt="CodeQL"></a>
  -->
</p>

<p align="center">
  <a href="https://docs.jbogaert.be/modlab/"><b>📖 Documentation</b></a> ·
  <a href="https://github.com/jbogaert-labs/modlab/issues">💬 Questions &amp; ideas</a> ·
  <a href="https://github.com/sponsors/Jonasz1996">💖 Sponsor</a> ·
  <a href="https://buymeacoffee.com/jbogaertlabs">☕ Buy me a coffee</a>
</p>

<p align="center">
  <img src="docs/assets/screenshots/home.png" alt="ModLab home" width="900">
</p>

<details open>
<summary>More screenshots (made with example data)</summary>

| | |
|---|---|
| ![Sound per car](docs/assets/screenshots/sound-per-car.png)<br>**Sound per car**: which engine sound every car uses, and a unique one for each | ![RPM curve of a recording](docs/assets/screenshots/rpm-curve.png)<br>**Recording to engine sound**: the RPM curve, and the idle, acceleration and deceleration parts |
| ![Handling](docs/assets/screenshots/handling.png)<br>**Handling**: live telemetry, and understeer and oversteer over time | ![Textures](docs/assets/screenshots/textures.png)<br>**Textures**: original and new version side by side |
| ![Backup](docs/assets/screenshots/backup.png)<br>**Backup all**: full copies with a checksum, and restore | ![Mod health](docs/assets/screenshots/mod-health.png)<br>**Health check**: what is wrong in the mod folder, with repair |

<p align="center">
  <img src="docs/assets/screenshots/phone.png" alt="ModLab on a phone" width="900"><br>
  <b>On a phone</b>: sound per car, the live dashboard and backups
</p>

</details>

> [!WARNING]
> **Experimental.** Many plugins are still **early stage**: they carry an *Experimental* label in the app. ModLab writes to your game files, so **make a backup of your mods and saves first** (ModLab has a backup page). Not affiliated with or endorsed by Microsoft, Xbox Game Studios or Playground Games.

## Key features

- **Engine sounds**: sound per car, an engine sound workbench and automatic audio mods.
- **Handling and textures**: tuning advice from live telemetry, grip and force feedback; view, replace and upscale car textures.
- **Mod health check**: finds broken or conflicting files and offers a fix where it can.
- **Telemetry**: live data from the game while you drive.
- **FH6 Menu** (experimental, offline only): an in-game mod menu for Forza Horizon 6 (F2, ReShade add-on) with live telemetry, an automatic address finder, teleport and freezing values. No credits, cars or garage, and nothing that bypasses anti-cheat.
- **Backups** before every change, restore with one click.
- **Optional AI** suggestions via a local Ollama server or a cloud API (see also [HomeNeuron](https://github.com/jbogaert-labs/homeneuron)).
- **GTA Trilogy DE** (experimental): handling and top speed as a pak mod, trainers, car paks, sound, a map with a satellite look, an in-game mod menu (F2, arrow keys, real mods through CLEO Redux: spawn any vehicle, player, weapons, world, teleport) and a cheat menu (F1), extra mods for San Andreas on one page (build mode, tougher police, fighting styles, cracks in walls and more) and reading GTA V add-on cars (`dlc.rpf`) to put their name, handling and engine sound on a car of the game.
- **Unreal Engine** (optional, experimental): ModLab sets up its own Unreal container through Docker; the ModLab image stays light.
- English and Dutch interface.

## Before you start

- **Use mods offline only.** Forza Horizon 6 has an anti-cheat that detects prohibited software and leads to warnings, suspensions and permanent bans ([Forza anti-cheat update](https://forza.net/news/forza-horizon-6-anti-cheat-update)). It does not say which mods count, so nobody can promise that a mod is safe.
- **Know where your game folder is**: the folder with `forzahorizon6.exe` and `media`. Steam: *Manage › Browse local files*, usually `…\steamapps\common\ForzaHorizon6`. Xbox app: *Manage › Files › Browse*, usually `…\XboxGames\Forza Horizon 6\Content`.
- **Engine sounds and other zip mods need a mod loader** in that folder: `wevtapi.dll` with `zipmanifest.user.xml`. ModLab does not include it; it comes with the [RevoluSound Team Pack](https://www.nexusmods.com/forzahorizon6/mods/56). The FH6 Menu needs [ReShade](https://reshade.me) with full add-on support, which ModLab can install for you.
- **Have an authenticator app ready** (Aegis, Google Authenticator, 1Password, …). ModLab asks for it when you create your account.
- **Make a backup first**: *Forza Horizon 6 › FH6 Backup all*, and copy your save folder yourself.

## Quick start

**Linux** (Debian, Ubuntu, Proxmox LXC, … with or without Docker installed):
```bash
curl -fsSL https://docs.jbogaert.be/modlab/install.sh | bash
```

On a minimal Debian, install curl first: `sudo apt install curl` (as root, leave out `sudo`).
Proxmox LXC: unprivileged, with nesting and keyctl enabled.

**Windows** (PowerShell, Docker Desktop):
```powershell
irm https://docs.jbogaert.be/modlab/install.ps1 | iex
```

The script checks your system, offers to install Docker, creates a `.env` with random secrets and starts ModLab.
Running the same command again updates it; your `.env` is never overwritten. Or use **Admin › About & updates** in ModLab (one click with the optional `compose.update.yaml`; with ClusterForge, update through ClusterForge).

Then open the URL it prints. The first visit asks for the **setup code** that the installer shows at the end, a user name and password, and a code from your authenticator app. After that ModLab opens a window to connect your game folder.

## Windows setup

1. **Docker Desktop** (with WSL 2) is needed. The Windows one-liner offers to install it with `winget`.
2. **Share your mods/game folder over SMB** on the gaming PC: right-click the folder → *Properties* → *Sharing* → *Advanced Sharing* → *Share this folder*, and give access to a separate **local** user (not your Microsoft account).
   Share only the folder that holds your games, not a whole drive.
3. **Connect it in ModLab**: the window *Shared folder on the game PC* opens by itself after the first sign-in (later: *Change* on the start page). Fill in the game PC `GAME-PC`, share `Mods` (`\\GAME-PC\Mods`) and that user, click **Connect and find games**, pick your game and click **Save**. All tools use this one setting.
4. **Local AI on the same PC works** (GPU via Docker Desktop/WSL), but **don't run it while you game**: the game and the AI share the same video memory and both will stutter. The AI page has a pause button and a tip to pause the AI while a game is running.

## Requirements

| | Minimum | Recommended | With local AI on the same machine |
|---|---|---|---|
| CPU | 2 cores (amd64 or arm64) | 4 cores (audio analysis) | 4–8 cores |
| RAM | 512 MB without audio analysis (Windows: 4 GB for Docker Desktop) | 2 GB for engine sounds (Windows: 8 GB) | 4–16 GB, depends on the model |
| Disk | 5 GB | 20 GB | 20–50 GB |
| GPU | none | none | optional: NVIDIA with 8 GB VRAM |
| Software | Windows 10/11 with Docker Desktop (WSL 2), or Linux with Docker and Compose v2 | | |

Measured at rest after a fresh install: about 190 MB RAM and 1.8 GB disk. Analysing a recording of 15 minutes takes up to 0.5 GB on top of that; ModLab lets analyses wait for each other when memory is short. Details: [Installation](https://docs.jbogaert.be/modlab/install/).

## Other ways to install

- **Docker Compose by hand**: download [`compose.yaml`](compose.yaml) and [`.env.example`](.env.example) (save it as `.env` and fill in the secrets), `docker compose up -d`. See [Installation](https://docs.jbogaert.be/modlab/install/).
- **Separate server**: ModLab can also run on a Linux server or a ClusterForge host and reach your gaming PC over SMB.

## Uninstall

Put your game files back first, then remove ModLab from the server: see [Uninstall](https://docs.jbogaert.be/modlab/install/#uninstall).

## Documentation

[Installation](https://docs.jbogaert.be/modlab/install/) ·
[Windows & SMB](https://docs.jbogaert.be/modlab/windows/) ·
[Audio mods](https://docs.jbogaert.be/modlab/audio/) ·
[Backups](https://docs.jbogaert.be/modlab/backups/) ·
[Mod catalog](https://docs.jbogaert.be/modlab/catalog/) ·
[HD textures](https://docs.jbogaert.be/modlab/hd-textures/) ·
[Relief and shine](docs/relief.md) ·
[New explosions](docs/explosions.md) ·
[Real skin and clothes](docs/people.md) ·
[Grass, leaves and water](docs/nature.md) ·
[Game PC control](https://docs.jbogaert.be/modlab/gamepc/) ·
[Updating](https://docs.jbogaert.be/modlab/updating/) ·
[Reference](https://docs.jbogaert.be/modlab/reference/)

## Security

Found a vulnerability? Please **do not** open a public issue. Report it privately as described in the [security policy](https://github.com/jbogaert-labs/modlab/security/policy).

Version 1.23.0 fixes the findings of a separate AI-assisted security review. No human third party has audited this project yet.

## Support the project

ModLab is free. If it helps you, you can [💖 sponsor me on GitHub](https://github.com/sponsors/Jonasz1996) or [☕ buy me a coffee](https://buymeacoffee.com/jbogaertlabs). It keeps the updates coming.

## About this project

Built by a sysadmin as a homelab hobby, developed with the help of AI (Claude) and tested daily on a multi-node Proxmox cluster.
The code is largely "vibe-coded" with Claude: I design, test and run it, the AI writes most of the code. Review it like you would any young project before trusting it with important data.

## License

[GNU AGPL-3.0](LICENSE). You may use, change and share it; if you offer a modified version as a service, you must share your changes too. Third-party code in `vendor/` keeps its own licence.
