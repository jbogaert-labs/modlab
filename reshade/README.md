# Example ReShade presets

These presets ship with ModLab. In the ReShade editor, pick one under **📚 Example presets**: ModLab loads it, shows
which effect packages it needs and can tick those packages for you in *Download all effects*. From there you can adjust
it, save your own copy or put it on the game PC with **→ game PC**.

Only `.ini` files live here. ModLab never ships shaders, game files or other people's mods: every effect comes from the
effect package list of the official ReShade installer and is downloaded from its own repository. The list of presets,
with titles and the packages each one needs, is in [`examples.json`](examples.json).

| Preset | Game | Effects | What it is |
|---|---|---|---|
| [`fh6/FH6_ModLab_Clean.ini`](fh6/FH6_ModLab_Clean.ini) | Forza Horizon 6 | 16 | The maintainer's own FH6 look: colour correction, MXAO contact shadows, light haze, bloom with eye adaptation, rich but natural colours, CMAA 2 and sharpening. 4K, SDR. |
| [`fh6/FH6_VividPhotoreal.ini`](fh6/FH6_VividPhotoreal.ini) | Forza Horizon 6 | 6 | A lighter look with MXAO, haze, bloom, Lightroom, Vibrance and CAS. See [`fh6/README.md`](fh6/README.md) (Dutch). |
| [`gta-sa-de/GTASA_DE_ModLab_Clean.ini`](gta-sa-de/GTASA_DE_ModLab_Clean.ini) | GTA San Andreas – Definitive Edition | 16 | The *FH6 · ModLab Clean* effects with Unreal Engine 4 depth settings, weaker sand-coloured fog and slightly lower saturation. |
| [`gta-sa-de/GTASA_DE_ModLab_RT.ini`](gta-sa-de/GTASA_DE_ModLab_RT.ini) | GTA San Andreas – Definitive Edition | 19 | **Experimental.** *ModLab Clean* plus subtle ray-marched global illumination, screen-space shadows and a faint floor sheen. Heavy. In-game testing preferred *ModLab Clean*, which is the recommended SA preset. See [`gta-sa-de/README.md`](gta-sa-de/README.md). |
| [`acvalhalla/ACV_VividPhotoreal.ini`](acvalhalla/ACV_VividPhotoreal.ini) | Assassin's Creed Valhalla | 5 | Vivid, photorealistic look. See [`acvalhalla/README.md`](acvalhalla/README.md) (Dutch). |

## Effect packages per preset

Package names are the ones in the ReShade installer under *Select effect packages to install*.

| Package (installer name) | Effects used | License | ModLab Clean (FH6 and SA) | ModLab RT (SA) | Vivid Photoreal (FH6) | Vivid Photoreal (ACV) |
|---|---|---|:-:|:-:|:-:|:-:|
| Standard effects | Deband, DisplayDepth | per shader (Deband: MIT) | ✓ | ✓ | ✓ | ✓ |
| SweetFX by CeeJay.dk | Vibrance, DPX, Curves, CAS, Vignette | MIT | ✓ | ✓ | ✓ | ✓ |
| Legacy effects | Colourfulness, AdaptiveSharpen | per shader | ✓ | ✓ | | |
| OtisFX by Otis_Inf | AdaptiveFog | MIT | ✓ | ✓ | ✓ | |
| qUINT by Marty McFly | MXAO, Bloom, Lightroom, ADOF | free, all rights reserved | ✓ | ✓ | ✓ | ✓ |
| Color effects by prod80 | RT Correct Color | MIT | ✓ | ✓ | | |
| Insane-Shaders by Lord of Lunacy | CMAA 2 | CC0 | ✓ | ✓ | | |
| GShade-Shaders by Marot | Clarity2, ImageSharpening | per shader | ✓ | ✓ | | |
| potatoFX by PotatoFury | pColors | MIT | ✓ | ✓ | | |
| reshade-shaders by Barbatos | BaBa Launcher, BaBa GI, BaBa SSR | MIT | | ✓ | | |

## Installing the effects

There are two places that need the effects:

1. **The game PC.** ReShade compiles the effects there. Run the official ReShade installer for the game and tick the
   packages listed for the preset. For GTA SA DE, the *GTA mod menu* page of ModLab puts ReShade itself in the game but no
   effects: run the installer once afterwards on `Gameface\Binaries\Win64\SanAndreas.exe` (keep the existing ReShade
   when it asks) and tick the packages.
2. **The ModLab server** (optional, for editing). In the ReShade editor, load the example and click
   **📦 Download this preset's packages**: ModLab opens *Download all effects* with exactly the missing packages ticked
   and downloads them to `data/reshade/shaders/`. The editor then shows every setting of the preset.

**🔍 Check** in the editor flags `.fx` files that are missing, duplicate techniques and missing depth settings before
anything goes to the game.

## Depth settings

Every preset uses these global preprocessor definitions:

```
RESHADE_DEPTH_INPUT_IS_REVERSED=1
RESHADE_DEPTH_INPUT_IS_UPSIDE_DOWN=0
RESHADE_DEPTH_INPUT_IS_LOGARITHMIC=0
RESHADE_DEPTH_LINEARIZATION_FAR_PLANE=1000.0
```

Forza Horizon 6 and Unreal Engine 4 games (such as the Definitive Edition of GTA San Andreas) render with a reversed
depth buffer, so `IS_REVERSED=1` is correct for both. Check it once per game with **In-game testing → DisplayDepth
test**: close objects should be dark and the sky white. If it is the other way round, set `IS_REVERSED` to `0`.

## Online play

ReShade only filters the final image and does not change game data, but games with anti-cheat may still treat it as
unwanted software. Use these presets in single player or offline. The standard ReShade build turns off depth effects
(MXAO, fog, GI, SSR) during online sessions on purpose.
