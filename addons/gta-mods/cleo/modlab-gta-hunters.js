// ModLab bounty hunters (San Andreas DE): the richer and the more notorious the player is, the more often somebody comes for the reward, also without
// stars. They come in a car or on foot, alone or with up to four. F2 > Police switches it off.
//
// Never in missions, films, buildings or with stars: then the hunters are removed at once, so nothing of ours is there when the game saves. Cars drive
// straight at the player over ground that was looked at first. The notoriety (0 to 100) goes up with stars and goes down by itself; it is in the menu's
// keep file, never in a save.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80], [0x572b578, 8, 0x572b5a0], [0x572b598, 16, 0x572b5c0]];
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
const VEHICLE_POOL = 0x572b598, PED_POOL = 0x572b5a0, POOL_SHARE = 0.6, TABLE = 0x572b578, TABLE_READS = 260, ENOUGH = 110;
const cityAt = (p) => (p.x < -1000 ? 1 : p.y > 600 ? 2 : 0), CITIES = ["Los Santos", "San Fierro", "Las Venturas"];
const flat = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

function makeWorld(mem) {                                   // only reads
  const i32 = (at) => mem.ReadI32(at, false, true);
  const pointer = (at, image) => { const lo = mem.ReadI32(at, false, image) >>> 0, hi = mem.ReadI32(at + 4, false, image); return hi > 0 && hi < 0x7fff ? hi * 0x100000000 + lo : 0; };
  let count = null, free = null;
  return {
    known: () => { const pe = i32(0x3c); return [TIME_STAMP, EPIC_STAMP].includes(i32(pe + 8)) && i32(pe + 0x50) === IMAGE_SIZE; },
    inMission: () => { const o = i32(MISSION_FLAG); return o > 0 && o < MISSION_FLAG - SCRIPT_SPACE && i32(SCRIPT_SPACE + o) === 1; },
    room() {                                                // places for people and for cars that we may still take
      return [PED_POOL, VEHICLE_POOL].map((pool) => {
        const p = pointer(pool, true), flags = p && pointer(p + 8, false), size = p ? mem.ReadI32(p + 16, false, false) : 0;
        if (!flags || size < 20 || size > 2000) return 0;
        let used = 0;
        for (let i = 0; i < size; i++) if (mem.ReadU8(flags + i, false, false) < 0x80) used++;
        return Math.floor(size * POOL_SHARE) - used;
      });
    },
    table() {                                               // is there room in the collision table? A part per call; false until it was counted once
      const p = pointer(TABLE, true), flags = p && pointer(p + 8, false), size = p ? mem.ReadI32(p + 16, false, false) : 0;
      if (!flags || size < 1000 || size > 65536) { count = free = null; return false; }
      if (!count || count.flags !== flags || count.size !== size) { count = { flags, size, at: 0, free: 0 }; free = null; }
      for (let n = 0; n < TABLE_READS && count.at + 3 < size; n++, count.at += 4) {
        const v = mem.ReadI32(flags + count.at, false, false);
        count.free += ((v >>> 7) & 1) + ((v >>> 15) & 1) + ((v >>> 23) & 1) + (v >>> 31);
      }
      if (count.at + 3 >= size) { free = count.free; count.at = 0; count.free = 0; }
      return free !== null && free >= ENOUGH;
    },
  };
}

function functions(name, wanted) {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib), found = wanted.map((n) => get(n));
      if (found.every((a) => a)) return found.map((a) => Memory.Fn.X64I32(a));
    } catch (e) { /* the next path */ }
  }
  return null;
}
const library = () => functions("modlab_gta_menu.addon64", ["modlab_order", "modlab_tell", "modlab_post", "modlab_load", "modlab_save", "modlab_mark", "modlab_ticket", "modlab_menu_open"]);

const CHANNEL = 27;                                         // slots 0 choice (2 = off), 1 notoriety, 2 seconds to the next
const HEAT = { star: [0, 1, 3, 6, 12, 20, 30], cools: 120, won: 5, lost: 25 };        // per star reached; seconds per point that it goes down; for beating them, and off when they got him
const FROM = 0.12, WAIT = { least: 12 * 60, most: 55 * 60, retry: 45 };               // no hunters below this danger; seconds
const TEAMS = [[0.35, 1, 22, 20], [0.6, 2, 22, 25], [0.8, 3, 28, 25], [2, 4, 30, 30]];   // danger below, men, weapon (pistol, uzi, AK), accuracy
const LOOKS = [{ men: [111, 112], car: 405 }, { men: [125, 126], car: 405 }, { men: [124, 127], car: 421 }];     // per city
const NEAR = 40, FAR = 85, SEEN = 60, STOP = 18, ON_FOOT = [24, 38], LOST = 110, LOST_FOR = 12, DRIVE = 17, HATE = 4, MISSION1 = 24, FINISHED = 7, TASK_KILL = 0x5e2, STRAIGHT = 2, AVOID = 2;
const SHOT_FOR = 150, CLEAN = 45;                           // seconds that they keep trying; metres at which what is left goes
const TICKET = { coming: 24, beaten: 25, got: 26 };

// 0 to 1.: half from the money (ten thousand is nothing, a million is all), half from the notoriety.
const danger = (wealth, heat) => Math.min(1, 0.5 * Math.max(0, Math.min(1, Math.log10(Math.max(1, wealth) / 1e4) / 2)) + 0.5 * (heat / 100));
const bountyOf = (wealth, heat) => Math.round((danger(wealth, heat) * 50000 + Math.min(100000, wealth * 0.02)) / 500) * 500;
const pause = (d, r) => (WAIT.most - (WAIT.most - WAIT.least) * d) * (0.75 + 0.5 * r);

function makeHunters(nat, world, hooks, random = Math.random) {
  const { ticket = () => {}, note = () => {}, keep = () => {} } = hooks;
  const s = { heat: 0, next: 0 };
  let team = null, asked = [], stars = 0, saved = 0, speed = 0, was = null, still = 0;
  const me = () => nat("GET_PLAYER_CHAR", 0), charThere = (c) => nat("DOES_CHAR_EXIST", c), carThere = (c) => nat("DOES_VEHICLE_EXIST", c), any = (l) => l[Math.floor(random() * l.length)];
  const ground = (p, slack) => { const z = nat("GET_GROUND_Z_FOR_3D_COORD", p.x, p.y, p.z + 2); return z !== 0 && Math.abs(z - p.z) < slack ? z : null; };
  const alive = (m) => charThere(m.char) && !nat("IS_CHAR_DEAD", m.char);
  const store = () => { saved = 0; keep(s); };

  function free() { asked.forEach((m) => nat("MARK_MODEL_AS_NO_LONGER_NEEDED", m)); asked = []; }
  function ask(models) { let ready = true; for (const m of models) { if (!asked.includes(m)) { asked.push(m); nat("REQUEST_MODEL", m); } if (!nat("HAS_MODEL_LOADED", m)) ready = false; } return ready; }
  function clear() {                                        // everything of ours goes now; a car that he took himself becomes an ordinary car
    const q = team; team = null; free(); if (!q) return;
    for (const m of q.men) if (charThere(m.char)) nat("DELETE_CHAR", m.char);
    if (q.car && carThere(q.car)) nat(nat("IS_CHAR_IN_CAR", me(), q.car) ? "MARK_CAR_AS_NO_LONGER_NEEDED" : "DELETE_CAR", q.car);
  }
  function forget() { team = null; asked = []; was = null; still = 0; stars = 0; }        // another save: those numbers are of others now

  // Between a place and the player: flat ground and nothing in the way.
  function open(a, b) {
    if (Math.abs(a.z - b.z) > 4) return false;
    for (const f of [0.2, 0.4, 0.6, 0.8]) if (ground({ x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f, z: a.z + (b.z - a.z) * f }, 1.5) === null) return false;
    return !!nat("IS_LINE_OF_SIGHT_CLEAR", a.x, a.y, a.z + 1, b.x, b.y, b.z + 0.6, true, false, false, true, false);
  }
  const empty = (p, z, r) => !nat("IS_AREA_OCCUPIED", p.x - r, p.y - r, z, p.x + r, p.y + r, z + 3, false, true, true, false, false);
  function roadside(p) {                                    // a place on the road for their car
    const low = { x: p.x, y: p.y, z: p.z - 1 };
    const list = Array.from({ length: 10 }, (_, i) => { const a = (i * Math.PI) / 5, q = nat("GET_CLOSEST_CAR_NODE_WITH_HEADING", p.x + 62 * Math.cos(a), p.y + 62 * Math.sin(a), p.z); return { x: q.nodeX, y: q.nodeY, z: q.nodeZ + 1 }; }).filter((q) => flat(q, p) >= NEAR && flat(q, p) <= FAR);     // nodes lie about a metre under the road
    for (let n = 0; n < 6 && list.length; n++) {
      const i = Math.floor(random() * list.length), q = list.splice(i, 1)[0], z = Math.abs(q.z - low.z) < 5 ? ground(q, 2.5) : null;
      if (z === null) continue;
      const at = { x: q.x, y: q.y, z };
      if (flat(at, p) < SEEN && nat("IS_POINT_ON_SCREEN", at.x, at.y, z + 1, 4)) continue;
      if (empty(at, z, 3) && open(at, p)) return at;
    }
    return null;
  }
  function corner(p) {                                      // a place out of the picture for men on foot
    const turn = random() * 6.28;
    for (let i = 0; i < 12; i++) {
      const a = turn + (i * Math.PI) / 6, r = ON_FOOT[0] + (ON_FOOT[1] - ON_FOOT[0]) * random(), q = { x: p.x + r * Math.cos(a), y: p.y + r * Math.sin(a), z: p.z - 1 }, z = ground(q, 1.5);
      if (z !== null && !nat("IS_POINT_ON_SCREEN", q.x, q.y, z + 1, 1) && empty(q, z, 1) && open({ ...q, z }, p)) return { x: q.x, y: q.y, z };
    }
    return null;
  }
  function arm(char, kind) {
    team.men.push({ char, order: null }); nat("GIVE_WEAPON_TO_CHAR", char, kind[2], 9999); nat("SET_CHAR_ACCURACY", char, kind[3]); nat("SET_CHAR_RELATIONSHIP", char, HATE, 0); nat("SET_CHAR_MONEY", char, 100 + Math.floor(random() * 300));
  }
  function send(t, p, d, bounty) {                     // true: they are there
    const city = cityAt(p), look = LOOKS[city], kind = TEAMS.find((q) => d < q[0]) || TEAMS[TEAMS.length - 1], gun = nat("GET_WEAPONTYPE_MODEL", kind[2]);
    if (!ask([...look.men, look.car, gun])) return false;
    const [people, cars] = world.room(); if (people < kind[1] + 2 || !world.table()) return false;
    const road = cars >= 2 ? roadside(p) : null, side = road ? null : corner(p); if (!road && !side) return false;
    team = { men: [], car: null, at: t, lost: 0, stuck: 0, bounty, city, aimed: -9, out: false, x: 0, y: 0, over: false };
    if (road) {
      const h = ((Math.atan2(road.x - p.x, p.y - road.y) * 180) / Math.PI + 360) % 360, car = nat("CREATE_CAR", look.car, road.x, road.y, road.z); team.car = car; nat("SET_CAR_HEADING", car, h);
      arm(nat("CREATE_CHAR_INSIDE_CAR", car, MISSION1, look.men[0]), kind);
      for (let i = 1; i < kind[1]; i++) arm(nat("CREATE_CHAR_AS_PASSENGER", car, MISSION1, look.men[i % 2], i - 1), kind);
    } else for (let i = 0; i < Math.min(2, kind[1]); i++) arm(nat("CREATE_CHAR", MISSION1, look.men[i], side.x + i * 1.2, side.y, side.z), kind);
    free(); ticket(TICKET.coming, city, bounty, team.men.length, 0); note(team.men.length + " hunters " + (road ? "in a car" : "on foot") + " in " + CITIES[city] + ", bounty " + bounty + ", danger " + d.toFixed(2)); return true;
  }

  function chase(t, dt, p) {
    const q = team, left = q.men.filter(alive); let near = Infinity;
    for (const m of left) { m.p = nat("GET_CHAR_COORDINATES", m.char); near = Math.min(near, flat(m.p, p)); }
    if (!left.length && !q.over) {
      q.over = true; q.at = t; s.heat = Math.min(100, s.heat + HEAT.won); store();
      ticket(TICKET.beaten, q.city, q.bounty, q.men.length, 0); note("hunters beaten");
    }
    if (q.over || q.gone) {                                 // what is left goes when nobody looks
      const at = q.men.filter((m) => charThere(m.char)).map((m) => nat("GET_CHAR_COORDINATES", m.char)); if (q.car && carThere(q.car)) at.push(nat("GET_CAR_COORDINATES", q.car));
      if (at.every((a) => flat(a, p) > CLEAN && !nat("IS_POINT_ON_SCREEN", a.x, a.y, a.z, 3)) || at.every((a) => flat(a, p) > 200)) clear();
      return;
    }
    q.lost = near > LOST ? q.lost + dt : 0;
    if (q.lost > LOST_FOR || t - q.at > SHOT_FOR) { q.gone = true; note("hunters gave up"); for (const m of left) nat("CLEAR_CHAR_TASKS", m.char); return; }
    const c = q.car, drives = c && !q.out && carThere(c) && !nat("IS_CAR_DEAD", c) && alive(q.men[0]) && nat("IS_CHAR_IN_CAR", q.men[0].char, c);
    if (drives) {
      const at = nat("GET_CAR_COORDINATES", c), d = flat(at, p); q.stuck = Math.hypot(at.x - q.x, at.y - q.y) > 0.5 ? 0 : q.stuck + dt; q.x = at.x; q.y = at.y;
      if ((d < STOP && speed < 8) || (q.stuck > 3 && d < 60) || (d < FAR && speed < 8 && !open({ x: at.x, y: at.y, z: at.z - 0.7 }, p) && d < 45)) { q.out = true; nat("SET_CAR_CRUISE_SPEED", c, 0); }
      else {
        if (t - q.aimed > 0.5) { q.aimed = t; const v = Math.max(d < 35 ? 9 : DRIVE, Math.min(26, speed + 5)); nat("TASK_CAR_DRIVE_TO_COORD", q.men[0].char, c, p.x, p.y, p.z, v, STRAIGHT, 0, AVOID); nat("SET_CAR_CRUISE_SPEED", c, v); nat("SET_CAR_STRAIGHT_LINE_DISTANCE", c, 250); }
        return;
      }
    } else if (c) q.out = true;
    for (const m of left) {
      if (nat("IS_CHAR_IN_ANY_CAR", m.char)) { if (m.order !== "out" || t - m.since > 6) { m.order = "out"; m.since = t; nat("TASK_LEAVE_ANY_CAR", m.char); } continue; }
      if (m.order === "kill" && nat("GET_SCRIPT_TASK_STATUS", m.char, TASK_KILL) !== FINISHED) continue;
      m.order = "kill"; nat("TASK_KILL_CHAR_ON_FOOT", m.char, me());
    }
  }

  // g: free, playing, p, wealth, busy (no moment for it: in the air or in the water)
  function tick(t, dt, g) {
    if (!g.playing) { if (team && !team.over && !team.gone && nat("IS_CHAR_DEAD", me())) { const q = team; q.gone = true; s.heat = Math.max(0, s.heat - HEAT.lost); store(); ticket(TICKET.got, q.city, q.bounty, 0, 0); note("the hunters got him"); } was = null; stars = 0; return; }
    if (!g.free) { if (team || asked.length) clear(); was = null; still = 0; if (world.inMission()) stars = 6; return; }
    const now = nat("STORE_WANTED_LEVEL", 0);
    if (now > stars) { for (let i = stars + 1; i <= now; i++) s.heat += HEAT.star[i] - HEAT.star[i - 1]; s.heat = Math.min(100, s.heat); store(); }
    stars = now;
    s.heat = Math.max(0, s.heat - dt / HEAT.cools);
    speed = was && dt > 0 ? flat(was, g.p) / dt : 0; was = g.p; saved += dt; if (saved > 60) store();
    if (team) return chase(t, dt, g.p);
    const d = danger(g.wealth, s.heat);
    if (d < FROM) { if (asked.length) free(); return; }
    if (!(s.next > 0)) { s.next = Math.round(pause(d, random())); store(); }
    s.next -= Math.min(dt, s.next - 0.5);                   // a rising danger does not wait for the old time
    s.next = Math.min(s.next, pause(d, 1));
    still = !now && !g.busy && speed < 14 ? still + dt : 0;
    if (s.next > 1) return;
    if (still < 5) { if (asked.length && now) free(); return; }
    if (send(t, g.p, d, bountyOf(g.wealth, s.heat))) { s.next = Math.round(pause(d, random())); store(); }
    else if (still > 25) { still = 0; free(); s.next = WAIT.retry; }          // no good place here: later, somewhere else
  }
  return { tick, clear, forget, s, state: () => ({ team, asked, stars, speed, still }) };
}

function main() {
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab hunters: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  const menu = library();
  if (!menu) return note("no menu found, nothing done");
  const [order, tell, , load, save, mark, ticket] = menu;
  const hunt = makeHunters(native, world, { ticket, note, keep: (s) => { save(CHANNEL, 1, Math.round(s.heat)); save(CHANNEL, 2, Math.ceil(s.next)); } });
  hunt.s.heat = Math.max(0, Math.min(100, load(CHANNEL, 1))); hunt.s.next = Math.max(0, Math.min(WAIT.most * 1.25, load(CHANNEL, 2)));
  let on = load(CHANNEL, 0) !== 2, last = null, errors = 0, told = 0;
  order(CHANNEL);
  note("ready, " + (on ? "on" : "off") + ", notoriety " + hunt.s.heat);
  while (true) {
    wait(on ? (hunt.state().team ? 100 : 250) : 500);
    try {
      if (order(CHANNEL) === 1) { on = !on; save(CHANNEL, 0, on ? 1 : 2); if (!on) hunt.clear(); note(on ? "on" : "off"); }
      const t = native("GET_GAME_TIMER") / 1000; let dt = last === null ? 0 : t - last; last = t;
      if (dt < 0) hunt.forget(); if (dt < 0 || dt > 5) dt = 0;
      const g = { playing: !!native("IS_PLAYER_PLAYING", 0), free: false, p: null, wealth: 0, busy: false };
      if (g.playing) {
        const c = native("GET_PLAYER_CHAR", 0); g.p = native("GET_CHAR_COORDINATES", c); g.wealth = native("STORE_SCORE", 0);
        g.free = !world.inMission() && !!native("IS_PLAYER_CONTROL_ON", 0) && !native("GET_FADING_STATUS") && native("GET_AREA_VISIBLE") === 0;
        g.busy = !!native("IS_CHAR_IN_AIR", c) || !!native("IS_CHAR_IN_WATER", c) || !!native("IS_CHAR_IN_FLYING_VEHICLE", c) || !!native("IS_CHAR_IN_ANY_BOAT", c);
      }
      if (on) { world.table(); hunt.tick(t, dt, g); }
      if (Math.abs(Date.now() - told) > 500) {
        told = Date.now(); const heat = hunt.s.heat, d = Math.round(100 * danger(g.wealth, heat)), b = d >= FROM * 100 ? bountyOf(g.wealth, heat) : 0;
        tell(CHANNEL, +on); if (g.playing) { mark(CHANNEL, 0, b); mark(CHANNEL, 1, d); }
      }
      errors = Math.max(0, errors - 0.01);
    } catch (e) {
      try { hunt.clear(); } catch (x) { hunt.forget(); }
      note("error: " + e);
      if (++errors > 5) { tell(CHANNEL, 0); return note("stopped"); }
      wait(1000);
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makeHunters, main, danger, bountyOf, pause, TEAMS, WAIT, HEAT, TICKET };
else main();
