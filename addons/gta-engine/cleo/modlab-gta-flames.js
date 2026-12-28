// ModLab exhaust flames (San Andreas DE): a short flame from the exhaust of a sports car with each hard pop. ModLab installs this
// script as CLEO/modlab-gta-flames[mem][dll].js together with the engine sound.
//
// modlab_gta_engine.dll makes the pops and counts the hard ones; this script reads that count and shows the game's own muzzle
// flash at the back of the car for some three frames (one flash can be gone within a frame at 20 frames a second). It is only a
// picture: no fire, no damage, nothing in the save, and nothing is written to memory. Without this file the pops stay.
const FX = "gunflash";          // an effect of the game itself
const SHOW = 100, GONE = 500;   // ms: the flame stops, and is removed from the game
const APART = 60, MOST = 8;     // ms between two flames; never more effects at the same time
const AGAIN = [45, 95];         // ms: the flash is lit again, so that one flame is seen for about three frames
// Where the exhaust is, from the size of the car: under the rear bumper, on both sides. Good enough for a flash of a tenth of a second.
const SIDE = 0.27, UP = 0.27, BEHIND = 0.05;   // part of the width; metres above the lowest point; metres behind the car
function exhausts(size) {       // GET_MODEL_DIMENSIONS: the lowest corner and the highest one. A car reaches farther back than down
  const x = (size.right - size.left) * SIDE, y = Math.min(size.bottom, size.back) - BEHIND, z = Math.max(size.bottom, size.back) + UP;
  return [x, -x].map((side) => ({ x: side, y, z }));
}

function makeFlames(nat, count, note) {
  let last = -1, clock = -1, shown = -1e9, live = [], none = false, todo = [];
  const drop = (e) => { nat("STOP_FX_SYSTEM", e.f); nat("KILL_FX_SYSTEM_NOW", e.f); };
  function flame(t, car, x, y, z) {
    while (live.length >= MOST) drop(live.shift());
    const f = nat("CREATE_FX_SYSTEM_ON_CAR_WITH_DIRECTION", FX, car, x, y, z, 0, -1, 0, true);
    if (!(f > 0)) { if (!none) { none = true; note("the effect is not there"); } return; }
    live.push({ f, at: t, off: false });
    nat("PLAY_FX_SYSTEM", f);
  }
  function tick(t) {            // every frame, t in ms
    if (t < clock) { live = []; todo = []; }   // another save: the effects are gone with it
    clock = t;
    live = live.filter((e) => {
      if (t - e.at >= GONE) { drop(e); return false; }
      if (!e.off && t - e.at >= SHOW) { e.off = true; nat("STOP_FX_SYSTEM", e.f); }
      return true;
    });
    const n = count(), fresh = last >= 0 && n !== last;
    last = n;
    if (fresh && t - shown >= APART) { shown = t; todo = [t, ...AGAIN.map((a) => t + a)]; }
    if (!todo.length || todo[0] > t) return;
    todo.shift();
    if (!nat("IS_PLAYER_PLAYING", 0)) { todo = []; return; }
    const me = nat("GET_PLAYER_CHAR", 0);
    if (!nat("IS_CHAR_IN_ANY_CAR", me)) return;
    const car = nat("STORE_CAR_CHAR_IS_IN_NO_SAVE", me);
    for (const e of exhausts(nat("GET_MODEL_DIMENSIONS", nat("GET_CAR_MODEL", car)))) flame(t, car, e.x, e.y, e.z);
  }
  return { tick, live: () => live.length };
}

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\modlab_gta_engine.dll", "modlab_gta_engine.dll"]) {
    try {
      const lib = DynamicLibrary.Load(p);
      if (lib) return Memory.Fn.X64I32((lib.getProcedure || lib.GetProcedure).call(lib, "modlab_engine_flames"));
    } catch (e) { /* the next place */ }
  }
  return null;
}

function main() {
  const note = (s) => log("ModLab flames: " + s), count = load();
  if (!count) return note("this engine sound has no pops, nothing to show");
  const flames = makeFlames(native, count, note);
  note("ready");
  let wrong = 0;
  while (true) {
    wait(0);
    try { flames.tick(native("GET_GAME_TIMER")); wrong = 0; } catch (e) {
      if (++wrong === 1) note("went wrong: " + e);
      if (wrong > 200) return note("stopped");
    }
  }
}
if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { makeFlames, exhausts, MOST };
else main();
