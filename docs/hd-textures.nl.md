# HD-textures (GTA Trilogy DE)

*GTA Trilogy → HD-textures* maakt textures van de game groter en scherper met AI-opschaling en installeert ze als één
eigen pak in `~mods`.

## Hoe een pakket werkt

Een pakket is een **recept**: de lijst textures en de schaal. ModLab levert alleen het recept, nooit
beelden van de game. De beelden komen uit één van drie bronnen:

| Bron | Wat er gebeurt |
| --- | --- |
| **Lokaal maken** | ModLab leest elke texture uit de paks van je eigen game en schaalt hem op via de AI-worker (`upscaler/`, Real-ESRGAN). Hervatbaar: klare beelden blijven bewaard. |
| **Downloadlink** | Stel je een link in, dan haalt *Maken of downloaden* daar een kant-en-klare pakket-zip op. |
| **Importeren** | Een pakket-zip met de hand uploaden. |

Een pakket-zip bevat `manifest.json` (met het pakket-id) en `images/*.png`. ModLab neemt alleen beelden over waarvan
de naam in het recept staat. *Exporteren* maakt van je klare beelden zo'n zip, bijvoorbeeld om op je eigen opslag te
bewaren.

## Installeren

*Installeren in de game* schrijft elke texture met een beeld op de nieuwe grootte (zelfde pixelformaat, alle mips
opnieuw, pakketkop bijgewerkt) in `960-ModLab-HDTextures_P.pak` in `~mods`. Eerst komt er een back-up en de game moet
dicht zijn. *Uitzetten* hernoemt de pak naar `.off`; *Verwijderen* haalt hem weg (met back-up).

## Het eerste pakket

*San Andreas HD · deel 1* bevat de 1.640 kleinste kleurtextures van San Andreas (256 px of kleiner), vier keer zo
groot. Maskers, normal maps en borden met tekst zitten er niet in: een AI-upscaler maakt vervormde letters niet
leesbaar en kan de belichting van materialen verstoren.

## Voertuigen

Voertuigen zitten niet in de pakketten met grotere textures (San Andreas HD 1 en HD 2 bevatten wel kleine
voertuigtextures). Kies onder *Voertuigen* een game en *Voertuigen tonen*, vink aan welke je wil en druk op *Gekozen
voertuigen maken*. ModLab schaalt hun textures 4x (tot 512 px) of 2x (tot 1024 px) op in het pakket *eigen keuze*, dat
je installeert zoals elk pakket. Wat een pakket al maakte, wordt niet opnieuw gemaakt, en textures die een andere mod
vervangt, worden overgeslagen. *Gedeeld* bevat de wielen, lichten, glas en vuil die veel voertuigen gebruiken.

## Welk AI-model gebruikt is

Het model is dat van de worker op de *AI*-pagina. ModLab bewaart het per beeld en toont het naast het pakket.

## De AI-worker kiezen

ModLab kan twee AI-workers bijhouden, bijvoorbeeld een op de game-pc en een op een AI-server. Stel beide adressen in op
de *AI*-pagina. *FH6 Textures* en *GTA HD-textures* tonen dan elk een lijst om de worker voor die game te kiezen. De
keuze geldt ook voor een lopende taak, vanaf de volgende texture. Workers op verschillende machines kunnen tegelijk werken.

### Model en tegelgrootte

Kies het model en de tegelgrootte van elke worker op de pagina *AI*. ModLab onthoudt beide per worker en zet ze voor
elke opschaling opnieuw, zodat een herstart van de worker het standaardmodel niet terugbrengt. Kleinere tegels
gebruiken minder videogeheugen; probeer 256 bij een kaart met 8 of 12 GB. Ontbreekt het gekozen model op een worker,
dan stopt de taak met een melding in plaats van een ander model te gebruiken. De tegelgrootte vraagt een bijgewerkte
worker.
