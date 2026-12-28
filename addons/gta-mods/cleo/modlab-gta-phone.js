// ModLab phone (San Andreas DE): an old mobile phone on P, drawn by modlab_gta_phone.addon64. Arrows choose, Enter is OK, Backspace goes back.
//   Call:      two friends from Grove Street. They come from around the corner, walk along, get in the car and shoot back at who hurts CJ or them.
//   Police:    pay the fines of modlab-gta-cameras and the officer of modlab-gta-officer.
//   Supplies:  weapons, handed over at once and dearer than in the shop, and what the labs of modlab-gta-business have and need.
// The rules and the money of the other mods stay with them: the phone reads what they keep in the menu and sends the same orders as F2.
//
// Not in a mission, in a film or inside a building. The friends are gone before the game can save, so nothing of them stays in a save.
// Nothing is written into the memory of the game.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80], [0x572b5a0, 8, 0x572b5c8]];
function placed(mem) {            // the memory of the game with the addresses of this file, whichever build runs
  if (mem.ReadI32(mem.ReadI32(0x3c, false, true) + 8, false, true) !== EPIC_STAMP) return mem;
  const to = (a) => {
    const b = a < 0x1000 ? [0, 0, 0] : EPIC.find((q) => a >= q[0] && a < q[0] + q[1]);
    if (!b) throw new Error("no place for " + a.toString(16) + " in this build");
    return a - b[0] + b[2];
  };
  const out = { epic: true };
  for (const n of ["ReadU8", "ReadI32", "ReadFloat"]) out[n] = (a, protect, image) => mem[n](image ? to(a) : a, protect, image);
  return out;
}
const SCRIPT_SPACE = 0x51beae0, MISSION_FLAG = 0x521c91c, PED_POOL = 0x572b5a0, PED = { size: 0xb10, matrix: 0x18, x: 0x30 };

function makeWorld(mem) {                                   // only reads
  const i32 = (at) => mem.ReadI32(at, false, true);
  const pointer = (at, image) => (mem.ReadI32(at, false, image) >>> 0) + (mem.ReadI32(at + 4, false, image) >>> 0) * 4294967296;
  return {
    known: () => { const pe = i32(0x3c); return [TIME_STAMP, EPIC_STAMP].includes(i32(pe + 8)) && i32(pe + 0x50) === IMAGE_SIZE; },
    inMission: () => { const o = i32(MISSION_FLAG); return o > 0 && o < MISSION_FLAG - SCRIPT_SPACE && i32(SCRIPT_SPACE + o) === 1; },
    around(p, r) {                                          // the handles of who stands within r metres
      const pool = pointer(PED_POOL, true), out = []; if (pool < 0x10000) return out;
      const all = pointer(pool, false), used = pointer(pool + 8, false), n = Math.min(mem.ReadI32(pool + 16, false, false), 1000);
      for (let i = 0; i < n; i++) {
        const flag = mem.ReadU8(used + i, false, false); if (flag >= 0x80) continue;
        const m = pointer(all + i * PED.size + PED.matrix, false); if (m < 0x10000) continue;
        if (Math.hypot(mem.ReadFloat(m + PED.x, false, false) - p.x, mem.ReadFloat(m + PED.x + 4, false, false) - p.y) < r) out.push(i * 256 + flag);
      }
      return out;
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

// ------------------------------------------------------------------ calling friends
const FRIENDS = [{ name: "Homie 1", model: 105 }, { name: "Homie 2", model: 107 }];
const SAYS = { coming: 1, nobody: 2, far: 3, later: 4, busy: 5 };                    // what the little screen says, SAYS in the add-on
const COME = 1, GO = 3, HUNG_UP = 99;                       // what the add-on tells
const PHONE = 330, GUN = { type: 28, model: 352, bullets: 9999 }, HEALTH = 200, NO_MIND = 65542;      // the phone in his hand; a small gun that also works from a car
const TASK = { goto: 1497, kill: 1506, phone: 1833 }, FINISHED = 7;
const NEAR = 10, SEEN = 40, LOST = 160, BEHIND = 45, GROUP_RANGE = [60, 30];         // metres; the range of the group with them and without
const CALM = 5000, SULK = 60000, STEP = 250;                // ms: after a mission (the game saves by itself then), after he died, between two looks at him

// screen: { tick, show, away }
function makePhone({ world, screen, nat, note, say, now }) {
  const me = () => nat("GET_PLAYER_CHAR", 0), at = (c) => nat("GET_CHAR_COORDINATES", c), dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, (a.z - b.z) / 2);
  const playing = () => !!nat("IS_PLAYER_PLAYING", 0), inCar = (c) => !!nat("IS_CHAR_IN_ANY_CAR", c), group = () => nat("GET_PLAYER_GROUP", 0);
  const busy = (c, t) => nat("GET_SCRIPT_TASK_STATUS", c, t) !== FINISHED, there = (c) => !!nat("DOES_CHAR_EXIST", c), seen = (c) => !!nat("IS_CHAR_ON_SCREEN", c);
  let team = [], h = null;                                  // who came to help, and the one that is looked after at this moment
  let call = null, ears = false;                            // the telephone call that runs; is the phone in his hand
  let last = -1, quietAt = -1e9, sulk = FRIENDS.map(() => 0), looked = -1e9, told = false, open = false, allowed = 0;
  const of = (n) => team.find((q) => q.who === n) || null, mates = () => team.filter((q) => q !== h), name = () => FRIENDS[h.who].name;
  const ours = () => !!h && there(h.c) && nat("GET_CHAR_MODEL", h.c) === FRIENDS[h.who].model;
  const soft = (f) => { try { f(); } catch (e) { note("not undone: " + e); } };

  // ---- the end of a helper
  function loose() {                                        // everything of him that the game could keep: the sign on the map, the group, his behaviour
    const q = h;
    if (q.blip) { const b = q.blip; q.blip = 0; soft(() => { if (nat("DOES_BLIP_EXIST", b)) nat("REMOVE_BLIP", b); }); }
    soft(() => { if (there(q.c) && nat("IS_GROUP_MEMBER", q.c, group())) nat("REMOVE_CHAR_FROM_GROUP", q.c); });
    if (q.range) { q.range = false; if (!team.some((o) => o.range)) soft(() => nat("SET_GROUP_SEPARATION_RANGE", group(), GROUP_RANGE[1])); }
    if (q.mind) { const d = q.mind; q.mind = 0; soft(() => { if (there(q.c)) nat("SET_CHAR_DECISION_MAKER", q.c, NO_MIND); nat("REMOVE_DECISION_MAKER", d); }); }      // never while he still uses it
  }
  function forget() { team = team.filter((o) => o !== h); h = null; }
  function drop(why) { if (!h) return; note(name() + " is gone: " + why); const c = h.c, there_ = ours(); loose(); if (there_) soft(() => nat("DELETE_CHAR", c)); forget(); }
  function leave(why) {                                     // he walks away and is taken away when nobody looks
    if (!h || h.state === "leaves") return;
    loose(); h.state = "leaves"; h.since = now(); note(name() + " leaves: " + why);
    nat("CLEAR_CHAR_TASKS", h.c); if (inCar(h.c)) nat("TASK_LEAVE_ANY_CAR", h.c); else { h.walks = true; nat("TASK_WANDER_STANDARD", h.c); }
  }

  // ---- where he comes from: out of sight, on the ground, and near enough to walk
  const floor = (x, y, z) => { const g = nat("GET_GROUND_Z_FOR_3D_COORD", x, y, z + 3); return g !== 0 && Math.abs(g - z) < 6 ? g : null; };
  const filled = (q) => !nat("IS_LINE_OF_SIGHT_CLEAR", q.x, q.y, q.z + 0.6, q.x, q.y, q.z + 2.2, true, true, false, true, false);
  function pavement(x, y, p, near) {                        // where the map has one
    const n = Math.max(Math.abs(p.x), Math.abs(p.y)) < 2950 ? nat("GET_CLOSEST_CHAR_NODE", x, y, p.z) : null; if (!n) return null;
    const q = { x: n.nodeX ?? n.x, y: n.nodeY ?? n.y, z: n.nodeZ ?? n.z };
    if (q.x === undefined || Math.hypot(q.x - x, q.y - y) >= 15 || Math.abs(q.z - p.z) >= 8 || Math.hypot(q.x - p.x, q.y - p.y) <= near - 4) return null;
    const g = floor(q.x, q.y, q.z); return g === null ? null : { x: q.x, y: q.y, z: g };
  }
  function straight(x, y, p) {                              // otherwise only where he can walk straight on
    const g = floor(x, y, p.z - 1); if (g === null || !nat("IS_LINE_OF_SIGHT_CLEAR", p.x, p.y, p.z + 0.5, x, y, g + 1.5, true, false, false, false, false)) return null;
    return { x, y, z: g };
  }
  function spot(p, near, far) {
    const back = (nat("GET_CHAR_HEADING", me()) - 90) * Math.PI / 180;
    for (const r of [far, (far + near) / 2, near]) for (const turn of [0, 0.5, -0.5, 1, -1, 1.5, -1.5, 2.2, -2.2, 3.1]) {
      const x = p.x + r * Math.cos(back + turn), y = p.y + r * Math.sin(back + turn), q = pavement(x, y, p, near) || straight(x, y, p);
      if (q && !nat("IS_POINT_ON_SCREEN", q.x, q.y, q.z + 1, 2) && !filled(q) && !mates().some((o) => there(o.c) && dist(at(o.c), { x: q.x, y: q.y, z: q.z + 1 }) < 3)) return q;
    }
    return null;
  }

  // ---- calling, one step per turn
  function* rest(ms) { const t = now() + ms; do yield; while (now() < t); }
  function* load(list, ms) {
    for (const m of list) if (!nat("IS_MODEL_AVAILABLE", m)) return false;
    for (const m of list) { call.models.add(m); nat("REQUEST_MODEL", m); }
    const t = now() + ms; while (!list.every((m) => nat("HAS_MODEL_LOADED", m))) { if (now() > t) return false; yield; }
    return true;
  }
  const handsFree = () => {
    const c = me();
    return !inCar(c) && !nat("IS_CHAR_IN_AIR", c) && !nat("IS_CHAR_IN_WATER", c) && !nat("IS_PLAYER_USING_JETPACK", 0) && !nat("IS_CHAR_DUCKING", c) && !nat("IS_CHAR_SHOOTING", c);
  };
  function handOff() { if (!ears) return; ears = false; soft(() => { if (playing()) nat("TASK_USE_MOBILE_PHONE", me(), false); }); }
  function* ring(n, what) {
    if (busy(me(), TASK.phone)) { screen.show(SAYS.busy, 1800, 0); return note("the game is on the phone already"); }
    if (handsFree() && (yield* load([PHONE], 1500)) && handsFree()) { nat("TASK_USE_MOBILE_PHONE", me(), true); ears = true; }
    if (what === GO) { yield* rest(1600); h = of(n); if (h) { screen.show(SAYS.later, 2200, 1); leave("sent away"); } else screen.show(SAYS.nobody, 1800, 0); yield* rest(1500); return; }
    yield* rest(2600);
    if (of(n)) { screen.show(SAYS.busy, 2200, 0); yield* rest(1500); return; }
    if (now() < sulk[n]) { yield* rest(2000); screen.show(SAYS.nobody, 2000, 0); note(FRIENDS[n].name + " does not answer, he just died"); yield* rest(1500); return; }
    if (!(yield* load([FRIENDS[n].model, GUN.model], 6000))) { screen.show(SAYS.nobody, 2000, 0); note(FRIENDS[n].name + " could not be loaded"); return; }
    h = null; const p = at(me()), q = nat("IS_CHAR_IN_AIR", me()) || nat("IS_CHAR_IN_WATER", me()) ? null : spot(p, 18, SEEN);
    if (!q) { screen.show(SAYS.far, 2500, 0); note("no place for " + FRIENDS[n].name + " near " + [p.x, p.y, p.z].map(Math.round).join(" ")); yield* rest(1500); return; }
    create(n, q, p); screen.show(SAYS.coming, 2600, 1); yield* rest(2200);
  }
  function create(n, q, p) {
    const c = nat("CREATE_CHAR", 24, FRIENDS[n].model, q.x, q.y, q.z), t = now();
    // best: how near he has come; order: when he was last told something; car, out, far: since when he should get in or out, or is too far; seat: the one he goes for
    h = { c, who: n, state: "comes", since: t, best: 1e9, bestAt: t, order: -1e9, enemy: 0, car: 0, out: 0, tries: 0, far: 0, blip: 0, mind: 0, range: false, joined: 0, hurt: null, seat: -1 }; team.push(h);
    nat("SET_CHAR_HEADING", c, (Math.atan2(-(p.x - q.x), p.y - q.y) * 180 / Math.PI + 360) % 360); h.mind = nat("LOAD_CHAR_DECISION_MAKER", 0); nat("SET_CHAR_DECISION_MAKER", c, h.mind);
    nat("SET_CHAR_HEALTH", c, HEALTH); nat("SET_CHAR_SUFFERS_CRITICAL_HITS", c, false); nat("SET_CHAR_ACCURACY", c, 60); nat("SET_CHAR_SHOOT_RATE", c, 70);
    nat("GIVE_WEAPON_TO_CHAR", c, GUN.type, GUN.bullets); nat("SET_CURRENT_CHAR_WEAPON", c, 0);
    nat("LISTEN_TO_PLAYER_GROUP_COMMANDS", c, false);       // the arrows of the phone are also the orders to a gang
    h.blip = nat("ADD_BLIP_FOR_CHAR", c); nat("SET_BLIP_AS_FRIENDLY", h.blip, true);
    note(FRIENDS[n].name + " comes, from " + Math.round(Math.hypot(p.x - q.x, p.y - q.y)) + " m");
  }
  function hangUp(why) {
    if (!call) return;
    const models = [...call.models]; call = null; handOff(); for (const m of models) soft(() => nat("MARK_MODEL_AS_NO_LONGER_NEEDED", m));
    if (why) note("call ended: " + why);
  }

  // ---- what he does, four times a second
  const order = (f) => { h.order = now(); f(); };
  function join() {
    const g = group(); if (!nat("IS_GROUP_MEMBER", h.c, g)) { nat("CLEAR_CHAR_TASKS", h.c); nat("SET_GROUP_MEMBER", g, h.c); }
    nat("SET_CHAR_NEVER_LEAVES_GROUP", h.c, true); if (!h.range) { h.range = true; nat("SET_GROUP_SEPARATION_RANGE", g, GROUP_RANGE[0]); }
    h.state = "along"; h.joined = now();
  }
  const outOfGroup = () => { if (nat("IS_GROUP_MEMBER", h.c, group())) nat("REMOVE_CHAR_FROM_GROUP", h.c); };
  function put(q, why) { nat("SET_CHAR_COORDINATES", h.c, q.x, q.y, q.z); h.far = 0; h.best = 1e9; h.bestAt = now(); h.order = -1e9; note(name() + " put nearer: " + why); }
  function comes(p, d) {
    const t = now(), c = h.c; if (d < h.best - 1.5) { h.best = d; h.bestAt = t; }
    if (d < NEAR) { note(name() + " is there after " + Math.round((t - h.since) / 1000) + " s"); return join(); }
    if (t - h.bestAt > 8000 && !seen(c)) { const q = spot(p, 14, 24); if (q) return put(q, "he got no further"); h.bestAt = t; }
    if (t - h.since > 90000) return leave("he cannot get there");
    if (!busy(c, TASK.goto) && t - h.order > 1500) order(() => nat("TASK_GOTO_CHAR", c, me(), 20000, 4));
  }
  function enemy(p) {                                       // only somebody who did hurt CJ or him
    const own = me(), both = [nat("GET_CHAR_HEALTH", own) + nat("GET_CHAR_ARMOUR", own), nat("GET_CHAR_HEALTH", h.c)], was = h.hurt; h.hurt = both;
    if (!was || !(both[0] < was[0] || both[1] < was[1])) return 0;
    let best = 0, near = 40;
    for (const x of world.around(p, near)) {
      if (x === own || team.some((o) => o.c === x) || !there(x) || nat("IS_CHAR_DEAD", x)) continue;
      if (!nat("HAS_CHAR_BEEN_DAMAGED_BY_CHAR", own, x) && !nat("HAS_CHAR_BEEN_DAMAGED_BY_CHAR", h.c, x)) continue;
      const d = dist(at(x), p); if (d < near) { near = d; best = x; }
    }
    return best;
  }
  function fights(p) {                                      // true: he is busy with somebody
    const t = now(), c = h.c, next = enemy(p);
    if (h.enemy && (!there(h.enemy) || nat("IS_CHAR_DEAD", h.enemy) || dist(at(h.enemy), p) > 60 || t - h.fightAt > 45000)) {
      h.enemy = 0; if (!next) { nat("CLEAR_CHAR_TASKS", c); h.order = -1e9; if (!inCar(c)) join(); return false; }
    }
    if (!h.enemy && next) { h.enemy = next; h.fightAt = t; h.order = -1e9; note(name() + " shoots back"); }
    if (!h.enemy) return false;
    if (t - h.order < 1500) return true;
    if (inCar(c)) { if (t - h.order > 6000) order(() => { nat("SET_CURRENT_CHAR_WEAPON", c, GUN.type); nat("TASK_DRIVE_BY", c, h.enemy, -1, 0, 0, 0, 100, 8, true, 90); }); return false; }      // and the rest goes on
    if (!busy(c, TASK.kill)) order(() => { outOfGroup(); nat("SET_CURRENT_CHAR_WEAPON", c, GUN.type); nat("TASK_KILL_CHAR_ON_FOOT", c, h.enemy); });
    return true;
  }
  function getIn(car, d) {
    const t = now(), c = h.c; h.out = 0; h.tries = 0;
    if (inCar(c)) { if (nat("IS_CHAR_IN_CAR", c, car)) { h.car = 0; h.far = 0; h.seat = -1; } else if (!h.car || t - h.car > 5000) { h.car = t; nat("TASK_LEAVE_ANY_CAR", c); } return; }
    if (h.enemy) { h.enemy = 0; nat("CLEAR_CHAR_TASKS", c); }
    const seats = Math.min(nat("GET_MAXIMUM_NUMBER_OF_PASSENGERS", car), 3); h.seat = -1;
    for (let i = 0; i < seats && h.seat < 0; i++) if (nat("IS_CAR_PASSENGER_SEAT_FREE", car, i) && !mates().some((o) => o.seat === i)) h.seat = i;
    if (nat("IS_CHAR_GETTING_IN_TO_A_CAR", c)) return;
    if (d > LOST) { if (!h.far) h.far = t; else if (t - h.far > 8000) drop("left behind"); return; }
    if (h.seat < 0) return;                                 // no room: he waits there
    if (!h.car) { h.car = t; h.ordered = false; }
    if (t - h.car > 4000 && !h.ordered && d < 30) { h.ordered = true; outOfGroup(); nat("TASK_ENTER_CAR_AS_PASSENGER", c, car, 10000, h.seat); }      // the game lets the group get in by itself first
    if ((t - h.car > 9000 && d > 25 && !seen(c)) || (t - h.car > 15000 && d < 60)) { outOfGroup(); nat("CLEAR_CHAR_TASKS_IMMEDIATELY", c); nat("WARP_CHAR_INTO_CAR_AS_PASSENGER", c, car, h.seat); h.car = 0; note(name() + " put in the car"); }
  }
  function getOut(own) {
    const t = now(); if (!h.out) { h.out = t; return; }
    if (t - h.out <= 2000) return;
    h.out = t; if (++h.tries <= 2) return nat("TASK_LEAVE_ANY_CAR", h.c);
    const o = nat("GET_OFFSET_FROM_CHAR_IN_WORLD_COORDS", own, 1.5, -2.5, 0); nat("WARP_CHAR_FROM_CAR_TO_COORD", h.c, o.x, o.y, o.z - 1);
  }
  function along(p, d) {
    const t = now(), c = h.c, own = me(), car = inCar(own) ? nat("STORE_CAR_CHAR_IS_IN_NO_SAVE", own) : 0;
    if (car > 0) return getIn(car, d);
    h.car = 0; h.seat = -1; if (inCar(c)) return getOut(own);
    h.out = 0; h.tries = 0;
    if (!h.enemy && !nat("IS_GROUP_MEMBER", c, group()) && t - h.joined > 3000) join();
    if (d < BEHIND) h.far = 0; else if (!h.far) h.far = t;
    else if (t - h.far > 6000 && !seen(c)) { const q = spot(p, 12, 22); if (q) put(q, "he was " + Math.round(d) + " m behind"); else if (d > LOST) drop("left behind"); }
  }
  function look() {
    if (!ours()) { loose(); note(name() + " is not there any more"); return forget(); }
    const c = h.c, t = now();
    if (nat("IS_CHAR_DEAD", c)) { sulk[h.who] = t + SULK; loose(); nat("MARK_CHAR_AS_NO_LONGER_NEEDED", c); note(name() + " died"); say(name() + " is down"); return forget(); }
    const p = at(me()), d = dist(p, at(c));
    if (h.state === "leaves") {
      if (!h.walks && !inCar(c)) { h.walks = true; nat("TASK_WANDER_STANDARD", c); }
      if (t - h.since > 1500 && (!seen(c) || d > 60 || t - h.since > 30000)) drop("out of sight");
    } else if (h.state === "comes") comes(p, d); else if (!fights(p)) along(p, d);
  }

  // ---- every step
  function beat() {
    const g = nat("GET_GAME_TIMER");
    if (last >= 0 && g < last) { if (team.length) note("another save was loaded, the helpers are forgotten"); h = null; team = []; call = null; ears = false; sulk = FRIENDS.map(() => 0); quietAt = -1e9; }      // these numbers are of others now
    last = g;
    const t = now(), mission = world.inMission(), live = playing(), inside = live && nat("GET_AREA_VISIBLE") !== 0, dark = !!nat("GET_FADING_STATUS"); if (mission) quietAt = t;
    const why = mission ? "a mission" : !live ? "the player is down" : inside ? "inside a building" : "";
    for (h of [...team]) {                                  // before anything can be saved: first what the game could keep, he himself at once when nobody sees it
      if (!why) { if (h.ends) drop("interrupted"); continue; }
      if (!h.ends) { h.ends = t; if (ours()) loose(); }
      if (inside || !ours() || t - h.ends > 450 || dark || !seen(h.c)) drop(why);
    }
    const calm = live && !dark && !!nat("IS_PLAYER_CONTROL_ON", 0); allowed = !calm ? 0 : t - quietAt < CALM ? 3 : inside ? 2 : 1;
    if (call && allowed !== 1) hangUp("not possible now");
    const clock = calm ? nat("GET_TIME_OF_DAY") : null, state = (q) => (q.state === "leaves" ? 0 : q.state === "along" ? 2 : 1);
    const s = screen.tick(allowed, team.reduce((v, q) => v + state(q) * 4 ** q.who, 0), clock ? clock.hours * 60 + clock.minutes : 0), what = s >> 8; open = (s & 1) === 1;
    if (open && allowed === 1 && !told) { told = true; say("Phone. Arrows: choose. Enter: OK. Backspace: back. P: put away"); }
    if (what === HUNG_UP) hangUp("hung up");
    else if (what && allowed === 1 && !call && FRIENDS[Math.floor(what / 10) - 1]) { call = { models: new Set(), run: null }; call.run = ring(Math.floor(what / 10) - 1, what % 10); }
    if (call) {
      const k = call; let r; try { r = call.run.next(); } catch (e) { note("call: " + e); screen.away(); r = { done: true }; }
      if (r.done && call === k) hangUp();
    }
    if (t - looked >= STEP) { looked = t; for (h of [...team]) if (!h.ends) try { look(); } catch (e) { note("helper: " + e); drop("an error"); } }
  }
  return { beat, ready: () => open && allowed === 1 && !call, team: () => team, stop: () => { hangUp("stopped"); for (h of [...team]) drop("stopped"); } };
}

// ------------------------------------------------------------------ the pages: rows in the add-on, what is chosen comes back
const APP = { fines: 1, officer: 2, weapons: 3, stock: 4 }, READ = 0, BUY = 1, PICK = 2;      // kinds of rows: only to read, with a price and "sure?", chosen at once
const ANSWER = { done: 1, poor: 2, no: 3, map: 4 }, SHOWN = 2000, WAIT = 1500;      // ms; how long another script may take to do it
// Channels of the menu, with the numbers those scripts keep and the orders they take (the same as from F2).
const FINES = { channel: 23, open: 1, step: 7, towed: 4, pay: 2 }, CITY = ["LS", "SF", "LV"];
const OFFICER = { channel: 26, state: 1, left: 2, price: 3, offer: 1, deal: 2, due: 3, pay: 2, stop: 3 };
const LABS = { channel: 29, off: 0, keep: 1, show: 10, bring: 100, full: 20, list: [["LS", 2000], ["SF", 4000], ["LV", 7000], ["FARM", 15000]] };      // name, price of supplies: as in modlab-gta-business
// Brought to him, so dearer than in the shop: name, type, bullets, price.
const ARMS = [["ARMOUR", 0, 100, 300], ["PISTOL", 22, 60, 300], ["DEAGLE", 24, 35, 1500], ["SHOTGUN", 25, 25, 800], ["MICRO UZI", 28, 120, 700], ["MP5", 29, 120, 2500], ["AK-47", 30, 120, 4500],
  ["M4", 31, 150, 5800], ["SNIPER RIFLE", 34, 20, 6500], ["GRENADES", 16, 5, 1500]];

// board: { alive, row, text, take, answer } of the add-on; post and load of the menu
function makePages({ board, post, load, nat, note, say, now }) {
  const shown = {}, me = () => nat("GET_PLAYER_CHAR", 0), score = () => nat("STORE_SCORE", 0);
  function show(app, list) {                                // [words, price, kind]; only written when it changed
    board.alive(app); const key = JSON.stringify(list); if (shown[app] === key) return;
    shown[app] = key; board.row(app, -1, 0, 0);
    list.forEach(([words, price, kind], i) => {
      board.row(app, i, price, kind);
      for (let p = 0; p * 4 < words.length; p++) board.text(app, i, p, [0, 1, 2, 3].reduce((a, j) => a | (words.charCodeAt(p * 4 + j) || 0) << 8 * j, 0));
    });
  }
  // A page of another script: rows as above with, after them, what has to happen: { order, done }. done tells that the other script did it.
  function page(app, channel, make) {
    let asked = null;
    return {
      step() {
        const list = make(), v = board.take(app), q = v && list[v - 1] && list[v - 1][3];
        if (asked) { const ok = asked.done(); if (ok || now() - asked.at > WAIT) { board.answer(app, ok ? asked.code : ANSWER.no, SHOWN); asked = null; } }
        else if (q) { if (score() < list[v - 1][1]) board.answer(app, ANSWER.poor, SHOWN); else { post(channel, q.order); note("order " + q.order + " to " + channel); asked = { ...q, code: q.code || ANSWER.done, at: now() }; } }
        show(app, list.map((r) => r.slice(0, 3)));
      },
      stop() { asked = null; board.take(app); },
    };
  }
  const get = (c, n) => load(c.channel, n);
  const fines = page(APP.fines, FINES.channel, () => {
    const list = CITY.flatMap((city, i) => {
      const open = get(FINES, FINES.open + i); if (!(open > 0)) return [];
      return [get(FINES, FINES.step + i) === FINES.towed ? [city + " CAR: STATION", 0, READ] : ["FINE " + city, open, BUY, { order: FINES.pay + i, done: () => !(get(FINES, FINES.open + i) > 0) }]];
    });
    return list.length ? list : [["NO FINES", 0, READ]];
  });
  const officer = page(APP.officer, OFFICER.channel, () => {
    const s = get(OFFICER, OFFICER.state), change = (order) => ({ order, done: () => get(OFFICER, OFFICER.state) !== s });
    if (get(OFFICER, 0) === 2) return [];
    if (s === OFFICER.offer || s === OFFICER.due) return [["PAY THE COP", get(OFFICER, OFFICER.price), BUY, change(OFFICER.pay)], ...(s === OFFICER.due ? [["NO MORE DEAL", 0, PICK, change(OFFICER.stop)]] : [])];
    return s === OFFICER.deal ? [["COP: " + Math.ceil(get(OFFICER, OFFICER.left) / 60) + "H LEFT", 0, READ], ["NO MORE DEAL", 0, PICK, change(OFFICER.stop)]] : [];
  });
  const stock = page(APP.stock, LABS.channel, () => {
    if (get(LABS, LABS.off) & 1) return [["LABS ARE OFF", 0, READ]];
    const list = LABS.list.flatMap(([name, price], i) => {
      const [own, supplies, boxes] = [0, 1, 2].map((n) => get(LABS, LABS.keep + 5 * i + n)); if (own !== 1) return [];
      return [[name + " " + boxes + "/" + LABS.full + " BOX", 0, PICK, { order: LABS.show + i, code: ANSWER.map, done: () => true }],
        ...(supplies < LABS.full ? [[name + " SUPPLIES", price, BUY, { order: LABS.bring + i, done: () => get(LABS, LABS.keep + 5 * i + 1) >= LABS.full - 1 }]] : [])];
    });
    return list.length ? list : [["NO LABS YET", 0, READ]];
  });

  // ---- weapons: the phone does this itself
  let order = null;
  function finish(code, why) {
    if (order.model) nat("MARK_MODEL_AS_NO_LONGER_NEEDED", order.model);
    if (code === ANSWER.done) { nat("ADD_SCORE", 0, -order.price); note("sold " + order.name); }
    order = null; if (code) board.answer(APP.weapons, code, SHOWN); if (why) say(why);
  }
  function begin([name, type, bullets, price]) {
    order = { name, type, bullets, price, at: now(), model: 0 };
    if (nat("STORE_WANTED_LEVEL", 0) > 0) return finish(ANSWER.no, "Lose the police first");
    if (nat("IS_CHAR_IN_ANY_CAR", me())) return finish(ANSWER.no, "Get out of the car first");
    if (score() < price) return finish(ANSWER.poor);
    if (!type) { if (nat("GET_CHAR_ARMOUR", me()) >= 100) return finish(ANSWER.no, "You are wearing armour already"); nat("ADD_ARMOUR_TO_CHAR", me(), bullets); return finish(ANSWER.done); }
    const m = nat("GET_WEAPONTYPE_MODEL", type); if (!(m > 0) || !nat("IS_MODEL_AVAILABLE", m)) return finish(ANSWER.no);
    nat("REQUEST_MODEL", m); order.model = m;
  }
  const weapons = {
    step() {
      const v = board.take(APP.weapons); if (!order && ARMS[v - 1]) begin(ARMS[v - 1]);
      if (order && nat("HAS_MODEL_LOADED", order.model)) {
        if (score() < order.price) finish(ANSWER.poor); else if (nat("IS_CHAR_IN_ANY_CAR", me())) finish(ANSWER.no);
        else { nat("GIVE_WEAPON_TO_CHAR", me(), order.type, order.bullets); finish(ANSWER.done); }
      } else if (order && now() - order.at > 5000) finish(ANSWER.no);
      show(APP.weapons, ARMS.map(([name, , , price]) => [name, price, BUY]));
    },
    stop() { if (order) finish(0); board.take(APP.weapons); },
  };
  const all = [fines, officer, weapons, stock]; let was = false;
  return { step(ready) { if (ready) all.forEach((p) => p.step()); else if (was) all.forEach((p) => p.stop()); was = ready; }, stop: () => all.forEach((p) => p.stop()) };
}

function main() {
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab phone: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  const s = functions("modlab_gta_phone.addon64", ["phone_hello", "phone_tick", "phone_show", "phone_away", "phone_alive", "phone_row", "phone_text", "phone_take", "phone_answer"]);
  if (!s) return note("no phone found, nothing done");
  const [hello, tick, show, away, alive, row, text, take, answer] = s; if (hello(1) !== 1) return note("another version of the phone, nothing done");
  const menu = functions("modlab_gta_menu.addon64", ["modlab_post", "modlab_load"]) || [() => 0, () => 0];      // without the menu: calling and weapons
  const io = { nat: native, note, say: (t) => showTextBox(t), now: Date.now };
  const phone = makePhone({ ...io, world, screen: { tick, show, away } }), pages = makePages({ ...io, board: { alive, row, text, take, answer }, post: menu[0], load: menu[1] });
  note("ready"); let wrong = 0, bad = 0;
  while (true) {
    wait(100);
    try {
      phone.beat();
      if (bad < 6) try { pages.step(phone.ready()); } catch (e) { bad++; note("pages: " + e); try { pages.stop(); } catch (x) { note("pages: " + x); } }
      wrong = 0;
    } catch (e) { if (++wrong === 1) note("error: " + e); if (wrong > 20) { phone.stop(); return note("stopped"); } }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makePhone, makePages, main, FRIENDS, SAYS, GROUP_RANGE, ARMS, LABS, FINES, OFFICER, APP };
else main();
