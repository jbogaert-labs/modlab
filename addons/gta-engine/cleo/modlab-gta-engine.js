// ModLab engine sound (San Andreas DE): tells modlab_gta_engine.dll every frame what the player's car and cars nearby do. ModLab installs
// this script as CLEO/modlab-gta-engine[mem][dll].js with the DLL next to it; the [mem] and [dll] tokens give CLEO Redux
// permission to load the DLL. The script only reads. Commands: Sanny Builder library, sa_unreal.
const VERSION = 2;
const KEY = { IN_CAR: 0, MODEL: 1, SPEED: 2, THROTTLE: 3, BRAKE: 4, HEALTH: 5, DISTANCE: 6, PAN: 7, INTERIOR: 8, AIR: 9, ID: 10 };
const SLOT = 32, OTHERS = 6, RANGE = 90;     // keys per car, other cars at once, metres
const CROSS = 16, SQUARE = 14;      // throttle and brake on a controller

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\modlab_gta_engine.dll", "modlab_gta_engine.dll"]) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
    const fn = (n) => Memory.Fn.X64I32(get(n));
    return { hello: fn("modlab_engine_hello"), set: fn("modlab_engine_set"), commit: fn("modlab_engine_commit"), has: fn("modlab_engine_has") };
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

const usable = (car) => !ask("IS_CAR_IN_WATER", false, car) && native("GET_CAR_HEALTH", car) >= 250;     // not drowned or on fire

// Where a car is, seen from the camera.
function place(set, car, view) {
  if (!view) { set(KEY.DISTANCE, 600); set(KEY.PAN, 0); return 6; }
  const p = native("GET_CAR_COORDINATES", car), { cam, at } = view;
  const dx = p.x - cam.x, dy = p.y - cam.y, dz = p.z - cam.z, d = Math.hypot(dx, dy, dz);
  const fx = at.x - cam.x, fy = at.y - cam.y, f = Math.hypot(fx, fy);
  set(KEY.DISTANCE, Math.min(d, 1000) * 100);
  set(KEY.PAN, f > 0.01 && d > 0.5 ? (dx * fy - dy * fx) / f / d * 1000 : 0);     // positive: the car is right of the view
  return d;
}

// Other cars. The game cannot list its cars, it only gives one of a model within a circle. So every frame asks for one
// model in a circle somewhere around the camera; a car that was found is followed until it is gone or far away.
const seen = new Map();             // car -> { model, slot }
let models = [], checked = 0, turn = 0, clock = 0;
function find(dll, mine, cam) {
  if (clock >= checked) {           // the synth can be switched on and off during the game
    checked = clock + 120;
    models = [];
    for (let m = 400; m < 612; m++) if (dll.has(m)) models.push(m);
  }
  if (!models.length) { seen.clear(); return; }
  const model = models[turn++ % models.length], r = 8 + Math.random() * (RANGE - 8), a = Math.random() * 6.2832, off = Math.random() * (RANGE - r);
  const car = ask("GET_RANDOM_CAR_IN_SPHERE_NO_SAVE", -1, cam.x + Math.cos(a) * off, cam.y + Math.sin(a) * off, cam.z, r, model);
  if (car > 0 && car !== mine && !seen.has(car)) seen.set(car, { model, slot: 0 });
}
function others(dll, mine, view) {
  clock++;
  if (view) find(dll, mine, view.cam);
  const near = [];
  for (const [car, c] of seen) {
    if (!view || car === mine || !native("DOES_VEHICLE_EXIST", car) || native("GET_CAR_MODEL", car) !== c.model) { seen.delete(car); continue; }
    const p = native("GET_CAR_COORDINATES", car), d = Math.hypot(p.x - view.cam.x, p.y - view.cam.y, p.z - view.cam.z);
    if (d > RANGE * 1.2) { seen.delete(car); continue; }
    if (ask("GET_DRIVER_OF_CAR", -1, car) > 0 && usable(car)) near.push({ car, c, d: c.slot ? d * 0.8 : d });     // parked: engine off
    else c.slot = 0;
  }
  near.sort((a, b) => a.d - b.d);
  for (const n of near.splice(OTHERS)) n.c.slot = 0;
  const taken = {};
  for (const n of near) if (n.c.slot) taken[n.c.slot] = n;
  for (const n of near) for (let s = 1; !n.c.slot; s++) if (!taken[s]) { taken[s] = n; n.c.slot = s; }
  for (let s = 1; s <= OTHERS; s++) {
    const set = (k, v) => dll.set(k + s * SLOT, Math.round(v) | 0), n = taken[s];
    set(KEY.IN_CAR, n ? 1 : 0);
    if (!n) continue;
    set(KEY.ID, n.car);
    set(KEY.MODEL, n.c.model);
    set(KEY.SPEED, native("GET_CAR_SPEED", n.car) * 1000);
    set(KEY.HEALTH, native("GET_CAR_HEALTH", n.car));
    set(KEY.AIR, ask("IS_CAR_IN_AIR_PROPER", false, n.car) ? 1 : 0);
    place(set, n.car, view);
  }
}

function frame(dll) {
  const set = (k, v) => dll.set(k, Math.round(v) | 0);
  const me = native("GET_PLAYER_CHAR", 0);
  const mine = native("IS_PLAYER_PLAYING", 0) && native("IS_CHAR_IN_ANY_CAR", me) ? native("STORE_CAR_CHAR_IS_IN_NO_SAVE", me) : 0;
  const cam = ask("GET_ACTIVE_CAMERA_COORDINATES", null), at = ask("GET_ACTIVE_CAMERA_POINT_AT", null);
  const view = cam && at ? { cam, at } : null;
  if (mine && usable(mine)) {
    set(KEY.IN_CAR, 1);
    set(KEY.ID, mine);
    set(KEY.MODEL, native("GET_CAR_MODEL", mine));
    set(KEY.SPEED, native("GET_CAR_SPEED", mine) * 1000);
    set(KEY.HEALTH, native("GET_CAR_HEALTH", mine));
    set(KEY.THROTTLE, ask("GET_PAD_STATE", 0, 0, CROSS));
    set(KEY.BRAKE, ask("GET_PAD_STATE", 0, 0, SQUARE));
    set(KEY.AIR, ask("IS_CAR_IN_AIR_PROPER", false, mine) ? 1 : 0);
    set(KEY.INTERIOR, ask("GET_PLAYER_IN_CAR_CAMERA_MODE", 1) === 0 ? 1 : 0);
    place(set, mine, view);
  } else set(KEY.IN_CAR, 0);
  others(dll, mine, view);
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

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB_ENGINE = { KEY, SLOT, OTHERS, seen, frame, ask, load };
else main();
