// ModLab speedometer (San Andreas DE): loads modlab_gta_dash.addon64 and tells it every frame what the player drives. ModLab
// installs this script as CLEO/modlab-gta-dash[mem][dll].js; the [mem] and [dll] tokens give CLEO Redux permission to load the
// add-on. The script only reads. Commands: Sanny Builder library, sa_unreal.
const VERSION = 1, NAME = "modlab_gta_dash.addon64";
const KIND = { SPEED_ONLY: 0, CAR: 1, BIKE: 2, HEAVY: 3 };      // same as in dash_core.h

// Vehicles without a gearbox to show: boats, aircraft, bicycles, trains, remote-controlled toys and the hovercraft.
const NO_GEARS = new Set([417, 425, 430, 441, 446, 447, 449, 452, 453, 454, 460, 464, 465, 469, 472, 473, 476, 481, 484, 487, 488, 493, 497,
  501, 509, 510, 511, 512, 513, 519, 520, 537, 538, 539, 548, 553, 563, 564, 577, 592, 593, 594, 595]);
const BIKES = new Set([448, 461, 462, 463, 468, 521, 522, 523, 581, 586]);
const TRUCKS = new Set([403, 406, 407, 408, 414, 427, 431, 432, 433, 437, 443, 455, 456, 486, 498, 499, 514, 515, 524, 532, 544, 573, 578]);
const kind = (model) => (NO_GEARS.has(model) ? KIND.SPEED_ONLY : BIKES.has(model) ? KIND.BIKE : TRUCKS.has(model) ? KIND.HEAVY : KIND.CAR);

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + NAME, NAME]) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
    const fn = (n) => Memory.Fn.X64I32(get(n));
    return { hello: fn("modlab_dash_hello"), frame: fn("modlab_dash_frame") };
  }
  return null;
}

// A command that this game version does not know is asked once and then left out; the dial works without it.
const off = {};
function ask(name, fallback, ...args) {
  if (off[name]) return fallback;
  try {
    const v = native(name, ...args);
    return v === undefined ? fallback : v;
  } catch (e) {
    off[name] = true;
    log("ModLab speedometer: " + name + " does not work here (" + e + ")");
    return fallback;
  }
}

function backwards(car) {
  const v = ask("GET_CAR_SPEED_VECTOR", null, car), h = ask("GET_CAR_HEADING", null, car);
  if (!v || h === null) return false;
  const a = h * Math.PI / 180, ahead = v.y * Math.cos(a) - v.x * Math.sin(a);
  return ahead < -0.7 * Math.hypot(v.x, v.y);       // a slide is not reversing
}

function frame(dll) {
  const me = native("GET_PLAYER_CHAR", 0);
  // no dial in a cutscene, while the game takes the controls away
  const drives = native("IS_PLAYER_PLAYING", 0) && native("IS_CHAR_IN_ANY_CAR", me) && ask("IS_PLAYER_CONTROL_ON", true, 0);
  if (!drives) { dll.frame(-1, 0, 0, 0); return; }
  const car = native("STORE_CAR_CHAR_IS_IN_NO_SAVE", me), speed = native("GET_CAR_SPEED", car);
  const back = Math.abs(speed) > 0.5 && backwards(car), air = ask("IS_CAR_IN_AIR_PROPER", false, car);
  dll.frame(kind(native("GET_CAR_MODEL", car)), car, Math.round(speed * 1000) | 0, (back ? 1 : 0) + (air ? 2 : 0));
}

function main() {
  const dll = load();
  if (!dll) { log("ModLab speedometer: " + NAME + " not found or refused"); return; }
  if (!dll.hello(VERSION)) { log("ModLab speedometer: script and add-on do not fit, install it again with ModLab"); while (true) wait(60000); }
  log("ModLab speedometer: ready");
  let failed = 0;
  while (true) {
    wait(0);
    try {
      frame(dll);
      failed = 0;
    } catch (e) {       // loading screen, player not ready yet
      if (++failed === 600) log("ModLab speedometer: no vehicle data (" + e + ")");
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB_DASH = { KIND, kind, frame };
else main();
