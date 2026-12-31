# Naslag

*[English](reference.md) · Nederlands*

Details voor gevorderden en ontwikkelaars: wat elke tool doet, hoe ModLab gebouwd is, draaien uit broncode en achter een reverse proxy.

## Wat het doet

ModLab bundelt een reeks modding-tools achter één webpagina. De startpagina heeft een kaart per
onderdeel: Forza Horizon 6, GTA Trilogy, ReShade, de AI-assistent, game-pc beheer, de mod-catalogus en Unreal Engine.
De pagina's zijn NL/EN (`ui/i18n.js`).


- **FH6 Audio** is één plugin (`plugins/fh6audio/`) met één menu bovenaan elke audiopagina (`ui/fh6-audio-menu.js`,
  `/api/fh6audio/menu`): *Mijn auto's*, *Nieuwe mod* en *Meer* (geluid per auto, effectgeluiden, radio, automatische
  audiomod, simulator, werkbank, bank nakijken, bibliotheek, automod (oud) en de koppeling met de game-pc). Het rekenwerk dat
  niet aan FH6 vastzit (toerental, cyclusanalyse, hersynthese, granules, wav, MS-ADPCM, FMOD-banks, Freesound) staat in
  `audiocore/` (zie `audiocore/README.md`, brug `plugins/audio_core.py`), zodat andere games (bv. GTA) het kunnen
  hergebruiken. De oude modulenamen (`plugins/fh6_audio.py`, ...) verwijzen door. Onderdelen:
- **Mijn auto's** (`plugins/fh6audio/mycars.py`, `ui/fh6-mycars.html`, `ui/fh6-audio-steps.js`): de lijst van auto's met
  een eigen motorgeluid en per auto een pagina met vijf stappen: Opname, Knippen, Bouwen, Luisteren, In de game.
  `GET /api/fh6audio/cars` en `/api/fh6audio/cars/{code}` brengen de builds, de installaties met hun back-ups, de
  autolijst en de bewaarde controles (`jobs/<id>/cfg/checks.json`) samen, zonder de game-pc te lezen.
- **FH6 Engine Audio** (`plugins/fh6audio/workshop.py`, `plugins/fh6audio/workbench.py`, `plugins/fh6_cars.py`):
  eigen motorgeluid maken voor Forza Horizon 6. Opname kiezen (eigen wav, Freesound of YouTube), toerentalcurve
  analyseren, Idle/Acc/Dec-stukken knippen, loops en granules bouwen, MS-ADPCM-zip + EngineSynth-xml maken,
  vergelijken met het origineel en (met back-up) in de game-map zetten inclusief `zipmanifest.user.xml`.
  Onder de motorkap draait de CLI-tool `vendor/fh6synth`. "Dec luider (dB)" in stap Knippen (standaard +6) zet gas los
  luider dan de in-game maatstaf (Dec ~3 dB onder Acc), omdat Dec in-game anders nauwelijks hoorbaar was; 0 = maatstaf.
  Een bestaande build kan dat ook via "Herbouwen met nieuwe instellingen" (Dec-niveau dB).
- **FH6 Opname zoeken** (`plugins/fh6audio/recsearch.py`, stap Opname van FH6 Audio): zoektermen per rol (Acc/Idle/Dec)
  met het model van de auto (standaard met "stock"), een voor-score op titel, kanaal en duur met badges (onboard,
  muziek, praten, aftermarket-uitlaat, Doppler), de kaart "Aanbevolen voor deze auto" (startlijst
  `plugins/fh6audio/recsearch_known.json` met beoordeelde video's, alleen metadata, plus de opnames uit eerdere builds) met
  instelbare voorkeurskanalen (leeg bij een nieuwe installatie, een bestaande houdt haar lijst), en na het downloaden
  een score per rol met het beste stuk als voorstel.
  Knop "rustig optrekken 1000–3500 rpm" (uitgelicht bij turbo's: volgas-opnames zijn daar vaak pas vanaf ~3700 rpm
  bruikbaar): zoekt ook "POV drive", score "Acc laag" na download, en zo'n stuk gaat met het vinkje "als extra stuk
  voor laag toerental" als extra Acc-stuk mee in de build (naast het volgas-stuk uit een andere opname).
  Modelnaam en fabriekswaarde (pk) worden per auto bewaard (standaard uit de startlijst, anders afgeleid uit de
  autocode; de game-database is versleuteld en wordt niet gelezen). Tuning kost punten in de voor-score: stage 1-3,
  remap, E85 en een vermogen in de titel boven de fabriekswaarde −20, een andere uitlaat (ook een kanaal van een
  uitlaatmerk als Armytrix of Akrapovic) −30; het vinkje "ook aftermarket" haalt die strafpunten weg.
  Een build bewaart per ruwe opname het geknipte stuk per rol (tijd en toerental); "Aanbevolen" toont dat later samen
  met de bruikbare cycli uit het buildlog (bij oudere builds alleen toerental en bruikbare cycli).
  De score na download draait als achtergrondtaak met voortgangsbalk (`POST /api/recsearch/score` met `async`,
  daarna `GET /api/recsearch/score/status`); bij opnames vanaf 90 s komt eerst een voorlopige score op een kwart van
  de meetpunten (~1/5 van de rekentijd), daarna de volledige. Stap 04 toont hoe ver de RPM-curve is
  (`/api/audio/rpm-curve/progress`). "Toepassen en knippen" zet het voorstel per rol in de editors en knipt het meteen.
  Kiest de score een ander stuk dan in de editor staat, dan biedt elk rolpaneel "Gebruik het stuk van de score" aan.
  Lange opnames (tot 30 min): de RPM-curve loopt op de achtergrond (`GET /api/audio/rpm-curve?bg=1` geeft 202 met
  voortgang tot de curve klaar is), zonder lang open verzoek dat een proxy kan afbreken. Zware analyses delen een
  geheugenbudget (`MODLAB_ANALYSIS_MB`, standaard wat er vrij is, hoogstens 2000; ~0,45 MB per seconde audio): daarboven wachten ze op volgorde.
  De autolijst toont de aanzuiging van de auto: zegt de auto-xml turbo of compressor, dan beslist de bank van de auto
  welke (bv. Supra RZ: xml compressor, bank biturbo); werkt ook op een oude scan zonder opnieuw te scannen.
  Test: `python tests/test_fh6_recsearch.py` en `python tests/test_ui_recsearch.py`.
- **FH6 Handling** (`plugins/fh6_handling.py`): live telemetrie via de officiële Data Out (UDP) met
  tuning-advies, editor voor grip/stuurgevoel per ondergrond (`NatalSurfaceTypes.xml`) en force feedback per
  stuur, en "Inpakken en installeren" van een automap naar `mediapc/Cars` (zoals FTS Zipper). Versleutelde
  game-bestanden (o.a. `gamedbRC.slt`) worden bewust niet ontsleuteld. Test: `python tests/test_fh6_handling.py`.
  Schrijven naar de game maakt eerst een back-up op de game-pc (zelfde map en manifest als "Back-up alles"), toont
  vooraf een diff t.o.v. wat de game nu gebruikt en weigert als `forzahorizon6.exe` draait. Tab **Per auto**
  (`plugins/fh6_handling_overview.py`): welke auto's een eigen car-zip of motor-xml in `mediapc` hebben, plus de
  globale overrides. Tab **Tuning-blad** (`plugins/fh6_tuning.py`): per auto advieswaarden voor het tuningmenu van de
  game uit de telemetrie (banden, uitlijning, ARB, veren, demping, aero, remmen, diff, eindoverbrenging), met reden,
  eigen waarden en export als CSV/JSON/afdrukbare pagina; raakt geen game-bestanden. De echte rij-eigenschappen per
  auto staan in de versleutelde `gamedbRC.slt` en zijn dus niet als bestand te bewerken.
  Test: `python tests/test_fh6_handling_game.py`.
- **FH6 Geluid per auto** (`plugins/fh6audio/sounds.py`, `ui/fh6-sounds.html`): tabel van alle auto's met hun huidige
  Engine/Exhaust/Intake (per level), Backfire, TurboBOV, GearCrack en Limiter uit de ModularCar-xml. "Uniek toewijzen"
  geeft elke auto een eigen combinatie binnen hetzelfde motortype (afgeleid uit de naam, bv. `G_V8TTM_…` → V8), met
  vaste seed zodat het herhaalbaar is; per auto met de hand aan te passen (wordt dan "vast"). Pool = namen uit alle
  auto-xml's (game, `data/uploads`, `data/cars`) die echt als EngineSynth in de game staan. Toepassen schrijft alleen
  gewijzigde xml's naar `mediapc/Audio/ModularCars`, met back-up op de server (terug te zetten via de lijst) en een
  `.bak` naast het bestand; alleen attribuutwaarden veranderen (provenance-comments blijven). CSV export/import om na
  een game-update opnieuw toe te passen. Test: `python tests/test_fh6_sounds.py`.
- **FH6 Back-up alles** (`plugins/fh6_backup.py`, `ui/fh6-backup.html`): volledige kopie van
  `mediapc/Audio/EngineSynth`, `mediapc/Audio/ModularCars` en `zipmanifest.user.xml` (optioneel ook de car-zips in
  `media/Cars`, ±17 GB) met sha256-manifest, standaard op de game-pc zelf in `<ouder van de game-map>/ModLab-backups/<stempel>/`.
  Herstel maakt eerst automatisch een back-up van de huidige staat en zet alleen gewijzigde bestanden terug.
  Weigert als `forzahorizon6.exe` in gebruik is (SMB). Test: `python tests/test_fh6_backup.py`.
- **FH6 Game-instellingen** (`plugins/fh6_settings.py`, `ui/fh6-settings.html`): het grafische menu en verborgen
  waarden (FOV per camera, spiegels, cubemaps) uit `Users/<gebruiker>/AppData/Local/ForzaHorizon6/LocalStorage_Shared/
  ForzaUserConfigSelections/UserConfigSelections` op de share, plus de platte XML's voor weer en tijd
  (`Weather`, `TimeOfDay`, `Sky`) en rendering (`Rendering`, `LensFlare`, `Water`, `Tracks`). Bewerkt per attribuut in
  de tekst zelf (opmaak, commentaar, BOM en CRLF blijven), originelen in `media/` worden nooit overschreven (eigen
  versie in `mediapc/`), versleutelde bestanden worden alleen als 'niet leesbaar' getoond. Vóór elke schrijfactie een
  back-up met sha256 in `ModLab-backups/instellingen/<stempel>/`, herstel per back-up. Weigert als de game draait.
  Test: `python tests/test_fh6_settings.py`.
  - *Presets* (`plugins/fh6_settings_presets.py`): Realistisch, Spektakel, Helder zicht, Filmisch, Lichter voor de pc
    en eigen presets (`data/fh6_settings/presets.json`). Regels zoeken een instelling op naam (set/mul/atmost/atleast);
    wat niet bestaat wordt overgeslagen. Eerst rijen met vinkjes + diff, dan één back-up van alle bestanden.
  - *AI-hulp* (`plugins/ai_settings.py`, AI-taak `settings`): probleem in gewone taal -> ModLab kiest zelf de passende
    instellingen uit een index (`data/fh6_settings/index.json`, licht en na elkaar gelezen, 12 u geldig), het model
    zegt welke van X naar Y met uitleg NL/EN, ModLab controleert (refs, soort, bereik). Toepassen pas na bevestiging,
    via `/api/settings/plan/apply` (back-up, eigen kopie in mediapc). Test: `python tests/test_fh6_settings_presets_ai.py`.
- **Zoeken op autolijsten** (`ui/carsearch.js`, `/api/cars/makes`): Geluid per auto, Handling, Textures en de
  autolijst bij FH6 Audio hebben een zoekveld met 🔍 en ✕ (Enter zoekt, Esc wist). Elk woord moet voorkomen in de
  code, de merknaam (AUD = Audi) of de motornamen: `audi r8`, `nissan`, `v10`. Test: `python tests/test_carsearch.py`.
- **FH6 Addon** (`plugins/fh6_addon.py`, `plugins/fh6_addon_build.py`, `ui/fh6-addon.html`): eigen tab in het
  pauzemenu en eigen pauzepagina's, bovenop de Season Changer-mod in `mediapc/` (`Stateflow/pause.xml`,
  `UI/Scenes/Anthem/A_PauseMenu.xaml`, `A_Placeholder.xaml`). Tab: tot 10 tegels met bestaande pauzecommando's
  (eigen pagina, weer & tijd via fotomodus, instellingen, drone, foto's, garage, claxon, statistieken). Pagina's: tot 5
  kaarten (seizoen wisselen, live seizoen, snelkoppelingen, subpagina's). Optie: weer en tijd uit fotomodus blijven
  offline staan. Installeert via de game-bron (SMB of lokaal) vanuit een bewaarde basis, met back-up in
  `ModLab-backups/addon/`, weigert als de game draait; Verwijderen zet de basis terug. Gebruikt alleen states die al in
  `pause.xml` of in de game zelf zitten, niets online. Kaarten voor weer (helder, bewolkt, regen, storm), tijd van de
  dag, verkeer uit/aan, nummerplaat en live weer/tijd terug: alleen buiten een netwerksessie (online doet de kaart
  niets). Tot 9 kaarten per pagina. **Menu-mod uit een zip**: een zelf gedownloade menu-mod (bv. Endgame Mod Menu)
  ongewijzigd in `mediapc` zetten en weer verwijderen, met back-up; alleen XML/XAML/swatchbin, dll/exe geweigerd.
  Test: `python tests/test_fh6_addon.py`.
- **FH6 Radio** (`plugins/fh6audio/radio.py`, `ui/fh6-radio.html`): installeert de mod **FH6 Universal Radio** (g0ldyy,
  Nexus 215, GPLv3): eigen radiozender via Streamer Mode met YouTube-links, internetradio, eigen muziek, Spotify en
  Jellyfin (dashboard op poort 8420 van de game-pc). Versie 1.1.10 zit ongewijzigd in `vendor/universal-radio/` met
  licentie en bronlink; een nieuwere release-zip upload je op de pagina. Zet `version.dll` en `fh6-radio/` naast
  `forzahorizon6.exe` via de game-bron, met gerichte back-up op de game-pc, weigert als de game draait, vervangt een
  `version.dll` van een andere mod alleen na bevestiging en laat `fh6-radio/config.toml` (jouw instellingen) staan.
  Verwijderen haalt de bestanden weer weg (optie: alles opruimen). Test: `python tests/test_fh6_radio.py`.
- **FH6 Paint jobs** (`plugins/fh6_livery.py`, `plugins/fh6_livery_format.py`, `plugins/fh6_livery_planner.py`,
  `ui/fh6-livery.html`): leest via de game-bron de onversleutelde zips in `media/Livery` (Grub-bundles).
  **Bibliotheek**: alle vinyl-vormen (`Vinyls.zip`, 2D-meshes → SVG, per set, eigen kleur) en decals (`Decals.zip`,
  BC7-texturen → PNG), te downloaden. **Vinyl-planner**: afbeelding → ellipsen/rechthoeken (zoals geometrize), met
  voorbeeld, CSV-stappenlijst om in de editor na te bouwen en geometrize-JSON; zet niets in de draaiende game (geen
  geheugen-injectie). **Eigen decals** (experimenteel, niet in-game getest): eigen afbeelding in plaats van een
  decal-textuur, als BC3 in een kopie van `Decals.zip` naar `mediapc/Livery/Decals.zip` plus regel in
  `zipmanifest.user.xml`; eerst back-up op de game-pc (en kopie van het manifest op de server), weigert als de game
  draait, ook weer te verwijderen. **Decal-test**: zet een opvallend testbeeld op een decal om te zien of de game de
  override laadt. Planner op maat: zijde van de auto, laaglimiet per zijde (3000 = aanname), gespiegelde kopie voor de
  andere kant, overzicht en zip-export per zijde, checklistmodus (stap voor stap afvinken, voorbeeld tot de huidige laag).
  Eigen vinyl groups en liveries staan in de versleutelde save/online en zijn geen bestand; dat legt de pagina ook uit.
  Test: `python tests/test_fh6_livery.py`.
- **FH6 Onderdelen & tuning** (`plugins/fh6_parts.py`, `ui/fh6-parts.html`). **Velgen-wisselaar** (experimenteel,
  niet in-game getest): velg X krijgt het model van velg Y. Kopie van `media/Cars/_library/scene/wheels/<Y>.zip` met
  hernoemde bestanden naar `mediapc/Cars/_library/scene/wheels/<X>.zip` plus regel in `zipmanifest.user.xml`, met
  back-up, weigert als de game draait, terug te zetten; of als downloadpakket om zelf te plaatsen. Puur uiterlijk.
  **Onderdelen per auto**: `Manifest.xml` uit de car-zip (alleen lezen), wisselbare onderdelen en hun modellen.
  **Tune-calculator**: startwaarden voor het tuningmenu uit gewicht, verdeling, aandrijving, doel en de
  schuifbereiken uit de game; aandrijving/vermogen uit de telemetrie; opslaan als basis in het tuning-blad. Schrijft
  niets in de game of de save. Upgrades, prijzen en PI staan in de versleutelde gamedb en worden niet gelezen.
  Test: `python tests/test_fh6_parts.py`.
- **FH6 Textures** (`plugins/fh6_textures.py`, `plugins/fh6_textures_format.py`, `ui/fh6-textures.html`): texturen
  (`.swatchbin`) uit onversleutelde zips bekijken, vooral `media/Cars/<auto>.zip` en `media/WeatherTextures.zip`.
  Leest via de game-bron alleen de inhoudsopgave en de texturen die je opent, na elkaar (licht voor de game-pc).
  Per texture: voorbeeld en PNG-export, nieuwe versie uit een eigen PNG of door 2x/4x op te schalen (Lanczos met
  lichte verscherping, of AI via een aparte GPU-container, zie `upscaler/`), ook voor een hele auto in één keer.
  ModLab schrijft de texture terug in hetzelfde formaat (BC7/BC5/BC4/BC3/BC1/R8/RGBA8 via `etcpak`) met een nieuwe
  mip-keten en aangepaste TXCH-header. **Installeren** zet de klaargezette texturen als losse bestanden in
  `mediapc/<zipmap>/<pad in de zip>` (zoals community-mods, bv. `mediapc/WeatherTextures/raindrops/swatches/…`), met
  eerst een gerichte back-up op de game-pc; weigert als de game draait, ook weer te verwijderen. Xbox-texturen
  (header-versie 2, getegeld) en versleutelde zips worden alleen herkend. Losse texturen voor auto's zijn nog niet
  in-game getest: gebruik eerst 'Proef: alleen deze in de game zetten' (met checklist). Stond er al een bestand (bv. een
  community-mod), dan bewaart ModLab dat en zet het bij 'Verwijderen' terug. 'Alles opschalen' toont eerst een plan
  (aantal, MB, extra videogeheugen); maskers en één-kanaals texturen (BC4/R8) tellen als 'overige', niet als kleur. AI: `MODLAB_UPSCALE_URL=http://<gpu-host>:7860` of het adres op de pagina.
  Test: `python tests/test_fh6_textures.py`.
- **FH6 Logo's & laadschermen** (`plugins/fh6_branding.py`, `ui/fh6-branding.html`): splash, UI-afbeeldingen en
  laadvideo's vervangen. Eigen afbeeldingen voeg je toe met **Uploaden** op de pagina. Via de API
  (`POST /api/branding/library/upload {"upload": pad}`) werkt alleen een pad **in de container onder `/data`**, zoals
  `POST /api/uploads` het teruggeeft; een pad op de host of de game-pc wordt geweigerd met die uitleg.
  Test: `python tests/test_fh6_branding.py`.
- **FH6 Lichten** (`plugins/fh6_lights.py`, `fh6_lights_build.py`, `ui/fh6-lights.html`): lichtregeling voor alle
  auto's via `Cars/_library/DefaultLightControllers.xml` (plat XML): helderheid per lampgroep, LED/gloeilamp (slew),
  knippertempo, noodremlicht (afstellen, uit, of op alle remlichten). Eigen kopie in `mediapc/Cars/_library/` vanuit een
  basis, back-ups in `ModLab-backups/lichten/`, weigert als de game draait. Ook "licht-mod uit een zip" (ongewijzigd).
  Lichtkleur per auto staat niet hier maar in de auto-zip (`LightPresets.bin`, modelbins).
  Deel 2, lichtkleur per auto (`plugins/fh6_lightpresets.py`): kleur/sterkte van koplampen en achterlichten in
  `LightPresets.bin` (LDFB v3; namen uit `LightPresets.bin_debug`, lampen uit `Lights.bin`) en de gloed van het lampglas
  (modelbin-materiaal `EmissiveColor_TintColorParam`). Eigen kopie van de auto-zip in `mediapc/Cars/<auto>.zip` +
  regel in `zipmanifest.user.xml`; Mijn eigen kopieën, soort `lights`. Niet in-game getest.
  Test: `python tests/test_fh6_lights.py` (optioneel `FH6_LIGHTCONTROLLERS=<pad>` en `FH6_CARZIP=<auto-zip>`).
- **Bandenrook & spray** (`plugins/fh6_tirefx.py`, `ui/fh6-tirefx.html`): rook, stof, spray, sneeuw, modder
  (`media/Physics/TireEffectsDefinitions.xml`) en brokstukken (`BreakEffects.xml`) meer/minder, langer, groter of in
  een kleur. De opbouw is niet gedocumenteerd: waarden worden herkend aan naam en plek (soort x eigenschap), presets
  zijn factoren t.o.v. het media-origineel (niet opstapelen). Lezen/diff/back-up/schrijven via FH6 Game-instellingen
  (groep `effecten`), eigen kopie in `mediapc/Physics/` (Mijn eigen kopieën, soort instelling). Test:
  `python tests/test_fh6_tirefx.py`.
- **Snelstart** (`plugins/fh6_quickstart.py`, `ui/fh6-quickstart.html`): intro-video's (`T10_MS_Combined`,
  logo/legal/…) vervangen door een leeg Bink 2-filmpje (eenmalig gemaakt met RAD Video Tools en geüpload) of de
  kortste video uit de game; leest de Bink-kop voor de lengte. Installeren via fh6_branding; Mijn eigen kopieën kent
  daarvoor de soort `video`. Test: `python tests/test_fh6_quickstart.py`.
- **HUD- en knop-iconen** (`plugins/fh6_hud.py`, `ui/fh6-hud.html`): knop- en HUD-texturen in de UI-zips herkennen
  aan hun naam, Xbox-knoppen vervangen door zelf getekende PlayStation-stijl iconen (icoon geraden uit de naam,
  per texture te wijzigen) en HUD/tellers kleuren (tint, verzadiging, helderheid, dekking). Klaarzetten/installeren
  via FH6 Textures/Logo's (HiRes mee, back-up, soort texture). Test: `python tests/test_fh6_hud.py`.
- **Weergod** (`plugins/fh6_weergod.py`, `fh6_weergod_build.py`, `fh6_ppr.py`, `ui/fh6-weergod.html`): FH6-weer
  aanpassen via `mediapc/Weather/WeatherManager.ppr` (binair, niet versleuteld; lezer/schrijver in `fh6_ppr.py`) en
  `StormEffects.xml`: zichtbare bliksemschichten, onweer/regen/wind, weertype-kansen per seizoen en speciale stormen
  (experiment) met effecten uit `media/PopcornFX.zip`. Presets met eigen waarden, basis + back-up in
  `ModLab-backups/weergod/`, weigert als de game draait. Ook "weer-mod uit een zip" (ongewijzigd, met back-up).
  Test: `python tests/test_fh6_weergod.py` (optioneel `FH6_WEATHERMANAGER=<pad>` voor het echte bestand).
- **Lucht & tijd** (`plugins/fh6_lucht.py`, `fh6_lucht_build.py`, `ui/fh6-lucht.html`, experiment): bewerkt
  `TimeOfDay/TimeOfDay_Brio.ppr` (lucht, mist, zon, maan, wolken over de dag; via `fh6_ppr`). Presets (helder,
  donkere nachten, gouden uur, somber, fotomodus), schuifjes die velden op naam aanpassen (het voorbeeld telt per schuif
  hoeveel velden hij raakt) en eigen regels (patroon op type/blok/veld, mul/add/set/tint, optioneel een uurvenster) met
  een inhoudsopgave van het bestand. Zelfde basis/back-up-aanpak als Weergod (`ModLab-backups/lucht/`), eigen kopie in
  `mediapc/TimeOfDay/`, in Mijn eigen kopieën als soort `sky`. Of de game een .ppr uit mediapc laadt, is nog niet
  in-game bevestigd. Test: `python tests/test_fh6_lucht.py` (met `FH6_TIMEOFDAY=<pad>` ook het echte bestand).
- **FH6 Modbeheer & gezondheidscheck** (`plugins/fh6_mods.py`, `ui/fh6-mods.html`): alleen-lezen controle van
  `mediapc/` en `zipmanifest.user.xml` op de achtergrond (kapotte XML/.ppr, zipmanifest-regels die niet kloppen met
  de zip, zips zonder regel, regels naar ontbrekende zips, lege bestanden, `.modlab-part`, restanten, mappen die niet in
  `media/` bestaan, conflicten tussen mods). Herstel alleen voor zipmanifest, met voorbeeld en back-up
  (`ModLab-backups/modbeheer/_manifest/`). Community-mods (zip) **ongewijzigd** installeren in `mediapc/` met back-up van
  wat er stond, nieuwe zips krijgen een zipmanifest-regel; aan/uit/verwijderen, conflicten vragen bevestiging (laatste
  wint) en bij uitzetten gaat de back-up naar de mod die nu wint. Nooit in `media/`, nooit .exe/.dll/scripts. Mod-zips en
  register in `data/mods/`; in Mijn eigen kopieën als soort `mod`. Test: `python tests/test_fh6_mods.py`.
- **FH6 Telemetrie 2.0** (`plugins/fh6_telemetry2.py`, `ui/fh6-telemetry.html`, `ui/fh6-dash.html`): bouwt op de
  Data Out-ontvanger van FH6 Handling (luistert via `C.telemetry.listeners`). Telefoon-dashboard (toeren met
  schakellicht, versnelling, snelheid, pedalen, G-krachten, banden, ronde en delta), ritten met de gereden lijn
  (`data/telemetry2/sessions/`, CSV-export), rondes uit de race zelf of over een eigen start/finish-lijn in de vrije
  wereld, delta t.o.v. je beste ronde (zelfde auto en lijn) op dezelfde afstand, en de lijn op de kaarttegels van FH6
  Kaart na een ijking met 2-3 punten. Raakt geen gamebestanden. Test: `python tests/test_fh6_telemetry2.py`.
- **FH6 Menu** *(experimenteel, alleen offline)* (`plugins/fh6_menu.py`, `ui/fh6-menu.html`, add-on in
  `addons/fh6-menu/`, gebouwd in CI naar `vendor/fh6-menu/modlab_fh6_menu.addon64`): eigen modmenu in FH6 als
  ReShade-add-on (F2; ReShade met add-on-ondersteuning nodig). Tabbladen Live (Data Out via
  `/api/tele/live?raw=1`), Zoeker (vindt positie, RPM en snelheid in het geheugen door met de telemetrie te
  vergelijken, test de positie en zoekt een pointerketen vanaf `forzahorizon6.exe`; plus een eigen float/int-zoekopdracht),
  Teleport en Waarden (lezen, schrijven, bevriezen). Installeren vraagt een bevestigde banwaarschuwing; het menu kan
  uit (`.off`) voor online spelen. Schrijft alleen zijn eigen bestanden naast ReShade; de gevonden ketens
  (`modlab-fh6-menu-found.txt`, per gameversie) bewaart ModLab ook in `data/fh6menu/`. Bewust niet: credits, wheelspins,
  auto's/garage en niets dat anti-cheat omzeilt. Tests: `python tests/test_fh6_menu.py`, `addons/fh6-menu/test.sh`.
- **GTA Satellietkaart** (`plugins/gta_satmap.py`, opname in `addons/gta-menu`): F2 › *Satellietkaart opnemen* laat een
  camera recht naar beneden over een raster vliegen (uit de `satmap`-regel in `modlab-gta-menu.txt`, `SATMAP` in
  `plugins/gta_menu.py`) en bewaart per vak een uitgesneden screenshot in `Gameface/Binaries/Win64/modlab-satmap/`. De
  kaartpagina haalt ze op, meet de stap uit de overlap (fasecorrelatie, mediaan van alle buurparen) en zet het midden
  van elke tegel aan elkaar tot `data/gta/satmap/<game>/satmap.jpg`. Test: `python tests/test_gta_satmap.py`,
  `addons/gta-menu/test.sh`.
- **Satellietkaarten van ModLab** (`plugins/gta_ownmap.py`, beelden in `assets/gta-maps/`): GTA Kaart ›
  *Satellietkaart van ModLab* installeert een kant-en-klare satellietkaart voor GTA III, Vice City of San Andreas als
  `970-ModLab-Map_P.pak`. De pak wordt op de server gemaakt uit het beeld en de eigen radarbestanden van de game: het
  zeevlak en één landmodel krijgen het beeld (radar en pauzemenu), de andere landmodellen worden leeg. Er wordt geen
  kaart-pak van iemand anders gebruikt. Test: `python tests/test_gta_ownmap.py`. *Scherpe kaart (AI)* maakt met de
  AI-worker een veel scherpere versie: het beeld wordt in blokken van 896 px opgeschaald (model
  `4x-PBRify_UpscalerV4.pth` als de worker het heeft; hervatbaar, wacht als de worker weg is) en in 3 x 3 vlakken van
  8192 px gesneden (San Andreas 4 x 4) in `data/gta/map/sharp/<game>/`. Elk vlak komt op een eigen landmodel met een
  eigen texture die aan de randen stopt; installeren gebruikt ze, tenzij *scherpe kaart gebruiken* uit staat. Vlakken
  in `assets/gta-maps/<game>/<rij>_<kolom>.jpg` worden gebruikt als ModLab er zelf geen maakte. API:
  `GET/POST/DELETE /api/gta/map/{game}/own/sharp`, `POST .../own/sharp/stop`, `POST .../own/install` met `sharp`. *Kant-en-klaar downloaden* haalt de geteste
  vlakken uit de release `gta-sharp-maps-1` (vaste sha256; `POST .../own/sharp/download` zonder `url`). Vlakken kunnen
  ook uit een zip komen:
  uploaden (`POST .../own/sharp/import`), een downloadlink naar eigen opslag (`POST .../own/sharp/download`, alleen
  publieke adressen) of de export van een andere ModLab (`GET .../own/sharp/export`).
- **Oodle** (`plugins/oodle.py`): de basis-paks van GTA Trilogy DE zijn met Oodle gecomprimeerd. `plugins/ue4pak.py`
  pakt die bestanden uit met de officiële Oodle-bibliotheek, die ModLab niet mag meeleveren: bij het eerste gebruik
  downloadt ModLab `liboo2corelinux64.so.9` (Oodle 2.9.10, arm64: `liboo2corelinuxarm64.so.9`) van de OodleUE-spiegel
  op GitHub, controleert de sha256 en bewaart hem in `/data/tools/oodle`. Zonder internet: zet het bestand daar zelf of
  wijs het aan met `MODLAB_OODLE_LIB`; `MODLAB_OODLE_DOWNLOAD=0` zet het downloaden uit. GTA Handling leest
  `handling.cfg` hiermee automatisch in (ook opnieuw na een game-update); met de hand uploaden blijft als reserve.
  GTA Geluid gebruikt hem voor geluiden die met Oodle in de pak staan; zonder bibliotheek tonen die als *Oodle
  (bibliotheek niet beschikbaar)*.
- **GTA Bank uit opname** (`plugins/gta_bankrec.py`): vult elk sample van een motorbank van de GTA Trilogy (bv.
  `GENRL/PORSCHE_P`, desgewenst ook `_D`) uit één opname van een echte auto. Het toerental wordt gevolgd met
  `audiocore.rpmtrack` (stationair, gas erop, gas los), elk stuk wordt in motorcycli gedeeld en `gta_bankfit` bouwt
  de samples op de toonhoogtes van de originelen; GTA Geluid codeert ze. *Automatisch maken* gebruikt de zoek- en
  scoreregels van de automatische audiomod van FH6 (YouTube, origineel, juiste model) en heeft geen bestand nodig.
  Vervangingen komen pas in de game na *Installeren* in GTA Geluid. Uploads blijven één dag in `/data/gta/bankrec`.
  *Klank bijsturen* filtert elk gemaakt sample voor het bewaard wordt: een bas-plank onder 220 Hz (*meer bas*), een
  demping van spectrale pieken die meer dan 6 dB boven de andere harmonischen binnen ±35 % uitsteken (*zoemtonen
  dempen*; circulair voor loops) en extra versterking voor de samples van stationair en gas los.
  *Plofjes en knetters* zet korte stootjes gefilterde ruis met een lage plof op de samples van gas los
  (`gta_bankfit.crackle`), bovenop het motorvolume. De GTA V-automod gebruikt dezelfde stappen voor een bank uit een
  `.awc`, plus het gewicht van de *motorlaag* naast de uitlaatlaag (`engine_mix`, 0–1).
  In San Andreas bepaalt het nummer van een sample waarvoor het dient (`gta_bankfit.sa_role`): in `_P` is `S_000`
  gas erop, `S_001` de hoogste versnelling en `S_002` gas los; in `_D` is `S_000` toeren maken en `S_001` stationair,
  ook voor de auto die je rijdt. Gas erop klimt dus tot het sample eindigt (daar schakelt de game), `X_Start` draait
  op het toerental van `X_Loop`, gas los gebruikt altijd de gas-los-opname. Elk
  motorsample krijgt het volume van het origineel zoals het oor het weegt (A-weging, `gta_audio.level_engine`).
- **GTA Eigen geluid per auto** (`plugins/gta_audioslots.py`, `addons/gta-audio`): San Andreas koppelt elk
  voertuigmodel aan een motorbank voor de speler (`_P`) en een voor andere auto's (`_D`) in een tabel in het geheugen
  van de game, waardoor veel auto's één bank delen (de Admiral deelt `GENRL/MERC_P` met de Sentinel, de taxi en de
  politie). ModLab kan een auto een van de negen motorbanken geven die in de game zitten maar door geen voertuig
  gebruikt worden (`COUPE`, `DODGE`, `FORD_T`, `HONDA`, `MONSTER`, `PADDY`, `SALOON`, `SPORT`, `ATV`); dat slot vul je
  daarna zoals elke bank. *Slots installeren* zet `modlab_gta_audio.dll`, het CLEO Redux-script
  `modlab-gta-audio[mem][dll].js` en de lijst `modlab-gta-audio.txt` in `Gameface/Binaries/Win64/CLEO` (met back-up).
  Bij het starten wijst het script die modellen naar hun slot, alleen als de tabel nog de verwachte originele banken
  heeft. Het exe-bestand verandert nooit. Tabelgegevens (uit gta-reversed, indeling gecontroleerd op de Definitive
  Edition) staan in `plugins/gta_audio_sa_banks.json`. Experimenteel.
- **GTA Geluidsmotor** (`plugins/gta_engine.py`, `ui/gta-engine.html`, `addons/gta-engine`, `plugins/gta_engine_pack.py`):
  vervangt het motorgeluid van een auto in San Andreas zelf, niet de samples ervan.
  - *Alle auto's in één keer* vraagt één klik. `plugins/gta_engine_library.json` heeft recepten voor 154 auto's, motoren,
    vrachtwagens en bussen: welke van 57 vrije opnames op Freesound (CC0 of CC BY) samen elk van de 41 geluiden vormen, waar elke
    motorcyclus begint, en per auto het toerental, de versnellingen, toonhoogte en het niveau. In de repository zit daar geen
    geluid van. ModLab haalt de voorbeelden op (70 MB, zonder account), knipt de geluiden (`plugins/gta_engine_library.py`),
    bewaart die in `data/gta/engine/voices` en wist de downloads. Is een opname niet bereikbaar, dan worden de andere geluiden
    toch gemaakt en haalt een nieuwe klik enkel op wat ontbreekt. De versnellingen volgen de topsnelheid van elke auto in je
    eigen game. Zonder vinkje houdt een auto het geluid van de game; een geluid dat je zelf maakte, gaat altijd voor. De pagina
    toont makers en licenties: vermeld die als je de gemaakte pakketten deelt.
  De stappen voor een eigen geluid:
  1. *Geluid maken*: kies een auto van de game en geef de naam van de echte auto. ModLab zoekt op YouTube met dezelfde
     regels als *Bank uit opname*, of gebruikt een opname die je uploadt. Het haalt zes video's van 20 seconden of langer op, en hoogstens tien zolang
     er een stuk of genoeg stationair ontbreekt (eerst video's met stationair of een koude start in de titel), knipt elk stuk optrekken, gas los en stationair daarin in motorcycli en meet die
     (`plugins/gta_engine_pick.py`): hoe goed opeenvolgende cycli op elkaar lijken, sprongen in niveau, bereik, clipping en
     of het toerental bij de vuurlijn past. De rustigste en langste stukken winnen: één lange trek, een tweede trek uit een
     andere opname als motorlaag, een stuk gas los en meerdere stukjes van hetzelfde stationair, liefst van een warme motor en met genoeg cycli om geen herhaling te horen. Generaties met een andere
     motor worden niet gemengd als de titels ze onderscheiden. Het logboek noemt de gekozen stukken. Reken op enkele
     minuten. Is er geen stuk met gas los, dan komt er een doffe kopie van gas erop voor in de plaats.
  2. *Luisteren en bijstellen*: een voorbeeld van een korte rit in de browser, en per auto stationair en maximaal
     toerental, topsnelheid, versnellingen, volume en plofjes. Pakketten staan in `data/gta/engine`; wat alleen in de game
     staat, wordt overgenomen.
  3. *In de game zetten*: toont welke auto's het motorgeluid van de game verliezen, maakt een back-up en schrijft de DLL,
     het script, de pakketten, de lijst met auto's en `980-ModLab-EngineSilence_P.pak`, dat één motorbank die geen voertuig
     gebruikt stil maakt en voor elke auto de twee geluiden van slippende banden op asfalt vervangt
     (`GENRL/VEHICLE_GEN/S_024` en `S_025`), tenzij je die zelf al verving. *Uitzetten* en F10 laten die twee staan. Mislukt het schrijven halverwege, dan wordt alles teruggezet. *Uitzetten* hernoemt het script
     naar `.off`; *Alles terugzetten* haalt na een back-up alle bestanden weg en bewaart de geluiden in ModLab. Heeft CLEO
     Redux nodig (`GTA Menu` installeert het).
  API: `GET /api/gta/engine/sa`, `POST .../make`, `GET .../job`, `POST .../job/cancel`, `GET .../demo.wav?model=`,
  `POST .../settings`, `.../remove`, `.../install` (`dry_run`), `.../toggle`, `.../restore`, `.../library/make`,
  `.../library/set` (`on`, of `model` en `use`), `GET .../library/credits`. Tests:
  `python tests/test_gta_engine_page.py`, `python tests/test_ui_gta_engine.py`. Onderdelen van de add-on:
  - `engine_core.h`, gewone C++17 zonder aanroepen naar Windows of de game. Leest een pakket (`.mle`: instellingen van
    motor en versnellingsbak, daarna lagen met 16-bits opnames en van elke motorcyclus de plaats, lengte en het
    toerental), berekent toerental, versnelling en belasting, en mengt de lagen in fase. Een game die zelf een toerental
    geeft, kan dat doorgeven.
  - `modlab_gta_engine.cpp`, de DLL: speelt het geluid af via WASAPI in een eigen thread, leest het toetsenbord en dooft
    uit als het script een derde seconde niets meldt of de game niet vooraan staat. In het pauzemenu, in tussenfilmpjes en
    bij een zwart scherm is hij stil. Waarden lopen vloeiend tussen twee beelden, dus 20 beelden per seconde geeft geen
    stapjes. Pakketten heten `modlab-engine\<model>.mle`; een regel in `modlab-engine-cars.txt` geeft een auto een gedeeld
    geluid met eigen instellingen. Een auto waarvan het pakket niet leesbaar is, houdt het geluid van de game.
    Zolang de geluidsuitvoer werkt, wijst hij de auto's in `modlab-engine-mute.txt` naar een stille motorbank, in
    dezelfde tabel in het geheugen als *GTA Eigen geluid per auto*. Werkt de uitvoer niet of drukt de speler op F10, dan
    komen de oude banken terug voor auto's die daarna verschijnen. Na drie starts op rij die in een crash eindigden, wacht het
    geluid, zegt dat op het scherm, en zet F10 het aan. Met `on=0` in `modlab-engine.ini` blijft het uit. Logbestand: `modlab-gta-engine.log`. Gas en rem komen uit de game,
    het toetsenbord (W, S en de pijltjes, op hun plaats, dus ook Z op AZERTY) en de triggers van de controller (XInput). Ziet geen daarvan gas terwijl de auto blijft versnellen,
    dan leidt de geluidsmotor het gas af uit de snelheid.
  - *Plofjes van sportauto's*: 25 sportauto's hebben echte plofjes uit de uitlaat: een of twee bij elke schakeling op vol gas,
    en een uitstervende reeks na gas los op hoge toeren. `vendor/gta-engine/pops.pcm` bevat er 32, geknipt uit
    [geluid 457733](https://freesound.org/people/Jonas_Jocys/sounds/457733/) van Jonas_Jocys (CC BY 4.0, bewerkt), en zit in
    de DLL. `cleo/modlab-gta-flames.js` toont bij een harde plof een korte vlam aan de uitlaat: het mondingsvuur van de game,
    zonder brand of schade. Beide kunnen uit op de pagina (`pops=0` en `flames=0` in `modlab-engine.ini`).
  - `tyres.h`, ook gewone C++17: de banden van de auto waarin de speler rijdt, met of zonder eigen motorgeluid. De slip
    volgt uit hoe hard de auto snelheid verliest (9 tot 18 m/s²) hoe snel hij zijwaarts beweegt en hoe hard hij
    wegrijdt; het niveau volgt de slip, de toonhoogte de snelheid, en een lange slip wordt voller. De ondergrond is niet bekend, dus slippen op gras klinkt ook naar rubber. De opname
    is `vendor/gta-engine/tyres.pcm`, 8 s uit [geluid 71739](https://freesound.org/people/audible-edge/sounds/71739/)
    van Freesound (CC0), en zit in de DLL. `tyres=` in `modlab-engine.ini` regelt het volume (0 tot 200); opnieuw
    installeren zet het terug op 100.
  - `cleo/modlab-gta-engine.js`, het CLEO Redux-script: geeft elk beeld snelheid, zijwaartse snelheid, model, gas, rem, schade, camera en "in
    de lucht" door. Het zoekt ook de 24 dichtstbijzijnde rijdende auto's met een
    geluid binnen 90 m, uit de lijst met voertuigen in het geheugen (beide bouwen van versie 1.0.112) of door te zoeken; de DLL speelt die met afstand, dopplereffect en het volume `traffic` uit `modlab-engine.ini`. Het
    leest alleen. Opdrachten die de gameversie niet kent, slaat het over.
  `test/render.cpp` maakt van een rit (`.csv`) geluid op een pc zonder de game. `tests/test_gta_engine.py` test
  pakketten, geluidsmotor en script met gemaakte opnames. In de repository staan geen opnames uit games of video's;
  de enige opnames zijn de banden (CC0) en de plofjes (CC BY 4.0).
- **GTA Weer** (`plugins/gta_weather.py`, `ui/gta-weather.html`, `addons/gta-weather`): vervangt het weer van GTA III,
  Vice City en San Andreas door ons eigen weer. De pagina zet de ReShade-add-on `modlab_gta_weather.addon64` na een
  back-up naast `dxgi.dll`, zet hem uit en aan (`.off` achter de naam) en haalt hem weg. Geen enkel bestand van de game
  verandert. Nodig: ReShade en CLEO Redux (`GTA Menu` installeert het). De gewone ReShade slaat add-ons in de map over, dus het script
  `CLEO/modlab-gta-weather[mem][dll].js` laadt deze.
  - *Kleuren*: `tools/sky_table.py` berekent daglicht dat verstrooid wordt in een heldere, heiige, mistige, bewolkte of
    stoffige atmosfeer (lucht, deeltjes en ozon, met meervoudige verstrooiing) voor elk half uur, en schrijft
    `sky_table.h`. De add-on schrijft die kleuren over de kleuren die de game net berekend heeft voor lucht, mist, zon,
    wolken en omgevingslicht, met de helderheid die de game op dat moment heeft, bij zon iets lager. Het
    logboek `modlab-weather.log` geeft beide per uur van de game. Bij ander weer verloopt alles geleidelijk.
  - *Classic Lighting* heeft een eigen groen hemellicht en oranje zon. De add-on zet het daarom uit zolang ons weer aan
    staat, met de functie van het optiemenu. De instelling van de speler verandert niet en geldt weer na F9.
  - *Lucht*: in de levels van de game zit de natuurkundige lucht van Unreal Engine, achter een koepel met twee geschilderde
    kleuren. Overdag verbergt de add-on die koepel en krijgt de lucht de waarden van de aarde. Zon, lucht, wolken en verte
    krijgen hun kleur dan samen, van de hoogte van de zon. De lamp van de game zakt nooit onder 30 graden. Daarom geeft de
    add-on de lucht de echte hoogte van de zon: bij zonsopgang en zonsondergang verlicht een lage zon de lucht en de wolken,
    en de schaduwen blijven die van de game. 's Nachts is de koepel terug, voor de sterren en de maan. *Echte
    lucht* in het venster zet dit uit, *Helderheid van de lucht* regelt hoe licht ze is.
  - *Wolken*: de game tekent echte 3D-wolken. De schuifjes *Grootte*, *Hoogte* en *Rafels van de wolken* veranderen hun
    vorm (1 = zoals de game), in de laag en het materiaal van de wolken; een materiaal dat de add-on niet kent, blijft zoals
    het is. Ze worden getekend op een kwart van de resolutie. Het schuifje *Scherpte van de wolken* zet de
    engine-variabelen `r.VolumetricRenderTarget.Mode` en `r.VolumetricCloud.ViewRaySampleMaxCount` voor scherpere randen.
    Dat kost wat beelden per seconde; 0 laat ze aan de game. De lamp van de zon verlicht ook de wolken. Daarom is ze bij
    zonsondergang goud en niet diep oranje, en kleurt roze schemering de lucht niet meer paars.
  - *Volgorde*: op elk heel uur kiest de add-on het volgende weertype, per streek en uur van de dag. Vice City
    krijgt het klimaat en licht van Miami, GTA III dat van New York; GTA III heeft geen mist, omdat de game er zelf bewolking
    van maakt. Weer dat een missie,
    een cheat of het F2-menu vasthoudt, blijft staan. Regen en bliksem zijn die van de game.
  - *ReShade*: `AdaptiveFog.fx` volgt de nevel en `PD80_01B_RT_Correct_Color.fx` haalt geen kleurzweem meer weg, alleen
    tijdens het spelen. Met het ReShade-venster open staan de waarden van de preset er weer, dus ze worden er nooit in
    bewaard.
  - *In de game*: F9 zet het uit en aan, Shift+F9 laat ReShade een foto met en een foto zonder ons weer bewaren vanaf dezelfde plek, en een korte tekst op het scherm zegt welk weer je ziet; *Home > Add-ons > ModLab weather* heeft de schuifjes. Instellingen:
    `modlab-weather.ini`, logboek: `modlab-weather.log`, allebei naast de add-on. Functies van de game worden gezocht op
    bytepatroon; ontbreekt er een of is hij niet uniek, dan doet de add-on niets en meldt dat.
  - *Na een crash*: stopt de game binnen een minuut na het laden, dan slaat de volgende start de add-on één keer over.
  API: `GET /api/gta/weather/{gta3|vc|sa}`, `POST .../install` (`dry_run`, `lang`), `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_weather.py`, `python tests/test_ui_gta_weather.py`, `addons/gta-weather/test.sh [LibertyCity.exe ViceCity.exe SanAndreas.exe]`.
  Bytepatronen en de indeling van de kleuren komen uit [SkyGfxDE](https://github.com/RAZORRZR0/SkyGfxDE) (MIT).
- **GTA Licht** (`plugins/gta_light.py`, `ui/gta-light.html`): wordt niet meer aangeboden, omdat het beeld ervan kon flikkeren.
  De pagina haalt enkel nog de add-on van ModLab 1.26.0 uit San Andreas, na een back-up. De GTA-pagina toont de kaart alleen
  zolang de add-on nog in de game staat. API: `GET /api/gta/light/sa`, `POST .../restore`. Tests:
  `python tests/test_gta_light.py`, `python tests/test_ui_gta_light.py`.
- **GTA Reliëf en glans** (`plugins/gta_relief.py`, `plugins/gta_relief_maps.py`, `ui/gta-relief.html`): maakt normal maps
  (`_N`) en ruwheid (groen van `_P`) voor wegen en gebouwen van San Andreas uit de kleurtextures (`_BC`), en voegt de
  parameters `Normal` en `PackedTexture` toe aan materialen die ze niet hebben. Werkbestanden staan in `gta/relief` in de
  datamap, het resultaat is `964-ModLab-Relief_P.pak` in `~mods`. API: `GET /api/gta/relief/sa`, `.../job`,
  `.../preview.jpg` (`relief`, `shine`, `after`), `POST .../make` (`relief`, `shine`: 0 tot 2), `.../stop`, `.../install`
  (`dry_run`), `.../toggle`, `.../restore`, `.../clear`. Tests: `python tests/test_gta_relief.py`,
  `python tests/test_ui_gta_relief.py`.
- **Stuur voor San Andreas** (experimenteel; `plugins/gta_wheel.py`, `ui/gta-wheel.html`, `addons/gta-wheel`): rijd met een echt
  stuur en pedalen. *ModLab Stuur* draait op de pc waar het stuur in zit: de game-pc, of de pc waarop je de game streamt. Het is één
  programma zonder installatie, voor Windows (een venster, DirectInput) en Linux (een terminal, evdev).
  - *Instellen*: je draait aan het stuur en drukt gas, rem en handrem in; het programma zoekt welke as wat is, ook met pedalen op een
    eigen stekker, omgekeerde pedalen of twee pedalen op één as. Een Moza werkt zonder instellen.
  - *Netwerk*: kleine UDP-pakketjes op poort 47790, 250 per seconde tijdens het rijden (`protocol.h`). Het rijmodel
    (`addons/gta-mods/handling`) luistert alleen als `CLEO/modlab-wheel.ini` `from = <adres>` bevat, en alleen naar dat adres.
    Met twee pc's heeft elke kant het adres van de andere nodig. Na 0,25 s zonder pakketjes rijdt het toetsenbord.
  - *Stuur of toetsenbord*: wat het laatst gebruikt is. Een stuur dat alleen maar ligt, stuurt niets door.
  - *Alle andere spellen* (`pad.h`): het programma maakt een virtuele Xbox 360-controller: de linkerstick stuurt traploos, de
    triggers zijn gas en rem, A is de handrem, B en X schakelen. Linux gebruikt uinput, Windows de driver ViGEmBus, die de gebruiker
    installeert. Moonlight geeft de controller door, dus op de pc met het spel komt niets bij. San Andreas krijgt intussen niets. Een
    stuur dat 10 s met rust gelaten wordt, telt als een stick in rust. Een schuif slaat de dode zone van een spel over. Geen force
    feedback. Getest met nagebootste drivers, nog niet met de echte.
  - *Force feedback*: gebouwd, met een grens, een bewaker voor een velg die wordt rondgegooid, en duwen die na 0,1 s vanzelf
    stoppen. Ze zit op slot in de programma's die ModLab uitdeelt (`FORCE_FEEDBACK` in `version.h`) tot ze op echte sturen bewezen is.

  API: `GET /api/gta/wheel/sa`, `POST .../on` (`address`, leeg = de game-pc), `POST .../off`, `GET /api/gta/wheel/program/{windows|linux}`.
  Tests: `python tests/test_gta_wheel.py`, `python tests/test_ui_gta_wheel.py`, en `test.sh`, `test-linux.sh` en `test-wine.sh` in `addons/gta-wheel`.
- **Meer mods voor San Andreas** (experimenteel; `plugins/gta_mods.py`, `ui/gta-mods.html`, `addons/gta-mods`): vijfentwintig mods op één
  pagina, samen of apart te installeren, bij te werken, uit te zetten (`.off` achter de naam) en te verwijderen, altijd na een
  back-up. Geen enkel bestand van de game verandert. Bloed, rook, spatwater, vlam, waterrand, grond, spiegels, motorblokken, ogen en haar werken zonder CLEO Redux, de rest heeft het nodig; de bouwmodus, de vijf politiemods met sterren, boetes, gevangenis en jagers, Zaken en geld en de telefoon ook het modmenu (F2).
  - *Bouwmodus* (`modlab-gta-build.js`): muren, vloeren, trappen en daken op een raster, gemaakt van schuttingpanelen die de game al
    heeft. Aan te zetten in F2, waar je ook de toetsen kiest. In missies en voor het laden van een save wordt alles opgeruimd.
  - *Eigen rijmodel* (`modlab-gta-handling.js`, `modlab_gta_handling.dll`): rekent de auto of vrachtwagen van de speler uit in stappen
    van 2 ms, met banden, vering, motor en versnellingen naar zijn echte voorbeeld. Andere voertuigen en onverwachte toestanden gaan naar
    het model van de game. Het script maakt ook de cijfers van de game in het geheugen zwaarder, ook voor het verkeer; F2 schakelt beide.
    Zes schuifjes op de pagina (-5 tot 5) staan in `CLEO/modlab-gta-handling.ini`, dat de DLL leest als de game start.
  - *Strengere politie* (`modlab-gta-police.js`): snellere politie, meer eenheden en wegversperringen, 30% meer wapenschade en het leger
    na een halve minuut met zes sterren. Tijdens een missie gelden de cijfers van de game.
  - *Moeilijkheid van de politie* (`modlab-gta-wanted.js`): een balk onder de sterren, agenten op de kaart zolang de speler gezocht wordt, en
    drie standen voor hoe zwaar een misdaad telt en hoe lang verstoppen duurt. De game houdt de sterren bij; het script verschuift alleen de punten erachter.
  - *Flitsers en boetes* (`modlab-gta-cameras.js`, `modlab-gta-cameras.json`): `plugins/gta_roads.py` berekent de plekken uit het wegennet
    van de eigen game (`data/paths/NODES*.DAT`) en schrijft ze in het JSON-bestand: zeven kruispunten met verkeerslichten en tot zes rechte
    wegen per stad, en acht wegen erbuiten. Een boete betaal je in F2 binnen een speldag. Daarna is ze anderhalf keer zo duur en
    volgen een agent, een wielklem en een sleepwagen; de auto koop je terug bij het politiebureau.
    De foto naast de boete komt van een ReShade-add-on (`modlab_gta_flash.addon64`): de camera van de game staat enkele beelden lang aan de
    kant van de weg, terwijl het laatste beeld op het scherm blijft. Is daar geen plaats, dan is het wat de speler ziet; F2 zet het uit.
  - *Gevangenis* (`modlab-gta-prison.js`): wie met vier sterren of meer wordt opgepakt, gaat naar de cel van het politiebureau in die stad,
    in een filmpje van ongeveer tien seconden. Daarna wordt de borg (4.000 tot 15.000) betaald, of gaan er twaalf uur voorbij bij te weinig geld.
  - *Corrupte agent* (`modlab-gta-officer.js`): laat de boetes van de flitsers verdwijnen voor een maandelijks bedrag, vraagt steeds meer en kan
    de speler verraden. *Premiejagers* (`modlab-gta-hunters.js`): komen vaker naarmate de speler meer geld en sterren heeft of had.
    Deze vijf doen niets in missies, zetten niets in een save en bewaren hun getallen in `modlab-gta-keep.ini` naast het modmenu.
  - *Zaken en geld* (`modlab-gta-business.js`): labs, overvallen, smokkel en een race, elk met een eigen schakelaar in F2 > Geld, waar je ook
    de plekken op de kaart zet. Alles begint op een cirkel op de grond: ga erin staan voor het aanbod, blijf vier seconden om het aan te
    nemen, en stap eraf en erop voor het volgende. Een lab maakt van voorraad 20 dozen in 16 minuten, de kwekerij in 32. Je verkoopt ze met
    een busje aan drie kopers, voor meer geld in een andere stad, en een bende kan een vol lab aanvallen. Een overval kost een inleg (10.000 of
    100.000) en levert vijf keer zoveel op; de inleg komt terug als er een missie begint voor de eerste wagen open is. De prijzen wisselen
    elke speldag. Wat de speler bezit staat in `modlab-gta-keep.ini`, niet in de save.
  - *Mobiele telefoon* (`modlab-gta-phone.js`, `modlab_gta_phone.addon64`): P haalt hem tevoorschijn. De ReShade-add-on tekent de telefoon,
    maakt de piepjes en hoort de toetsen; het script doet alles in de game. *Call*: twee vrienden komen van buiten beeld, lopen mee, stappen in,
    schieten terug op wie CJ of hen raakt, en zijn weg voor een missie begint of de game kan opslaan. *Police* en *Supplies* tonen wat de
    flitsers, de agent en de labs in het modmenu bewaren, en geven dezelfde opdrachten als F2; voorraad kost evenveel als in de cirkel. *Weapons* zijn duurder
    dan in de winkel. Het beeld (`assets/gta-mods/phone.png`, getekend door `addons/gta-mods/phone/picture.py`) gaat mee als `CLEO/modlab-gta-phone.rgba`.
  - *Vechtstijlen* (`modlab-gta-fight.js`): K kiest boksen, kickboksen, karate, taekwondo of MMA, in combinaties van bewegingen die de
    game heeft. De eigen stijl blijft in de save bewaard en komt binnen terug; sla dus op in een huis voor je de mod verwijdert.
  - *Barsten in muren* (`modlab-gta-impact.js`, `modlab_gta_impact.dll`, `956-ModLab-Impact_P.pak`): een barst, stof en vonken waar een
    voertuig een muur raakt. In `CLEO/modlab-gta-impact.ini` staat hoeveel, hoe lang en vanaf welke snelheid.
  - *Droog onder bruggen* (`modlab-gta-shelter.js`, `modlab_gta_shelter.dll`): het script zoekt een dak boven en rond de camera, de DLL
    vertelt de regen van de game waar het ophoudt.
  - *Nieuw bloed* (`993-ModLab-Blood_P.pak`): donkerdere plassen en voetafdrukken. *Schoon scherm* (`modlab-gta-hud.js`): Shift+H verbergt de HUD.
  - *Vollere bandenrook*, *Korter spatwater* en *Zichtbaar mondingsvuur* (`983-ModLab-TireSmoke_P.pak`, `-WheelSpray_P`, `-MuzzleFlash_P`):
    het effect uit de eigen game van de gebruiker met enkele andere getallen (hoeveel deeltjes, hoe lang, hoe groot). Een ander effect dan verwacht wordt geweigerd.
  - *Zachte waterrand* en *Gras en zand zonder herhaling* (`985-ModLab-Shore_P.pak`, `985-ModLab-Ground_P.pak`; `plugins/gta_scenery.py`):
    extra instructies in de pixelshaders van het water en van zes grondmaterialen. De instructies zijn van ModLab zelf en staan als tekst in de
    plugin; `ue4shader.Program` zet ze erin. `gta_scenery_shaders.json` zegt per hash waar ze in elke shader komen en welke registers wat
    bevatten. Een shader die niet in de lijst staat, betekent een andere gameversie: dan wordt er niets geschreven. De waterrand gaat voor op het water van
    `984-ModLab-Nature_P.pak`.
  - *Scherpe autospiegels* (`951-ModLab-Mirrors_P.pak`): beelden van 1024 in plaats van 512 pixels, zicht tot 100 m in plaats van 50 m, en glas dat het beeld
    zonder tint toont. Het live beeld vraagt de hoogste stand van Car Reflections in de game.
  - *Spiegelkappen in de lakkleur* (`790-ModLab-MirrorHousings_P.pak`; `plugins/gta_mirrors.py`): de driehoeken rond het glas van een buitenspiegel gaan naar
    een deel met de lak van de auto. De vorm blijft, en de lijst van beschadigde delen gaat mee. Vervangen auto's (`800-ModLab-Car-*`) gaan voor.
  - *Mooiere motorblokken* (`972-ModLab-Engines_P.pak`): de motor in het onderdelenbeeld dat de meeste auto's delen, wordt metaal met reliëf. De rest van
    dat beeld wordt letterlijk overgenomen. ModLab begint van het beeld in de hoogste pak in `~mods`, dus zet een HD-pakket voor voertuigen er eerst in.
  - *Natuurlijke ogen* (`971-ModLab-Eyes_P.pak`; `plugins/gta_looks.py`): de gedeelde oogmaterialen van CJ, mensen op straat en de meeste personages krijgen
    een nieuw beeld en bijna geen glans. De iris houdt haar kleur en krijgt een echte maat (1,06 cm); hoe groot de oogbol is, is per materiaal gemeten.
  - *Haar met losse haren* (`971-ModLab-Hair_P.pak`): bepaalt de richting van het haar uit de kleur en de normal map van de game, en tekent
    er haren langs in dezelfde kleuren (2048 pixels, reliëf 1024). Waar geen duidelijke richting is, zoals bij kort kroeshaar, een band of huid, blijft het
    beeld. Gebruikt tot vier processorkernen, ongeveer 0,5 GB geheugen per kern en 2 GB vrije ruimte in de datamap, loopt op de achtergrond door en schrijft
    pas op het einde in de game. `GET .../job` zegt hoe ver het is.
  - *Paks*: ter plaatse gemaakt van materialen en textures van de eigen game van de gebruiker en de beelden in `assets/gta-mods`, die
    `addons/gta-mods/pictures.py` berekent. ModLab bevat geen bestanden van de game.
  - *Veiligheid*: scripts en DLL's kijken eerst naar de versie van de game en doen niets bij een andere.
  API: `GET /api/gta/mods/sa`, `POST .../install` (`ids`, `dry_run`), `.../toggle` (`ids`, `enabled`), `.../settings` (`id`,
  `values`), `.../remove` (`ids`). Tests: `python tests/test_gta_mods.py`, `python tests/test_gta_looks.py`, `python tests/test_gta_scenery.py`, `python tests/test_gta_roads.py`, `python tests/test_ui_gta_mods.py`, `addons/gta-mods/test.sh`.
- **GTA Natte straten** (`plugins/gta_wet.py`, `ui/gta-wet.html`, `addons/gta-wet`): laat straten in San Andreas spiegelen als
  het regent. De pagina zet de ReShade-add-on `modlab_gta_wet.addon64` na een back-up in de game, kiest de stand, zet hem uit
  en aan en haalt hem weg. Nodig: ReShade en CLEO Redux, zoals bij het weer. Geen enkel bestand van de game verandert.
  - De game heeft één decal over de hele kaart (`BP_WetRoads`) en toont die bij regen, alleen met *Visuals* op de derde of
    vierde stand. De add-on haakt in op de functie die hem bijwerkt en verandert de ruwheid, het metaal, de specular en de
    laagste dekking van het materiaal. Hoe nat de straten zijn en hoe snel ze drogen, blijft aan de game.
  - *In de game*: F7 wisselt de stand, Shift+F7 bewaart van elke stand een screenshot vanaf dezelfde plek, en *Home > Add-ons >
    ModLab wet roads* heeft een schuifje voor de sterkte. Instellingen: `modlab-wet.ini`, logboek: `modlab-wet.log`.
  - De functie wordt gevonden op bytepatroon en het materiaal aan zijn getallen. Klopt er iets niet, dan verandert er niets. Na
    een crash vlak na het laden slaat de volgende start de add-on één keer over.
  API: `GET /api/gta/wet/sa`, `POST .../install` (`dry_run`, `mode`, `lang`), `.../mode`, `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_wet.py`, `python tests/test_ui_gta_wet.py`, `addons/gta-wet/test.sh [SanAndreas.exe]`.
- **GTA Nacht** (`plugins/gta_night.py`, `ui/gta-night.html`, `addons/gta-night`): een bredere gloed rond lampen, neon en
  koplampen in San Andreas bij nacht, met lichtbundels als keuze. De pagina zet de ReShade-add-on `modlab_gta_night.addon64` na
  een back-up in de game, kiest de stand, zet hem uit en aan en haalt hem weg. Nodig: ReShade en CLEO Redux, zoals bij het weer.
  Geen enkel bestand van de game verandert.
  - *Gloed*: de engine tekent haar gloed in zes maten; de brede wegen 's nachts zwaarder door. Dat werkt op alles wat fel is, dus
    ook op vuur. *Bundels*: volumetrische mist, die de game uit laat staan. De zuinige versie rekent grover.
  - Beide komen op tussen 19.30 en 21 uur en verdwijnen tussen 5.30 en 7 uur. Overdag, en in de stand van de game, zijn alle
    getallen die van de game.
  - *In de game*: F5 wisselt de stand, Shift+F5 bewaart van elke stand een screenshot vanaf dezelfde plek, en *Home > Add-ons >
    ModLab night* heeft een schuifje voor de sterkte. Instellingen: `modlab-night.ini`; logboek met de fps per stand: `modlab-night.log`.
  - Functies worden gevonden op bytepatroon. Klopt er iets niet, dan verandert er niets. Na een crash vlak na het laden slaat de
    volgende start de add-on één keer over.
  API: `GET /api/gta/night/sa`, `POST .../install` (`dry_run`, `mode`, `lang`), `.../mode`, `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_night.py`, `python tests/test_ui_gta_night.py`, `addons/gta-night/test.sh [SanAndreas.exe]`.
- **GTA Snelheidsmeter** (`plugins/gta_dash.py`, `ui/gta-dash.html`, `addons/gta-dash`): een ronde meter met snelheid, toerental
  en versnelling in San Andreas. De pagina zet de ReShade-add-on `modlab_gta_dash.addon64` na een back-up in de game, stelt
  eenheid en grootte in, zet hem uit en aan en haalt hem weg. Nodig: ReShade en CLEO Redux, zoals bij het weer. Geen enkel
  bestand van de game verandert.
  - *Toerental en versnelling*: van de geluidsmotor als die de auto speelt (`modlab_engine_dash` in `modlab_gta_engine.dll`).
    Anders berekent hetzelfde aandrijfmodel ze uit de snelheid, met eigen getallen voor auto's, motoren en vrachtwagens.
    Boten, vliegtuigen, treinen en fietsen tonen alleen de snelheid.
  - *In de game*: *F2 > Snelheidsmeter* en *Home > Add-ons > ModLab speedometer*. De meter verdwijnt te voet, in filmpjes en
    in het pauzemenu. Instellingen: `modlab-dash.ini`; logboek: `modlab-dash.log`.
  API: `GET /api/gta/dash/sa`, `POST .../install` (`dry_run`, `mph`, `size`, `lang`), `.../settings` (`mph`, `size` 60 tot 160),
  `.../toggle`, `.../restore`. Tests: `python tests/test_gta_dash.py`, `python tests/test_ui_gta_dash.py`, `addons/gta-dash/test.sh`.
- **GTA DLSS** (`plugins/gta_dlss.py`, `ui/gta-dlss.html`, `addons/gta-dlss`): de rendergrootte van DLSS in San Andreas, en het
  DLSS-bestand zelf. Alleen voor San Andreas 1.0.112.48699928 (beide bouwen, ook die van de Epic Games Store), niet voor Vice City en GTA III.
  - *Add-on*: de game vraagt elk beeld aan de ingebouwde DLSS-plugin welk deel van het scherm hij moet berekenen. Voor *Quality*
    is dat 67% van de breedte en hoogte. De ReShade-add-on `modlab_gta_dlss.addon64` verandert dat ene getal in het geheugen in
    80% of 100% (DLAA). Geen hooks, en geen enkel bestand van de game verandert. Nodig: ReShade en CLEO Redux, zoals bij het weer.
  - *In het menu van de game* moet DLSS op *Quality* staan. In een andere stand, of met DLSS uit, doet de add-on niets.
  - *Snelheid*: DLAA berekent 2,2 keer zoveel pixels als Quality, 80% berekent er 1,4 keer zoveel. Een nieuwe installatie begint
    met Quality. F3 opent het beeldmenu van ModLab met de stand (zonder dat menu wisselt F3 meteen) en de laatste keuze staat in `modlab-dlss.ini`. Het logboek
    `modlab-dlss.log` geeft per stand de fps en de belasting van de videokaart.
  - *Veiligheid*: de add-on vergelijkt eerst de code van de game, en stopt als iets anders hetzelfde getal verandert. Na een
    crash vlak na het laden slaat de volgende start hem één keer over.
  - *`nvngx_dlss.dll`*: ModLab levert dit bestand niet mee en downloadt het niet, omdat de
    [licentie van NVIDIA](https://github.com/NVIDIA/DLSS/blob/main/LICENSE.txt) niet toestaat het los te verspreiden. Download
    het bij [NVIDIA](https://github.com/NVIDIA/DLSS/tree/main/lib/Windows_x86_64/rel) en kies het op de pagina. ModLab aanvaardt
    alleen die naam, controleert de handtekening van NVIDIA (`plugins/authenticode.py`) en toont de versie en SHA-256 voor er
    iets verandert. Bestanden van andere DLSS-onderdelen, zoals `nvngx_dlssnr.dll`, worden geweigerd. Elke vervanging maakt een
    back-up en is terug te draaien, ook na meerdere vervangingen.
  API: `GET /api/gta/dlss/sa`, `POST .../install` (`dry_run`, `mode`, `lang`), `.../mode`, `.../restore`, `.../dll` (formulier:
  `file`, `dry_run`), `.../dll/restore`. Tests: `python tests/test_gta_dlss.py`, `python tests/test_ui_gta_dlss.py`,
  `addons/gta-dlss/test.sh [SanAndreas.exe]`.
- **GTA Regen en donder** (`plugins/gta_rain.py`, `ui/gta-rain.html`, `addons/gta-ambience`, `assets/gta-ambience`): nieuw geluid
  voor regen en donder in San Andreas. De pagina zet na een back-up een DLL, een CLEO Redux-script en elf geluiden in de map `CLEO`,
  regelt het volume, zet het geluid uit en aan en haalt alles weg. Nodig: CLEO Redux. Geen enkel bestand van de game verandert.
  - De DLL leest de sterkte van de regen en het moment van de donder uit de game en speelt zijn eigen geluiden via Windows. In het
    geheugen van de game zet hij het volume van twee geluiden stil, regen en donder; dat komt terug zodra de laag stopt of uitgaat.
    De plaatsen worden gevonden op bytepatroon en de volumetabel aan zijn waarden: klopt er iets niet, dan blijft die ongemoeid.
  - *In de game*: Shift+F6 schakelt regen en donder. Instellingen: `modlab-ambience.ini`, logboek: `modlab-gta-ambience.log`. Na een
    crash vlak na het laden slaat de volgende start de laag één keer over.
  - Dezelfde DLL kan omgevingsgeluid spelen (stad, zee, wind; F6). ModLab installeert dat niet; regels daarvoor die al in
    `modlab-ambience/scene.txt` staan, blijven.
  API: `GET /api/gta/rain/sa`, `POST .../install` (`dry_run`, `volume`), `.../volume`, `.../toggle`, `.../restore`. Tests:
  `python tests/test_gta_rain.py`, `python tests/test_ui_gta_rain.py`, `python tests/test_gta_ambience.py`.
- **GTA Filmkleur** (`plugins/gta_camera.py`, `ui/gta-camera.html`, `addons/gta-camera`): filmcontrast, kleuren en
  belichting per uur van de dag in San Andreas, en een zachte verte als je die kiest. De pagina zet de ReShade-add-on
  `modlab_gta_camera.addon64` na een back-up in de game, kiest de twee effecten, zet hem uit en aan en haalt hem weg. Nodig:
  ReShade en CLEO Redux. Geen hooks, en geen enkel bestand van de game verandert.
  - De add-on schrijft de filmcurve, witbalans, gain, belichting en vignet in het post-process-volume van de game zelf, met
    eigen waarden voor dag en gouden uur. De nacht houdt de waarden van de game, behalve met `night=1`. Bij sterkte 0 staan de waarden van de game er weer.
  - *Zachte verte* is de onscherpte op afstand van de engine. Ze staat uit na een nieuwe installatie.
  - *In de game*: F4 zet de filmkleur aan en uit, Shift+F4 de zachte verte, Ctrl+F4 bewaart drie screenshots om te
    vergelijken, en *Home > Add-ons > ModLab camera* heeft de schuifjes. Instellingen: `modlab-camera.ini`, logboek met de
    fps: `modlab-camera.log`.
  - De adressen worden gezocht op bytepatroon. Ontbreekt er een, dan doet de add-on niets en meldt dat. Na een crash vlak na
    het laden slaat de volgende start hem één keer over.
  API: `GET /api/gta/camera/sa`, `POST .../install` (`dry_run`, `film`, `soft`, `lang`), `.../settings`, `.../toggle`,
  `.../restore`. Tests: `python tests/test_gta_camera.py`, `python tests/test_ui_gta_camera.py`,
  `addons/gta-camera/test.sh [SanAndreas.exe]`.
- **GTA Geluidspakket** (`plugins/gta_soundpack.py`, `ui/gta-soundpack.html`): inventaris van alle geluiden van San
  Andreas, alleen lezen. Banken staan per groep volgens hun naam in het originele spel. Samplerate, kanalen, lengte en
  loop komen uit de geluidsbestanden: een achtergrondtaak, te starten per groep, leest ze één keer uit de basis-pak en bewaart ze in
  `data/gta/soundpack/sa/scan.json`, ook als je hem stopt; de volgende keer gaat hij verder en na een game-update
  begint hij opnieuw. Een onleesbaar geluid staat erbij met de reden en stopt de rest niet. Bestanden zonder
  eigen geluid zijn apart geteld: `Bank_*` en `PAK_*` zijn lijsten en `S_001` naast `S_001_Start`/`S_001_Loop` is
  een cue. Stemmen en radio staan als "blijft origineel". Welke `SCRIPT`-banken stemmen bevatten is
  afgeleid uit hun naam: alleen de banken in `SCRIPT_FX` gelden als effecten. De namen naast de geluidsnummers
  (`plugins/gta_sa_sounds.json`) komen uit het originele spel en staan er alleen als het aantal geluiden klopt. API:
  `GET /api/gta/soundpack/sa/inventory`, `GET .../bank?bank=`, `POST .../scan` (`group`, `fresh`),
  `POST .../scan/cancel`, `GET .../report.json|md`. Tests: `python tests/test_gta_soundpack.py`,
  `python tests/test_ui_gta_soundpack.py`.
- **Beheer** (`ui/admin.html`): *Over & updates* (`plugins/self_update.py`) toont de huidige en nieuwste versie, de
  changelog van elke nieuwere release (GitHub-releases), de sponsorknoppen en een knop **Bijwerken** met een live log.
  De knop werkt als ModLab het image van GitHub draait en de Docker-socket heeft (`compose.update.yaml`): een
  helper-container uit het eigen image van ModLab haalt het nieuwe image op, maakt de container met dezelfde
  instellingen opnieuw en zet terug als de nieuwe niet blijft draaien. Zelf gebouwd, geen socket of ClusterForge
  (`MODLAB_INSTALL=clusterforge` of een label met `clusterforge`): de pagina toont de commando's en de knop staat uit.
  *Crashlog* (`plugins/crashlog.py`): onverwachte serverfouten, antwoorden 500 (niet 502-504: de game-pc staat uit of
  de AI is bezig) en JavaScript-fouten van de pagina's in `data/crashlog/crashlog.jsonl` (geheimen gemaskeerd, geen
  querystrings), bekijken, exporteren, wissen, uitzetten en een vooringevulde bugmelding op GitHub. Test: `python
  tests/test_admin.py`.
- **Huisstijl** (op de pagina Beheer; `plugins/appearance.py`): een accentkleur, een achtergrond en een logo, voor
  iedereen gelijk en ook op de loginpagina. ModLab heeft één account, dus wie aangemeld is kan dit wijzigen; met
  `MODLAB_AUTH=off` is dat iedereen die de proxy doorlaat. Afbeeldingen zijn PNG, JPEG of WebP (herkend aan de eerste
  bytes, geen SVG), tot 1 MB voor het logo en 5 MB voor de achtergrond, en zijn zonder aanmelden op te vragen. Alles
  staat in de database (tabel `appearance`) en zit dus in een back-up van de map `data`. Elk onderdeel heeft een eigen
  knop om de standaard terug te zetten; zonder keuze ziet ModLab eruit zoals altijd.
- **Donker, licht of volgens het systeem** (`ui/theme.js`): elke bezoeker kiest met de knop rechtsboven; de keuze blijft
  in de browser bewaard en donker is de standaard. Het dashboard voor de telefoon (`fh6-dash.html`) is altijd zwart.
  Links en randen in de accentkleur worden per modus lichter of donkerder gemaakt tot het contrast 4,5:1 is.
  Schrijf kleuren in een pagina als `var(--token,#kleur)`: `#kleur` is de donkere modus en `plugins/appearance.py` bevat
  de lichte waarde van elk token. Tests: `python tests/test_appearance.py`, `python tests/test_ui_theme.py`.
- **GTA Effectgeluiden** (`plugins/gta_effects.py`, `ui/gta-effects.html`, `assets/gta-effects`): kant-en-klare wapens,
  botsingen, kogelinslagen en explosies voor de drie games. `assets/gta-effects/sounds.json` noemt per game en groep de
  geluiden, en de CC0-opnames waaruit ze gemaakt zijn. Installeren bouwt de geluidsbestanden van de game zelf opnieuw op
  met de nieuwe Ogg en schrijft ze na een back-up in `982-ModLab-Effects_P.pak` in `~mods`; de minigun krijgt ook nieuwe
  cues, want daarin staan de lengtes van start en loop. GTA III en Vice City spelen één bestand per kant zonder lagen,
  dus daar zijn het volledige mixen op de samplerate van het origineel. `volume` in `sounds.json` noemt geluiden die
  harder spelen dan een bestand op vol niveau kan: bij de autobotsingen wordt `Volume` in de SoundWave verdubbeld (+6 dB). De pak van GTA Geluid (`990-`) laadt later, dus
  je eigen vervangingen winnen. In San Andreas gaat met de botsingen een CLEO Redux-script mee (`addons/gta-effects/cleo`):
  de game leest het startpunt van een botsingsgeluid, een percentage, als milliseconden, dus elke tik speelt bijna het
  hele geluid. Het script zet in de botsingstabel het gewicht van het oppervlak 'persoon' van 20 op 2, alleen in de
  bekende gameversie: tegen een auto stappen is stil, sprinten geeft een zachte tik en iemand aanrijden klinkt zachter.
  API: `GET /api/gta/effects/{game}`, `GET .../sound.ogg?sound=`, `POST .../install`
  (`groups` of `remove`, `dry_run` staat standaard aan). Tests: `python tests/test_gta_effects.py`,
  `python tests/test_ui_gta_effects.py`.
- **GTA V-automod: cookset** (`plugins/gta_cookkit.py`, `plugins/ue4asset.py`, `plugins/gta5/fbx.py`,
  `addons/unreal/`): maakt `ModLab-cook/<auto>/` naast de game: UE 4.26-project `Gameface`, `modlab/car.fbx` op het
  originele skelet (botnamen, hiërarchie en materiaalslots gelezen uit de gecookte `SKR_<auto>(_skel)`-bestanden),
  texturen, `vehicle.json`, `cook.bat`/`cook.ps1` (importeren met `cook_vehicle.py`, cooken voor WindowsNoEditor
  `-unversioned`, UnrealPak met `../../../Gameface/Content/...`-paden naar `out/`). De automod installeert `out/*.pak`
  via Auto's vervangen. Cooken moet op Windows: DirectX-shaders (PCD3D_SM5) kan de Linux-editor niet compileren.
  Test: `python tests/test_gta_cookkit.py`.
  *Hulpje* (`addons/unreal/helper/`): `install-helper.bat` kopieert het hulpje naar `%LOCALAPPDATA%\ModLab\helper` en
  start het bij het aanmelden; het schrijft elke 5 s `<game>/ModLab-cook/helper.txt` en cookt een set zodra ModLab er
  `request.txt` in zet, met alleen zijn eigen kopie van project en scripts; status in `out/state.txt`, `out/done.txt`.
- **GTA Modmenu** *(experimenteel)* (`plugins/gta_menu.py`, `ui/gta-menu.html`, add-on in `addons/gta-menu/`, gebouwd
  in CI naar `vendor/gta-menu/modlab_gta_menu.addon64`): F2 opent het modmenu, met de pijltjes te bedienen (Enter/→
  kiezen, Backspace/← terug, PageUp/PageDown, een letter springt). Elke auto spawnen (model-ID's uit `vehicles.ide`/
  `default.ide` in de basis-pak), mijn voertuig, speler, wapens, wereld, teleport (plekken in
  `modlab-gta-menu-locs.txt`) en de cheats; F1 blijft het cheatmenu. De add-on zet opdrachten in een wachtrij; het CLEO
  Redux-script `CLEO/modlab-menu[mem][dll].js` (`addons/gta-menu/cleo/modlab-menu.js`) haalt ze op via de
  Dylib-plugin en voert ze uit met de scriptcommando's van de game. ASI-loader en CLEO Redux installeert
  `plugins/gta_prereq.py`. In San Andreas opent F3 het beeldmenu met het weer, DLSS, de filmkleur, de nacht en de natte straten
  die ModLab in de game zette. Regels voor andere mods staan er alleen als die draaien. Alleen singleplayer. Tests: `python tests/test_gta_modmenu.py`, `python tests/test_gta.py`,
  `addons/gta-menu/test.sh`.
- **AI-assistent** (`plugins/ai_assistant.py`, `ai_core.py`, `ai_reshade.py`, `ai_audio.py`, `ui/ai.html`), derde kaart
  op de startpagina. Beheer: per plugin (ReShade, motorgeluid, textures) aan/uit, provider (lokaal **Ollama** op
  `http://ai-server:11434` als standaard, of **cloud**: Anthropic of OpenAI-compatibel), model en een vaste
  instructie. De cloud-sleutel staat versleuteld (Fernet, sleutel uit `MODLAB_SECRET_KEY` of `data/ai/secret.key`),
  wordt nooit teruggegeven of gelogd, alleen `…1234` is zichtbaar. Alle AI-taken gaan in één **wachtrij** met
  **GPU-venster** (altijd / alleen tussen UU:MM en UU:MM / nooit, plus een pauzeknop voor gamen); er draait één
  GPU-taak tegelijk en optioneel wordt het VRAM vrijgemaakt tussen Ollama en de worker. Staat de AI-server uit, dan
  meldt ModLab "AI niet bereikbaar" (korte timeouts, gecachete status) en kan een taak wachten tot hij terug is.
  **ReShade-generator**: beschrijving → nieuwe preset of aangepaste kopie van een bestaande (ingebouwde presets uit
  `reshade/` of die in `data/reshade`), met diff en presetcontrole; het model kiest alleen uit een kleine shader-set
  (max. 8, hard 12) en ModLab zet de waarden binnen de grenzen; bewaren = nieuw bestand in `presets/AI/`.
  **Motorgeluid**: beschrijving → zoekopdrachten, opname per rol (Idle/Acc/Dec per Exh/Eng/Int) uit de werksessie en
  mix; bewaard als plan in `data/ai/audio/` (werksessie blijft ongewijzigd). **Opnames opschonen**: vinkje
  *AI-bewerking* bij het bouwen in FH6 Audio stuurt de gekozen knipsels via de wachtrij naar de worker (`/audio/clean`:
  stemmen eruit met Demucs, ruis eruit met een filter dat motortonen spaart); de build gebruikt een opgeschoonde kopie
  in `data/ai/audio-clean/` (cache per opname en instelling), het origineel blijft staan. **Textures**: AI-opschaling via de
  AI-worker (`upscaler/`); FH6 Textures gebruikt dezelfde worker en hetzelfde GPU-venster als er geen eigen adres
  is ingesteld. Ollama krijgt `num_ctx` 8192 (instelbaar) en `think: false`; ModLab haalt alleen zijn eigen
  Ollama-modellen uit het VRAM. GPU-venster ook als "minuten van elk uur" (bv. `15-20,35-45` op een gedeelde GPU).
  Vóór een worker-taak controleert de wachtrij het vrije VRAM (standaard 2500 MB): te weinig = wachten, niet falen.
  Test: `python tests/test_ai_assistant.py`. Uitrol op de AI-server: `upscaler/DEPLOY.md` (ook zonder
  nvidia-container-toolkit: `upscaler/docker-compose.nodriver.yaml`).
- **ReShade** (`plugins/reshade.py`): preset-builder met INI-editor en bestandsbeheer. **Alle effecten downloaden**
  (`plugins/reshade_packs.py`, knop in de editor): toont de lijst uit de ReShade-installer ("Select effect
  packages to install", `EffectPackages.ini` in de tak `list` van crosire/reshade-shaders) en downloadt de aangevinkte
  pakketten van GitHub naar `data/reshade/shaders/<pakket>/` (`Shaders/`, `Textures/` en een `modlab-package.json` met
  bron, sha256 en datum), zodat de editor alle effecten kent. Per pakket dezelfde regels als de installer (de map
  `Shaders`, `DenyEffectFiles`, geen add-ons); een pakket dat mislukt houdt de rest niet tegen, eigen mappen in
  `shaders/` blijven staan en op de game-pc verandert niets. Hetzelfde `.fx`-bestand in twee mappen toont de editor
  één keer. Test: `python tests/test_reshade_packs.py`. **Voorbeeldpresets** (keuzelijst in de editor) laadt een
  preset uit `reshade/` (lijst in `reshade/examples.json`), toont welke pakketten hij nodig heeft en vinkt die aan in
  *Alle effecten downloaden*. Test: `python tests/test_reshade_examples.py`.
- **Audio-bibliotheek**: originele en gemodde bestanden naast elkaar bewaren en vergelijken.

### FH6 telemetrie aanzetten

In FH6: Settings → HUD and Gameplay → Data Out = On, IP = de machine waar ModLab draait, poort 5685 (`MODLAB_TELEMETRY_PORT`, 0 = uit). `compose.yaml` zet UDP 5685 open; staat er een firewall op de server, laat UDP 5685 vanaf de game-pc toe.

## Zip-methode 22 (originele game-zips)

De EngineSynth-zips in de `media`-map van FH6 gebruiken zip-methode 22. Dat is geen gewone compressie maar
Forza's eigen versleuteling. ModLab pakt die bewust niet uit en geeft een duidelijke melding. Werkroutes:

1. dezelfde motor uit `mediapc` (mod-versies zijn gewone Deflate-zips; de game geeft `mediapc` voorrang);
2. een bestaande mod-zip als basis;
3. alleen de XML's van de auto plus eigen opnames.

Gewone zip-methodes (Stored, Deflate, Deflate64, BZip2, LZMA, Zstandard) worden wel gelezen (`vendor/fh6synth/ziputil.py`).

## Architectuur

```
/srv/modlab/
├── app.py              # FastAPI: jobs, uploads, plugin-registratie, statische UI
├── plugins/
│   ├── fh6audio/           # plugin FH6 Audio: alles voor geluid in FH6, één menu (ui/fh6-audio-menu.js)
│   │   ├── workshop.py     # stap voor stap: opname, toerentalcurve, knippen/hersynthese, bouwen, installeren
│   │   ├── workbench.py    # werkbank, review, automod (oud), bibliotheek
│   │   ├── recsearch.py    # opname zoeken: zoektermen, voor-score, aanbevolen opnames, score per rol
│   │   ├── mycars.py       # mijn auto's: per auto de builds, wat in de game staat, controles en back-ups
│   │   ├── autoaudio.py    # automatische audiomod;  audiosim.py: simulator
│   │   ├── sounds.py       # geluid per auto: overzicht, uniek toewijzen, toepassen met back-up, csv
│   │   ├── fxsounds.py     # effectgeluiden (FMOD-banks)
│   │   └── radio.py        # Universal Radio-mod installeren/verwijderen (version.dll + fh6-radio/), met back-up
│   ├── audio_core.py       # brug naar audiocore/ (spelonafhankelijk, ook voor andere games)
│   ├── fh6_cars.py         # game-koppeling (SMB/lokaal), autolijst, installeren met back-up
│   ├── fh6_handling.py     # telemetrie + tuning-advies, ondergrond/FFB-editor, auto inpakken
│   ├── fh6_backup.py       # back-up alles van de audio-mappen (op de game-pc) + herstel
│   ├── fh6_gamefiles.py    # gedeeld: streamend kopiëren met sha256, vrije ruimte, 'draait de game?'
│   ├── fh6_handling_overview.py  # per auto: eigen car-zips/motor-xml's in mediapc (alleen lezen)
│   ├── fh6_tuning.py       # tuning-blad per auto uit de telemetrie (geen game-bestanden)
│   ├── fh6_settings.py     # game-instellingen: grafisch menu/FOV, weer, tijd, rendering (met back-up)
│   ├── fh6_addon.py        # eigen pauzetab en pauzepagina's (op de Season Changer), met back-up
│   ├── fh6_livery*.py      # paint jobs: bibliotheek (Grub-bundles), vinyl-planner, eigen decals
│   ├── fh6_parts.py        # onderdelen & tuning: velgen-wisselaar, onderdelen per auto, tune-calculator
│   ├── ai_*.py            # AI-assistent: providers, wachtrij/GPU-venster, ReShade-generator, audio-voorstel
│   └── reshade.py
├── ui/                 # statische frontend (fh6-audio.html is de hoofdpagina voor audio)
├── audiocore/          # spelonafhankelijke audiokern: toerental, hersynthese, granules, wav, MS-ADPCM, FMOD (/app/audiocore)
├── vendor/fh6synth/    # FH6-audio-CLI (EngineSynth, in-game afwerking, emulator), in de container /app/tools/fh6synth
├── vendor/universal-radio/ # release-zip FH6 Universal Radio 1.1.10 (GPLv3, LICENSE + SOURCE.md)
├── tests/              # rooktest (python tests/smoke_test.py)
├── Dockerfile
├── compose.yaml
└── data/               # runtime (gitignored): modlab.db, uploads/, jobs/, banks/, reshade/, audio-library/
```

## Eerste installatie

De container start alleen als root om `./data` schrijfbaar te maken voor de app-gebruiker (uid 10001) en laat
daarna root los. Een `data`-map die Docker als root aanmaakte werkt dus zonder handmatige `chown`.

```bash
# 1. Secrets
echo 'FREESOUND_API_KEY=jouw_key' > /srv/modlab/.env
chmod 600 /srv/modlab/.env

# 2. Bouwen & starten
cd /srv/modlab
docker compose up -d --build
docker compose logs --tail 20
```

Optioneel: `MODLAB_GAME_REF=/pad/naar/game` (alleen lezen) als de game-map lokaal gemount is in plaats van via SMB.

ReShade-effecten voor de effectenlijst: open de ReShade-editor en klik op *Alle effecten downloaden*.
Shadermappen die je zelf in `data/reshade/shaders/<naam>/` zet, blijven werken naast de gedownloade pakketten.

## Lokaal draaien zonder Docker

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # ffmpeg moet geïnstalleerd zijn
MODLAB_DATA=./data .venv/bin/uvicorn app:app --port 8000
.venv/bin/python tests/smoke_test.py                                   # snelle zelftest
```

## Achter Nginx Proxy Manager + Authentik

ModLab heeft een ingebouwde login (`MODLAB_AUTH=local`, standaard: wachtwoord plus code uit een authenticator-app,
sessies van 7 dagen, `MODLAB_SESSION_HOURS` verandert dat). Een sessie die 48 uur niet gebruikt wordt, stopt ook
(`MODLAB_SESSION_IDLE_HOURS`, 0 = geen limiet). Achter NPM met Authentik kun je beide houden, of Authentik alleen de
login laten doen met `MODLAB_AUTH=off`.

Het FH6-menu in de game leest `/api/tele/live` zonder login (alleen live telemetrie), en alleen de game-pc krijgt
antwoord. Zolang ModLab de game-pc niet kent, zijn dat de machine waarop ModLab draait en het lokale adres waar de
telemetrie vandaan komt. `MODLAB_AUTH_PUBLIC` (paden met komma's) verandert welke paden open staan.

Over HTTPS krijgt de sessiecookie `Secure`, ook achter een proxy. `MODLAB_COOKIE_SECURE=1` doet dat ook als de browser
en de proxy niet zeggen hoe de pagina geopend is; de installer zet het met `MODLAB_HTTPS=1`. Een pagina die je op je
eigen netwerk over gewoon `http://` opent, krijgt nooit een `Secure`-cookie, want dan zou aanmelden mislukken.

De container luistert op poort 8000 op alle netwerkkaarten, zodat NPM er vanaf een andere
CT of VM bij kan. Dat betekent ook dat elk toestel dat poort 8000 bereikt, ModLab bereikt zonder langs NPM te gaan. Met de
ingebouwde login is dat geen probleem; met `MODLAB_AUTH=off` wel, dus proxymodus vraagt een gedeeld geheim:

- `.env`: `MODLAB_AUTH=off` en `MODLAB_PROXY_SECRET=<lange willekeurige waarde>` (bv. `openssl rand -hex 32`);
- NPM, tabblad Advanced van de proxy host: de header binnen `location /`, zoals hieronder. Buiten een `location` geeft
  NPM hem niet door. Staat er in je Authentik-stuk al een `location /`, zet dan alleen de regel `proxy_set_header` daarin;
- zonder de header antwoordt ModLab 403; zonder `MODLAB_PROXY_SECRET` antwoordt hij 503 met deze uitleg.
  `MODLAB_AUTH_INSECURE=1` zet de controle uit, alleen voor een poort waar niets anders dan de proxy bij kan.

```nginx
location / {
  proxy_set_header X-ModLab-Proxy-Secret "<dezelfde waarde>";
  include conf.d/include/proxy.conf;
}
```

Een Access List van NPM geldt niet voor een `location /` die je zelf schrijft.

Ook aanbevolen, in beide modi:

- `MODLAB_ALLOWED_HOSTS=modlab.voorbeeld.be,<IP van de CT>`: ModLab antwoordt alleen op die namen, wat DNS-rebinding
  tegenhoudt (een website die haar eigen naam naar het adres van ModLab laat wijzen);
- `MODLAB_TRUSTED_PROXIES=<IP van NPM>`: de loginrem ziet dan het echte adres van de bezoeker in plaats van dat van NPM;
- publiceer poort 8000 alleen waar de proxy hem nodig heeft: `127.0.0.1:8000:8000` als NPM op dezelfde host draait
  (`MODLAB_PORT=127.0.0.1:8000`), anders een firewallregel die alleen NPM binnenlaat.

Proxy Host in NPM:

- Forward Hostname/IP: het IP-adres van de CT of machine waar ModLab draait, poort `8000`, schema `http`;
- SSL: Let's Encrypt-certificaat, Force SSL en HSTS aan;
- laat *Cache Assets* uit: ModLab zegt zelf wat de browser mag bewaren, en NPM zou ook afbeeldingen van achter de login
  bewaren;
- Authentik koppel je zoals bij je andere diensten (forward auth via de outpost, tabblad Advanced);
- in datzelfde tabblad Advanced, voor lange bouw-jobs en het afspelen van audio:

```nginx
proxy_read_timeout 3600s;
proxy_buffering off;
proxy_request_buffering off;
```

Uploads tot 2 GB werken met de standaardinstelling van NPM (`client_max_body_size 2000m`); zet er voor grotere bestanden
`client_max_body_size 4100m;` bij. Zet poort 8000 niet
rechtstreeks open in je router: van buitenaf loopt alles via NPM en Authentik.

### Security-headers

ModLab stuurt zelf security-headers mee, zodat ook een losse installatie zonder NPM beschermd is:
`Content-Security-Policy` (scripts en stijlen alleen van ModLab zelf, `frame-ancestors 'self'`, `object-src 'none'`),
`X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
`Permissions-Policy` (geen camera, microfoon, locatie, betalen, USB) en `Cross-Origin-Opener-Policy: same-origin`.
Een header die de proxy al zette blijft staan. `MODLAB_CSP` vervangt de CSP; `MODLAB_SECURITY_HEADERS=0` zet ze
allemaal uit. TLS/HSTS hoort bij de proxy, niet bij ModLab.

**Verzoeken van andere sites (CSRF).** Achter Authentik stuurt de browser de login-cookie ook mee als een pagina op een
andere site een formulier naar ModLab post. ModLab weigert daarom elk schrijvend verzoek (POST, PUT, DELETE) dat een
browser markeert als afkomstig van een andere site (`Sec-Fetch-Site: cross-site` of `same-site`, of een `Origin` die niet
de ModLab-host is). De pagina's van ModLab zelf, `curl`, scripts en de AI-worker blijven werken.
`MODLAB_ALLOWED_ORIGINS` (komma's, bv. `https://tools.example.com`) staat extra origins toe; `MODLAB_CSRF_CHECK=0` zet
de controle uit.

**Uploadlimiet.** `/api/uploads` neemt bestanden tot `MODLAB_MAX_UPLOAD_MB` (standaard 4096 MB); grotere krijgen een 413
en laten niets achter op schijf. Andere aanvragen mogen hoogstens 32 MB zijn. Uploads en jobs samen blijven onder `MODLAB_MAX_STORAGE_GB` (standaard 200, 0 = geen
grens) en een upload laat `MODLAB_MIN_FREE_MB` (standaard 1024) vrij op de schijf; anders antwoordt ModLab 507 en wist
het niets. De pagina Beheer verwijdert ongebruikte uploads, YouTube-opnames, knipsels, oude jobs en
bestanden van de AI-worker; `MODLAB_CLEANUP_DAYS` doet dat elke dag voor
ongebruikte uploads en mislukte jobs ouder dan dat aantal dagen (standaard 0 = uit).

**API-documentatie.** De interactieve API-pagina's (`/docs`, `/redoc`) en `/openapi.json` staan standaard uit, omdat ze
elke route tonen aan iedereen die ModLab bereikt. `MODLAB_API_DOCS=1` zet ze aan, bv. op een testinstallatie of voor een
API-scan.

**security.txt.** `/.well-known/security.txt` (RFC 9116) verwijst naar het formulier om een kwetsbaarheid privé te
melden in de repository.

## Bijwerken (data blijft staan)

Je data (banks, jobs, opnames, instellingen, `modlab.db`) staat in `./data` naast `compose.yaml`. Die map
staat niet in git en blijft bij bijwerken gewoon staan:

```bash
cd /srv/modlab
git fetch origin && git checkout main && git pull
MODLAB_VERSION=$(git describe --always --dirty) docker compose up -d --build
```

`MODLAB_VERSION` zet de versie/commit die rechtsboven op elke pagina staat (en in `/api/version`). Zonder die
variabele bouwt het ook, maar dan toont de UI "versie onbekend".

### Screenshots voor docs/GitHub

Open een pagina met `?mask=1` (bv. `/fh6-backup.html?mask=1`): IP-adressen, `smb://`- en `\\server\share`-paden en
domeinnamen worden op het scherm vervangen door voorbeeldwaarden, en opslaan/installeren is in die modus
uitgeschakeld. Er verandert niets aan de echte configuratie. `?mask=0` zet het weer uit (de keuze blijft per browser
bewaard).

## Ontwikkeling

UI-wijzigingen testen zonder rebuild:

```yaml
# in compose.yaml onder volumes:
volumes:
  - ./data:/data
  - ./ui:/app/ui:ro
```

Dan is `docker compose restart modlab` genoeg.

Nieuwe plugin toevoegen: maak `plugins/<naam>.py` met `ID`, `NAME`, `OPS` en een `register(app, C)` functie, voeg toe aan `app.py` in de import-lijst.

