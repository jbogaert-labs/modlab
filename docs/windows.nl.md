# Windows & SMB

*[English](windows.md) · Nederlands*

## Docker Desktop (WSL 2)

ModLab draait in Docker. Op Windows is dat **Docker Desktop met WSL 2**. De Windows-1-regel biedt
`winget install -e --id Docker.DockerDesktop` aan; herstart als Windows dat vraagt, start Docker Desktop één keer,
wacht op "Engine running" en draai de 1-regel opnieuw.

## Windows: de gamemap delen via SMB

ModLab leest en schrijft de gamebestanden via een SMB-share op de game-pc. Dat werkt zowel als ModLab op de game-pc
zelf draait als op een andere machine.

1. **Maak een eigen lokale gebruiker** voor ModLab: Instellingen → Accounts → Andere gebruikers → *Account toevoegen*
   → "Ik beschik niet over de aanmeldingsgegevens van deze persoon" → *Een gebruiker zonder Microsoft-account
   toevoegen*. Bijvoorbeeld `modlab`, met een sterk wachtwoord.
2. Rechtsklik op de map waarin je game staat (bijvoorbeeld `D:\Games`) → **Eigenschappen** → tab **Delen** →
   **Geavanceerd delen…**
3. Vink **Deze map delen** aan, sharenaam `Mods`.
4. **Machtigingen** → *Iedereen* verwijderen → **Toevoegen…** → `modlab` → **Wijzigen** en **Lezen** aanvinken → OK.
5. Tab **Beveiliging** → **Bewerken…** → **Toevoegen…** → `modlab` → **Wijzigen** toestaan → OK.
6. Je share is nu `\\GAME-PC\Mods`, waarbij `GAME-PC` de computernaam is (Instellingen → Systeem → Info) of het
   IP-adres. Draait ModLab op een andere machine, sta dan *Bestands- en printerdeling* toe in de Windows-firewall
   voor je privénetwerk.

Deel **geen** hele schijf (`C:\`) en gebruik geen beheerdersaccount voor de share. Wie een ModLab-sessie kan gebruiken,
kan alles schrijven wat de share-gebruiker mag; met een hele schijf en een beheerdersaccount zijn dat ook de
opstartmappen en geplande taken, en dus de hele pc. ModLab waarschuwt als de root van de share `Windows` en `Users`
bevat. In de gamemap zelf schrijven betekent altijd code bij de volgende start van de game (zo werken mods), dus houd de
ModLab-login sterk.

## De share verbinden in ModLab

Na de eerste aanmelding opent de startpagina vanzelf het venster **Gedeelde map op de game-pc (SMB)**. Later open je het
met **Instellen** of **Wijzigen** op de startpagina.

1. **Game-pc**: `GAME-PC` (de computernaam of het IP-adres). **Share**: `Mods`.
2. **Gebruiker** en **Wachtwoord**: de lokale gebruiker uit stap 1 hierboven.
3. Klik op **Verbinden en games zoeken**. ModLab test de verbinding en zoekt Forza Horizon 6 en de GTA Trilogy, tot drie
   mappen diep.
4. Kies de map van elke game en klik op **Opslaan**. Voor FH6 is dat de map met `forzahorizon6.exe` en `media`;
   ModLab leest dan meteen de autolijst.

Alle tools gebruiken deze ene instelling en maken een back-up op de game-pc voordat ze iets schrijven. Dezelfde
instellingen staan in **FH6 Audio → Meer → Koppeling met de game-pc**, met daar ook de keuze *Lokale map* voor een gamemap die onder `/data` gekoppeld is.

## Wat er in de gamemap moet staan

| Voor | In de map met `forzahorizon6.exe` | Waar je het haalt |
|---|---|---|
| Motorgeluid, auto-zips en andere zip-mods | de mod-lader `wevtapi.dll` en zijn lijst `zipmanifest.user.xml` | zit in het [RevoluSound Team Pack](https://www.nexusmods.com/forzahorizon6/mods/56) op Nexus Mods; ModLab levert hem niet mee |
| ReShade-presets | ReShade | [reshade.me](https://reshade.me) |
| FH6-menu | ReShade **met volledige add-on-ondersteuning** | de pagina FH6-menu kan het installeren |

De mod-lader laadt alleen zips die in `zipmanifest.user.xml` staan. ModLab zet zijn eigen zips in die lijst. De pagina
*Modbeheer & gezondheidscheck* vindt regels die niet kloppen.

**Speel met mods alleen offline.** De anti-cheat van Forza Horizon 6 herkent verboden software, met waarschuwingen,
schorsingen en permanente bans als gevolg
([Forza anti-cheat-update](https://forza.net/news/forza-horizon-6-anti-cheat-update)). Er staat niet bij welke mods
meetellen.

## FH6-telemetrie

In FH6: Settings → HUD and Gameplay → Data Out = On, IP = de machine waar ModLab draait, poort 5685 (UDP).

## Lokale AI (optioneel)

De AI-assistent kan Ollama op je eigen Windows-pc gebruiken, met de GPU via WSL. ModLab vindt Ollama op dezelfde
machine via `http://host.docker.internal:11434` (in `.env` als `MODLAB_OLLAMA_URL`, ook aan te passen op de AI-pagina).

Liever **niet tijdens het gamen**: de game en de AI delen hetzelfde VRAM, waardoor de game hapert of crasht en de AI
traag wordt. Klik op de AI-pagina op **⏸ AI pauzeren (gamen)** voor je een game start; AI-taken wachten dan in de
wachtrij tot je hervat. Een cloud-API (Anthropic of OpenAI-compatibel) heeft geen GPU nodig.
