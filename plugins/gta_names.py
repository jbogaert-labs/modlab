"""Names of the San Andreas vehicles as the game shows them, for the model names that do not read like them (rdtrain is
the Roadtrain). Models that are not listed are simply written with a capital."""
from __future__ import annotations

SA = dict(x.split("=") for x in """
ambulan=Ambulance|androm=Andromada|artict1=Trailer (articulated 1)|artict2=Trailer (articulated 2)
artict3=Trailer (articulated 3)|at400=AT-400|bagboxa=Baggage trailer A|bagboxb=Baggage trailer B|bfinject=BF Injection
bf400=BF-400|blistac=Blista Compact|bloodra=Bloodring Banger A|bmx=BMX|buccanee=Buccaneer|coastg=Coastguard
combine=Combine Harvester|copbike=HPV1000 (police bike)|copcarla=Police (Los Santos)|copcarru=Police Ranger
copcarsf=Police (San Fierro)|copcarvg=Police (Las Venturas)|cropdust=Cropduster|dft30=DFT-30|duneride=Dune
esperant=Esperanto|farmtr1=Farm trailer|fbiranch=FBI Rancher|fbitruck=FBI Truck|fcr900=FCR-900|firela=Fire Truck (ladder)
firetruk=Fire Truck|freibox=Freight box car|freiflat=Freight flat car|glenshit=Glendale (wrecked)|greenwoo=Greenwood
hotrina=Hotring Racer A|hotrinb=Hotring Racer B|hotring=Hotring Racer|landstal=Landstalker|leviathn=Leviathan
linerun=Linerunner|mrwhoop=Mr. Whoopee|mtbike=Mountain Bike|newsvan=Newsvan|nrg500=NRG-500|pcj600=PCJ-600|peren=Perennial
petro=Tanker|petrotr=Trailer (tanker)|polmav=Police Maverick|raindanc=Raindance|rcbandit=RC Bandit|rcbaron=RC Baron
rccam=RC Cam|rcgoblin=RC Goblin|rcraider=RC Raider|rctiger=RC Tiger|rdtrain=Roadtrain|remingtn=Remington
rnchlure=Rancher (Lure)|sadlshit=Sadler (wrecked)|seaspar=Seasparrow|securica=Securicar|streakc=Streak carriage
stunt=Stuntplane|supergt=Super GT|swatvan=S.W.A.T.|topfun=Berkley's RC Van|trash=Trashmaster|tugstair=Tug stairs
utility=Utility Van|utiltr1=Utility trailer|vcnmav=News Chopper|monstera=Monster A|monsterb=Monster B|zr350=ZR-350
""".replace("\n", "|").strip("|").split("|"))


def name(game: str, model: str) -> str:
    """Name to show for a model of a game."""
    return (SA.get(model.lower()) if game == "sa" else None) or model.capitalize()
