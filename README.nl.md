<p align="center">
  <img src="docs/assets/logo.svg" alt="ModLab" width="96">
</p>

<h1 align="center">ModLab</h1>

<p align="center">
  <b>Een modding-werkbank voor Forza Horizon 6 op je eigen pc: motorgeluid, handling, textures en modgezondheid, met automatische back-ups.</b><br>
  <a href="README.md">English</a> · Nederlands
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
  <a href="https://docs.jbogaert.be/modlab/"><b>📖 Documentatie</b></a> ·
  <a href="https://github.com/jbogaert-labs/modlab/issues">💬 Vragen &amp; ideeën</a> ·
  <a href="https://github.com/sponsors/Jonasz1996">💖 Sponsor</a> ·
  <a href="https://buymeacoffee.com/jbogaertlabs">☕ Trakteer op een koffie</a>
</p>

<p align="center">
  <img src="docs/assets/screenshots/home.png" alt="ModLab-startpagina" width="900">
</p>

<details open>
<summary>Meer screenshots (gemaakt met voorbeeldgegevens)</summary>

| | |
|---|---|
| ![Geluid per auto](docs/assets/screenshots/sound-per-car.png)<br>**Geluid per auto**: welk motorgeluid elke auto gebruikt, en een uniek geluid voor elke auto | ![Toerentalcurve van een opname](docs/assets/screenshots/rpm-curve.png)<br>**Van opname naar motorgeluid**: de toerentalcurve en de stukken stationair, optrekken en gas los |
| ![Handling](docs/assets/screenshots/handling.png)<br>**Handling**: live telemetrie, en onderstuur en overstuur in de tijd | ![Textures](docs/assets/screenshots/textures.png)<br>**Textures**: origineel en nieuwe versie naast elkaar |
| ![Back-up](docs/assets/screenshots/backup.png)<br>**Back-up alles**: volledige kopieën met controlegetal, en herstellen | ![Modgezondheid](docs/assets/screenshots/mod-health.png)<br>**Gezondheidscheck**: wat er mis is in de modmap, met herstel |

<p align="center">
  <img src="docs/assets/screenshots/phone.png" alt="ModLab op een telefoon" width="900"><br>
  <b>Op een telefoon</b>: geluid per auto, het live dashboard en back-ups
</p>

</details>

> [!WARNING]
> **Experimenteel.** Veel plugins zijn nog in een **vroeg stadium**: ze hebben in de app het label *Experimenteel*. ModLab schrijft in je gamebestanden, dus **maak eerst een back-up van je mods en saves** (ModLab heeft een back-uppagina). Niet verbonden aan of goedgekeurd door Microsoft, Xbox Game Studios of Playground Games.

## Belangrijkste functies

- **Motorgeluid**: geluid per auto, een motorgeluid-werkbank en automatische audiomods.
- **Handling en textures**: tuning-advies uit live telemetrie, grip en force feedback; auto-texturen bekijken, vervangen en opschalen.
- **Modgezondheid**: vindt kapotte of botsende bestanden en biedt een herstel aan waar dat kan.
- **Telemetrie**: live data uit de game terwijl je rijdt.
- **FH6-menu** (experimenteel, alleen offline): een modmenu in Forza Horizon 6 zelf (F2, ReShade-add-on) met live telemetrie, een automatische adreszoeker, teleport en waarden bevriezen. Geen credits, auto's of garage, en niets dat anti-cheat omzeilt.
- **Back-ups** vóór elke wijziging, herstellen met één klik.
- **Optionele AI**-voorstellen via een lokale Ollama-server of een cloud-API (zie ook [HomeNeuron](https://github.com/jbogaert-labs/homeneuron)).
- **GTA Trilogy DE** (experimenteel): handling en topsnelheid als pak-mod, trainers, auto-paks, geluid, een kaart met satellietlook, een modmenu in de game (F2, pijltjes, echte mods via CLEO Redux: elke auto spawnen, speler, wapens, wereld, teleport) met een cheatmenu (F1), extra mods voor San Andreas op één pagina (bouwmodus, strengere politie, vechtstijlen, barsten in muren en meer), en add-on-auto's van GTA V (`dlc.rpf`) inlezen om hun naam, handling en motorgeluid op een auto van de game te zetten.
- **Unreal Engine** (optioneel, experimenteel): ModLab zet zelf een Unreal-container op via Docker; het ModLab-image blijft licht.
- Nederlandse en Engelse interface.

## Voor je begint

- **Gebruik mods alleen offline.** Forza Horizon 6 heeft een anti-cheat die verboden software herkent, met waarschuwingen, schorsingen en permanente bans als gevolg ([Forza anti-cheat-update](https://forza.net/news/forza-horizon-6-anti-cheat-update)). Er staat niet bij welke mods meetellen, dus niemand kan beloven dat een mod veilig is.
- **Weet waar je gamemap staat**: de map met `forzahorizon6.exe` en `media`. Steam: *Beheren › Door lokale bestanden bladeren*, meestal `…\steamapps\common\ForzaHorizon6`. Xbox-app: *Beheren › Bestanden › Bladeren*, meestal `…\XboxGames\Forza Horizon 6\Content`.
- **Motorgeluid en andere zip-mods hebben een mod-lader nodig** in die map: `wevtapi.dll` met `zipmanifest.user.xml`. ModLab levert hem niet mee; hij zit bij het [RevoluSound Team Pack](https://www.nexusmods.com/forzahorizon6/mods/56). Het FH6-menu heeft [ReShade](https://reshade.me) met volledige add-on-ondersteuning nodig; die kan ModLab voor je installeren.
- **Zet een authenticator-app klaar** (Aegis, Google Authenticator, 1Password, …). ModLab vraagt erom als je je account maakt.
- **Maak eerst een back-up**: *Forza Horizon 6 › FH6 Back-up alles*, en kopieer zelf je save-map.

## Snel starten

**Linux** (Debian, Ubuntu, Proxmox LXC, … met of zonder Docker):
```bash
curl -fsSL https://docs.jbogaert.be/modlab/install.sh | bash
```

Installeer op een kale Debian eerst curl: `sudo apt install curl` (als root laat je `sudo` weg).
Proxmox LXC: unprivileged, met nesting en keyctl aan.

**Windows** (PowerShell, Docker Desktop):
```powershell
irm https://docs.jbogaert.be/modlab/install.ps1 | iex
```

Het script controleert je systeem, biedt aan Docker te installeren, maakt een `.env` met willekeurige geheimen en start ModLab.
Hetzelfde commando opnieuw draaien werkt het bij; je `.env` wordt nooit overschreven. Of gebruik **Beheer › Over & updates** in ModLab (één klik met het optionele `compose.update.yaml`; met ClusterForge werk je bij via ClusterForge).

Open daarna de URL die het toont. Het eerste bezoek vraagt de **instelcode** die de installer op het einde toont, een gebruikersnaam en wachtwoord, en een code uit je authenticator-app. Daarna opent ModLab een venster om je gamemap te verbinden.

## Windows instellen

1. **Docker Desktop** (met WSL 2) is nodig. De Windows-1-regel biedt aan het met `winget` te installeren.
2. **Deel je mods-/gamemap via SMB** op de game-pc: rechtsklik op de map → *Eigenschappen* → *Delen* → *Geavanceerd delen* → *Deze map delen*, en geef toegang aan een aparte **lokale** gebruiker (niet je Microsoft-account).
   Deel alleen de map waarin je games staan, geen hele schijf.
3. **Verbind hem in ModLab**: het venster *Gedeelde map op de game-pc* opent vanzelf na de eerste aanmelding (later: *Wijzigen* op de startpagina). Vul de game-pc `GAME-PC`, share `Mods` (`\\GAME-PC\Mods`) en die gebruiker in, klik op **Verbinden en games zoeken**, kies je game en klik op **Opslaan**. Alle tools gebruiken deze ene instelling.
4. **Lokale AI op dezelfde pc werkt** (GPU via Docker Desktop/WSL), maar **niet tijdens het gamen**: de game en de AI delen hetzelfde videogeheugen en haperen allebei. De AI-pagina heeft een pauzeknop en een tip om de AI te pauzeren terwijl er een game draait.

## Vereisten

| | Minimum | Aanbevolen | Met lokale AI op dezelfde machine |
|---|---|---|---|
| CPU | 2 kernen (amd64 of arm64) | 4 kernen (audio-analyse) | 4–8 kernen |
| RAM | 512 MB zonder audio-analyse (Windows: 4 GB voor Docker Desktop) | 2 GB voor motorgeluid (Windows: 8 GB) | 4–16 GB, hangt af van het model |
| Schijf | 5 GB | 20 GB | 20–50 GB |
| GPU | geen | geen | optioneel: NVIDIA met 8 GB VRAM |
| Software | Windows 10/11 met Docker Desktop (WSL 2), of Linux met Docker en Compose v2 | | |

Gemeten in rust na een verse installatie: ongeveer 190 MB RAM en 1,8 GB schijf. Een opname van 15 minuten analyseren vraagt daar tot 0,5 GB bovenop; bij weinig geheugen laat ModLab analyses op elkaar wachten. Details: [Installeren](https://docs.jbogaert.be/modlab/install.nl/).

## Andere manieren om te installeren

- **Docker Compose met de hand**: download [`compose.yaml`](compose.yaml) en [`.env.example`](.env.example) (bewaar als `.env` en vul de geheimen in), `docker compose up -d`. Zie [Installeren](https://docs.jbogaert.be/modlab/install.nl/).
- **Aparte server**: ModLab kan ook op een Linux-server of een ClusterForge-host draaien en je game-pc via SMB bereiken.

## Verwijderen

Zet eerst je gamebestanden terug en haal daarna ModLab van de server: zie [Verwijderen](https://docs.jbogaert.be/modlab/install.nl/#verwijderen).

## Documentatie

[Installeren](https://docs.jbogaert.be/modlab/install.nl/) ·
[Windows & SMB](https://docs.jbogaert.be/modlab/windows.nl/) ·
[Audiomods](https://docs.jbogaert.be/modlab/audio.nl/) ·
[Back-ups](https://docs.jbogaert.be/modlab/backups.nl/) ·
[Mod-catalogus](https://docs.jbogaert.be/modlab/catalog.nl/) ·
[HD-textures](https://docs.jbogaert.be/modlab/hd-textures.nl/) ·
[Reliëf en glans](docs/relief.nl.md) ·
[Nieuwe ontploffingen](docs/explosions.nl.md) ·
[Echte huid en kleding](docs/people.nl.md) ·
[Gras, bladeren en water](docs/nature.nl.md) ·
[Game-pc beheer](https://docs.jbogaert.be/modlab/gamepc.nl/) ·
[Bijwerken](https://docs.jbogaert.be/modlab/updating.nl/) ·
[Naslag](https://docs.jbogaert.be/modlab/reference.nl/)

## Beveiliging

Een kwetsbaarheid gevonden? Open **geen** publiek issue. Meld het privé zoals beschreven in het [beveiligingsbeleid](https://github.com/jbogaert-labs/modlab/security/policy).

Versie 1.23.0 lost de bevindingen op van een aparte AI-ondersteunde beveiligingscontrole. Nog geen enkele menselijke derde partij heeft dit project doorgelicht.

## Steun het project

ModLab is gratis. Heb je er iets aan, dan kun je [💖 me sponsoren op GitHub](https://github.com/sponsors/Jonasz1996) of [☕ me trakteren op een koffie](https://buymeacoffee.com/jbogaertlabs). Zo blijven de updates komen.

## Over dit project

Gebouwd door een sysadmin als homelab-hobby, ontwikkeld met hulp van AI (Claude) en dagelijks getest op een Proxmox-cluster met meerdere nodes.
De code is grotendeels "gevibe-codet" met Claude: ik ontwerp, test en draai het, de AI schrijft de meeste code. Bekijk het zoals elk jong project voor je het belangrijke data toevertrouwt.

## Licentie

[GNU AGPL-3.0](LICENSE). Je mag het gebruiken, aanpassen en delen; bied je een aangepaste versie aan als dienst, dan moet je je wijzigingen ook delen. Code van derden in `vendor/` houdt zijn eigen licentie.
