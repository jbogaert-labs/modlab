# In-game afwerking (`ingame.py`)

`build` en `fh6synth ingame <zip> --cyl N` werken ruw motorgeluid af tot loops en sweeps die zich in de game
gedragen als de RST-motoren. De doelwaarden hieronder zijn medianen uit `refcompare.py` op 25 leesbare
RST-zips (20 Exh, 5 Eng, Revolusound pack 2.0). Er zitten geen RST-bestanden of audio in de repo; alleen deze getallen.

## Doelwaarden per kanaal

| | Exh | Eng | Int* |
|---|---|---|---|
| niveau-helling Acc (dB per 1000 rpm): bron binnen dit bereik blijft, erbuiten de mediaan | +0,4 .. +1,8 (mediaan +1,15) | +1,0 .. +3,2 (+2,5) | +0,7 .. +2,5 (+1,8) |
| luidste Acc-loop | -15 LUFS (RST -15,5) | -15 LUFS (RST -13,6) | -15 LUFS |
| Dec t.o.v. Acc | -3,3 dB | -7,3 dB | -5,0 dB |
| idle t.o.v. laagste Acc-loop | -10,7 dB | -12,1 dB | -11,0 dB |
| klankhelling Acc / Dec / Idle (dB/oct, 100 Hz-8 kHz), mediaan | -2,7 / -5,3 / -6,9 | -2,0 / -1,1 / -4,4 | -2,3 / -3,0 / -5,5 |
| klankhelling: bereik waarbinnen niets gecorrigeerd wordt (RST p10-p90) | Acc -4,6..-0,8, Dec -7,2..-2,4, Idle -8,9..-4,9 | Acc -3,0..-1,0, Dec -3,0..-0,5, Idle -6,4..-2,4 | Exh en Eng samen |

\* Int: geen leesbare RST-referentie, waarden tussen Exh en Eng gekozen.

Verder (alle kanalen):
- hoogdoorlaat (4e orde, 24 dB/oct) op 0,45 x vuurfrequentie van het laagste toerental in de groep, tussen 25 en
  50 Hz. Nagemeten op 642 Exh- en 164 Eng-loops van RST: een vaste bodem (-12 dB rond 45-50 Hz, steil eronder) en
  daarboven gaat de grondtoon gewoon door (idles hebben 70-90 % energie onder 80 Hz). Dat het gemiddelde zo laag is
  (0,3 % onder 80 Hz) komt doordat de vuurfrequentie van de meeste loops boven 80 Hz ligt;
- niveau-helling: als de helling van de opname buiten het RST-bereik ligt, is dat bijna altijd een opname-effect
  (automatische versterking van telefoon/camera, auto die wegrijdt) en wordt de RST-mediaan gebruikt;
- klankhelling wordt na de hoogdoorlaat gemeten en alleen bijgestuurd als ze buiten het RST-bereik valt, naar de
  dichtstbijzijnde grens, maximaal 2,5 dB/oct en alleen tussen 100 Hz en 8 kHz. Zo blijft het karakter van de opname
  en wordt ruis/codec-rommel van YouTube-bronnen niet opgeblazen. Blijft het daarna nog ver buiten het bereik, dan
  meldt de build-log dat een betere opname meer helpt dan EQ;
- sweep: strikt oplopend, 0,1 % rpm per granule (max. 1200; RST ~0,25 %, 85-98 % oplopend, jitter 0,1-0,4 %).
  Dichter dan RST omdat de game bij traag optrekken (4e-6e versnelling) lang rond dezelfde granules blijft en er
  willekeurig tussen springt (GranularHoldWalk): elke echte cyclus komt hoogstens één keer in de sweep, en waar de
  opname te weinig verschillende cycli heeft komt een NIEUWE cyclus uit een klankmodel van de echte cycli eromheen
  (`CycleModel`: gemiddelde per motororde + gemeten spreiding x ruis; `sweep_fill`). Gemeten met de emulator op drie
  korte trekjes (`tests/test_slow_gear.py`): herhaling binnen 12 cycli 5e 80 % -> 20 %, 6e 89 % -> 31 %;
- uitlijning (`align_table`, `align`): alle granules beginnen op dezelfde krukashoek (fase van de sterkste orde,
  per opnamestuk gladgestreken, één vaste keuze per stuk tegen het grootste stuk), met de grens op het stilste punt
  van de cyclus. Granules uit verschillende opnamestukken lagen eerst op willekeurige hoeken naast elkaar; bij de
  sprongen in een hoge versnelling gaf dat naden die niet aansluiten (samenhang van cyclus tot cyclus in de render
  5e/6e 0,67 -> 0,90, opname zelf ~0,95);
- loops: met `sweep_fill` aangevuld met nieuwe cycli uit hetzelfde klankmodel als er te weinig verschillende echte
  zijn (elke cyclus in de loop anders, i.p.v. een wandeling over dezelfde handvol). Verder: zoveel mogelijk verschillende cycli binnen ±2 % (verbreed tot 8 %, en tot 15 % als er anders minder dan
  4 verschillende zijn: een loop uit 1-3 cycli klinkt statisch), geordend als vloeiende keten. Zijn er minder
  verschillende cycli dan de loop lang is, dan een willekeurige wandeling over die keten (elke stap naar een
  gelijkende buur) in plaats van heen-en-terug, want dat gaf een vast patroon (bij een ruisige test met 4-6 cycli:
  herhaling 0,6-0,95 -> 0,07-0,37);
- idle t.o.v. het gemiddelde van de 3 laagste Acc-loops (dezelfde referentie waarmee de RST-waarde gemeten is);
  granules met een andere echte periode (NCC, ±6 %) of zonder gelijkenis met hun buren vallen af
  (RST: herhaling 'extra' 0,005-0,02, pitchfout ~1 cent);
- niveau per cyclus voor 70 % gladgestreken.

## EngineSynth-xml (`xml_ingame`)

| instelling | waarde (zoals RST) |
|---|---|
| LoopRPMRate / GranularRPMRate / MaxXFadeRPMRange | 600 / 800 / 2000 |
| VolumeCurve NormEngineRPM | 0 -> 1,35, 0,05 -> 1, 1 -> 1 |
| GranularBalanceMinCurve | 0 tot (begin Dec-sweep - 1), daarna 1 (boven dat toerental speelt vooral de sweep) |
| MinRPM | idle-toerental (staat `min_rpm: null` in de config, zoals bij de ModLab-werkbank, dan blijft die van de template) |
| MasterVolume | per motortype uit de motornaam, voor Exh en Eng (RST gebruikt voor beide dezelfde waarde): F4 1, I4 1,22, I5 1, I6 1,3, V6 1, V8 1,69, V10 1,35, V12 1,35. Zonder motortype alleen op cilinderaantal waar dat eenduidig is (5, 8, 10, 12). Int houdt de waarde van de template (geen RST-Int om na te meten). Een `master_volume` in de config wint |

## Uitzetten of bijstellen

- `"ingame": false` per kanaal in config.json: oude bouw (6 herhaalde granules per loop, piek-normalisatie op -3 dBFS).
- `"xml_ingame": false` (globaal of per kanaal): EngineSynth-xml niet aanpassen; `fh6synth ingame --keep-xml` idem.
- Idle: `"rel_db"` bij Idle overschrijft de doelwaarde; `"gain"` werkt daarbovenop als factor (x2 = standaard,
  x4 = 6 dB luider), net als in de oude bouw; `fh6synth ingame --idle-db`.
- `peak_db` in de config: in de in-game afwerking een niveauverschuiving t.o.v. de standaard -3
  (bv. -1,5 = alles 1,5 dB luider), want er wordt niet meer op piek genormaliseerd.
- `"ingame_opts"` per kanaal, standaardwaarden:
  `{"target_lufs": -15, "sweep_step": 0.001, "sweep_fill": true, "align": true, "loop_tol": 0.02, "cycle_even": 0.7, "tilt_target": "range",
  "tilt_strength": 1.0, "tilt_max": 2.5, "slope_target": "auto", "hp_factor": 0.45, "hp_max": 50, "hp_order": 4,
  "q_min": 0.5}` (`tilt_strength: 0` = geen klankcorrectie, `sweep_fill: false` / `align: false` / `sweep_step: 0.0025` = de vorige bouw, `tilt_target: "median"` = altijd naar de RST-mediaan,
  `slope_target`: `"median"` altijd de RST-mediaan, `"clamp"` naar de dichtste grens).
- ModLab-werkbank: vinkje "In-game afwerking" bij stap 06 en een keuze bij "Herbouwen" (of `"ingame": false` in de aanvraag).

De build-log meldt loops waar de opname te dun is ("weinig verschillende cycli") of buiten het opgenomen
bereik ligt, en een verdacht smal toerentalbereik (meestal een verkeerd aantal cilinders); daar helpt alleen een
betere opname of de juiste instelling. Bronmateriaal dat de drempel niet haalt (bv. een Dec-sweep met knallen) krijgt
per opname zijn beste helft, zodat een goede Acc-sweep een slechte Dec-sweep niet verbergt. Nameten: `refcompare.py --ref <RST-zips> --test <eigen zips>`.
