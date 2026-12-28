# Installing ModLab

*English · [Nederlands](install.nl.md)*

> **Experimental.** Many plugins are still early stage and carry an *Experimental* label in the app. ModLab writes to
> your game files, so **make a backup of your mods and saves first** (ModLab → Forza Horizon 6 → *FH6 Backup all*,
> and a copy of your save folder). Not affiliated with or endorsed by Microsoft, Xbox Game Studios or Playground Games.

## One line

**Linux** (amd64/arm64):

```bash
curl -fsSL https://docs.jbogaert.be/modlab/install.sh | bash
```

On a minimal Debian, install curl first: `sudo apt install curl` (as root, leave out `sudo`).
Proxmox LXC: unprivileged, with nesting and keyctl enabled.

**Windows** (PowerShell, as your normal user):

```powershell
irm https://docs.jbogaert.be/modlab/install.ps1 | iex
```

Run the same command again to **update**. The installer never overwrites an existing `.env` (your secrets) or the
`data` folder (your banks, recordings, settings).

## Minimum requirements

Measured on a fresh install (Debian 13, idle after setup): about **190 MB RAM** and **1.8 GB disk**. The minimum is
that plus a margin, enough for everything except audio analysis. Analysing a recording of
15 minutes takes up to 0.5 GB on top of that. ModLab sizes the budget for analyses to the memory of the machine and lets
them wait for each other above it, so 2 GB is enough for engine sounds and 4 GB is comfortable.

**Without optional parts** — ModLab itself: all FH6 and ReShade tools, audio analysis and building; AI off or via a
cloud API. This is what the one-line installers set up and check.

| | Minimum | Recommended |
|---|---|---|
| CPU | 2 cores, 64-bit (amd64 or arm64) | 4 cores |
| RAM, Linux | 512 MB | 2 GB (audio analysis) |
| RAM, Windows (Docker Desktop + WSL 2) | 4 GB | 8 GB |
| Free disk space | 5 GB | 20 GB (recordings, banks, backups) |
| Software, Linux | Docker Engine with Compose v2 | latest Docker Engine |
| Software, Windows | Windows 10 22H2 or 11 (64-bit), Docker Desktop with WSL 2 | Windows 11, latest Docker Desktop |

**With everything** — the above plus local AI on the same machine (Ollama and the AI worker for texture upscaling and
cleaning recordings). The AI values depend on the model and are estimates, not measurements.

| | Minimum | Recommended |
|---|---|---|
| CPU | 4 cores | 8 cores |
| RAM, Linux | 4 GB (small model, e.g. qwen3:0.6b ≈ 0.5 GB) | 16 GB (8B model ≈ 5-6 GB) |
| RAM, Windows (Docker Desktop + WSL 2) | 8 GB | 16 GB or more |
| GPU | none (AI on the CPU, slow) | NVIDIA with 8 GB VRAM (not used by a game at the same time) |
| Free disk space | 20 GB (models, worker image) | 50 GB |

Building ModLab from source (`docker compose up -d --build`) temporarily needs about 2 GB of free RAM; the one-line
installers download a prebuilt image instead. Below the minimum of the first table the installers stop; below the
recommended value they warn.

## What the Linux installer does

1. Checks the CPU (amd64/arm64), RAM and free disk space (install folder and `/var/lib/docker`).
2. If Docker is missing, asks (on your terminal) to install it with the official script from get.docker.com.
   `NONINTERACTIVE=1` skips the question and installs it.
3. Checks that Docker runs and that Compose v2 (`docker compose`) is there.
4. Downloads `compose.yaml` from `jbogaert-labs/modlab` (the latest release) into `/opt/modlab`, without
   the `build:` section, because there is no source code in that folder.
5. Creates `/opt/modlab/.env` with random secrets and the time zone of the machine (`chmod 600`), only if it does
   not exist yet.
6. Runs `docker compose pull` and `docker compose up -d`, waits until ModLab answers, then shows the URL, the one-time setup code for
   the first visit (see [Login](#login)) and this documentation link.

Options: `MODLAB_DIR` (install folder), `MODLAB_PORT` (web port for a new `.env`), `MODLAB_BRANCH`, `NONINTERACTIVE=1`.
Example: `curl -fsSL https://docs.jbogaert.be/modlab/install.sh | MODLAB_PORT=8080 bash`.

## What the Windows installer does

1. Checks RAM and free disk space.
2. If Docker Desktop is missing, offers `winget install -e --id Docker.DockerDesktop`. Afterwards: restart if Windows
   asks, start Docker Desktop once, wait for "Engine running", open a new PowerShell window and run the one-liner again.
3. Stops with a clear message if Docker is installed but not running.
4. Installs into `%USERPROFILE%\modlab`: `compose.yaml` plus a `.env` with secrets from `RandomNumberGenerator`
   (readable by your user only).
5. Runs `docker compose pull` and `up -d`, waits until ModLab answers, shows the one-time setup code for the first visit and opens ModLab in your
   browser.

## By hand with Docker Compose

Download [`compose.yaml`](https://github.com/jbogaert-labs/modlab/blob/main/compose.yaml) and
[`.env.example`](https://github.com/jbogaert-labs/modlab/blob/main/.env.example) into an empty folder, save the second
one as `.env`, set your time zone in it and run `docker compose up -d`. The secrets may stay empty: ModLab then makes its
own key in `data/ai/secret.key`.

## Windows, SMB share and local AI

Set up the game share, add it in ModLab and run local AI on the same PC: see [Windows & SMB](windows.md).

## Files

| Path | What |
|---|---|
| `/opt/modlab/compose.yaml` or `%USERPROFILE%\modlab\compose.yaml` | updated by every run of the installer |
| `.env` | your settings and secrets; created once, never overwritten |
| `data/` | all ModLab data; [back it up](backups.md#modlabs-own-data) together with `.env` |

Run **one ModLab per data folder**. A second one on the same `data/` stops with a message in its log: two would
overwrite each other's state and write to the game PC at the same time. So no replicas, and with active/standby start the
second one only after the first has stopped.

## Uninstall

Do the game PC first: ModLab needs to run to put your game files back.

**1. Game PC**

- Put your game back: remove your mods in the tools you used, or restore a backup from before your first mod in
  *Forza Horizon 6 › FH6 Backup all*. Uninstalling ModLab does not change your game files, so mods that are installed
  stay installed.
- Using [Game PC control](gamepc.md)? Double-click `uninstall-gamepc.bat` from the install zip, and
  `uninstall-aiworker.bat` if you installed the AI worker. Lost the zip? Download it again on the *Game PC control* page.
- Stop sharing the game folder (folder → *Properties* → *Sharing* → *Advanced Sharing* → untick *Share this folder*) and
  delete the local user you made for it (*Settings → Accounts → Other users*).
- The folder `ModLab-backups` next to your game holds the copies ModLab made. Delete it when you no longer need them.

**2. Server**

The last command deletes everything ModLab keeps: accounts, settings, recordings, engine sound banks and backups on the
server. Copy `data` and `.env` somewhere else first if you may want them back.

Linux (as root, leave out `sudo`):

```bash
cd /opt/modlab
sudo docker compose down --rmi all
cd /
sudo rm -rf /opt/modlab
```

Windows (PowerShell):

```powershell
cd "$env:USERPROFILE\modlab"
docker compose down --rmi all
cd ..
Remove-Item -Recurse -Force "$env:USERPROFILE\modlab"
```

`down --rmi all` removes the container, its network and the ModLab image. Docker itself stays installed. An AI worker on
another machine has its own folder: run the same `docker compose down --rmi all` there.

## Login

ModLab has its own login with a password and a code from an authenticator app (MFA). On the first visit it asks for a
one-time **setup code**. The installer shows it at the end; you can also run `docker compose logs modlab` in the install
folder and look for `Setup code`, or read `data/auth/setup-code.txt`. Then you pick a user name and password and scan a QR code with an app such as Aegis,
Google Authenticator or 1Password. Lost the password or the app? `docker compose exec modlab python -m plugins.auth
reset` removes the account and prints a new setup code.

After several wrong tries ModLab makes you wait before the next one: 5 wrong sign-ins from one address, or 10 wrong
codes from the app for the account, give a wait of a minute that doubles up to an hour. If the account has to wait
while you made no mistakes yourself, someone else knows your password: run the reset command above and choose a new one.

Already behind a reverse proxy that does the login (such as Authentik)? Set `MODLAB_AUTH=off` in `.env` to skip the
built-in login, together with `MODLAB_PROXY_SECRET=<long random value>`, and let the proxy add the header
`X-ModLab-Proxy-Secret: <same value>` to every request (see [the reference](reference.md#behind-nginx-proxy-manager-authentik)).
Without that secret ModLab cannot tell a request from the proxy from one that reached port 8000 directly, so it
refuses to serve in proxy mode. Either way, do not expose port 8000 to the internet directly: put a reverse proxy with
HTTPS in front, and set `MODLAB_ALLOWED_HOSTS` to the names you use to reach ModLab. With such a proxy, install with
`MODLAB_HTTPS=1`, or add `MODLAB_COOKIE_SECURE=1` to an existing `.env`. Signing in over `http://` on your own network
keeps working.
