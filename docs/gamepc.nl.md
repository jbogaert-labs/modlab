# Game-pc beheer

*[English](gamepc.md) · Nederlands*

**Start → Game-pc beheer** beheert de Windows game-pc vanuit ModLab over **OpenSSH**, met vaste acties:

- **Status**: Windows-versie, aan sinds, vrij geheugen en schijfruimte, welke game draait, herstart van Windows Update.
- **Processen**: de grootste processen; één sluiten (systeemprocessen zijn beschermd).
- **Game geforceerd sluiten**: sluit de games die de agent kent (Forza Horizon 6, AC Valhalla, GTA) in één klik.
- **Game-pc herstarten**: Windows herstart na 15 seconden; *Herstart annuleren* houdt het tegen.
- **Logs**: het einde van game-logs (`*.log` in de gamemappen die je aan het installatiescript geeft, startrapporten
  van Forza Horizon 6) en de fouten in de Windows-logboeken Toepassing en Systeem.
- **Crashdumps**: minidumps van de game en van Windows; *Ophalen* kopieert er één naar de ModLab-server (de nieuwste
  5 blijven) om te downloaden en in WinDbg te openen.
- **Geschiedenis**: elke actie, met resultaat.

Er is **geen vrije shell**: ModLab kan geen ander commando op de game-pc uitvoeren.

## Hoe het afgeschermd is

| Laag | Wat het doet |
| --- | --- |
| Sleutel | ModLab maakt een eigen ed25519-sleutel (`data/gamepc/id_ed25519`, verlaat de server nooit). |
| `authorized_keys` | `from="<ModLab>",restrict,command="…modlab-gamepc.ps1"`: de sleutel werkt alleen vanaf het adres van ModLab, zonder doorsturen of terminal, en wat er ook gestuurd wordt, Windows start het agentscript en niets anders. |
| Agent | `C:\ProgramData\ModLab\gamepc\modlab-gamepc.ps1` kent alleen de acties hierboven en controleert elk argument. Logs en dumps worden gekozen op id, nooit op pad. Alleen beheerders kunnen het wijzigen. |
| `sshd_config` | Alleen sleutels (geen wachtwoorden), `AllowUsers <gebruiker>@<ModLab>`, geen doorsturen. |
| Firewall | Eén regel *ModLab SSH*: poort 22 alleen vanaf het adres van ModLab. De algemene OpenSSH-regel gaat uit. |
| Host key | ModLab legt de host key van de game-pc vast bij de eerste verbinding en weigert een andere tot je op *Vergeten* klikt. |

## Instellen (eenmalig)

1. Vul in ModLab het **adres van de game-pc** in, de **Windows-gebruiker** waarmee je speelt en het **adres van de
   ModLab-server**: het IP-adres waarmee ModLab bij de game-pc aankomt (bij Docker: het adres van de host). Klik
   **Opslaan**. Kan ook in `.env`: `MODLAB_GAMEPC_HOST`, `MODLAB_GAMEPC_USER`, `MODLAB_GAMEPC_PORT`,
   `MODLAB_GAMEPC_ALLOW_FROM`.
2. Klik **Installatiescript (zip)** en kopieer de map `modlab-gamepc` naar de game-pc.
3. Dubbelklik **`install-gamepc.bat`**. Windows vraagt om beheerdersrechten. Het script toont eerst wat het verandert
   en vraagt of je door wilt gaan. Daarna:
   - gebruikt de OpenSSH-server als die er al is, en downloadt anders het nieuwste **Win32-OpenSSH-MSI** van
     [github.com/PowerShell/Win32-OpenSSH](https://github.com/PowerShell/Win32-OpenSSH/releases) en installeert alleen
     de server. Het MSI moet een geldige Microsoft-handtekening hebben (en kloppen met de sha256 die GitHub toont).
     Optionele Windows-onderdelen zijn niet nodig, dus het werkt ook op een uitgeklede Windows. Geen internet op de
     game-pc? Download het MSI zelf en draai `install-gamepc.ps1 -Msi <bestand>`;
   - zet de agent, de sleutel, de sshd-instellingen en de firewallregel klaar (zie hierboven);
   - toont op het einde de **vingerafdruk van de host key**.
4. Klik in ModLab op **Verbinding testen** en controleer dat de vingerafdruk klopt.

Je kunt het script altijd opnieuw draaien (bv. als ModLab na een update meldt dat de agent te oud is): het vervangt
zijn eigen eerdere instellingen. Extra gamemappen voor logs: `install-gamepc.ps1 -GameDir "D:\Games\Forza Horizon 6"`.
De lijst met games en mappen staat in `C:\ProgramData\ModLab\gamepc\config.json`.

Let op: het script zet **inloggen met een wachtwoord over SSH uit** op die pc. Gebruik je SSH op de game-pc ook voor
iets anders, gebruik daar dan ook sleutels.

## Weghalen

Dubbelklik `uninstall-gamepc.bat`: dat haalt de sleutel van ModLab, de agent, het sshd-blok en de firewallregel weg.
OpenSSH zelf blijft geïnstalleerd; verwijderen kan via *Instellingen → Apps*. Heeft het installatiescript het
geïnstalleerd, dan wordt het gestopt en start het niet meer mee met Windows. Was het er al, dan blijft het draaien met je
eigen instellingen (`uninstall-gamepc.ps1 -StopSshd` stopt het dan ook).

## AI-worker op de game-pc (optioneel)

De NVIDIA-GPU van de game-pc kan als AI-worker voor ModLab werken (HD-textures, FH6 Textures) terwijl je niet gamet.
In de installatie-zip zit ook `install-aiworker.bat`. Dubbelklik die op de game-pc (beheerdersrechten; eenmalig
ongeveer 3 GB voor PyTorch). Het:

- zet een eigen Python (de officiële python.org-build van NuGet, vaste versie, sha256 en handtekening gecontroleerd),
  PyTorch met CUDA, de AI-worker (dezelfde `upscaler/app.py` als op een Linux-AI-server) en het Real-ESRGAN
  x4plus-model (sha256 gecontroleerd) in `C:\ProgramData\ModLab\aiworker`. Niets op `PATH`, geen andere Python
  aangeraakt en de gamemap wordt nooit aangeraakt;
- maakt één firewallregel, *ModLab AI worker*, voor poort 7860 alleen vanaf de ModLab-server. De worker vraagt ook
  een sleutel die ModLab ervoor maakte (die staat in `settings.json` van de zip);
- maakt een geplande taak, *ModLab AI worker*, als LOCAL SERVICE (`-AsSystem` draait hem als SYSTEM als dat account
  de GPU niet ziet). Die start en stopt de worker volgens de schakelaar;
- werkt de agent van Game-pc beheer bij, zodat ModLab de schakelaar kan omzetten.

Op de pagina *Game-pc beheer*, onderdeel **AI-worker**:

| Schakelaar | Wat het doet |
|---|---|
| Uit | De worker draait nooit. |
| Alleen als er niet gegamed wordt (standaard) | Draait zolang geen game uit de lijst van de agent draait, vanaf 2 minuten nadat de laatste game sloot. Start een game en de worker stopt meteen, zodat de game de GPU en het geheugen terugkrijgt. |
| Altijd | Draait ook tijdens het gamen. |

*Alleen tussen* beperkt beide aan-standen tot een urenvenster, zoals 22–8 voor 's nachts. **Gebruik als AI-worker van
ModLab** zet de AI-instellingen van ModLab op de game-pc (adres en sleutel); de knop wordt dan *Terug naar de vorige
AI-worker*. Het GPU-venster op de AI-pagina blijft gelden: zet het op *altijd* als de game-pc de enige worker is.

Weghalen: `uninstall-aiworker.bat` (taak, firewallregel en de hele map `C:\ProgramData\ModLab\aiworker`).
