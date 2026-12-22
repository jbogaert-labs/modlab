# GTA San Andreas – Definitive Edition presets

Two presets for the Unreal Engine 4 remaster of San Andreas. **`GTASA_DE_ModLab_Clean.ini` is the recommended one.**
`GTASA_DE_ModLab_RT.ini` is experimental: in-game testing in the desert and at night/dawn showed that screen-space GI
and reflections add a glassy sheen and extra brightness that San Andreas' art style does not need. It ships as a starting
point for people who want to experiment with these effects. Both use the effect packages listed in
[`../README.md`](../README.md); the heavy one also needs **reshade-shaders by Barbatos**.

| Preset | Look | Cost |
|---|---|---|
| `GTASA_DE_ModLab_Clean.ini` | The effects of `FH6_ModLab_Clean.ini`: colour correction, MXAO, haze, bloom with eye adaptation, colour grading, CMAA 2 and sharpening. San Andreas already has strong blue distance fog, so AdaptiveFog is weaker, starts further away and is sand-coloured (0.22 → 0.08, start 0.30 → 0.60), and DPX saturation is lower (2.0 → 1.6) to keep the sky and horizon from turning cyan. | Moderate |
| `GTASA_DE_ModLab_RT.ini` *(experimental)* | *ModLab Clean* with three effects in front: global illumination, screen-space shadows and reflections. | Heavy |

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
| **BaBa GI** | intensity 0.6, 4 rays, 10 steps, half resolution, no multi-bounce | Ray-marched indirect light: subtle coloured bounce light from walls, cars and the ground. Kept low because SA's sunny scenes are already bright; higher values lift the whole image. Its own AO is 0.5 because MXAO already adds contact shadows. Screen-space shadows are on (0.6). The sun widget is off. |
| **BaBa SSR** | floors only, intensity 0.15, glossiness 0.05, roughness detection 2.0, fade distance 1.5, no sky fallback | A faint, rough sheen on flat ground. Screen-space reflections cannot tell asphalt from sand, so they are kept weak and rough; the sky fallback is off because it put a mirror-like cyan layer over the desert. Temporal accumulation and anti-smear keep it stable while driving. |

Both GI and SSR assume a vertical field of view of 60°. If reflections slide or GI looks offset, change *FOV* / *Game FOV*
in both effects until the debug views line up with the scene.

Want wet-looking roads at night or in rain? Raise SSR *Intensity* to 0.5–0.7 and *Glossiness* to 0.4 for that scene; in the desert that makes the sand look like glass.

Expect a large frame-time cost at 4K. Lower *Rays per Pixel* to 2 or *Resolution Scale* to 0.333 in BaBa GI first, then
*Ray Tracing Quality* to *Normal* in BaBa SSR.

## Not included on purpose

- **iMMERSE Pro RTGI** and other paid shaders: they may not be redistributed and are not in the installer list.
- **LumeniteFX** and **ZenteonFX**: free to use and in the installer list, but under the AGNYA license, which restricts
  redistribution. You can still add them yourself in the editor.
