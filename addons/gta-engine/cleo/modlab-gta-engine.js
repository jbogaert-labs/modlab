// ModLab engine sound (San Andreas DE): tells modlab_gta_engine.dll every frame what the player's car and cars nearby do. ModLab installs
// this script as CLEO/modlab-gta-engine[mem][dll].js with the DLL next to it; the [mem] and [dll] tokens give CLEO Redux
// permission to load the DLL. The script only reads. Commands: Sanny Builder library, sa_unreal.
const VERSION = 7;
const KEY = { IN_CAR: 0, MODEL: 1, SPEED: 2, THROTTLE: 3, BRAKE: 4, HEALTH: 5, DISTANCE: 6, PAN: 7, INTERIOR: 8, AIR: 9, ID: 10, SLIDE: 11, QUIET: 12 };
const SLOT = 32, OTHERS = 24, RANGE = 90, SEARCHES = 3;     // keys per car, other cars at once, metres
const CROSS = 16, SQUARE = 14;      // throttle and brake on a controller

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\modlab_gta_engine.dll", "modlab_gta_engine.dll"]) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
    const fn = (n) => Memory.Fn.X64I32(get(n));
    return { hello: fn("modlab_engine_hello"), set: fn("modlab_engine_set"), commit: fn("modlab_engine_commit"), tick: fn("modlab_engine_tick"), has: fn("modlab_engine_has") };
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

// Vehicles without car tyres on the road: boats, aircraft, bikes, trains, trailers, remote-controlled toys, tank and hovercraft.
const NO_TYRES = new Set([417, 425, 430, 432, 435, 441, 446, 447, 448, 449, 450, 452, 453, 454, 460, 461, 462, 463, 464, 465, 468, 469, 472, 473,
  476, 481, 484, 487, 488, 493, 497, 501, 509, 510, 511, 512, 513, 519, 520, 521, 522, 523, 537, 538, 539, 548, 553, 563, 564, 569, 570, 577,
  581, 584, 586, 590, 591, 592, 593, 594, 595, 606, 607, 608, 610, 611]);
// How loud the engines may be, in percent: silent in a cutscene and while the screen fades, soft while the player has no control.
function quiet() {
  if (ask("HAS_CUTSCENE_LOADED", false) || ask("GET_FADING_STATUS", false)) return 0;
  return ask("IS_PLAYER_CONTROL_ON", true, 0) ? 100 : 35;
}
// Speed sideways in m/s: how far the tyres slip in a bend. -1 for a vehicle without car tyres.
function slide(car, model, speed) {
  if (NO_TYRES.has(model)) return -1;
  const v = ask("GET_CAR_SPEED_VECTOR", null, car), h = ask("GET_CAR_HEADING", null, car);
  if (!v || h === null) return 0;
  const size = Math.hypot(v.x, v.y, v.z), a = h * Math.PI / 180;        // only the direction: its unit does not matter
  return size > 0.01 ? Math.abs(v.x * Math.cos(a) + v.y * Math.sin(a)) / size * Math.abs(speed) : 0;
}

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

// Other cars. The game keeps its vehicles in one list in memory, with a byte per place that says if it is taken; place and byte
// together are the number that the commands use. This only reads that list, four times a second, and asks the game about each car.
// The place of that list in the two builds of the game that were measured, by the time stamp of the exe: Rockstar Games Launcher and
// Epic Games Store. Any other build uses the search below.
const POOLS = { 0x66fc70b2: 0x572b598, 0x66fc8849: 0x572b5c0 }, IMAGE_SIZE = 0x5ca4400, LOOK = 5;      // LOOK: frames between two looks
let blind = false;
function list() {                               // the numbers of all vehicles, or null when the list is not where we expect it
  if (blind) return null;
  try {
    const pointer = (at, image) => {
      const lo = Memory.ReadI32(at, false, image) >>> 0, hi = Memory.ReadI32(at + 4, false, image);
      return hi > 0 && hi < 0x7fff ? hi * 0x100000000 + lo : 0;
    };
    const pe = Memory.ReadI32(0x3c, false, true), pool = Memory.ReadI32(pe + 0x50, false, true) === IMAGE_SIZE ? POOLS[Memory.ReadI32(pe + 8, false, true)] : 0;
    if (!pool) { blind = true; return null; }
    const p = pointer(pool, true), flags = p && pointer(p + 8, false), size = p ? Memory.ReadI32(p + 16, false, false) : 0, out = [];
    if (!p) return [];                          // no game yet
    if (!flags || size < 20 || size > 2000) { blind = true; log("ModLab engine: the list of vehicles is not where it should be, searching instead"); return null; }
    for (let i = 0; i < size; i++) { const flag = Memory.ReadU8(flags + i, false, false); if (flag < 0x80) out.push(i * 256 + flag); }
    return out;
  } catch (e) { blind = true; log("ModLab engine: no list of vehicles (" + e + "), searching instead"); return null; }
}
// Without that list: the game gives one car of a model within a circle. So every frame asks for a few models in a circle
// somewhere around the camera; a car that was found is followed until it is gone or far away.
const seen = new Map();             // car -> { model, slot }
let models = [], checked = 0, turn = 0, clock = 0;
function find(dll, mine, cam) {
  if (clock >= checked) {           // the synth can be switched on and off during the game
    checked = clock + 100;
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
  const look = clock % LOOK === 1, all = view && look ? list() : null;
  if (all) for (const car of all) {
    if (car === mine || seen.has(car) || !native("DOES_VEHICLE_EXIST", car)) continue;
    const model = native("GET_CAR_MODEL", car);
    if (dll.has(model)) seen.set(car, { model, slot: 0 });
  }
  if (view && blind) for (let i = 0; i < SEARCHES; i++) find(dll, mine, view.cam);
  if (look || !view) choose(mine, view);
  for (let s = 1; s <= OTHERS; s++) tell(dll, s, view);
}
// Which cars are heard: the nearest ones with a driver. A car keeps its place for as long as it is one of them.
let taken = {};
function choose(mine, view) {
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
  taken = {};
  for (const n of near) if (n.c.slot) taken[n.c.slot] = n;
  for (const n of near) for (let s = 1; !n.c.slot; s++) if (!taken[s]) { taken[s] = n; n.c.slot = s; }
}
const told = {};
function tell(dll, s, view) {
  const set = (k, v) => dll.set(k + s * SLOT, Math.round(v) | 0);
  let n = taken[s];
  if (n && !native("DOES_VEHICLE_EXIST", n.car)) { seen.delete(n.car); delete taken[s]; n = null; }
  if (!n) { if (told[s]) { told[s] = 0; set(KEY.IN_CAR, 0); } return; }
  if (told[s] !== n.car || (clock + s) % LOOK === 0) {      // what hardly changes: once in a while
    if (told[s] !== n.car) { set(KEY.ID, n.car); set(KEY.MODEL, n.c.model); }
    set(KEY.HEALTH, native("GET_CAR_HEALTH", n.car));
    set(KEY.AIR, ask("IS_CAR_IN_AIR_PROPER", false, n.car) ? 1 : 0);
    set(KEY.IN_CAR, 1);
    told[s] = n.car;
  }
  set(KEY.SPEED, native("GET_CAR_SPEED", n.car) * 1000);
  place(set, n.car, view);
}

function frame(dll) {
  const set = (k, v) => dll.set(k, Math.round(v) | 0);
  const me = native("GET_PLAYER_CHAR", 0);
  const mine = native("IS_PLAYER_PLAYING", 0) && native("IS_CHAR_IN_ANY_CAR", me) ? native("STORE_CAR_CHAR_IS_IN_NO_SAVE", me) : 0;
  const cam = ask("GET_ACTIVE_CAMERA_COORDINATES", null), at = ask("GET_ACTIVE_CAMERA_POINT_AT", null);
  const view = cam && at ? { cam, at } : null;
  set(KEY.QUIET, quiet());
  if (mine && usable(mine)) {
    set(KEY.IN_CAR, 1);
    set(KEY.ID, mine);
    const model = native("GET_CAR_MODEL", mine), speed = native("GET_CAR_SPEED", mine), side = slide(mine, model, speed);
    set(KEY.MODEL, model);
    set(KEY.SPEED, speed * 1000);
    set(KEY.SLIDE, side < 0 ? -1 : side * 1000);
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

// What the player has to know: never silently without the engine sounds.
const SAY = {
  1: "Engine sound: ON", 2: "Engine sound: OFF, the game has its own sound",
  3: "Engine sound is waiting: the game crashed 3 times in a row. Switch it on with F10",
  4: "Engine sound stopped because of an error. Switch it on with F10",
  5: "Engine sound: no sound output found. It comes back by itself",
};
let waiting = [];
function tick(dll) {                    // keeps a message until the player can see it
  const code = dll.tick();
  if (code === 1 || code === 2) waiting = [];
  if (code) { log("ModLab engine: " + SAY[code]); waiting.push(SAY[code]); }
  if (!waiting.length) return;
  try {
    if (native("IS_PLAYER_PLAYING", 0) && !ask("GET_FADING_STATUS", false) && !ask("HAS_CUTSCENE_LOADED", false)) showTextBox(waiting.shift());
  } catch (e) { /* no player yet: later */ }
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
    tick(dll);
    try {
      frame(dll);
      failed = 0;
    } catch (e) {       // loading screen, player not ready yet
      if (++failed === 600) log("ModLab engine: no car data (" + e + ")");
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB_ENGINE = { KEY, SLOT, OTHERS, seen, frame, tick, ask, load };
else main();
