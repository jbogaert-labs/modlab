// ModLab rain, thunder and surroundings (GTA Trilogy DE): tells modlab_gta_ambience.dll every frame where the camera is, how late it is and
// where the water lies. The DLL reads the rain and the lightning itself. ModLab installs this script as CLEO/modlab-gta-ambience[mem][dll].js with the DLL next to it; the [mem]
// and [dll] tokens give CLEO Redux permission to load the DLL. The script only reads. Commands: Sanny Builder library, sa_unreal.
// GTA III and Vice City have no commands for the camera, the water and the city: there it only tells the hour and the car.
const VERSION = 2;
const PLACES = typeof HOST === "undefined" || !/^(gta3|re3|vc|reVC)/i.test(HOST);
const KEY = { X: 0, Y: 1, Z: 2, HOUR: 3, CITY: 4, WATER: 5, WATER_DISTANCE: 6, WATER_PAN: 7, SPEED: 8, INDOORS: 9, IN_CAR: 10 };
const RINGS = [15, 50, 120], ROUND = 8;     // metres around the camera; points per ring. One point per frame

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\modlab_gta_ambience.dll", "modlab_gta_ambience.dll"]) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
    const fn = (n) => Memory.Fn.X64I32(get(n));
    return { hello: fn("modlab_ambience_hello"), set: fn("modlab_ambience_set"), commit: fn("modlab_ambience_commit") };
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
    log("ModLab surroundings: " + name + " does not work here (" + e + ")");
    return fallback;
  }
}

// The points around the camera: is there open water, is it in a city? Water also lies under the land, so it only counts
// where the ground is lower. The game gives height 0 where it has no ground in memory, such as far out at sea.
const points = [];
for (const r of RINGS) for (let i = 0; i < ROUND; i++) { const a = (i + r / 100) / ROUND * 2 * Math.PI; points.push({ dx: Math.cos(a) * r, dy: Math.sin(a) * r, r, wet: false, city: false }); }
let turn = 0, filled = false;
function look(cam) {
  const p = points[turn], x = cam.x + p.dx, y = cam.y + p.dy;
  const water = ask("GET_WATER_HEIGHT_AT_COORDS", -1000, x, y, false);
  const ground = water > -100 ? ask("GET_GROUND_Z_FOR_3D_COORD", 1000, x, y, Math.max(cam.z, water) + 60) : 1000;
  p.wet = water > -100 && (ground < water - 0.1 || ground === 0);
  if (p.r === RINGS[2]) p.city = ask("GET_CITY_FROM_COORDS", 0, x, y, cam.z) > 0;
  if (++turn === points.length) { turn = 0; filled = true; }
}

function water(view) {
  let wet = 0, near = 1000, sx = 0, sy = 0;
  for (const p of points) if (p.wet) { wet++; near = Math.min(near, p.r); sx += p.dx / p.r; sy += p.dy / p.r; }
  const fx = view.at.x - view.cam.x, fy = view.at.y - view.cam.y, f = Math.hypot(fx, fy);
  const pan = wet && f > 0.01 ? (sx * fy - sy * fx) / f / wet : 0;     // positive: right of the view
  return { share: wet / points.length, near, pan };
}

// Where the camera is; false when there is none yet.
function place(set) {
  const cam = ask("GET_ACTIVE_CAMERA_COORDINATES", null), at = ask("GET_ACTIVE_CAMERA_POINT_AT", null);
  if (!cam || !at) return false;
  const inside = ask("GET_AREA_VISIBLE", 0) !== 0;
  if (!inside) {
    if (!filled) for (let i = 0; i < points.length; i++) look(cam);
    look(cam);
  }
  const w = water({ cam, at }), city = points.filter((p) => p.city).length / ROUND;
  set(KEY.X, cam.x * 100); set(KEY.Y, cam.y * 100); set(KEY.Z, cam.z * 100);
  set(KEY.CITY, city * 1000);
  set(KEY.WATER, w.share * 1000); set(KEY.WATER_DISTANCE, w.near * 10); set(KEY.WATER_PAN, w.pan * 1000);
  set(KEY.INDOORS, inside ? 1 : 0);
  return true;
}

function frame(dll) {
  const set = (k, v) => dll.set(k, Math.round(v) | 0);
  if (PLACES && !place(set)) return;            // without a frame the sound fades out
  const t = ask("GET_TIME_OF_DAY", { hours: 12, minutes: 0 });
  set(KEY.HOUR, (t.hours + t.minutes / 60) * 100);
  const me = native("GET_PLAYER_CHAR", 0), car = native("IS_PLAYER_PLAYING", 0) && native("IS_CHAR_IN_ANY_CAR", me);
  set(KEY.IN_CAR, car ? 1 : 0);
  set(KEY.SPEED, car ? native("GET_CAR_SPEED", native("STORE_CAR_CHAR_IS_IN_NO_SAVE", me)) * 100 : 0);
  dll.commit();
}

function main() {
  const dll = load();
  if (!dll) { log("ModLab surroundings: modlab_gta_ambience.dll not found"); return; }
  const ok = dll.hello(VERSION);
  log("ModLab surroundings: " + (ok > 0 ? "started" : "not started (" + ok + ")") + ", see modlab-gta-ambience.log");
  if (ok < 1) return;
  let failed = 0;
  while (true) {
    wait(0);
    try {
      frame(dll);
      failed = 0;
    } catch (e) {       // loading screen, player not ready yet
      if (++failed === 600) log("ModLab surroundings: no data (" + e + ")");
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB_AMBIENCE = { KEY, points, frame, water, ask, load };
else main();
