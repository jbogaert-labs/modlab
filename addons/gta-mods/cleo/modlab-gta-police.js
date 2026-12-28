// ModLab GTA police and combat: tougher free roam, original missions (San Andreas DE).
//
// Free roam: faster police at 1-3 stars, more officers and cars, more roadblocks, better aim, 30% more gun damage for
// everybody. SWAT comes from 4 stars like in the original game, 5 stars mix FBI and SWAT, 6 stars mix army and FBI. Half a minute of 6 stars brings a
// seventh star: a tank, and an attack helicopter and a jet that take turns, with pauses. Then the ordinary police steps back
// (fewer, worse aim, original gun damage), or nobody lives longer than 20 seconds. The game's own counter stays at 6
// (above that its police cars get speed 0), so saves stay as they are. modlab_gta_police.addon64 draws the star and tells
// other scripts about it.
// The game marks a running mission in its script memory; while that mark is set, every number goes back to
// the original. F2 > Police switches the whole thing off and on.
// Nothing is written unless the game version and every original number are as expected. Game files stay untouched:
// removing this script brings the original behaviour back on the next start.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80], [0x5685100, 80 * 0x70, 0x5685130], [0x53eb720, 16, 0x53eb740],
  [0x572b598, 8, 0x572b5c0], [0x1053900, 0x400, 0x10531e0], [0x1069b00, 0x200, 0x10693e0], [0x1187400, 0x180, 0x1186ce0], [0x1218300, 0x200, 0x1217be0]];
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
const SCRIPT_SPACE = 0x51beae0, MISSION_FLAG = 0x521c91c;   // the flag holds an offset into the script space
const WEAPONS = 0x5685100, WEAPON_SIZE = 0x70, WEAPON_COUNT = 80, DAMAGE = 0x22, INSTANT_HIT = 1;
const DAMAGE_FACTOR = 1.3;
const PLAYERS = 0x53eb720;                                  // first player: [ped, wanted data, ...]
const LEVEL = 0x2c, FLAGS = 0x1e, SWAT = 8, FBI = 16;       // in the wanted data

// 6 stars start at 4600 points. The menu's "Wanted +1" gives 4620 and the game takes off 1 or 2 a second without police
// nearby, so they were gone after 10 to 20 seconds. We hold the points while counting and in the first part of the star.
const SIX = 4600, HOLD_AT = 4660;
const SEVENTH_AFTER = 30, SEVENTH_HOLD = 90;                // seconds of 6 stars; seconds that the seventh star cannot be lost
const ARMY_MAN = 287, COP_TYPE = 6, SPAWN_EVERY = 20, AGAIN_AFTER = 60, TOO_FAR = 450, TOO_FAR_JET = 1000;
const AIR_REST = 20;                                        // seconds with an empty sky between the helicopter and the jet
const RUNS = 2, HELI_ATTACK = 12, HELI_REST = 10, JET_REST = 15, LEAVES_IN = 30, LONGEST_RUN = 45;   // attacks per visit; seconds
const MAX_TOGETHER = 6;                                     // our vehicles and those of another script (the eighth star)
const UNITS = [
  { name: "tank", model: 432 }, { name: "helicopter", model: 425, air: true }, { name: "jet", model: 520, air: true },
];

// [address of the instruction, its original bytes, position of the changed byte(s), new value(s), and during the seventh star]
const PATCHES = [
  // officers and cars per number of stars; chance of a roadblock per spot (of 128)
  [0x1187527, "66c743190101", 4, [2, 1]],
  [0x11874fd, "66c743190302", 4, [4, 3]],
  [0x11874d1, "66c743190402", 4, [6, 4]], [0x11874c5, "b80c000000", 1, [24]],
  [0x1187499, "66c743190602", 4, [8, 4]], [0x118748d, "b812000000", 1, [36]],
  [0x1187463, "66c743190803", 4, [10, 5]], [0x1187457, "b818000000", 1, [48]],
  [0x1187411, "66c743190a03", 4, [10, 6], [5, 2]], [0x1187405, "b81e000000", 1, [60], [12]],
  // speed of police cars, 1 unit = 3 km/h; at 3 stars 54 -> 66 times the top speed (another constant of the game)
  [0x105392b, "b819000000", 1, [35]], [0x1053935, "b822000000", 1, [45]],
  [0x105394e, "f30f5905425fb703", 4, [0x2a, 0x65, 0x16, 0x03]],
  // the same speeds close to the player: 1 star in a car, 1 star on foot (13 near you stays), 2 stars in a car, on foot
  [0x1053b02, "41c680080600000f", 7, [21]], [0x1053b16, "b819000000", 1, [35]],
  [0x1053b39, "b819000000", 1, [35]], [0x1053b3e, "8d48f4", 2, [0xea]],
  [0x1053c29, "41c680080600001b", 7, [36]], [0x1053c3a, "b822000000", 1, [45]],
  [0x1053c57, "b822000000", 1, [45]],
  // aim: SWAT, FBI, army, officer
  [0x121835b, "66c783110a00004644", 8, [76]], [0x12183a1, "66c783110a00003c4c", 8, [84], [60]],
  [0x12183e7, "66c783110a00005054", 8, [90], [60]], [0x1218429, "c683120a00003c", 6, [70]],
  // a plane that attacks the player gets no target while the player is on foot, so it only circles: aim at the player
  [0x1069be5, "488bd3", 2, [0xd1]], [0x1069c0c, "488b98c8070000", 2, [0x80]], [0x1069c13, "488bd3", 2, [0xd0]],
];

const SPEED = [0x105394e, "f30f59058a66b703", 4, [0x6a, 0x6c, 0x16, 0x03]];     // points at its number, so it differs in the Epic build

const OFF = 0, TOUGH = 1, CALM = 2;                        // CALM: the seventh star
const COPS = 0x19, CROWD = [5, 2];                         // in the wanted data: officers and cars at most, as in PATCHES
const bytesOf = (hex) => hex.match(/../g).map((x) => parseInt(x, 16));
const same = (a, b) => a.every((v, i) => v === b[i]);
const changed = ([, hex, at, tough, calm], mode = TOUGH) => {
  const value = mode === CALM && calm ? calm : tough;
  return bytesOf(hex).map((b, i) => (mode !== OFF && i >= at && i < at + value.length ? value[i - at] : b));
};

function makeTuning(mem) {
  const patches = PATCHES.map((p) => (mem.epic && p[0] === SPEED[0] ? SPEED : p));
  const code = (p) => bytesOf(p[1]).map((_, i) => mem.ReadU8(p[0] + i, false, true));
  const damage = {};            // weapon -> [original, ours]
  let on = OFF;

  // "original", "ours" (this script was reloaded while it was active) or null
  function state() {
    const pe = mem.ReadI32(0x3c, false, true);
    if (![TIME_STAMP, EPIC_STAMP].includes(mem.ReadI32(pe + 8, false, true)) || mem.ReadI32(pe + 0x50, false, true) !== IMAGE_SIZE) return null;
    const is = (mode) => patches.every((p) => same(code(p), changed(p, mode)));
    return is(OFF) ? "original" : is(TOUGH) || is(CALM) ? "ours" : null;
  }
  function eachGun(f) {
    for (let i = 0; i < WEAPON_COUNT; i++) {
      const at = WEAPONS + i * WEAPON_SIZE;
      if (mem.ReadI32(at, false, true) !== INSTANT_HIT) continue;
      const now = mem.ReadU16(at + DAMAGE, false, true);
      if (now > 0 && now < 1000) f(i, now, (v) => mem.WriteU16(at + DAMAGE, v, false, true));
    }
  }
  const boost = (v) => Math.round(v * DAMAGE_FACTOR);
  function adopt() {            // reloaded: work out the originals from our own numbers
    on = patches.every((p) => same(code(p), changed(p))) ? TOUGH : CALM;
    if (on === TOUGH) eachGun((i, now) => { damage[i] = [Math.round(now / DAMAGE_FACTOR), now]; });
  }
  function set(want) {
    if (want !== on) {
      for (const p of patches) {
        const to = changed(p, want);
        for (let i = p[2]; i < p[2] + p[3].length; i++) mem.WriteU8(p[0] + i, to[i], true, true);
      }
    }
    // checked every time: the game reads weapon.dat again when it sets up a new game
    eachGun((i, now, write) => {
      const d = damage[i];
      if (want === TOUGH && !(d && now === d[1])) { damage[i] = [now, boost(now)]; write(boost(now)); }
      if (want !== TOUGH && d) { if (now === d[1]) write(d[0]); delete damage[i]; }
    });
    on = want;
  }
  function inMission() {
    const offset = mem.ReadI32(MISSION_FLAG, false, true);
    return offset > 0 && offset < MISSION_FLAG - SCRIPT_SPACE && mem.ReadI32(SCRIPT_SPACE + offset, false, true) === 1;
  }
  return { state, adopt, set, inMission, isOn: () => on, guns: () => Object.keys(damage).length };
}

// Which units the game sends. Its own order: SWAT first, then FBI, then army; these marks are the ones missions use too.
function makeForces(mem) {
  let ours = 0;
  function data(stars) {
    const lo = mem.ReadI32(PLAYERS + 8, false, true) >>> 0, hi = mem.ReadI32(PLAYERS + 12, false, true);
    if (hi <= 0 || hi > 0x7fff) return 0;
    const at = hi * 0x100000000 + lo;
    return mem.ReadI32(at + LEVEL, false, false) === stars ? at : 0;
  }
  const wish = (stars, sec) => (stars === 5 && sec % 60 < 20 ? SWAT : stars === 6 && sec % 60 < 20 ? FBI : 0);
  function set(stars, sec, active) {
    const want = active ? wish(stars, sec) : 0;
    if (want === ours) return;
    const at = data(stars);
    if (!at) return;
    const now = mem.ReadU8(at + FLAGS, false, false);
    mem.WriteU8(at + FLAGS, (now & ~ours) | want, false, false);
    ours = want;
  }
  function crowd() {            // the game fills these in when the points change; at the seventh star we want them now
    const at = data(6);
    if (at) CROWD.forEach((v, i) => mem.WriteU8(at + COPS + i, v, false, false));
  }
  function hold() {             // only while the game itself still says 6: a cleared level stays cleared
    const at = data(6);
    if (!at) return;
    const points = mem.ReadI32(at, false, false);
    if (points >= SIX && points < HOLD_AT) mem.WriteI32(at, HOLD_AT, false, false);
  }
  return { set, wish, hold, crowd };
}

// The game leaves a jet flown by the computer on its missiles, which it then never combines with the guns.
function makeJetGuns(mem) {
  const VEHICLES = 0x572b598, SIZE = 0xdb8, MODEL = 0x3a, WEAPON = 0x80b, GUNS = 1, MISSILES = 3;
  const pointer = (at, own) => mem.ReadI32(at + 4, false, own) * 0x100000000 + (mem.ReadI32(at, false, own) >>> 0);
  const good = (p) => p > 0x10000 && p < 0x7fffffffffff;
  return (car) => {
    const pool = pointer(VEHICLES, true), slot = car >> 8;
    if (!good(pool) || slot < 0) return false;
    const list = pointer(pool, false), used = pointer(pool + 8, false);
    if (!good(list) || !good(used) || mem.ReadU8(used + slot, false, false) !== (car & 0xff)) return false;
    const jet = list + slot * SIZE;
    if (mem.ReadU16(jet + MODEL, false, false) !== 520 || mem.ReadU8(jet + WEAPON, false, false) !== MISSILES) return false;
    mem.WriteU8(jet + WEAPON, GUNS, false, false);
    return true;
  };
}

// The seventh star: our own vehicles. nat = native(), all times in seconds.
function makeArmy(nat, random, jetGuns) {
  const P = 0;
  let units = [], requested = false, nextSpawn = 0, leaving = 0, nextAir = 0, lastAir = "jet";
  const again = {};
  const alive = (u) => nat("DOES_VEHICLE_EXIST", u.car) && !nat("IS_CAR_DEAD", u.car);
  const me = () => nat("GET_PLAYER_CHAR", P);
  const taken = (u) => nat("DOES_VEHICLE_EXIST", u.car) && nat("IS_CHAR_IN_CAR", me(), u.car);

  function letGo(u) {           // the game may clean it up when it likes
    if (nat("DOES_CHAR_EXIST", u.man)) nat("MARK_CHAR_AS_NO_LONGER_NEEDED", u.man);
    if (nat("DOES_VEHICLE_EXIST", u.car)) nat("MARK_CAR_AS_NO_LONGER_NEEDED", u.car);
  }
  function remove(u) {
    if (taken(u)) { letGo(u); return; }
    if (nat("DOES_CHAR_EXIST", u.man)) nat("DELETE_CHAR", u.man);
    if (nat("DOES_VEHICLE_EXIST", u.car)) nat("DELETE_CAR", u.car);
  }
  function distance(u) {
    const a = nat("GET_CAR_COORDINATES", u.car), b = nat("GET_CHAR_COORDINATES", me());
    return Math.hypot(a.x - b.x, a.y - b.y);
  }
  function models(want) {
    if (want === requested) return;
    for (const m of [ARMY_MAN, ...UNITS.map((u) => u.model)]) nat(want ? "REQUEST_MODEL" : "MARK_MODEL_AS_NO_LONGER_NEEDED", m);
    requested = want;
  }
  function place(kind) {        // where it appears: a road for a tank, the air for the others; null = no good spot now
    const p = nat("GET_CHAR_COORDINATES", me());
    if (kind.name === "tank") {
      for (let n = 15; n <= 95; n += 10) {
        const r = nat("GET_NTH_CLOSEST_CAR_NODE_WITH_HEADING", p.x, p.y, p.z, n);
        if (!r) continue;
        const far = Math.hypot(r.x - p.x, r.y - p.y);
        if (far >= 90 && far <= 220 && Math.abs(r.z - p.z) < 40) return { x: r.x, y: r.y, z: r.z + 1, heading: r.heading };
      }
      return null;
    }
    const a = random() * 2 * Math.PI, far = kind.name === "jet" ? 320 : 180;
    const x = p.x + Math.cos(a) * far, y = p.y + Math.sin(a) * far;
    const ground = Math.max(nat("GET_GROUND_Z_FOR_3D_COORD", x, y, 1000) || 0, p.z);
    // heading 0 = north; look at the player
    const heading = ((Math.atan2(x - p.x, p.y - y) * 180) / Math.PI + 360) % 360;
    return { x, y, z: ground + (kind.name === "jet" ? 110 : 60), heading };
  }
  function spawn(kind, now) {
    if (![ARMY_MAN, kind.model].every((m) => nat("HAS_MODEL_LOADED", m))) return false;
    const s = place(kind);
    if (!s) return false;
    const car = nat("CREATE_CAR", kind.model, s.x, s.y, s.z);
    const u = { kind: kind.name, car, man: 0 };
    units.push(u);
    nat("SET_CAR_HEADING", car, s.heading);
    u.man = nat("CREATE_CHAR_INSIDE_CAR", car, COP_TYPE, ARMY_MAN);
    if (kind.name === "tank") {
      nat("SET_CAR_CRUISE_SPEED", car, 20);
      nat("SET_CAR_DRIVING_STYLE", car, 2);
      nat("SET_CAR_MISSION", car, 2);           // ram the player, coming from far
    } else if (kind.name === "helicopter") {
      nat("SET_HELI_BLADES_FULL_SPEED", car);
      attack(u, now);
    } else {
      nat("PLANE_STARTS_IN_AIR", car);
      nat("SET_PLANE_UNDERCARRIAGE_UP", car, true);
      nat("SET_CAR_FORWARD_SPEED", car, 40);
      jetGuns(car);
      attack(u, now);
    }
    return true;
  }
  function attack(u, now) {
    u.runs = (u.runs || 0) + 1;
    if (u.kind === "jet") nat("PLANE_ATTACK_PLAYER", u.car, P, 40);
    else nat("HELI_ATTACK_PLAYER", u.car, P, 25);
    u.run = { close: Infinity, until: 0, end: now + LONGEST_RUN };
  }
  // They attack in runs with a pause after each, and leave after the last one. The jet: the game fires at 30 to 160 metres,
  // every other second; once past the player it flies on and turns. The helicopter goes back a bit after a few seconds.
  function fly(u, now) {
    if (u.gone) return;
    const a = nat("GET_CAR_COORDINATES", u.car), b = nat("GET_CHAR_COORDINATES", me());
    const far = Math.hypot(a.x - b.x, a.y - b.y), jet = u.kind === "jet";
    if (!u.run) {
      if (now >= u.back && (!jet || far > 300 || now >= u.back + 10)) attack(u, now);
      return;
    }
    const past = u.run.close < 160 && far > u.run.close;
    u.run.close = Math.min(u.run.close, far);
    if (!jet && !u.run.until && far < 160) u.run.until = now + HELI_ATTACK;
    if (now < u.run.end && (jet ? !past : !(u.run.until && now >= u.run.until))) return;
    const last = u.runs >= RUNS, k = (last ? 1500 : jet ? 500 : 220) / Math.max(far, 1);
    nat(jet ? "PLANE_GOTO_COORDS" : "HELI_GOTO_COORDS", u.car, b.x + (a.x - b.x) * k, b.y + (a.y - b.y) * k, b.z + 60, 40, 70);
    u.run = null;
    u.back = now + (jet ? JET_REST : HELI_REST);
    if (last) u.gone = now + LEAVES_IN;
  }
  function tick(now, room = MAX_TOGETHER) {     // once a second while the seventh star is on
    leaving = 0;
    models(true);
    units = units.filter((u) => {
      if (!alive(u) || taken(u) || !nat("DOES_CHAR_EXIST", u.man) || nat("IS_CHAR_DEAD", u.man)) {
        letGo(u);
        if (u.kind === "tank") again.tank = now + AGAIN_AFTER; else nextAir = now + AIR_REST;
        return false;
      }
      const seen = nat("IS_CAR_ON_SCREEN", u.car), tooFar = distance(u) > (u.kind === "jet" ? TOO_FAR_JET : TOO_FAR);
      if ((tooFar && !seen) || (u.gone && now >= u.gone && (!seen || now >= u.gone + LEAVES_IN))) {
        remove(u);
        if (u.gone) nextAir = now + AIR_REST;
        return false;
      }
      if (u.kind !== "tank") fly(u, now);
      return true;
    });
    if (now < nextSpawn || units.length >= room || nat("GET_AREA_VISIBLE") !== 0) return;
    // one tank, and one in the air: the helicopter and the jet take turns
    const free = (k) => (k.air ? now >= nextAir && k.name !== lastAir : now >= (again[k.name] || 0));
    const kind = UNITS.find((k) => free(k) && !units.some((u) => (u.kind !== "tank") === !!k.air));
    const came = kind && spawn(kind, now);
    if (came && kind.air) lastAir = kind.name;
    nextSpawn = now + (came ? SPAWN_EVERY : 2);
  }
  function leave(now) {         // the star is gone: out of sight first, all of them after 20 seconds
    models(false);
    if (!units.length) return;
    leaving = leaving || now + 20;
    units = units.filter((u) => {
      if (now < leaving && alive(u) && nat("IS_CAR_ON_SCREEN", u.car)) return true;
      remove(u);
      return false;
    });
  }
  function clear() {            // a mission starts, or the player is wasted or busted: at once
    models(false);
    for (const u of units.splice(0)) remove(u);
    for (const k of Object.keys(again)) delete again[k];
    nextSpawn = leaving = nextAir = 0;
    lastAir = "jet";
  }
  return { tick, leave, clear, count: () => units.length, list: () => units };
}

// Counts how long 6 stars last: on = the seventh star is there, hold = keep the points up.
function makeSeventh() {
  let since = -1;
  return (stars, now) => {
    if (stars < 6) { since = -1; return { on: false, hold: false }; }
    if (since < 0) since = now;
    return { on: now - since >= SEVENTH_AFTER, hold: now - since < SEVENTH_AFTER + SEVENTH_HOLD };
  };
}

function library(names, path) {
  const lib = DynamicLibrary.Load(path);
  const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
  return names.map((n) => Memory.Fn.X64I32(get(n)));
}

function starInView() {
  const name = "modlab_gta_police.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + name, name]) {
    try { return library(["modlab_police_star"], p)[0]; } catch (e) { /* the next path */ }
  }
  log("ModLab police: " + name + " not found, the seventh star is not drawn");
  return () => 0;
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

function main() {
  const memory = placed(Memory), game = makeTuning(memory);
  const state = game.state();
  if (!state) { log("ModLab police: unknown game version or other numbers than expected, nothing changed"); return; }
  if (state === "ours") game.adopt();
  const menu = menuLink(2);
  const drawStar = starInView(), forces = makeForces(memory), army = makeArmy(native, Math.random, makeJetGuns(memory));
  let seventh = makeSeventh(), enabled = true, last = "", lastSecond = -1, star = false, broken = false, seen = -1, lastStars = 0;
  log("ModLab police: ready (" + state + ")");
  while (true) {
    wait(50);
    if (menu.order() === 1) {
      enabled = !enabled;
      showTextBox(enabled ? "Tougher police and combat: ON (not in missions)" : "Tougher police and combat: OFF");
    }
    menu.tell(enabled ? 1 : 0);
    const mission = game.inMission();
    game.set(!enabled || mission ? OFF : star ? CALM : TOUGH);
    const now = !enabled ? "off, original numbers" : mission ? "mission, original numbers" : star ? "seventh star, calmer police" : "free roam, tougher";
    if (now !== last) { log("ModLab police: " + now + " (" + game.guns() + " guns)"); last = now; }

    const second = Math.floor(Date.now() / 1000);
    if (second === lastSecond) continue;
    lastSecond = second;
    if (broken) continue;
    try {
      const playing = native("IS_PLAYER_PLAYING", 0), stars = playing ? native("STORE_WANTED_LEVEL", 0) : 0;
      const active = enabled && !mission && playing;
      forces.set(stars, second, active);
      if (!active) seventh = makeSeventh();
      const { on, hold } = active ? seventh(stars, second) : { on: false, hold: false };
      if (hold) forces.hold();
      if (stars !== lastStars) { log("ModLab police: stars " + stars); lastStars = stars; }
      if (on && !star) showTextBox("SEVENTH STAR: the army comes for you");
      if (on !== star) log("ModLab police: seventh star " + (on ? "on" : "off"));
      star = on;
      const others = drawStar(star ? 1 : 0);    // vehicles of the script of the eighth star
      if (star) { forces.crowd(); army.tick(second, MAX_TOGETHER - others); }
      else if (active) army.leave(second);
      else army.clear();
      if (army.count() !== seen) { seen = army.count(); log("ModLab police: army " + (army.list().map((u) => u.kind).join(", ") || "none")); }
    } catch (e) {
      broken = true;
      log("ModLab police: seventh star stopped: " + e);
      try { forces.set(native("STORE_WANTED_LEVEL", 0), second, false); army.clear(); } catch (x) { /* nothing left to tidy */ }
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, SPEED, PATCHES, makeTuning, changed, bytesOf, makeForces, makeArmy, makeSeventh, makeJetGuns, OFF, TOUGH, CALM };
else main();
