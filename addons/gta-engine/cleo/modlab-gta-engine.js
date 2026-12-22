// ModLab engine sound (San Andreas DE): tells modlab_gta_engine.dll every frame what the player's car does. ModLab installs
// this script as CLEO/modlab-gta-engine[mem][dll].js with the DLL next to it; the [mem] and [dll] tokens give CLEO Redux
// permission to load the DLL. The script only reads. Commands: Sanny Builder library, sa_unreal.
const VERSION = 1;
const KEY = { IN_CAR: 0, MODEL: 1, SPEED: 2, THROTTLE: 3, BRAKE: 4, HEALTH: 5, DISTANCE: 6, PAN: 7, INTERIOR: 8, AIR: 9 };
const CROSS = 16, SQUARE = 14;      // throttle and brake on a controller

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\modlab_gta_engine.dll", "modlab_gta_engine.dll"]) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
    const fn = (n) => Memory.Fn.X64I32(get(n));
    return { hello: fn("modlab_engine_hello"), set: fn("modlab_engine_set"), commit: fn("modlab_engine_commit") };
  }
  return null;
}

// A command that this game version does not know is asked once and then left out; the sound works without it.
const off = {};
function ask(name, fallback, ...args) {
  if (off[name]) return fallback;
  try {
    const v = native(name, ...args);
    return v === undefined ? fallback : v;
  } catch (e) {
    off[name] = true;
    log("ModLab engine: " + name + " does not work here (" + e + ")");
    return fallback;
  }
}

function frame(dll) {
  const set = (k, v) => dll.set(k, Math.round(v) | 0);
  const me = native("GET_PLAYER_CHAR", 0);
  const car = native("IS_PLAYER_PLAYING", 0) && native("IS_CHAR_IN_ANY_CAR", me) ? native("STORE_CAR_CHAR_IS_IN_NO_SAVE", me) : 0;
  if (!car || ask("IS_CAR_IN_WATER", false, car) || native("GET_CAR_HEALTH", car) < 250) {      // out, drowned or on fire
    set(KEY.IN_CAR, 0);
    dll.commit();
    return;
  }
  set(KEY.IN_CAR, 1);
  set(KEY.MODEL, native("GET_CAR_MODEL", car));
  set(KEY.SPEED, native("GET_CAR_SPEED", car) * 1000);
  set(KEY.HEALTH, native("GET_CAR_HEALTH", car));
  set(KEY.THROTTLE, ask("GET_PAD_STATE", 0, 0, CROSS));
  set(KEY.BRAKE, ask("GET_PAD_STATE", 0, 0, SQUARE));
  set(KEY.AIR, ask("IS_CAR_IN_AIR_PROPER", false, car) ? 1 : 0);
  set(KEY.INTERIOR, ask("GET_PLAYER_IN_CAR_CAMERA_MODE", 1) === 0 ? 1 : 0);
  const cam = ask("GET_ACTIVE_CAMERA_COORDINATES", null), at = ask("GET_ACTIVE_CAMERA_POINT_AT", null);
  if (cam && at) {
    const p = native("GET_CAR_COORDINATES", car);
    const dx = p.x - cam.x, dy = p.y - cam.y, dz = p.z - cam.z, d = Math.hypot(dx, dy, dz);
    const fx = at.x - cam.x, fy = at.y - cam.y, f = Math.hypot(fx, fy);
    set(KEY.DISTANCE, Math.min(d, 1000) * 100);
    set(KEY.PAN, f > 0.01 && d > 0.5 ? (dx * fy - dy * fx) / f / d * 1000 : 0);     // positive: the car is right of the view
  } else {
    set(KEY.DISTANCE, 600);
    set(KEY.PAN, 0);
  }
  dll.commit();
}

function main() {
  const dll = load();
  if (!dll) { log("ModLab engine: modlab_gta_engine.dll not found"); return; }
  const cars = dll.hello(VERSION);
  log("ModLab engine: " + (cars >= 0 ? cars + " car(s) with their own engine sound" : "not started (" + cars + "), see modlab-gta-engine.log"));
  if (cars < 1) return;
  let failed = 0;
  while (true) {
    wait(0);
    try {
      frame(dll);
      failed = 0;
    } catch (e) {       // loading screen, player not ready yet
      if (++failed === 600) log("ModLab engine: no car data (" + e + ")");
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB_ENGINE = { KEY, frame, ask, load };
else main();
