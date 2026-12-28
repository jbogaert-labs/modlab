// ModLab shelter (San Andreas DE): looks up from the camera while it rains, so that it stays dry under
// bridges, in tunnels and under roofs. Then it looks ahead for the place where the roof ends: there it keeps raining.
// modlab_gta_shelter.dll passes that on to the game and to the rain sound. ModLab installs this as
// CLEO/modlab-gta-shelter[mem][dll].js; the tokens give CLEO Redux permission to load the DLL.
const VERSION = 2;
const UP = 90, APART = 1.3;         // metres: how high to look, and half the distance between the two looks (a sign or a lamp is no roof)
const SIDES = [0, -15, 15, -30, 30].map((g) => [Math.cos(g * Math.PI / 180), Math.sin(g * Math.PI / 180)]);     // directions in view
const STEPS = [2.5, 5, 7.5, 10, 13, 16, 20, 25, 30, 40, 50, 65];      // metres ahead
const LOOKS = 4, OLD = 1500, DEEP = 30;                               // looks per frame; ms; metres
const DEEP_AFTER = 1000, DRY_IN = 2000, WET_IN = 1500;     // ms

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\modlab_gta_shelter.dll", "modlab_gta_shelter.dll"]) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib), fn = (n) => Memory.Fn.X64I32(get("modlab_shelter_" + n));
    return { hello: fn("hello"), busy: fn("busy"), set: fn("set") };
  }
  return null;
}

// Buildings and objects, not cars or people.
const clear = (a, b) => native("IS_LINE_OF_SIGHT_CLEAR", a.x, a.y, a.z, b.x, b.y, b.z, true, false, false, true, false) === true;

const NEW = () => ({ near: false, dir: { x: 0, y: 1 }, turn: 0, looks: 0, ray: 0, step: 0, low: 0, high: 0, ends: SIDES.map(() => null),
                     start: 0, outside: true, since: 0, dry: 0, at: 0 });
let s = NEW();

const seen = (a, b) => { s.looks++; return clear(a, b); };
const up = (p) => seen(p, { x: p.x, y: p.y, z: p.z + UP });           // nothing above
function roof(p) {
  for (const k of [-APART, APART]) if (up({ x: p.x + s.dir.x * k, y: p.y + s.dir.y * k, z: p.z })) return false;
  return true;
}

// Is it open to the sky there, and in view? A road can go up on the way out, so also a little higher. Beside a tunnel, or inside a
// building, nothing may be above either; that is what the look from the camera is for.
function open(cam, d) {
  const [c, k] = SIDES[s.ray], x = s.dir.x * c - s.dir.y * k, y = s.dir.y * c + s.dir.x * k;
  for (const rise of d < 10 ? [0] : [0, 0.12]) {
    const p = { x: cam.x + x * d, y: cam.y + y * d, z: cam.z + rise * d };
    if (up(p) && seen(cam, p)) return p;
  }
  return null;
}

// Walks along one direction after the other until the sky is open, then halves the last step twice.
function search(cam, now) {
  const next = (p) => { s.ends[s.ray] = { p, at: now }; s.ray = (s.ray + 1) % SIDES.length; s.step = s.low = s.high = 0; s.hit = null; };
  while (s.looks < LOOKS) {
    if (!s.hit) {
      const d = STEPS[s.step], p = open(cam, d);
      if (p) { s.hit = p; s.high = d; s.halves = 0; }
      else { s.low = d; if (++s.step >= STEPS.length) { next(null); return; } }
    } else if (s.halves++ < 2) {
      const d = (s.low + s.high) / 2, p = open(cam, d);
      if (p) { s.hit = p; s.high = d; } else s.low = d;
    } else { next(s.hit); return; }
  }
}

// How far ahead the rain starts, measured along the view as the game does. Straight ahead counts most; an
// opening at the edge of the view counts as half as far again, because the rain starts at one distance over the whole view. Undefined while not all directions are known yet, null when no opening is in view.
function start(cam, view, now) {
  const far = s.ends.map((e) => {
    if (!e || now - e.at > OLD) return undefined;
    if (!e.p) return null;
    const x = e.p.x - cam.x, y = e.p.y - cam.y, z = e.p.z - cam.z, d = x * view.x + y * view.y + z * view.z;
    return d < 0.5 * Math.hypot(x, y, z) ? null : Math.max(0.5, d);   // turned away from it
  });
  const best = (l) => l.reduce((a, b) => (b > 0 && (a === null || b < a) ? b : a), null);
  const any = best(far.map((d, i) => (d > 0 && i > 2 ? d * 1.5 : d)));
  return any === null && far.includes(undefined) ? undefined : any;
}

function frame(dll, now) {
  const cam = native("GET_ACTIVE_CAMERA_COORDINATES"), at = native("GET_ACTIVE_CAMERA_POINT_AT");
  const inside = native("GET_AREA_VISIBLE") !== 0;                    // the game keeps rain out of its own interiors
  let deep = false;
  if (inside || !cam || !at) s = NEW();
  else {
    const dx = at.x - cam.x, dy = at.y - cam.y, dz = at.z - cam.z, flat = Math.hypot(dx, dy), all = Math.hypot(flat, dz) || 1;
    if (flat > 0.2 * all) s.dir = { x: dx / flat, y: dy / flat };     // looking straight up or down: keep the direction
    s.looks = 0;
    if (s.turn++ % 2 === 0) {
      const near = roof(cam);
      if (near !== s.near) Object.assign(s, { near, ray: 0, step: 0, low: 0, high: 0, hit: null, ends: SIDES.map(() => null), start: 0, outside: true, since: 0 });
    }
    if (s.near) {
      search(cam, now);
      const d = start(cam, { x: dx / all, y: dy / all, z: dz / all }, now);
      if (d !== undefined) { s.outside = d !== null; if (d !== null) s.start = d; }
      if (s.outside && s.start < DEEP) s.since = 0; else if (!s.since) s.since = now;
      deep = s.since > 0 && now - s.since >= DEEP_AFTER;
    }
  }
  const step = s.at ? Math.min(now - s.at, 100) : 0;
  s.at = now;
  s.dry = deep ? Math.min(1, s.dry + step / DRY_IN) : Math.max(0, s.dry - step / WET_IN);
  dll.set(s.near ? 1 : 0, s.outside ? 1 : 0, s.near && s.outside ? Math.round(s.start * 100) : 0, Math.round(s.dry * 1000), deep ? 1 : 0);
}

function main() {
  const dll = load();
  if (!dll) { log("ModLab shelter: modlab_gta_shelter.dll not found"); return; }
  const ok = dll.hello(VERSION);
  log("ModLab shelter: " + (ok > 0 ? "started" : "not started (" + ok + "), see modlab-gta-shelter.log"));
  if (ok < 1) return;
  let failed = 0, told = "";
  while (true) {
    if (dll.busy() === 0) { s = NEW(); wait(250); continue; }
    wait(0);
    try {
      frame(dll, Date.now());
      failed = 0;
      const state = !s.near ? "open sky" : s.outside ? "roof, rain from " + (s.start < 5 ? "0" : s.start < 15 ? "5" : s.start < 30 ? "15" : "30") + " m ahead" : "roof, no opening in view";
      if (state !== told) { told = state; tell(state); }
    } catch (e) {       // loading screen, player not ready yet; without news the game has its own rain back
      if (++failed === 600) log("ModLab shelter: no data (" + e + ")");
    }
  }
}

let lines = 0;
function tell(state) {              // for checking afterwards: where a roof was seen
  if (lines++ >= 300) return;
  const c = native("GET_ACTIVE_CAMERA_COORDINATES");
  log("ModLab shelter: " + state + " at " + [c.x, c.y, c.z].map((v) => Math.round(v)).join(" "));
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB_SHELTER = { frame, state: () => s, reset: () => { s = NEW(); } };
else main();
