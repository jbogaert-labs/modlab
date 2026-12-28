# Relief and shine (GTA Trilogy DE)

Many roads and walls in the Definitive Edition are completely flat: they have no normal map, or one that is almost empty,
so light does very little on them. *GTA Trilogy → Relief and shine* gives them depth and a surface that is smooth in one
place and dull in another. No AI worker is needed.

## Use

1. Choose San Andreas, Vice City or GTA III. Each game has its own files and settings; ModLab makes one game at a time.
2. Choose how strong relief and shine should be. *Show a preview* renders a road and a wall from your own game in low
   sunlight, without and with these settings. 100% is the recommended strength.
3. Press *Make*. ModLab looks up the roads and walls once and then makes some 1,500 textures for San Andreas, 740 for Vice
   City or 500 for GTA III, one by one, in half an hour at most. You can stop and continue later. Another strength means
   that everything is made again.
4. Close the game and press *Put in the game*. A backup is made first. Everything is in one pak of its own,
   `964-ModLab-Relief_P.pak` in `~mods`.

*Switch off* renames the pak to `.off`; *Take out of the game* removes it, with a backup.

## What changes and what does not

- Roads, pavements, brick, concrete, plaster, wood, metal and soil in the streets and on buildings change. ModLab
  recognises them by the name of the texture.
- Windows, doors, signs, plants, water, people, vehicles and interiors stay as they are.
- Colours do not change, so it works together with the [HD textures](hd-textures.md).
- Relief that the game already has is kept, and a map never becomes smaller than the original.
- A texture or material that another mod in `~mods` replaces is left to that mod.

## Good to know

- Height is worked out from the colour: light is high, dark joints and cracks are low. A dark stain can therefore look
  slightly sunken.
- Making takes up to about 8 GB on the ModLab server. *Delete work files on the server* frees it again after installing. The
  pak is a few GB and needs video memory; switch it off if the game stutters.
- After a game update ModLab asks you to make everything again, because the originals may have changed.
- ModLab contains no images from the game, only the rules.
