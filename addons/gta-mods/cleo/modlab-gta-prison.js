// ModLab prison (San Andreas DE): arrested with four stars or more = locked up. A short film shows how the cell door closes; after that he pays bail, or
// serves his time when he does not have the money. Space or enter ends the film. F2 > Police switches it off.
//
// The cells are those that the game itself has inside its three police stations. Never in missions. Whatever happens, he stands outside the station again
// with everything as it was, and nothing is written into a save.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80], [0x53e2ad8, 24, 0x53e2b18], [0x53e2422, 1, 0x53e2462], [0x56b0a08, 8, 0x56b0a50]];
function placed(mem) {            // the memory of the game with the addresses of this file, whichever build runs
  if (mem.ReadI32(mem.ReadI32(0x3c, false, true) + 8, false, true) !== EPIC_STAMP) return mem;
  const to = (a) => {
    const b = a < 0x1000 ? [0, 0, 0] : EPIC.find((q) => a >= q[0] && a < q[0] + q[1]);
    if (!b) throw new Error("no place for " + a.toString(16) + " in this build");
    return a - b[0] + b[2];
  };
  const out = { epic: true };
  for (const n of ["ReadU8", "ReadU16", "ReadI32"]) out[n] = (a, protect, image) => mem[n](image ? to(a) : a, protect, image);
  for (const n of ["WriteU8", "WriteU16", "WriteI32"]) out[n] = (a, v, protect, image) => mem[n](image ? to(a) : a, v, protect, image);
  return out;
}
const SCRIPT_SPACE = 0x51beae0, MISSION_FLAG = 0x521c91c;
const LOADER = 0x56b0a08, LOADER_KIND = [0x53f0, 0x5568], LOADING = [0x2b0, 0x2b4];     // is anything being loaded; the kind in this build and in that of Epic
const CHANNEL = 25;                                         // of the menu; slot 0: choice (2 = off)
const STARS = 4, BAIL = { 4: 4000, 5: 8000, 6: 15000 }, HOURS = 12;                     // hours that he sits when he cannot pay
const TICKET = { jailed: 12, paid: 13, served: 14 };
const CALM = 2, JUST = 5;                                   // seconds that it must be quiet after the arrest; seconds that the stars before it still count
const cityAt = (p) => (p.x < -1000 ? 1 : p.y > 600 ? 2 : 0), CITIES = ["Los Santos", "San Fierro", "Las Venturas"];

function makeWorld(mem) {
  const i32 = (at) => mem.ReadI32(at, false, true);
  return {
    known: () => { const pe = i32(0x3c); return [TIME_STAMP, EPIC_STAMP].includes(i32(pe + 8)) && i32(pe + 0x50) === IMAGE_SIZE; },
    inMission: () => { const o = i32(MISSION_FLAG); return o > 0 && o < MISSION_FLAG - SCRIPT_SPACE && i32(SCRIPT_SPACE + o) === 1; },
    idle() {                                                // the game has loaded everything it wants
      const at = (i32(LOADER) >>> 0) + i32(LOADER + 4) * 2 ** 32;
      return at >= 0x10000 && (mem.ReadI32(at, false, false) & 0xffff) === LOADER_KIND[mem.epic ? 1 : 0] && LOADING.every((n) => mem.ReadI32(at + n, false, false) === 0);
    },
    camera(x, y, z) {                                       // the fixed camera by its own six numbers: the command would force the game to load
      const real = new DataView(new ArrayBuffer(4)), put = (at, v) => { real.setFloat32(0, v); mem.WriteI32(at, real.getInt32(0), false, true); };
      for (let i = 0; i < 3; i++) put(0x53e2ae4 + 4 * i, 0);
      [x, y, z].forEach((v, i) => put(0x53e2ad8 + 4 * i, v)); mem.WriteU8(0x53e2422, 0, false, true);
    },
  };
}

// Per city: at = the middle of the bars, on the side without the bed; out = from the cell to the corridor.
const CELLS = [{ area: 6, at: [266.3, 78.2, 1000.04], out: [1, 0], shift: 0 }, { area: 10, at: [222.9, 112.6, 998.04], out: [0, 1], shift: 0 }, { area: 3, at: [194.5, 160.2, 1002.03], out: [0, -1], shift: 0.09 }];
const GUARD = 280, LOAD = 6, INSIDE = 10, HOME = 12;        // the policeman; most seconds that something may take
const WORDS = {
  MLPR01: "Officer: ~w~The streets are safer already. Get comfortable.", MLPR02: "Officer: ~w~No view of the bay from this suite.", MLPR03: "Officer: ~w~The house always wins. Enjoy your stay.",
  MLPR04: "CJ: ~w~Hey! Where's my phone call?",
};

// One step a frame, so nothing waits. What was changed is noted, and put back in reverse, also when the film is stopped halfway.
function makeFilm(nat, { note = () => {}, camera = () => {}, idle = () => true, skip = () => false }) {
  let T = 0, stale = false; const STOP = {};
  const headingTo = (dx, dy) => (Math.atan2(-dx, dy) * 180 / Math.PI + 360) % 360;
  const ground = (x, y, z) => { for (const up of [0.6, 1.4]) { const g = nat("GET_GROUND_Z_FOR_3D_COORD", x, y, z + up); if (g !== 0 && Math.abs(g - z) < 1) return g; } return null; };        // z: about the floor
  function* pass(seconds, until = null, guard = null) { for (const end = T + seconds; T < end;) { if (guard) guard(); if (until && until()) return true; yield; } return false; }
  const look = (from, to) => { camera(...from); nat("POINT_CAMERA_AT_POINT", ...to, 2); };
  const say = (key, seconds) => nat("PRINT_NOW", key, Math.round(seconds * 1000), 1);
  const move = (c, name) => nat("TASK_PLAY_ANIM", c, name, "PED", 4, false, false, false, false, -1);

  // Gives true when it ended with a black picture, which the caller has to light, and else false.
  function* cell(city) {
    const undo = [], keep = (f, always = false) => undo.push([f, always]), t0 = T; let end = false;       // always: also when another save was loaded
    try { end = yield* play(city, keep); }
    catch (e) { note("film: " + e); }
    finally { for (const [f, always] of undo.reverse()) if (!stale || always) try { f(); } catch (e) { note("not undone: " + e); } }
    note("film " + (end ? "played" : "not played") + ", " + (T - t0).toFixed(1) + " s"); return end;
  }
  function* play(city, keep) {
    const c = nat("GET_PLAYER_CHAR", 0), from = nat("GET_CHAR_COORDINATES", c), h = nat("GET_CHAR_HEADING", c), q = CELLS[city], [ox, oy] = q.out;
    const at = (f, r, up = 0) => [q.at[0] + ox * f + oy * r, q.at[1] + oy * f - ox * r, q.at[2] + up];     // metres out of the cell, to the right, up
    if (!nat("IS_MODEL_AVAILABLE", GUARD)) return false;
    nat("REQUEST_MODEL", GUARD); keep(() => nat("MARK_MODEL_AS_NO_LONGER_NEEDED", GUARD), true);
    if (!(yield* pass(LOAD, () => nat("HAS_MODEL_LOADED", GUARD)))) return false;
    let home = true, dark = false;
    const enter = (area, x, y, z) => { nat("SET_AREA_VISIBLE", area); nat("SET_CHAR_AREA_VISIBLE", c, area); nat("REQUEST_COLLISION", x, y); nat("SET_CHAR_COORDINATES", c, x, y, z); };
    keep(() => { if (dark) nat("DO_FADE", 500, 1); }, true);
    keep(() => nat("FREEZE_CHAR_POSITION", c, false), true);
    keep(() => { if (!home) { enter(0, from.x, from.y, from.z - 1); nat("SET_CHAR_HEADING", c, h); } });
    keep(() => { if (nat("IS_PLAYER_PLAYING", 0)) nat("CLEAR_CHAR_TASKS", nat("GET_PLAYER_CHAR", 0)); });
    keep(() => nat("SET_PLAYER_CONTROL", 0, true), true); nat("SET_PLAYER_CONTROL", 0, false);
    keep(() => nat("SET_EVERYONE_IGNORE_PLAYER", 0, false), true); nat("SET_EVERYONE_IGNORE_PLAYER", 0, true);
    nat("SET_CURRENT_CHAR_WEAPON", c, 0); dark = true; nat("DO_FADE", 400, 0); yield* pass(0.5);
    nat("FREEZE_CHAR_POSITION", c, true); home = false;
    const p0 = at(-2.6, q.shift); enter(q.area, ...p0);
    let calm = T; const t0 = T;
    const loaded = (least, since, floor) => () => { if (!idle()) calm = T; return T - since > least && T - calm > 0.7 && floor() !== null; };
    try {
      yield* pass(INSIDE, loaded(2, t0, () => ground(...p0)));
      if (ground(...p0) === null) { note("no floor in the cell"); throw STOP; }
      nat("SET_CHAR_COORDINATES", c, p0[0], p0[1], ground(...p0)); nat("SET_CHAR_HEADING", c, headingTo(ox, oy)); nat("FREEZE_CHAR_POSITION", c, false);
      const w = at(1.4, -4), guard = nat("CREATE_CHAR", 24, GUARD, w[0], w[1], ground(...w) ?? w[2]);
      if (!(guard > 0)) throw new Error("no guard");
      keep(() => { if (nat("DOES_CHAR_EXIST", guard)) nat("DELETE_CHAR", guard); });
      nat("SET_CHAR_AREA_VISIBLE", guard, q.area); nat("SET_CHAR_HEADING", guard, headingTo(oy, -ox)); nat("DISABLE_CHAR_SPEECH", guard, true);
      keep(() => { nat("RESTORE_CAMERA_JUMPCUT"); nat("SET_CAMERA_BEHIND_PLAYER"); }, true); keep(() => nat("SWITCH_WIDESCREEN", false), true); keep(() => nat("CLEAR_PRINTS"), true);
      nat("SWITCH_WIDESCREEN", true); look(at(2.9, -2.2, 1.9), at(-0.8, 0.2, 1.2)); yield* pass(1);
      nat("DO_FADE", 500, 1); dark = false;
      const watch = () => { if (skip()) throw STOP; };
      nat("TASK_GO_STRAIGHT_TO_COORD", c, ...at(-0.6, q.shift), 4, 6000); nat("TASK_GO_STRAIGHT_TO_COORD", guard, ...at(1.2, -0.6), 4, 6000);           // he comes to the bars, the guard walks past
      yield* pass(3.2, null, watch);
      nat("TASK_TURN_CHAR_TO_FACE_CHAR", guard, c); look(at(-3.1, -0.75, 1.75), at(0.9, -0.35, 1.35)); say("MLPR0" + (city + 1), 3);
      yield* pass(0.7, null, watch); move(guard, "IDLE_CHAT"); yield* pass(2.4, null, watch);
      nat("CLEAR_CHAR_TASKS", guard); nat("TASK_GO_STRAIGHT_TO_COORD", guard, ...at(1.4, 5), 4, 6000);
      look(at(1.25, 0.75, 1.62), at(-0.6, -0.05, 1.5)); say("MLPR04", 3); move(c, "IDLE_CHAT"); yield* pass(3, null, watch);
    } catch (e) { if (e !== STOP) note("film: " + e); }
    if (!dark) { dark = true; nat("DO_FADE", 300, 0); yield* pass(0.4); }
    nat("CLEAR_CHAR_TASKS_IMMEDIATELY", c); nat("FREEZE_CHAR_POSITION", c, true); enter(0, from.x, from.y, from.z - 1); nat("SET_CHAR_HEADING", c, h); home = true;
    const street = () => ground(from.x, from.y, from.z - 1); calm = T; yield* pass(HOME, loaded(1.5, T, street));
    nat("SET_CHAR_COORDINATES", c, from.x, from.y, street() ?? from.z - 1);
    dark = false; return true;
  }
  return {
    cell, clock(t) { T = t; },
    drop(run, other) { stale = other; try { run.return(); } finally { stale = false; } },
  };
}

function makePrison(nat, world, hooks) {
  const { ticket = () => {}, note = () => {} } = hooks, film = makeFilm(nat, { ...hooks, note });
  let hot = 0, hotAt = -99, down = false, taken = 0, calmAt = null, last = null, run = null;
  const quiet = () => nat("IS_PLAYER_CONTROL_ON", 0) && !nat("GET_FADING_STATUS") && nat("GET_AREA_VISIBLE") === 0 && !nat("STORE_WANTED_LEVEL", 0) && !nat("IS_CHAR_IN_ANY_CAR", nat("GET_PLAYER_CHAR", 0));

  function reset(other = false) {                           // other: another save was loaded, so his place is not ours any more
    taken = hot = 0; calmAt = null; if (run) { const r = run; run = null; film.drop(r.steps, other); }
  }
  function settle(q, black) {
    try {
      if (nat("STORE_SCORE", 0) >= q.bail) { nat("ADD_SCORE", 0, -q.bail); ticket(TICKET.paid, q.city, q.bail, 0, 0); note("bail paid: " + q.bail); }
      else { const c = nat("GET_TIME_OF_DAY"); nat("SET_TIME_OF_DAY", (c.hours + HOURS) % 24, c.minutes); ticket(TICKET.served, q.city, 0, HOURS, 0); note("time served"); }
    } finally { if (black) nat("DO_FADE", 500, 1); }
  }
  function tick(t) {                                        // every frame, t = seconds of the clock of the game
    const dt = last === null ? 0 : t - last; last = t;
    if (dt < 0) { reset(true); return; }
    if (world.inMission()) { reset(); return; }
    if (!nat("IS_PLAYER_PLAYING", 0)) {
      if (run) reset();
      if (!down) { down = true; if (hot >= STARS && t - hotAt < JUST && !nat("IS_CHAR_DEAD", nat("GET_PLAYER_CHAR", 0))) { taken = hot; note("arrested with " + hot + " stars"); } }
      hot = 0; return;
    }
    down = false; film.clock(t);
    if (run) { const r = run, step = r.steps.next(); if (step.done) { run = null; settle(r, step.value); } return; }
    const s = nat("STORE_WANTED_LEVEL", 0);
    if (s >= STARS) { hot = Math.min(6, s); hotAt = t; } else if (t - hotAt > JUST) hot = 0;
    if (!taken || !quiet()) { calmAt = null; return; }
    if (calmAt === null) calmAt = t;
    if (t - calmAt < CALM) return;
    const city = cityAt(nat("GET_CHAR_COORDINATES", nat("GET_PLAYER_CHAR", 0))), bail = BAIL[taken]; taken = 0; calmAt = null;
    ticket(TICKET.jailed, city, bail, 0, 0); note("locked up in " + CITIES[city] + ", bail " + bail);
    run = { city, bail, steps: film.cell(city) };
  }
  return { tick, reset, state: () => ({ hot, taken, playing: !!run }) };
}

function library() {
  const name = "modlab_gta_menu.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib);
      const found = ["modlab_order", "modlab_tell", "modlab_load", "modlab_save", "modlab_ticket", "modlab_menu_open"].map((n) => get(n));
      if (found.every((a) => a)) return found.map((a) => Memory.Fn.X64I32(a));
    } catch (e) { /* the next path */ }
  }
  return null;
}

function main() {
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab prison: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  const menu = library();
  if (!menu) return note("no menu found, nothing done");
  const [order, tell, load, save, ticket, open] = menu;
  const user = DynamicLibrary.Load("user32.dll"), key = Memory.Fn.X64I32((user.getProcedure || user.GetProcedure).call(user, "GetAsyncKeyState")), down = (k) => (key(k) & 0x8000) !== 0;
  let on = load(CHANNEL, 0) !== 2, next = 0, errors = 0, held = true, heldAt = 0;
  for (const k in WORDS) FxtStore.insert(k, WORDS[k], true);
  const jail = makePrison(native, world, {
    ticket, note, camera: world.camera, idle: world.idle,
    skip() {                                                // space or enter, pressed anew
      const real = Date.now(), fresh = real - heldAt < 300, now = !open() && (down(0x20) || down(0x0d)), hit = fresh && now && !held;
      held = now || !fresh; heldAt = real; return hit;
    },
  });
  order(CHANNEL);
  note("ready, " + (on ? "on" : "off"));
  while (true) {
    wait(on ? 0 : 200);
    try {
      const real = Date.now();
      if (Math.abs(real - next) > 100) {
        next = real;
        if (order(CHANNEL) === 1) { on = !on; save(CHANNEL, 0, on ? 1 : 2); if (!on) jail.reset(); note(on ? "on" : "off"); }
        tell(CHANNEL, +on);
      }
      if (on) jail.tick(native("GET_GAME_TIMER") / 1000);
      errors = Math.max(0, errors - 0.001);
    } catch (e) {
      try { jail.reset(); } catch (x) { note("not undone: " + x); }
      note("error: " + e);
      if (++errors > 5) { tell(CHANNEL, 0); return note("stopped"); }
      wait(1000);
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makePrison, main, CELLS, WORDS, BAIL, TICKET };
else main();
