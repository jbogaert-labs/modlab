# GTA San Andreas – Definitive Edition presets

Two presets for the Unreal Engine 4 remaster of San Andreas. Both use the effect packages listed in
[`../README.md`](../README.md); the heavy one also needs **reshade-shaders by Barbatos**.

| Preset | Look | Cost |
|---|---|---|
| `GTASA_DE_Jonas_Clean.ini` | Identical to `FH6_Jonas_Clean.ini`: colour correction, MXAO, haze, bloom with eye adaptation, colour grading, CMAA 2 and sharpening. | Moderate |
| `GTASA_DE_Jonas_RT.ini` | *Jonas Clean* with three effects in front: global illumination, screen-space shadows and reflections. | Heavy |

## Installing

1. In ModLab, open the **GTA mod menu** page and install *ReShade with add-on support* (ModLab puts the official
   full add-on build in `Gameface\Binaries\Win64` as `dxgi.dll`).
2. Run the official ReShade installer once on `Gameface\Binaries\Win64\SanAndreas.exe`, keep the existing ReShade, and
   tick the effect packages of the preset.
3. In the ModLab ReShade editor, pick the preset under **📚 Example presets** and click **→ game PC**. ModLab writes
   it next to `ReShade.ini` and keeps a backup of a file with the same name.
4. In the game, open the ReShade overlay (Home) and select the preset.

## Depth (Unreal Engine 4)

UE4 renders with reversed-Z, so the presets set `RESHADE_DEPTH_INPUT_IS_REVERSED=1`, `IS_UPSIDE_DOWN=0` and
`IS_LOGARITHMIC=0`. GI, SSR, MXAO and the fog all depend on this. Before judging the look, run **In-game testing →
DisplayDepth test** in ModLab: near objects dark, the sky white. Depth is only available while ReShade sees the
game's depth buffer; if the debug view stays flat, select the depth buffer that matches the screen resolution on the
*Add-ons → Generic Depth* tab.

## What the heavy preset adds

All three effects are from [Barbatos' ReShade shaders](https://github.com/BarbatosBachiko/Reshade-Shaders) (MIT).

| Effect | Setting | Why |
|---|---|---|
| **BaBa Launcher** | runs first | Builds depth, normals and motion vectors once for GI and SSR. Light texture-based bump (0.6) gives the flat SA surfaces some relief. |
| **BaBa GI** | 4 rays, 10 steps, half resolution, multi-bounce 1.0 | Ray-marched indirect light: coloured bounce light from walls, cars and the ground. Its own AO is kept at 0.5 because MXAO already adds contact shadows. Screen-space shadows are on (0.6). The sun widget is off. |
| **BaBa SSR** | floors only, high quality, glossiness 0.45, vegetation masking 0.7 | Reflections on roads and pavements, which looks like wet tarmac at night and after rain, without turning walls into mirrors. Temporal accumulation and anti-smear keep it stable while driving. |

Both GI and SSR assume a vertical field of view of 60°. If reflections slide or GI looks offset, change *FOV* / *Game FOV*
in both effects until the debug views line up with the scene.

Expect a large frame-time cost at 4K. Lower *Rays per Pixel* to 2 or *Resolution Scale* to 0.333 in BaBa GI first, then
*Ray Tracing Quality* to *Normal* in BaBa SSR.

## Not included on purpose

- **iMMERSE Pro RTGI** and other paid shaders: they may not be redistributed and are not in the installer list.
- **LumeniteFX** and **ZenteonFX**: free to use and in the installer list, but under the AGNYA license, which restricts
  redistribution. You can still add them yourself in the editor.
