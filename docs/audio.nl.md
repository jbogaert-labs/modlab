# Audiomods

*[English](audio.md) · Nederlands*

ModLab bouwt motorgeluid-mods voor Forza Horizon 6. Alles voor geluid is één plugin, **FH6 Audio**: één kaart op de
Forza Horizon 6-pagina, en bovenaan elke audiopagina hetzelfde menu:

| Mod maken | Per auto & effecten | Banken & bestanden |
|---|---|---|
| Stap voor stap · Automatisch · Simulator | Geluid per auto · Effectgeluiden · Radio | Werkbank · Review · Automod (oud) · Bibliotheek |

Stel eerst de game-bron in (SMB-share of lokale map): zie [Windows & SMB](windows.nl.md).

## FH6 Audio (stap voor stap)

1. **Game, bestanden & auto's**: koppel de gamemap. ModLab leest de autolijst zodra je opslaat; klik na een game-update op
   **Scan autolijst**.
2. **Auto & basis-mod**: kies de auto waarvan je de motor wil veranderen, of begin van een bestaande mod-zip.
3. **Audio zoeken**: upload eigen opnames, of zoek op Freesound en YouTube. *Opname zoeken* geeft de resultaten een score.
4. **Analyseren & knippen**: ModLab herkent de toerentalcurve en knipt Idle-, Acc- (gas) en Dec-stukken (gas los).
5. **Bank review**: beluister de loops en vergelijk ze met het origineel.
6. **Mod bouwen**: bouwt de EngineSynth-zip en -xml. **Installeren** zet hem in de gamemap, met eerst een back-up;
   **Download** geeft je de bestanden om zelf te kopiëren.

Gebouwde mods blijven bewaard onder *Bewaarde mods & bronnen*: vergelijken, herbouwen met andere instellingen of
opnieuw installeren zonder opnieuw te knippen.

![Toerentalcurve van een opname met de stukken stationair, optrekken en gas los](assets/screenshots/rpm-curve.png)

## De andere onderdelen

- **Geluid per auto**: geef elke auto een eigen motorgeluid, met CSV-export/-import.
- **Automatische audiomod** *(Experimenteel)*: zoekt, scoort, knipt en bouwt in één keer een volledige geluidsset.
- **Audiomod-simulator** *(Experimenteel)*: speelt een bank offline af naast de opname.
- **Hersynthese** *(Experimenteel)*, in *Analyseren & knippen*: ModLab meet per toerental de klank van één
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

Voor ontwikkelaars: het spelonafhankelijke deel (toerental, hersynthese, granules, wav, MS-ADPCM, FMOD-banks) staat in
`audiocore/`, zodat andere games het kunnen hergebruiken; FH6 Audio zelf is `plugins/fh6audio/` + `vendor/fh6synth/`.
