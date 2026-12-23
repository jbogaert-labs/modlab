"""The engine synth in GTA III and Vice City DE: which engine sound every vehicle has there (plugins.gta_engine).

Both games keep one table in the exe with, per vehicle, the number of its engine sound and of its engine bank. Both also have
an engine that no vehicle uses and that holds only silence, so nothing has to be made silent in a file. The DLL checks the
numbers below before it changes anything (addons/gta-engine/old_table.h)."""

FIRST = {"gta3": 90, "vc": 130}
SILENT = {"gta3": (293, 9), "vc": (284, 19)}
SKID = {"gta3": "Gameface/Content/GTA3/Audio/Sfx/Skid.uexp", "vc": "Gameface/Content/ViceCity/Audio/Sfx/Skid.uexp"}
_SOUNDS = {      # sound,bank of every vehicle from FIRST on
    "gta3": """286,2 285,1 292,8 290,6 285,1 289,5 288,4 290,6 290,6 285,1 285,1 287,3 286,2 288,4 288,4 287,3 288,4 289,5 285,1 285,1
        286,2 289,5 286,2 285,1 291,7 285,1 289,5 288,4 288,4 292,8 285,1 290,6 290,6 290,6 285,0 285,0 318,0 290,6 285,1 285,1 288,4
        285,0 288,4 288,4 289,5 286,2 289,5 291,7 291,7 288,4 285,0 285,0 285,1 285,1 288,4 290,6 288,4 285,1 285,1 288,4 285,1""",
    "vc": """278,13 279,14 270,5 273,8 279,14 272,7 269,0 273,8 273,8 279,14 279,14 275,10 277,12 271,6 271,6 270,5 271,6 272,7 279,14
        279,14 278,13 272,7 278,13 271,6 274,9 454,30 272,7 271,6 271,6 275,10 269,0 273,8 273,8 273,8 274,9 269,0 285,20 273,8 279,14
        279,14 271,6 424,17 279,14 273,8 269,4 272,7 269,0 269,0 286,21 275,10 269,0 269,0 269,0 269,0 269,0 273,8 271,6 280,15 269,4
        276,11 462,35 288,23 286,21 285,20 424,17 426,18 277,12 277,12 287,22 269,0 271,6 275,10 269,0 269,0 277,12 269,4 274,9 275,10
        279,14 276,11 270,5 275,10 276,11 271,6 269,0 276,11 276,11 269,0 269,0 278,13 269,4 272,7 276,11 272,0 275,10 274,9 278,13
        269,0 271,6 278,13 269,4 426,18 274,9 275,10 269,4 277,12 270,5"""}
# boats, aircraft, trains and remote-controlled toys: the games play those in another way
_NO_ENGINE = {"gta3": {120, 124, 125, 126, 131, 140, 141, 142, 143, 150},
              "vc": {136, 155, 160, 164, 165, 171, 176, 177, 180, 181, 182, 183, 184, 190, 194, 195, 199, 202, 203, 214, 217, 218, 223, 227, 231}}


def models(game: str) -> dict:
    """{model: (sound, bank)} of the vehicles that can get a sound of their own."""
    rows = [tuple(int(x) for x in e.split(",")) for e in _SOUNDS[game].split()]
    return {FIRST[game] + i: e for i, e in enumerate(rows) if FIRST[game] + i not in _NO_ENGINE[game]}
