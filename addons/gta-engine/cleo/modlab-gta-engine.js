// ModLab engine sound (GTA Trilogy DE): tells modlab_gta_engine.dll every frame what the player's car and cars nearby do. ModLab installs
// this script as CLEO/modlab-gta-engine[mem][dll].js with the DLL next to it; the [mem] and [dll] tokens give CLEO Redux
// permission to load the DLL. The script only reads. Commands: Sanny Builder library, sa_unreal, vc_unreal and gta3_unreal.
const VERSION = 3;
const KEY = { IN_CAR: 0, MODEL: 1, SPEED: 2, THROTTLE: 3, BRAKE: 4, HEALTH: 5, DISTANCE: 6, PAN: 7, INTERIOR: 8, AIR: 9, ID: 10, SLIDE: 11 };
const SLOT = 32, OTHERS = 6, RANGE = 90;     // keys per car, other cars at once, metres
const CROSS = 16, SQUARE = 14;      // throttle and brake on a controller

// The three games. first, last: the vehicle models. noTyres: vehicles without car tyres on the road: boats, aircraft, bikes, trains,
// trailers, remote-controlled toys, tank and hovercraft. San Andreas knows more commands (rich): GTA III and Vice City do not
// tell where the camera is or which way a car moves, and only commands that they are known to have are used there.
const GAMES = {
  sa: { first: 400, last: 611, rich: true, traffic: true, noTyres: [417, 425, 430, 432, 435, 441, 446, 447, 448, 449, 450, 452, 453, 454, 460, 461, 462, 463,
    464, 465, 468, 469, 472, 473, 476, 481, 484, 487, 488, 493, 497, 501, 509, 510, 511, 512, 513, 519, 520, 521, 522, 523, 537, 538, 539,
    548, 553, 563, 564, 569, 570, 577, 581, 584, 586, 590, 591, 592, 593, 594, 595, 606, 607, 608, 610, 611] },
  vc: { first: 130, last: 239, traffic: true, noTyres: [136, 155, 160, 162, 164, 165, 166, 171, 176, 177, 178, 180, 181, 182, 183, 184, 190, 191, 192, 193,
    194, 195, 198, 199, 202, 203, 214, 217, 218, 223, 227, 231] },
  gta3: { first: 90, last: 159, noTyres: [120, 122, 124, 125, 126, 131, 140, 141, 142, 143, 150] },
};
const HOST_NAME = String(typeof HOST === "undefined" ? "" : HOST).toLowerCase();
const GAME = GAMES[/^(gta3|re3)/.test(HOST_NAME) ? "gta3" : /^(vc|revc)/.test(HOST_NAME) ? "vc" : "sa"];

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

const NO_TYRES = new Set(GAME.noTyres);
// Speed sideways in m/s: how far the tyres slip in a bend. -1 for a vehicle without car tyres.
function slide(car, model, speed) {
  if (NO_TYRES.has(model)) return -1;
  const h = ask("GET_CAR_HEADING", null, car);
  if (h === null) return 0;
  if (!GAME.rich) return slideByPlace(car, h, speed);
  const v = ask("GET_CAR_SPEED_VECTOR", null, car);
  return v ? sideways(v.x, v.y, Math.hypot(v.x, v.y, v.z), h, speed) : 0;
}
// Only the direction of (x, y) counts, its unit does not matter.
function sideways(x, y, size, heading, speed) {
  const a = heading * Math.PI / 180;
  return size > 0.01 ? Math.abs(x * Math.cos(a) + y * Math.sin(a)) / size * Math.abs(speed) : 0;
}
// Without a speed vector: the way the car went over the last frames, compared with where it pointed halfway.
const TRAIL = 7;
let trail = [], trailCar = 0;
function slideByPlace(car, heading, speed) {
  if (car !== trailCar) { trail = []; trailCar = car; }
  const p = native("GET_CAR_COORDINATES", car);
  trail.push({ x: p.x, y: p.y, heading });
  if (trail.length > TRAIL) trail.shift();
  const from = trail[0], dx = p.x - from.x, dy = p.y - from.y, size = Math.hypot(dx, dy);
  if (trail.length < TRAIL || size < 0.15 || size > 15) return 0;       // just got in, nearly still, or put somewhere else
  return sideways(dx, dy, size, trail[TRAIL >> 1].heading, speed);
}

// Is this still a car? The older games stop when they are asked something about a car that is gone.
const exists = (car) => (GAME.rich ? native("DOES_VEHICLE_EXIST", car) : !native("IS_CAR_DEAD", car));
// A button of the controller, 0 to 255.
const button = (id) => (GAME.rich ? ask("GET_PAD_STATE", 0, 0, id) : ask("IS_BUTTON_PRESSED", false, 0, id) ? 255 : 0);

// The camera: { cam, at }. GTA III and Vice City do not tell: there the player listens, looking where he faces.
function viewOf(me, mine) {
  if (GAME.rich) {
    const cam = ask("GET_ACTIVE_CAMERA_COORDINATES", null), at = ask("GET_ACTIVE_CAMERA_POINT_AT", null);
    return cam && at ? { cam, at } : null;
  }
  if (!me) return null;
  const cam = mine ? native("GET_CAR_COORDINATES", mine) : ask("GET_CHAR_COORDINATES", null, me), h = mine ? ask("GET_CAR_HEADING", null, mine) : null;
  if (!cam) return null;
  const a = (h || 0) * Math.PI / 180;           // on foot the camera turns freely: no left and right then
  return { cam, at: h === null ? cam : { x: cam.x - Math.sin(a), y: cam.y + Math.cos(a), z: cam.z } };
}

// Another car of this model within r metres of a point, or -1. GTA III has no command for it that leaves the traffic alone.
function search(x, y, z, r, model) {
  return GAME.rich ? ask("GET_RANDOM_CAR_IN_SPHERE_NO_SAVE", -1, x, y, z, r, model)
    : ask("GET_RANDOM_CAR_OF_TYPE_IN_AREA_NO_SAVE", -1, x - r, y - r, x + r, y + r, model);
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

// Other cars. The game cannot list its cars, it only gives one of a model within a circle. So every frame asks for one
// model in a circle somewhere around the camera; a car that was found is followed until it is gone or far away.
const seen = new Map();             // car -> { model, slot }
let models = [], checked = 0, turn = 0, clock = 0;
function find(dll, mine, cam) {
  if (!GAME.traffic) return;
  if (clock >= checked) {           // the synth can be switched on and off during the game
    checked = clock + 120;
    models = [];
    for (let m = GAME.first; m <= GAME.last; m++) if (dll.has(m)) models.push(m);
  }
  if (!models.length) { seen.clear(); return; }
  const model = models[turn++ % models.length], r = 8 + Math.random() * (RANGE - 8), a = Math.random() * 6.2832, off = Math.random() * (RANGE - r);
  const car = search(cam.x + Math.cos(a) * off, cam.y + Math.sin(a) * off, cam.z, r, model);
  if (car > 0 && car !== mine && !seen.has(car)) seen.set(car, { model, slot: 0 });
}
function others(dll, mine, view) {
  clock++;
  if (view) find(dll, mine, view.cam);
  const near = [];
  for (const [car, c] of seen) {
    if (!view || car === mine || !exists(car) || native("GET_CAR_MODEL", car) !== c.model) { seen.delete(car); continue; }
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
  const me = native("IS_PLAYER_PLAYING", 0) ? native("GET_PLAYER_CHAR", 0) : 0;
  const mine = me && native("IS_CHAR_IN_ANY_CAR", me) ? native("STORE_CAR_CHAR_IS_IN_NO_SAVE", me) : 0;
  const view = viewOf(me, mine);
  if (mine && usable(mine)) {
    set(KEY.IN_CAR, 1);
    set(KEY.ID, mine);
    const model = native("GET_CAR_MODEL", mine), speed = native("GET_CAR_SPEED", mine), side = slide(mine, model, speed);
    set(KEY.MODEL, model);
    set(KEY.SPEED, speed * 1000);
    set(KEY.SLIDE, side < 0 ? -1 : side * 1000);
    set(KEY.HEALTH, native("GET_CAR_HEALTH", mine));
    set(KEY.THROTTLE, button(CROSS));
    set(KEY.BRAKE, button(SQUARE));
    set(KEY.AIR, ask("IS_CAR_IN_AIR_PROPER", false, mine) ? 1 : 0);
    set(KEY.INTERIOR, GAME.rich && ask("GET_PLAYER_IN_CAR_CAMERA_MODE", 1) === 0 ? 1 : 0);
    place(set, mine, GAME.rich ? view : null);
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
