# HD-textures (GTA Trilogy DE)

*GTA Trilogy → HD-textures* maakt textures van de game groter en scherper met AI-opschaling en installeert ze als één
eigen pak in `~mods`.

## Hoe een pakket werkt

Een pakket is een **recept**: de lijst textures, de schaal en het AI-model. ModLab levert alleen het recept, nooit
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

## De AI-worker kiezen

ModLab kan twee AI-workers bijhouden, bijvoorbeeld een op de game-pc en een op een AI-server. Stel beide adressen in op
de *AI*-pagina. *FH6 Textures* en *GTA HD-textures* tonen dan elk een lijst om de worker voor die game te kiezen. De
keuze geldt ook voor een lopende taak, vanaf de volgende texture. Workers op verschillende machines kunnen tegelijk werken.
