# Audiomods

*[English](audio.md) · Nederlands*

ModLab bouwt motorgeluid-mods voor Forza Horizon 6. Alles voor geluid is één plugin, **FH6 Audio**: één kaart op de
Forza Horizon 6-pagina, en bovenaan elke audiopagina hetzelfde menu:

| Altijd zichtbaar | Achter *Meer* |
|---|---|
| Mijn auto's · Nieuwe mod | Gereedschap: Alle auto's en motorgeluiden, Effectgeluiden, Radio, Automatische audiomod, Simulator · Banken en bestanden: Werkbank, Bank nakijken, Bibliotheek, Automod (oud) · Instellen: Koppeling met de game-pc, Alle stappen onder elkaar |

Stel eerst de game-bron in (SMB-share of lokale map): zie [Windows & SMB](windows.nl.md). ModLab leest de
autolijst zodra je opslaat; klik na een game-update op *Scan autolijst* bij *Meer › Koppeling met de game-pc*.

## Mijn auto's

De lijst toont elke auto met een eigen motorgeluid: of hij in de game staat, bij welke upgrades je hem hoort, hoe ver
het optrekgeluid reikt en de status (*In orde*, *Aanpassen*, *Opnieuw bouwen* of *Niet gecontroleerd*). Vink meerdere
auto's aan om hun laatste wijziging in de game in één keer terug te draaien. *Open* toont de pagina van de auto.

Zonder de begrenzer van een auto toont ModLab alleen tot welk toerental het geluid loopt. *Pas aan* haalt de sprongen weg
die je hoort bij traag optrekken, in mods die al in de game staan: vink de auto's aan, vul de begrenzer in waar hij
ontbreekt (ModLab onthoudt hem) en bekijk de controle per auto. ModLab schrijft pas nadat je bevestigt, met een back-up
per auto. Een mod waarvan de opname te vroeg stopt, moet je opnieuw bouwen. Een aanpassing terugzetten doe je bij
*Back-up alles*.

## Een pagina per auto

Kies *Nieuwe mod* en daarna een auto, of open er een uit de lijst. Elke auto heeft dezelfde vijf stappen, één tegelijk:

1. **Opname**: haal het basisgeluid uit de game en laat ModLab zoeken, plak een YouTube-link, zoek op Freesound of
   upload een eigen opname. *Opname zoeken* geeft de resultaten een score. Opnames van je voorkeurskanalen scoren
   hoger; die lijst begint leeg, voeg YouTube-kanalen toe met *Aanpassen* onder *Aanbevolen voor deze auto*.
2. **Knippen**: ModLab herkent de toerentalcurve en knipt Idle-, Acc- (gas) en Dec-stukken (gas los).
3. **Bouwen**: kies bij welke upgrades je het geluid hoort en bouw. Zeldzame opties staan achter *Meer instellingen*.
4. **Luisteren**: wissel tijdens het afspelen tussen twee builds. Hier vergelijk je ook met het origineel en herbouw je
   met andere instellingen, zonder opnieuw te knippen.
5. **In de game**: zet de build in de gamemap, met eerst een back-up, geeft je de bestanden om zelf te kopiëren en zet
   eerdere wijzigingen terug.

*Controles* onderaan een stap toont wat ModLab in de build vond. *Meer › Alle stappen onder elkaar* toont alles onder
elkaar, voor alle auto's.

![Toerentalcurve van een opname met de stukken stationair, optrekken en gas los](assets/screenshots/rpm-curve.png)

## De andere onderdelen

- **Geluid per auto**: geef elke auto een eigen motorgeluid, met CSV-export/-import.
- **Automatische audiomod** *(Experimenteel)*: zoekt, scoort, knipt en bouwt in één keer een volledige geluidsset.
- **Audiomod-simulator** *(Experimenteel)*: speelt een bank offline af naast de opname.
- **Hersynthese** *(Experimenteel)*, in *Knippen*: ModLab meet per toerental de klank van één
  motorcyclus uit de opname en maakt daarmee nieuwe, schone Acc/Dec-sweeps en een idle. Wind, stemmen en muziek vallen
  weg, en toerentallen die de opname niet haalt worden aangevuld. Het resultaat gaat als gewoon knipsel de build in.
- **AI-bewerking** (optioneel): haalt stemmen en achtergrondruis uit opnames via de AI-worker.

ModLab weigert te installeren zolang de game draait. Sluit eerst de game.

![Geluid per auto met het motorgeluid van elke auto](assets/screenshots/sound-per-car.png)

## GTA San Andreas

De pagina **GTA Trilogy › Geluidspakket** toont elk geluid van San Andreas (Definitive Edition) per groep: motoren,
wapens, botsingen, voetstappen en meer. Open een groep en klik op *Lezen* voor de lengte, samplerate en loops; je kunt
stoppen en later verdergaan, en het resultaat als rapport downloaden. De pagina leest alleen, dus er verandert niets in
de game. Geluiden vervangen doe je in **GTA Geluid**; stemmen en radio blijven origineel.

De pagina **GTA Trilogy › Nieuwe effectgeluiden** vervangt wapens, botsingen, kogelinslagen en explosies door vollere
geluiden, in San Andreas, Vice City en GTA III. Bij elke regel kun je het originele en het nieuwe geluid vergelijken.
Vink de groepen aan die je wilt en klik op *In de game zetten*; *Originele geluiden terug* haalt ze er weer uit.
Herladen, slaan en kogels op mensen blijven origineel. Heb je in GTA Geluid zelf een geluid vervangen, dan blijft jouw
versie gelden.

Voor ontwikkelaars: het spelonafhankelijke deel (toerental, hersynthese, granules, wav, MS-ADPCM, FMOD-banks) staat in
`audiocore/`, zodat andere games het kunnen hergebruiken; FH6 Audio zelf is `plugins/fh6audio/` + `vendor/fh6synth/`.
