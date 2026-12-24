# ModLab installeren

*[English](install.md) · Nederlands*

> **Experimenteel.** Veel plugins zijn nog in een vroeg stadium en hebben in de app het label *Experimenteel*. ModLab
> schrijft in je gamebestanden, dus **maak eerst een back-up van je mods en saves** (ModLab → Forza Horizon 6 →
> *FH6 Back-up alles*, en een kopie van je save-map). Niet verbonden aan of goedgekeurd door Microsoft, Xbox Game Studios of
> Playground Games.

## In één regel

**Linux** (amd64/arm64):

```bash
curl -fsSL https://docs.jbogaert.be/modlab/install.sh | bash
```

Installeer op een kale Debian eerst curl: `sudo apt install curl` (als root laat je `sudo` weg).
Proxmox LXC: unprivileged, met nesting en keyctl aan.

**Windows** (PowerShell, als je gewone gebruiker):

```powershell
irm https://docs.jbogaert.be/modlab/install.ps1 | iex
```

Hetzelfde commando opnieuw draaien = **bijwerken**. De installer overschrijft nooit een bestaande `.env` (je
geheimen) of de map `data` (banken, opnames, instellingen).

## Minimale vereisten

Gemeten op een verse installatie (Debian 13, in rust na het inrichten): ongeveer **190 MB RAM** en **1,8 GB schijf**.
Het minimum is dat plus marge, genoeg voor alles behalve audio-analyse. Een opname van 15 minuten
analyseren vraagt daar tot 0,5 GB bovenop. ModLab stemt het budget voor analyses af op het geheugen van de machine en laat
ze daarboven op elkaar wachten, dus 2 GB is genoeg voor motorgeluid en 4 GB is ruim.

**Zonder optionele onderdelen** — ModLab zelf: alle FH6- en ReShade-tools, audio-analyse en bouwen; AI uit of via
een cloud-API. Dit is wat de 1-regel-installers opzetten en controleren.

| | Minimum | Aanbevolen |
|---|---|---|
| CPU | 2 kernen, 64-bit (amd64 of arm64) | 4 kernen |
| RAM, Linux | 512 MB | 2 GB (audio-analyse) |
| RAM, Windows (Docker Desktop + WSL 2) | 4 GB | 8 GB |
| Vrije schijfruimte | 5 GB | 20 GB (opnames, banken, back-ups) |
| Software, Linux | Docker Engine met Compose v2 | nieuwste Docker Engine |
| Software, Windows | Windows 10 22H2 of 11 (64-bit), Docker Desktop met WSL 2 | Windows 11, nieuwste Docker Desktop |

**Met alles** — het bovenstaande plus lokale AI op dezelfde machine (Ollama en de AI-worker voor texturen opschalen
en opnames opschonen). De AI-waarden hangen af van het model en zijn schattingen, geen metingen.

| | Minimum | Aanbevolen |
|---|---|---|
| CPU | 4 kernen | 8 kernen |
| RAM, Linux | 4 GB (klein model, bv. qwen3:0.6b ≈ 0,5 GB) | 16 GB (8B-model ≈ 5-6 GB) |
| RAM, Windows (Docker Desktop + WSL 2) | 8 GB | 16 GB of meer |
| GPU | geen (AI op de CPU, traag) | NVIDIA met 8 GB VRAM (niet tegelijk door een game gebruikt) |
| Vrije schijfruimte | 20 GB (modellen, worker-image) | 50 GB |

ModLab uit broncode bouwen (`docker compose up -d --build`) vraagt tijdelijk ongeveer 2 GB vrij RAM; de
1-regel-installers halen in plaats daarvan een kant-en-klare image op. Onder het minimum van de eerste tabel stoppen
de installers; onder de aanbevolen waarde waarschuwen ze.

## Wat de Linux-installer doet

1. Controleert CPU (amd64/arm64), RAM en vrije schijfruimte (installatiemap en `/var/lib/docker`).
2. Ontbreekt Docker, dan vraagt hij (in je terminal) of hij het mag installeren met het officiële script van
   get.docker.com. `NONINTERACTIVE=1` slaat de vraag over en installeert meteen.
3. Controleert of Docker draait en of Compose v2 (`docker compose`) er is.
4. Haalt `compose.yaml` uit `jbogaert-labs/modlab` (de nieuwste release) naar `/opt/modlab`, zonder het
   deel `build:`, want in die map staat geen broncode.
5. Maakt `/opt/modlab/.env` met willekeurige geheimen en de tijdzone van de machine (`chmod 600`), alleen als die
   nog niet bestaat.
6. Draait `docker compose pull` en `docker compose up -d`, wacht tot ModLab antwoordt en toont de URL, de eenmalige instelcode voor
   het eerste bezoek (zie [Login](#login)) en deze documentatie.

Opties: `MODLAB_DIR` (installatiemap), `MODLAB_PORT` (webpoort voor een nieuwe `.env`), `MODLAB_BRANCH`,
`NONINTERACTIVE=1`. Voorbeeld: `curl -fsSL https://docs.jbogaert.be/modlab/install.sh | MODLAB_PORT=8080 bash`.

## Wat de Windows-installer doet

1. Controleert RAM en vrije schijfruimte.
2. Ontbreekt Docker Desktop, dan biedt hij `winget install -e --id Docker.DockerDesktop` aan. Daarna: herstarten als
   Windows dat vraagt, Docker Desktop één keer starten, wachten op "Engine running", een nieuw PowerShell-venster
   openen en de 1-regel opnieuw draaien.
3. Stopt met een duidelijke melding als Docker wel geïnstalleerd is maar niet draait.
4. Installeert in `%USERPROFILE%\modlab`: `compose.yaml` en een `.env` met geheimen uit `RandomNumberGenerator`
   (alleen leesbaar voor jouw gebruiker).
5. Draait `docker compose pull` en `up -d`, wacht tot ModLab antwoordt, toont de eenmalige instelcode voor het eerste bezoek en opent ModLab in je
   browser.

## Met de hand via Docker Compose

Download [`compose.yaml`](https://github.com/jbogaert-labs/modlab/blob/main/compose.yaml) en
[`.env.example`](https://github.com/jbogaert-labs/modlab/blob/main/.env.example) naar een lege map, bewaar het tweede als
`.env`, zet je tijdzone erin en draai `docker compose up -d`. De geheimen mogen leeg blijven: ModLab maakt dan zelf een
sleutel in `data/ai/secret.key`.

## Windows, SMB-share en lokale AI

De gameshare instellen, toevoegen in ModLab en lokale AI op dezelfde pc: zie [Windows & SMB](windows.nl.md).

## Bestanden

| Pad | Wat |
|---|---|
| `/opt/modlab/compose.yaml` of `%USERPROFILE%\modlab\compose.yaml` | wordt bij elke run van de installer bijgewerkt |
| `.env` | je instellingen en geheimen; één keer aangemaakt, nooit overschreven |
| `data/` | alle ModLab-data; maak er samen met `.env` [een back-up van](backups.nl.md#modlabs-eigen-data) |

Draai **één ModLab per datamap**. Een tweede op dezelfde `data/` stopt met een melding in zijn log: twee zouden elkaars
stand overschrijven en tegelijk naar de game-pc schrijven. Dus geen replica's, en start bij active/standby de tweede pas
als de eerste gestopt is.

## Verwijderen

Begin met de game-pc: ModLab moet draaien om je gamebestanden terug te zetten.

**1. Game-pc**

- Zet je game terug: verwijder je mods in de tools die je gebruikte, of herstel een back-up van voor je eerste mod via
  *Forza Horizon 6 › FH6 Back-up alles*. ModLab verwijderen verandert niets aan je gamebestanden, dus geïnstalleerde mods
  blijven staan.
- Gebruik je [Game-pc beheer](gamepc.nl.md)? Dubbelklik `uninstall-gamepc.bat` uit de installatiezip, en
  `uninstall-aiworker.bat` als je de AI-worker installeerde. Zip kwijt? Download hem opnieuw op de pagina *Game-pc beheer*.
- Stop met het delen van de gamemap (map → *Eigenschappen* → *Delen* → *Geavanceerd delen* → *Deze map delen* uitvinken)
  en verwijder de lokale gebruiker die je ervoor maakte (*Instellingen → Accounts → Andere gebruikers*).
- De map `ModLab-backups` naast je game bevat de kopieën die ModLab maakte. Verwijder ze als je ze niet meer nodig hebt.

**2. Server**

Het laatste commando wist alles wat ModLab bewaart: accounts, instellingen, opnames, motorgeluid-banken en back-ups op de
server. Kopieer eerst `data` en `.env` naar een andere plek als je ze misschien nog wilt.

Linux (als root laat je `sudo` weg):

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

`down --rmi all` verwijdert de container, het netwerk en de ModLab-image. Docker zelf blijft geïnstalleerd. Een AI-worker
op een andere machine heeft een eigen map: draai daar hetzelfde `docker compose down --rmi all`.

## Login

ModLab heeft een eigen login met een wachtwoord en een code uit een authenticator-app (MFA). Bij het eerste bezoek vraagt
ModLab een eenmalige **instelcode**. De installer toont hem op het einde; je kunt ook `docker compose logs modlab` draaien
in de installatiemap en zoeken naar `Setup code`, of `data/auth/setup-code.txt` lezen. Daarna kies je een gebruikersnaam en wachtwoord en scan je een QR-code met een app
zoals Aegis, Google Authenticator of 1Password. Wachtwoord of app kwijt? `docker compose exec modlab python -m
plugins.auth reset` verwijdert het account en toont een nieuwe instelcode.

Na een aantal foute pogingen laat ModLab je wachten voor de volgende: 5 foute aanmeldingen vanaf één adres, of 10 foute
codes uit de app voor het account, geven een wachttijd van een minuut die verdubbelt tot een uur. Moet het account
wachten terwijl je zelf geen fouten maakte, dan kent iemand anders je wachtwoord: draai het reset-commando hierboven en
kies een nieuw wachtwoord.

Staat er al een reverse proxy voor die de login doet (zoals Authentik)? Zet `MODLAB_AUTH=off` in `.env` om de ingebouwde
login over te slaan, samen met `MODLAB_PROXY_SECRET=<lange willekeurige waarde>`, en laat de proxy bij elk verzoek de
header `X-ModLab-Proxy-Secret: <dezelfde waarde>` meesturen (zie [de referentie](reference.nl.md#achter-nginx-proxy-manager-authentik)).
Zonder dat geheim kan ModLab een verzoek via de proxy niet onderscheiden van een verzoek dat rechtstreeks op poort 8000
binnenkomt, en weigert hij in proxymodus te werken. Zet poort 8000 hoe dan ook niet rechtstreeks open naar internet: zet
er een reverse proxy met HTTPS voor, en zet `MODLAB_ALLOWED_HOSTS` op de namen waarmee je ModLab opent. Installeer met
zo'n proxy met `MODLAB_HTTPS=1`, of zet `MODLAB_COOKIE_SECURE=1` in een bestaande `.env`. Aanmelden over `http://` op je
eigen netwerk blijft werken.
