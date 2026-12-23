"""Which vehicle a texture of the GTA Trilogy (Definitive Edition) belongs to, from its path only.

The games keep vehicle textures in a folder of their own, named after the old model (T_admiral86body8bit256_BC). A few
sit between the street props. The HD packs leave vehicles out; the page lists them per vehicle instead, so that you make
only the ones you want. Textures that many vehicles use (wheels, lights, glass, dirt) are one entry: SHARED."""
from __future__ import annotations

import re

from plugins import gta_names

SHARED = "shared"

FOLDER_RE = re.compile(r"/(?:sanandreas/textures/gta3/vehicles|vicecity/textures/vehicle|vicecity/vehicles"
                       r"|gta3/textures/vehicles)/")
STRAY_RE = re.compile(r"/sanandreas/textures/(?:gta3|cutscene|txd|player)/")
# in the vehicle folders, but no part of a vehicle: scrapyard, docks, buildings, wrecks
NOT_VEHICLE_RE = re.compile(r"was_scrpyd|boat(?:cables|funnel|railing|side)|ballydoor|bluecab|lastrk|la_fuckcar|man_sdrm"
                            r"|recycle|prop_|trimkb|tyrecover|junk_tyre|lo_fucked|white[ab]?128|crimson64")
SHARED_STRAY_RE = re.compile(r"vehicle(?!_)|carscratch|wheels_atlas")
SUBWAY_RE = re.compile(r"sub(?:div|door|ext|floor|int|roof|seat|under)")
# what follows the model in a texture name: 86body8bit128, body256, interior128, wheel64, ...
PART = r"(?:body|cbody|interior|black|int(?=\d)|texpage|wheel|tyre|gear|chrome|bits|bag|decal|alpha|spring|pipes)"

# model names as they appear in the textures; the label comes from plugins/gta_names.py unless LABELS has one
MODELS = """
admiral ambulan angel at400 baggage bandito banshee barracks beagle benson bf400 bfinject blade blista blistac bloodra bmx
bobcat boxville bravura broadway buccaneer bullet burrito bus cabbie caddy camper cargobob cheetah clover coach comet copbike
copcarla copcarru cropdust dash deluxo dinghy dodo dozer dumper elegy enforcer esperant esperanto euros faggio fbitruck
fcr900 feltzer firetruk flash flatbed forklift fortune freeway freibox freiflat freight glendale greenwoo greenwood hermes
hotdog hotknife hotring hotrina hotrinb hunter hydra idaho infernus intruder jester jetmax journey kart kuruma landstal
launch leviathn linerun manana marquis maverick merit mesa monster monstera monsterb moonbeam mower mrwhoop mtbike mule
nebula nevada newsvan nrg500 oceanic packer patriot pcj600 peren petro petrotr pizzaboy police polmav pony predator previon
primo quad raindance rancher range rcbandit rcbaron rcgoblin rcraider rctiger rdtrain reefer regina remington rhino rio
romero rumpo rustler sabre sadler sanchez sandking savanna seasparrow securica sentinel shamal skimmer slamvan solair
sparrow speeder squalo stallion stinger stratum streak streakc stretch sultan swatvan sweeper tampa taxi topfun tornado
towtruck tractor tram trash tropic tug uranus utility vcnmav vincent virgo voodoo vortex walton washington wayfarer yankee
yosemite zr350
""".split()
LABELS = dict(x.split("=") for x in """
andromeda=Andromada|bagboxa=Baggage trailer|bagboxb=Baggage trailer|beamer=Sentinel|bloodrb=Bloodring Banger B
cement=Cement Truck|chopper=Helicopter|cityheli=Helicopter|coast=Coastguard|columb=Columbian Cartel Cruiser
combine=Combine Harvester|corpse=Manana|cuban=Cuban Hermes|diablos=Diablo Stallion|dunemaster=Dune|fbicar=FBI Car
fbirancher=FBI Rancher|firetruck=Fire Truck|gangbur=Gang Burrito|ghost=Ghost|hoods=Hoods Rumpo XL|kaufman=Kaufman Cab
lovefist=Love Fist|mafia=Mafia Sentinel|moonbm=Moonbeam|mrwhoo=Mr. Whoopee|mrwongs=Mr. Wongs|pheonix=Phoenix
policeheli=Police helicopter|policels=Police (Los Santos)|policemiami=Police|policesa=Police|ranch=Rancher
rcbarnstormer=RC Baron|rcbomb=RC Bandit|rccam=RC Cam|reminton=Remington|remintone=Remington|sabretur=Sabre Turbo
sentinal=Sentinel|spand=Spand Express|stalion=Stallion|taximiami=Taxi|vicechee=Cheetah (Vice Squad)|walt=Walton|washing=Washington
whiteheli=Helicopter|yakuza=Yakuza Stinger|yardie=Yardie Lobo|zebra=Zebra Cab
""".replace("\n", "|").strip("|").split("|"))
LABEL_OF = {**{m: gta_names.name("sa", m) for m in MODELS}, **LABELS}
MODEL_RE = re.compile(rf"(?:remap|cs)?({'|'.join(sorted(LABEL_OF, key=len, reverse=True))})(?=$|[\d_]|{PART})")


def _model(name):
    if SUBWAY_RE.match(name):
        return "Subway"
    m = MODEL_RE.match(name)
    return LABEL_OF[m[1]] if m else None


def vehicle_of(path: str) -> str | None:
    """Name of the vehicle a texture belongs to, SHARED for parts that several vehicles use, or None."""
    low = "/" + path.lower()
    name = low.rsplit("/", 1)[-1].removeprefix("t_").removesuffix("_bc")
    if NOT_VEHICLE_RE.match(name):
        return None
    if FOLDER_RE.search(low):
        return _model(name) or SHARED
    if STRAY_RE.search(low):
        if SHARED_STRAY_RE.match(name):
            return SHARED
        if re.search(r"92|\dbit|body|texpage|tyre", name):
            return _model(name)
    return None
