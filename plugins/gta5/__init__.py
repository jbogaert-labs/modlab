"""GTA V-bestandsformaten lezen (RAGE-engine), zonder OpenIV: voor de GTA V-automod van de Trilogy-plugin.

Een add-on-auto voor GTA V komt als dlc.rpf. Deze map leest alles wat daarin zit, in gewoon Python:

  rpf.py       RPF7-archief (ook archieven in archieven): inhoud tonen en bestanden uitpakken, zoals een zip
  rsc.py       RSC7-resource (.yft, .ytd, .ydr): uitpakken en pointers volgen
  texture.py   texturen uit een .ytd (of uit een .yft) -> DDS en PNG
  drawable.py  model uit een .yft/.ydr: onderdelen, botten, materialen -> punten en driehoeken
  awc.py       geluid uit een .awc (PCM en ADPCM) -> samples
  meta.py      vehicles.meta, handling.meta, carvariations.meta, content.xml, global.gxt2, joaat-hash
  dlc.py       één dlc.rpf als geheel: welke auto's zitten erin en welke bestanden horen bij welke auto
  export.py    model + texturen naar .glb (Blender, Unreal via Blender) en een voorbeeldplaatje

Alleen lezen. Ondersteund: archieven zonder versleuteling (zoals OpenIV ze maakt: 'OPEN') en de bestandsversies van
GTA V Legacy (yft 162, ytd 13, ydr 165). Archieven van de game zelf zijn versleuteld met sleutels uit GTA5.exe; die
sleutels levert ModLab niet mee, dus zulke archieven geven een duidelijke fout.

Opbouw van de formaten: met dank aan CodeWalker (dexyfex, MIT-licentie) en RageLib (Neodymium, MIT-licentie), waar
de structuren gedocumenteerd zijn. De code hier is eigen werk van ModLab.
"""
