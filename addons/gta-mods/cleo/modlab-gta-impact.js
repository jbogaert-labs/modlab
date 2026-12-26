// ModLab impact (San Andreas DE): walls crack where a car hits them. modlab_gta_impact.dll finds the blows
// and draws the cracks; this script tells it where the camera is and when to be quiet, and makes the dust, splinters and sparks.
// ModLab installs this as CLEO/modlab-gta-impact[mem][dll].js; the tokens give CLEO Redux permission to load the DLL.
const VERSION = 1, CHANNEL = 17;
const STONE = 1, METAL = 2, WOOD = 3;

function load() {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\modlab_gta_impact.dll", "modlab_gta_impact.dll"]) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib), fn = (n) => Memory.Fn.X64I32(get("modlab_impact_" + n));
    return { hello: fn("hello"), see: fn("see"), next: fn("next"), part: fn("part"), on: fn("on") };
  }
  return null;
}

// The F2 menu (modlab_gta_menu.addon64): an order comes from there once, and it shows what this script tells. No menu: no orders.
function menuLink(channel) {
  const name = "modlab_gta_menu.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  let f = null;
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib);
      const found = ["modlab_order", "modlab_tell", "modlab_item", "modlab_menu_open"].map((n) => get(n));
      if (found.every((a) => a)) { f = found.map((a) => Memory.Fn.X64I32(a)); break; }       // an older menu does not have them
    } catch (e) { /* the next path */ }
  }
  if (!f) log("ModLab: no menu with orders found (channel " + channel + ")");
  const [order, put, item, open] = f || [() => 0, () => 0, () => 0, () => 0];
  order(channel);               // what was asked before this script started again no longer counts
  let told, at = 0;
  return {
    order: () => order(channel),
    open: () => open() !== 0,
    tell(state) {               // also the sign of life, so again twice a second
      const t = Date.now();
      if (state === told && t >= at && t - at < 500) return;
      put(channel, state); told = state; at = t;
    },
    list(names) {               // four letters at a time
      item(channel, -1, 0, 0);
      names.forEach((s, i) => {
        for (let p = 0; p < 12 && p * 4 < s.length; p++) {
          let v = 0;
          for (let k = 0; k < 4; k++) v |= (s.charCodeAt(p * 4 + k) & 255 || 0) << (8 * k);
          item(channel, i, p, v);
        }
      });
    },
  };
}

const get = (n, ...a) => { try { return native(n, ...a); } catch (e) { return undefined; } };

// Quiet in films, fades, interiors, and while the player is not in control (scenes of missions). When in doubt: quiet.
let film = 0;
function quiet() {
  const t = get("GET_CUTSCENE_TIME") || 0, runs = t > 0 && t !== film;          // it keeps its last value after a film
  film = t;
  if (runs || !get("IS_PLAYER_PLAYING", 0) || !get("IS_PLAYER_CONTROL_ON", 0) || get("GET_AREA_VISIBLE") !== 0) return true;
  const fade = get("GET_FADING_STATUS");
  return fade === undefined || !!fade;
}

// Dust and splinters. Only effects that are finite by themselves (their particles stop after 1 to 3 s, whatever the game does), and on top of
// that this script stops and removes each one itself: never "play and forget", that left smoke standing with a looping effect.
const STOP = 400, KILL = 3000, MOST = 6;
let live = [];
function drop(e) { get("STOP_FX_SYSTEM", e.f); get("KILL_FX_SYSTEM_NOW", e.f); }
function effect(name, p) {
  const f = get("CREATE_FX_SYSTEM", name, p.x, p.y, p.z, true);
  if (!(f > 0)) return;
  while (live.length >= MOST) drop(live.shift());
  live.push({ f: f, at: Date.now(), stopped: false });
  get("PLAY_FX_SYSTEM", f);
}
function tidy() {                                              // every frame, also while quiet or switched off
  if (!live.length) return;
  const t = Date.now();
  live = live.filter((e) => {
    const age = t - e.at;
    if (age >= KILL || age < 0) { drop(e); return false; }
    if (age >= STOP && !e.stopped) { e.stopped = true; get("STOP_FX_SYSTEM", e.f); }
    return true;
  });
}

function blow(dll) {
  const v = []; for (let i = 0; i < 9; i++) v.push(dll.part(i));
  const n = { x: v[3] / 1000, y: v[4] / 1000, z: v[5] / 1000 }, speed = v[7] / 100;
  const p = { x: v[0] / 100 + n.x * 0.25, y: v[1] / 100 + n.y * 0.25, z: v[2] / 100 };          // just in front of the wall
  if (v[6] === STONE) effect("exhale", p);
  else if (v[6] === WOOD) effect("explosion_crate", p);
  else if (v[6] === METAL) get("ADD_SPARKS", p.x, p.y, p.z, n.x * 2, n.y * 2, 1, Math.min(40, Math.round(speed * 2)));
}

let turn = 0, still = true;
function frame(dll) {
  const c = get("GET_ACTIVE_CAMERA_COORDINATES"), a = get("GET_ACTIVE_CAMERA_POINT_AT");
  if (turn++ % 5 === 0) still = quiet();
  if (!c || !a) return;
  const x = a.x - c.x, y = a.y - c.y, d = Math.hypot(x, y) || 1;
  const waiting = dll.see(Math.round(c.x * 100), Math.round(c.y * 100), Math.round(c.z * 100), Math.round(x / d * 1000), Math.round(y / d * 1000), still ? 1 : 0);
  if (waiting) for (let i = 0; i < 2 && dll.next(); i++) if (!still) blow(dll);
}

function main() {
  const dll = load();
  if (!dll) { log("ModLab impact: modlab_gta_impact.dll not found"); return; }
  const ok = dll.hello(VERSION);
  log("ModLab impact: " + (ok > 0 ? "started" : "not started (" + ok + "), see modlab-gta-impact.log"));
  if (ok < 1) return;
  const menu = menuLink(CHANNEL);
  let on = dll.on(-1) !== 0;
  while (true) {
    wait(0);
    tidy();
    if (menu.order() === 1) { on = !on; dll.on(on ? 1 : 0); }
    menu.tell(on ? 1 : 0);
    if (on) frame(dll);
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB_IMPACT = { frame, quiet, tidy, left: () => live.length };
else main();
