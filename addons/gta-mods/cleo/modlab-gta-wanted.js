// ModLab wanted system (San Andreas DE): a bar under the stars, the police on the map and a difficulty. On from the start with difficulty "normal";
// F2 > Police switches each part, and the menu remembers the choice.
//
// Bar: six parts, one under each star, filled from the right as the stars are. A star he has is a full part, the next part shows how far the next star is,
// already before the first one. So it only rises with a crime and only falls when he hides. Amber: no star yet, red: they see him, blue: they lost him.
// Map: police that sees the player (red), police nearby that is still looking (blue) and the place where he was last seen (yellow).
// Difficulty: crimes count more, and out of sight the points run down to the next lower star in a fixed time. The points are the game's own number
// behind the stars, so the game keeps deciding the stars. At six stars and in missions nothing is changed.
// Nothing ends up in a save: dots only exist with stars, outside, with control over the player, and never just after a mission.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80], [0x53eb720, 16, 0x53eb740], [0x572b598, 16, 0x572b5c0]];
function placed(mem) {            // the memory of the game with the addresses of this file, whichever build runs
  if (mem.ReadI32(mem.ReadI32(0x3c, false, true) + 8, false, true) !== EPIC_STAMP) return mem;
  const to = (a) => {
    const b = a < 0x1000 ? [0, 0, 0] : EPIC.find((q) => a >= q[0] && a < q[0] + q[1]);
    if (!b) throw new Error("no place for " + a.toString(16) + " in this build");
    return a - b[0] + b[2];
  };
  const out = { epic: true };
  for (const n of ["ReadU8", "ReadU16", "ReadI32", "ReadFloat"]) out[n] = (a, protect, image) => mem[n](image ? to(a) : a, protect, image);
  for (const n of ["WriteU8", "WriteU16", "WriteI32"]) out[n] = (a, v, protect, image) => mem[n](image ? to(a) : a, v, protect, image);
  return out;
}
const SCRIPT_SPACE = 0x51beae0, MISSION_FLAG = 0x521c91c, PLAYERS = 0x53eb720, FLAGS = 0x1e, BACK_OFF = 7;
const VEHICLE_POOL = 0x572b598, PED_POOL = 0x572b5a0, CAR_SIZE = 0xdb8, CAR_MODEL = 0x3a, CAR_ORDER = 0x5f2, CHASE = 0x28, HELI = 497, COP = 6;
const FROM = [0, 50, 180, 550, 1200, 2400, 4600], SET = [0, 70, 200, 570, 1220, 2420, 4620];      // points where a star starts; points that the game sets with a star
const SIGHT = { man: 50, car: 70, heli: 130, close: 3, keep: 3 };       // metres; seconds that they still know it
// rise = how much a crime counts; hold = seconds that nothing goes down after a crime; wait = the same after they last saw him; hide = then the seconds per star; near = metres for the map; last = show where he was last seen
const LEVELS = [
  { name: "as the original", near: 80, last: true },
  { name: "easy", rise: 1, hold: 8, wait: 4, hide: [0, 7, 10, 13, 17, 20], near: 150, last: true },
  { name: "normal", rise: 1.7, hold: 15, wait: 8, hide: [0, 15, 20, 25, 30, 35], near: 80, last: true },
  { name: "realistic", rise: 2.5, hold: 25, wait: 15, hide: [0, 25, 40, 55, 70, 90], near: 0, last: false },
];
const DECAY = 4;                                            // the game takes off one or two points a second; a bigger drop is something else (paint shop, bribe, arrest)
const DOTS = 12, AFTER_MISSION = 10;                        // most dots on the map; seconds without dots after a mission (the game saves then)
// DRAW_RECT works in a 4:3 box of 640 x 448 in the middle of the screen; the stars stand right of it on a 16:9 screen
// first: the middle of the star on the right; step: to the next one, measured on a screenshot
const BAR = { first: 724, step: 18.67, y: 109.5, w: 17, h: 7, edge: 1.5 };
const CHANNEL = 20;                                         // of the menu; slots: 0 bar and 1 map (2 = off), 2 difficulty + 1 (0 = never chosen)

function makeWorld(mem) {
  const known = () => {
    const pe = mem.ReadI32(0x3c, false, true);
    return [TIME_STAMP, EPIC_STAMP].includes(mem.ReadI32(pe + 8, false, true)) && mem.ReadI32(pe + 0x50, false, true) === IMAGE_SIZE;
  };
  const inMission = () => {
    const offset = mem.ReadI32(MISSION_FLAG, false, true);
    return offset > 0 && offset < MISSION_FLAG - SCRIPT_SPACE && mem.ReadI32(SCRIPT_SPACE + offset, false, true) === 1;
  };
  const pointer = (at, image) => {
    const lo = mem.ReadI32(at, false, image) >>> 0, hi = mem.ReadI32(at + 4, false, image);
    return hi > 0 && hi < 0x7fff ? hi * 0x100000000 + lo : 0;
  };
  const data = () => pointer(PLAYERS + 8, true);
  function pool(where) {
    const p = pointer(where, true), list = p && pointer(p, false), flags = p && pointer(p + 8, false), size = p ? mem.ReadI32(p + 16, false, false) : 0;
    return list && flags && size >= 20 && size <= 2000 ? { list, flags, size } : null;
  }
  function people() {                                       // handles of everybody in the game now
    const p = pool(PED_POOL), all = [];
    for (let i = 0; p && i < p.size; i++) { const f = mem.ReadU8(p.flags + i, false, false); if (f < 0x80) all.push(i * 256 + f); }
    return all;
  }
  function helis() {                                        // places of police helicopters that are after the player
    const p = pool(VEHICLE_POOL), all = [];
    for (let i = 0; p && i < p.size; i++) {
      const car = p.list + i * CAR_SIZE;
      if (mem.ReadU8(p.flags + i, false, false) >= 0x80 || mem.ReadU16(car + CAR_MODEL, false, false) !== HELI || mem.ReadU8(car + CAR_ORDER, false, false) !== CHASE) continue;
      const m = pointer(car + 0x18, false);
      if (m) all.push({ x: mem.ReadFloat(m + 0x30, false, false), y: mem.ReadFloat(m + 0x34, false, false), z: mem.ReadFloat(m + 0x38, false, false) });
    }
    return all;
  }
  return {
    known, inMission, people, helis,
    points: () => { const at = data(); return at ? mem.ReadI32(at, false, false) : null; },
    setPoints: (v) => { const at = data(); if (at) mem.WriteI32(at, v, false, false); },
    ignored: () => { const at = data(); return !at || (mem.ReadU8(at + FLAGS, false, false) & BACK_OFF) !== 0; },
  };
}

const starOf = (p) => { let s = 0; while (s < 6 && p >= FROM[s + 1]) s++; return s; };
const part = (p, s) => (s >= 6 ? 1 : Math.max(0, Math.min(1, (p - FROM[s]) / (FROM[s + 1] - FROM[s]))));

function makeWanted(nat, world, note = () => {}) {
  let crimeAt = -99, level = 0, bar = false, map = false, last = -99, value = null, stars = 0, seenAt = -99, seen = false, cops = [], spot = null, shown = 0, fill = 0, colour = 0;
  let missionAt = -99, kinds = new Map(), dots = new Map(), lastDot = null, told = -1, calm = false;
  const flat = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const clear = (p, up, me) => nat("IS_LINE_OF_SIGHT_CLEAR", p.x, p.y, p.z + up, me.x, me.y, me.z + 0.7, true, false, false, false, false);

  function undot(key) { const d = dots.get(key); dots.delete(key); if (d) try { nat("REMOVE_BLIP", d.blip); } catch (e) { /* gone already */ } }
  function unmark() { if (lastDot) { const b = lastDot.blip; lastDot = null; try { nat("REMOVE_BLIP", b); } catch (e) { /* gone already */ } } }
  function noDots() { [...dots.keys()].forEach(undot); unmark(); }

  function look(me, t) {                                    // who of the police is near, and does anybody see him
    const all = world.people(), alive = new Set(all);
    for (const h of kinds.keys()) if (!alive.has(h)) kinds.delete(h);
    cops = [];
    for (const h of all) {
      if (!kinds.has(h)) kinds.set(h, nat("GET_PED_TYPE", h) === COP);
      if (!kinds.get(h) || nat("IS_CHAR_DEAD", h)) continue;
      const p = nat("GET_CHAR_COORDINATES", h), d = flat(p, me);
      if (d < 160) cops.push({ h, d, p, sees: false });
    }
    cops.sort((a, b) => a.d - b.d);
    for (const c of cops.slice(0, DOTS)) {
      const far = nat("IS_CHAR_IN_ANY_CAR", c.h) ? (c.p.z > me.z + 8 ? SIGHT.heli : SIGHT.car) : SIGHT.man;
      c.sees = (c.d < SIGHT.close && Math.abs(c.p.z - me.z) < 3) || (c.d < far && !!clear(c.p, c.p.z > me.z + 8 ? -2 : 0.8, me));
    }
    if (cops.some((c) => c.sees) || world.helis().some((p) => p.z > me.z + 8 && flat(p, me) < SIGHT.heli && clear(p, -2, me))) { seenAt = t; spot = { x: me.x, y: me.y, z: me.z }; }
    if (!spot) spot = { x: me.x, y: me.y, z: me.z };
    seen = t - seenAt < SIGHT.keep;
  }

  function count(t, dt, now, had) {                         // the difficulty: the points behind the stars; had = stars a moment ago
    if (stars >= 6 || starOf(now) >= 6) { value = now; return; }            // from here modlab-gta-police and the game decide
    const L = LEVELS[level], before = Math.round(value), delta = now - before;
    if (delta < -DECAY) { value = had && !stars ? 0 : now; crimeAt = -99; }                        // the game or another script took stars off
    else if (delta > 0) {
      const given = SET.some((p) => now <= p && now >= p - DECAY) && starOf(now) > starOf(before);      // stars that were given, not earned
      const natural = starOf(now), top = Math.min(FROM[6], FROM[Math.min(6, natural + 2)]) - 1;
      value = given || natural >= 6 ? now : Math.max(now, Math.min(top, value + delta * L.rise));
      if (!given) crimeAt = t;
      if (!given && stars) seenAt = Math.max(seenAt, t - SIGHT.keep + 1);   // somebody reported it
    } else if (!stars && had) { value = 0; crimeAt = -99; }                    // the last star is gone: he starts clean, the bar does not stay nearly full
    else if (!stars && t - crimeAt >= L.hold) value = now;                         // before the first star the game counts down itself
    const next = starOf(value);
    if (next > stars && next < 6) {
      nat("ALTER_WANTED_LEVEL", 0, next); stars = nat("STORE_WANTED_LEVEL", 0);
      if (stars !== next) { value = world.points() || 0; return; }          // the game allows no more stars now
      note("crime: " + stars + " stars");
    }
    if (stars && stars < 6) {
      value = Math.max(value, FROM[stars]);
      if (t - seenAt >= L.wait && t - crimeAt >= L.hold) {
        value -= ((FROM[stars + 1] - FROM[stars]) / L.hide[stars]) * dt;
        if (value < FROM[stars]) {
          const less = stars - 1;
          nat("ALTER_WANTED_LEVEL", 0, less); stars = nat("STORE_WANTED_LEVEL", 0);
          value = less ? FROM[less + 1] - 1 : 0;
          note("hidden: " + stars + " stars");
        }
      } else value = Math.max(value, FROM[stars] + DECAY + 2);              // held, so that the game itself does not take the star off
    }
    const want = Math.min(Math.round(value), FROM[stars + 1] - 1);           // rounded up it could be a star too many
    if (want !== world.points()) world.setPoints(want);
  }

  function mark(me) {
    const L = LEVELS[level], show = new Map();
    for (const c of cops.slice(0, DOTS)) if (c.sees || c.d < L.near) show.set(c.h, c.sees ? 0 : 2);
    for (const [h, d] of [...dots]) if (show.get(h) !== d.colour) undot(h);
    for (const [h, colour] of show) if (!dots.has(h)) {
      const blip = nat("ADD_BLIP_FOR_CHAR", h);
      dots.set(h, { blip, colour });
      nat("CHANGE_BLIP_COLOUR", blip, colour); nat("CHANGE_BLIP_SCALE", blip, 2); nat("CHANGE_BLIP_DISPLAY", blip, 2);
    }
    const lost = L.last && !seen && spot;
    if (lastDot && (!lost || flat(lastDot, spot) > 2)) unmark();
    if (lost && !lastDot) {
      lastDot = { blip: nat("ADD_BLIP_FOR_COORD", spot.x, spot.y, spot.z), x: spot.x, y: spot.y };
      nat("CHANGE_BLIP_COLOUR", lastDot.blip, 4); nat("CHANGE_BLIP_SCALE", lastDot.blip, 2); nat("CHANGE_BLIP_DISPLAY", lastDot.blip, 2);
    }
  }

  function idle() { noDots(); value = null; shown = 0; spot = null; seenAt = crimeAt = -99; seen = false; calm = true; return false; }

  function tick(t) {
    const dt = t - last; last = t;
    if (!level && !bar && !map) return calm ? false : idle();
    calm = false;
    if (dt < 0 || dt > 2) { value = null; seenAt = t; crimeAt = -99; }
    if (!nat("IS_PLAYER_PLAYING", 0)) return idle();
    if (world.inMission()) { missionAt = t; return idle(); }
    if (world.ignored()) return idle();
    if (t < missionAt) missionAt = -99;
    const now = world.points();
    if (now === null || now < 0) return idle();
    const free = nat("IS_PLAYER_CONTROL_ON", 0) && !nat("GET_FADING_STATUS"), before = stars, prior = value;
    stars = nat("STORE_WANTED_LEVEL", 0);
    if (!before && stars) seenAt = t;
    if (value === null) value = now;
    if (stars) {
      const c = nat("GET_CHAR_COORDINATES", nat("GET_PLAYER_CHAR", 0));
      look(c, t);
      if (map && free && nat("GET_AREA_VISIBLE") === 0 && t - missionAt > AFTER_MISSION) mark(c); else noDots();
    } else { noDots(); cops = []; spot = null; seen = false; }
    if (level && free && dt >= 0 && dt <= 2) count(t, dt, now, before); else value = now;
    if (!stars) noDots();
    fill = part(value, stars);
    colour = !stars ? 1 : seen ? 0 : 2;
    shown = bar && free && (stars > 0 || value >= 1 || (shown && smooth > 0.02)) ? 1 : 0;
    if (stars !== told) { told = stars; note(stars + " stars, " + Math.round(value) + " points, was " + (prior === null ? "-" : Math.round(prior)) + ", " + LEVELS[level].name); }
    return true;
  }

  let smooth = 0;
  const total = () => Math.min(6, stars + fill);              // 0 to 6: the whole bar
  function draw() {                                         // every frame: a rectangle lasts one frame
    if (!shown) { smooth = total(); return false; }
    smooth += (total() - smooth) * 0.2;                     // glides, also when a star comes or goes
    if (Math.abs(total() - smooth) < 0.01) smooth = total();
    const [r, g, b] = [[214, 48, 40], [232, 160, 32], [70, 140, 220]][colour], full = BAR.w - 2 * BAR.edge;
    nat("USE_TEXT_COMMANDS", true);
    for (let i = 0; i < 6; i++) {
      const x = BAR.first - i * BAR.step, w = full * Math.max(0, Math.min(1, smooth - i));
      nat("DRAW_RECT", x, BAR.y, BAR.w, BAR.h, 0, 0, 0, 190);
      if (w > 0.5) nat("DRAW_RECT", x + full / 2 - w / 2, BAR.y, w, BAR.h - 2 * BAR.edge, r, g, b, 255);
    }
    return true;
  }
  return {
    tick, draw, noDots, idle,
    set(b, m, l) { bar = b; map = m; if (l !== level) { value = null; seenAt = last; } level = l; if (!map) noDots(); },
    state: () => ({ stars, value, seen, fill, total: total(), smooth, colour, shown, cops, dots, lastDot, level, bar, map }),
  };
}

function library() {
  const name = "modlab_gta_menu.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib);
      const found = ["modlab_order", "modlab_tell", "modlab_load", "modlab_save", "modlab_menu_open"].map((n) => get(n));
      if (found.every((a) => a)) return found.map((a) => Memory.Fn.X64I32(a));
    } catch (e) { /* the next path */ }
  }
  return null;
}

function main() {
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab wanted: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  const menu = library();
  if (!menu) return note("no menu found, nothing done");
  const [order, tell, load, save, open] = menu, system = makeWanted(native, world, note);
  const user = DynamicLibrary.Load("user32.dll"), key = Memory.Fn.X64I32((user.getProcedure || user.GetProcedure).call(user, "GetAsyncKeyState")), down = (k) => (key(k) & 0x8000) !== 0;
  let bar = load(CHANNEL, 0) !== 2, map = load(CHANNEL, 1) !== 2, level = load(CHANNEL, 2) - 1, next = 0, was = true, hidden = false, errors = 0;
  if (!(level >= 0 && level < LEVELS.length)) level = 2;
  order(CHANNEL);
  system.set(bar, map, level);
  note("ready, bar " + (bar ? "on" : "off") + ", map " + (map ? "on" : "off") + ", difficulty " + LEVELS[level].name);
  while (true) {
    const on = bar || map || level > 0;
    wait(on ? 0 : 200);
    try {
      const h = down(0x48), hit = h && !was;                // Shift+H hides the screen (modlab-gta-hud), so this bar too
      was = h;
      if (hit && down(0x10)) hidden = !hidden;
      const real = Date.now(), opened = open() !== 0;
      if (opened) system.noDots();
      if (Math.abs(real - next) > 100) {
        next = real;
        const o = order(CHANNEL);
        if (o >= 1 && o <= 3) {
          if (o === 1) bar = !bar; else if (o === 2) map = !map; else level = (level + 1) % LEVELS.length;
          system.set(bar, map, level);
          save(CHANNEL, o - 1, o === 1 ? (bar ? 1 : 2) : o === 2 ? (map ? 1 : 2) : level + 1);
          note("bar " + (bar ? "on" : "off") + ", map " + (map ? "on" : "off") + ", difficulty " + LEVELS[level].name);
        }
        tell(CHANNEL, +bar + 2 * +map + 10 * level);
        if (!opened) system.tick(native("GET_GAME_TIMER") / 1000);
      }
      if (!hidden && !opened) system.draw();
      errors = Math.max(0, errors - 0.001);
    } catch (e) {
      try { system.idle(); } catch (x) { /* nothing left to clean */ }
      note("error: " + e);
      if (++errors > 5) { bar = map = false; level = 0; system.set(false, false, 0); tell(CHANNEL, 0); return note("stopped"); }
      wait(1000);
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makeWanted, main, starOf, part, LEVELS, FROM, SET, BAR };
else main();
