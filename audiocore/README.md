# audiocore: spelonafhankelijke audiokern van ModLab

Alles hier werkt zonder een bepaalde game: motorgeluid meten, maken en verpakken. Game-plugins bouwen erop
(FH6 Audio: `plugins/fh6audio/` + `vendor/fh6synth/`; later bv. GTA).

| module | wat |
|---|---|
| `rpmtrack.py` | toerentalcurve van een opname volgen (lijnenmodel, schaal-/octaafcontrole) |
| `analysis.py` | motorcycli vinden en knippen (autocorrelatie, NCC) |
| `resynth.py` | hersynthese: klank per toerental meten (ordes + variatie) en daarmee nieuw geluid maken |
| `granular.py` | granules: tabel, krukas-uitlijning, klankmodel (`CycleModel`), sweep, naadloze loops zonder herhaling |
| `wavio.py` | wav lezen/schrijven (PCM16), snelle meetwaarden |
| `msadpcm.py` | MS-ADPCM-codec (byte-compatibel met o.a. FH6 EngineSynth) |
| `fmod_fsb5.py`, `fmod_bank.py` | FMOD Sample Bank 5 en FMOD Studio-banks (.assets.bank) lezen/vervangen |
| `freesound.py` | Freesound-API (CC0/CC-BY-opnames zoeken) |
| `spectacle.py` | plofjes en knetters bij gas los |

## Gebruiken

Uit een plugin:
```python
from plugins import audio_core as AC
model = AC.resynth.analyze(x, cyl=8)
y = AC.resynth.synthesize(model, AC.resynth.sweep_curve(1500, 7000, 12.0))
```
De modules importeren elkaar plat (`import analysis`), daarom zet `plugins/audio_core.py` (of
`vendor/fh6synth/_audiocore.py` voor de CLI) deze map in `sys.path`. In de container staat ze in `/app/audiocore`;
een andere plek: `MODLAB_AUDIOCORE`.

Regel: hier komt niets dat een bestandsformaat, map of instelling van één game kent. Wat FH6-specifiek is
(EngineSynth-zip, ModularCar-xml, RST-doelwaarden, game-emulator) staat in `vendor/fh6synth/`.
Oude namen (`vendor/fh6synth/rpmtrack.py`, `plugins/fh6_fsb5.py`, ...) verwijzen door naar hier.
