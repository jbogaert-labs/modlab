"""Gegevens voor het F2-modmenu van GTA Trilogy DE: model-ID's uit de IDE-bestanden, wapens en weertypes per game.

- Voertuigen: de 'cars'-sectie van vehicles.ide (VC, SA) of default.ide (GTA III), uit
  Gameface/Content/OriginalData/<code>/data/ in de basis-pak. Per regel: ID, modelnaam, txd, soort, ... . Treinen worden
  weggelaten (CREATE_CAR kan geen trein maken).
- Wapens en weer: de WeaponType- en WeatherType-waarden zoals de scriptcommando's ze verwachten, uit de Sanny
  Builder-bibliotheek (github.com/sannybuilder/library, gta3_unreal / vc_unreal / sa_unreal, enums.json). Bij elk wapen
  staat de modelnaam; het model-ID komt uit de 'weap'-sectie van de IDE-bestanden (zo laadt het brugscript het model
  vóór GIVE_WEAPON_TO_CHAR). Een modelnaam die niet gevonden wordt, krijgt ID 0: dan geeft het script het wapen zonder
  het model eerst te laden.
"""
from __future__ import annotations

import re

SKIP_KINDS = {"train"}
IDE_FILES = {"gta3": ["default.ide"], "vc": ["vehicles.ide", "default.ide"], "sa": ["vehicles.ide", "default.ide"]}

# (WeaponType, modelnaam in de IDE, Nederlandse naam, Engelse naam)
WEAPONS = {
    "gta3": [(1, "bat", "Honkbalknuppel", "Baseball bat"), (2, "colt45", "Pistool", "Pistol"), (3, "uzi", "Uzi", "Uzi"),
             (4, "shotgun", "Shotgun", "Shotgun"), (5, "ak47", "AK-47", "AK-47"), (6, "m16", "M16", "M16"),
             (7, "sniper", "Sluipschuttersgeweer", "Sniper rifle"), (8, "rocketla", "Raketwerper", "Rocket launcher"),
             (9, "flame", "Vlammenwerper", "Flamethrower"), (10, "molotov", "Molotovcocktail", "Molotov"),
             (11, "grenade", "Granaat", "Grenade")],
    "vc": [(1, "brassknuckle", "Boksbeugel", "Brass knuckles"), (2, "screwdriver", "Schroevendraaier", "Screwdriver"),
           (3, "golfclub", "Golfclub", "Golf club"), (4, "nitestick", "Wapenstok", "Nightstick"),
           (5, "knifecur", "Mes", "Knife"), (6, "bat", "Honkbalknuppel", "Baseball bat"), (7, "hammer", "Hamer", "Hammer"),
           (8, "cleaver", "Hakmes", "Cleaver"), (9, "machete", "Machete", "Machete"), (10, "katana", "Katana", "Katana"),
           (11, "chnsaw", "Kettingzaag", "Chainsaw"), (12, "grenade", "Granaat", "Grenade"),
           (14, "teargas", "Traangas", "Tear gas"), (15, "molotov", "Molotovcocktail", "Molotov"),
           (17, "colt45", "Pistool", "Pistol"), (18, "python", "Python", "Python"), (19, "chromegun", "Shotgun", "Shotgun"),
           (20, "shotgspa", "SPAS-12", "SPAS-12"), (21, "buddyshot", "Stubby", "Stubby shotgun"),
           (22, "tec9", "Tec-9", "Tec-9"), (23, "uzi", "Uzi", "Uzi"), (24, "ingramsl", "Ingram (stil)", "Silenced Ingram"),
           (25, "mp5lng", "MP5", "MP5"), (26, "m4", "M4", "M4"), (27, "ruger", "Ruger", "Ruger"),
           (28, "sniper", "Sluipschuttersgeweer", "Sniper rifle"), (29, "laser", "Lasergeweer", "Laser scope rifle"),
           (30, "rocketla", "Raketwerper", "Rocket launcher"), (31, "flame", "Vlammenwerper", "Flamethrower"),
           (32, "m60", "M60", "M60"), (33, "minigun", "Minigun", "Minigun"), (36, "camera", "Camera", "Camera")],
    "sa": [(1, "brassknuckle", "Boksbeugel", "Brass knuckles"), (2, "golfclub", "Golfclub", "Golf club"),
           (3, "nitestick", "Wapenstok", "Nightstick"), (4, "knifecur", "Mes", "Knife"),
           (5, "bat", "Honkbalknuppel", "Baseball bat"), (6, "shovel", "Schop", "Shovel"),
           (7, "poolcue", "Biljartkeu", "Pool cue"), (8, "katana", "Katana", "Katana"), (9, "chnsaw", "Kettingzaag", "Chainsaw"),
           (14, "flowera", "Bloemen", "Flowers"), (15, "gun_cane", "Wandelstok", "Cane"), (16, "grenade", "Granaat", "Grenade"),
           (17, "teargas", "Traangas", "Tear gas"), (18, "molotov", "Molotovcocktail", "Molotov"),
           (22, "colt45", "Pistool", "Pistol"), (23, "silenced", "Pistool met demper", "Silenced pistol"),
           (24, "desert_eagle", "Desert Eagle", "Desert Eagle"), (25, "chromegun", "Shotgun", "Shotgun"),
           (26, "sawnoff", "Afgezaagde shotgun", "Sawn-off shotgun"), (27, "shotgspa", "Gevechtsshotgun", "Combat shotgun"),
           (28, "micro_uzi", "Micro Uzi", "Micro Uzi"), (29, "mp5lng", "MP5", "MP5"), (30, "ak47", "AK-47", "AK-47"),
           (31, "m4", "M4", "M4"), (32, "tec9", "Tec-9", "Tec-9"), (33, "cuntgun", "Jachtgeweer", "Country rifle"),
           (34, "sniper", "Sluipschuttersgeweer", "Sniper rifle"), (35, "rocketla", "Raketwerper", "Rocket launcher"),
           (36, "heatseek", "Hittezoekende raket", "Heat-seeking rocket launcher"),
           (37, "flame", "Vlammenwerper", "Flamethrower"), (38, "minigun", "Minigun", "Minigun"),
           (39, "satchel", "Tasbom", "Satchel charge"), (41, "spraycan", "Spuitbus", "Spray can"),
           (42, "fire_ex", "Brandblusser", "Fire extinguisher"), (43, "camera", "Camera", "Camera"),
           (46, "gun_para", "Parachute", "Parachute")],
}

# (WeatherType, Nederlandse naam, Engelse naam)
WEATHER = {
    "gta3": [(0, "Zonnig", "Sunny"), (1, "Bewolkt", "Cloudy"), (2, "Regen", "Rain"), (3, "Mist", "Fog")],
    "vc": [(0, "Zonnig", "Sunny"), (1, "Bewolkt", "Cloudy"), (2, "Regen", "Rain"), (3, "Mist", "Fog"),
           (4, "Extra zonnig", "Extra sunny"), (5, "Orkaan", "Hurricane"), (6, "Extra kleuren", "Extra colours")],
    "sa": [(0, "Extra zonnig (LS)", "Extra sunny (LS)"), (1, "Zonnig (LS)", "Sunny (LS)"),
           (2, "Extra zonnig met smog (LS)", "Extra sunny smog (LS)"), (3, "Zonnig met smog (LS)", "Sunny smog (LS)"),
           (4, "Bewolkt (LS)", "Cloudy (LS)"), (5, "Zonnig (SF)", "Sunny (SF)"), (6, "Extra zonnig (SF)", "Extra sunny (SF)"),
           (7, "Bewolkt (SF)", "Cloudy (SF)"), (8, "Regen (SF)", "Rain (SF)"), (9, "Mist (SF)", "Fog (SF)"),
           (10, "Zonnig (Las Venturas)", "Sunny (Las Venturas)"), (11, "Extra zonnig (Las Venturas)", "Extra sunny (Las Venturas)"),
           (12, "Bewolkt (Las Venturas)", "Cloudy (Las Venturas)"), (13, "Extra zonnig (platteland)", "Extra sunny (countryside)"),
           (14, "Zonnig (platteland)", "Sunny (countryside)"), (15, "Bewolkt (platteland)", "Cloudy (countryside)"),
           (16, "Regen (platteland)", "Rain (countryside)"), (17, "Extra zonnig (woestijn)", "Extra sunny (desert)"),
           (18, "Zonnig (woestijn)", "Sunny (desert)"), (19, "Zandstorm (woestijn)", "Sandstorm (desert)"),
           (20, "Onderwater", "Underwater")],
}

_SECTION = re.compile(r"^\s*([a-z0-9_]+)\s*$", re.I)


def parse_ide(text):
    """IDE-tekst -> {'cars': [(id, model, kind)], 'models': {modelnaam: id}} (alle secties, voor wapens)."""
    cars, models = [], {}
    section = None
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = _SECTION.match(line)
        if m and "," not in line:
            word = m.group(1).lower()
            section = None if word == "end" else word
            continue
        if section is None:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not parts[0].lstrip("-").isdigit():
            continue
        mid, name = int(parts[0]), parts[1].lower()
        if not name or mid <= 0:
            continue
        models.setdefault(name, mid)
        if section == "cars" and len(parts) >= 4:
            kind = parts[3].lower()
            if kind not in SKIP_KINDS:
                cars.append((mid, name, kind))
    return {"cars": cars, "models": models}


def merge_ide(texts):
    """Meerdere IDE-teksten samen (eerste wint bij dubbele namen)."""
    cars, models, seen = [], {}, set()
    for t in texts:
        r = parse_ide(t)
        for mid, name, kind in r["cars"]:
            if name not in seen:
                seen.add(name)
                cars.append((mid, name, kind))
        for name, mid in r["models"].items():
            models.setdefault(name, mid)
    return {"cars": cars, "models": models}


def weapons(k, models, lang="nl"):
    """[(type, model-ID of 0, naam)] voor game k."""
    return [(t, int(models.get(m, 0)), en if lang == "en" else nl) for t, m, nl, en in WEAPONS.get(k, [])]


def weathers(k, lang="nl"):
    return [(t, en if lang == "en" else nl) for t, nl, en in WEATHER.get(k, [])]
