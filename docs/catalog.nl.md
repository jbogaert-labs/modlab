# Mod-catalogus

*Start → Mod-catalogus* publiceert je eigen mods als GitHub Release, toont ze als catalogus met previews, en
installeert en verwijdert ze, altijd met een back-up van het origineel.

## Publiceren

1. Maak een **concept**. *Uit GTA Kaart* vult alles in: de geïnstalleerde `970-ModLab-Map_P.pak` uit `~mods` (of wat
   klaarstaat), de kaart-textures als PNG en screenshots die ModLab uit de kaart maakt: een overzicht, drie
   detailuitsneden op ware grootte en, als de drager er nog is, de kaart van vóór de mod. In-game screenshots of
   andere bestanden voeg je toe met *Uploaden*. Een *leeg concept* is voor andere mods.
2. Vul naam, versie (`x.y.z`), beschrijving, licentie en bronnen in. Wat op GitHub komt, schrijf je best in het
   Engels. Vink *Bevat bestanden van de game zelf* aan als de mod (aangepaste) game-bestanden bevat.
3. *Controle en publiceren* toont wat nog ontbreekt. *Publiceren op GitHub* maakt release `<id>-v<versie>` in de
   mods-repo met:
   - `<id>-<versie>.zip`: `manifest.json`, `README.txt`, `mod/`, `sources/`, `screenshots/`;
   - `manifest.json`: naam, game, versie, beschrijving, licentie, bronnen, installatieregels, sha256 van elk bestand
     en van de zip;
   - elke screenshot als eigen asset (te zien in de releasetekst, de README van de repo en ModLab).

   Opnieuw publiceren vraagt een hogere versie. Zonder GitHub-inlog geeft *Bundel downloaden* dezelfde bestanden plus
   de releasetekst om zelf te uploaden.

### GitHub-inlog

Publiceren gebruikt de release-app van de organisatie (app-id + private key) of een fine-grained token met alleen
*Contents: read and write* op de mods-repo. Vul hem in op de pagina (versleuteld in de datamap, nooit meer getoond) of
in `.env`:

| Variabele | Wat |
|---|---|
| `MODLAB_MODS_REPO` | mods-repo, standaard `jbogaert-labs/modlab-mods` |
| `MODLAB_RELEASE_APP_ID` + `MODLAB_RELEASE_APP_KEY_FILE` | app-id van de release-app en het pad van de PEM in de container |
| `MODLAB_GITHUB_TOKEN` | fine-grained token in plaats van de app |

De mods-repo opzetten (index-workflow, README met previews): zie `addons/modlab-mods/README.md`.

## Catalogus

De catalogus leest `index.json` van de mods-repo (gemaakt door de workflow daar), of anders de releases zelf.
*Installeren* downloadt de zip, controleert de sha256 van de zip en van elk bestand, maakt een back-up van wat er nu in
de game staat (ook "bestond niet") en schrijft dan de mod. *Verwijderen* zet die back-up terug; is het bestand na de
installatie nog veranderd (bijvoorbeeld door in GTA Kaart een nieuwe kaart te installeren), dan vraagt ModLab het
eerst. De game moet afgesloten zijn. Ondersteunde doelen: een pak in `~mods` van GTA III, Vice City of San Andreas
(Definitive Edition).

## Bundel voor AI-chat

*Bundel voor AI-chat* (op deze pagina en in GTA Kaart, stap 4) downloadt een zip met de kaart-texture op ware grootte
en op 2048 px, de screenshots, het manifest en een opdrachttekst (`OPDRACHT.md` of `TASK.md`, in de taal van de
pagina). Geef die aan een aparte chat om de kaart realistischer te maken; zet het resultaat in GTA Kaart terug als
eigen kaartbeeld.
