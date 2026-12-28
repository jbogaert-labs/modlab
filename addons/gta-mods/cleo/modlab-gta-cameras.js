// ModLab speed cameras and red-light cameras (San Andreas DE), with a fine per city: Los Santos, San Fierro and Las Venturas.
// On from the start; F2 > Police switches it off and the menu remembers that. Never in missions or during the riots.
//
// Red light: the game derives its traffic lights from its own clock, one phase for north-south and one for east-west. A camera flashes when the
// player drives over a stop line while his light is red. Without a camera, a police officer who sees it counts it as a crime.
// Speed: the camera measures on a straight road, in both directions, and gives a few km/h for free.
// Fine: goes in the book of the city and is paid in F2. After a day in the game it is raised, and then the police comes: at the door, with a wheel clamp,
// and at last with the tow truck; the car is bought back at the police station. With that switched off, the money is simply collected.
// The photo that a camera takes is shown next to the fine; it needs modlab_gta_flash.addon64, without it there is only the text.
// Nothing is created in the world: flash and camera light last one frame. Nothing ends up in a save; the books are in the menu's keep file.
//
// Where the cameras hang comes from modlab-gta-cameras.json, which ModLab makes from the road network of the user's own game (plugins/gta_roads.py):
// red: x, y, z, direction x and y, half the width, phase, camera x, y, z. speed: the same with the limit instead of the phase.
// lines: all stop lines with a light, as red without the last three.
import PLACES from "./modlab-gta-cameras.json";
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80], [0x53eb720, 16, 0x53eb740], [0x523a458, 4, 0x523a518], [0x51bd0d9, 1, 0x51bd0d9], [0x51bd101, 1, 0x51bd101],
  [0x572b454, 1, 0x572b475], [0x572b5a0, 8, 0x572b5c8], [0x53e2ad8, 24, 0x53e2b18], [0x53e2422, 1, 0x53e2462]];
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
const SCRIPT_SPACE = 0x51beae0, MISSION_FLAG = 0x521c91c, PLAYERS = 0x53eb720, CLOCK = 0x523a458, ALL_GREEN = 0x51bd0d9, RIOT = [0x51bd101, 0x572b454];
const PED_POOL = 0x572b5a0, COP = 6;
const FROM = [0, 50, 180, 550, 1200, 2400, 4600];           // points where a star starts
const CHANNEL = 23, WANTED = 20;                            // of the menu; slots: 0 choice (2 = off), 1-3 open fines, 4-6 seconds left, 7-9 step, 10 bailiff (2 = off), 11 photo (2 = off)
const CITIES = [                                            // a fine: base + per km/h too fast; red light
  { name: "Los Santos", base: 50, per: 5, red: 150 },
  { name: "San Fierro", base: 75, per: 6, red: 200 },
  { name: "Las Venturas", base: 100, per: 8, red: 250 },
];
const FREE = 8, HARD = 40;                                  // km/h too fast that is let go; from here on it counts as dangerous driving
const POINTS = { speed: 8, hard: 20, red: 15, seen: 35 };   // for the bar behind the stars; a camera alone never gives a star at once
const DAY = 24 * 60, RAISE = 1.5;                           // seconds to pay (a day in the game), and what it costs after that
const RED_FOR = 0.7, SLOW = 4;                              // seconds that it must be red already; metres per second below which nobody flashes
const AGAIN = 20, NEAR = 120;                               // seconds before the same camera flashes again; metres
const TICKET = { red: 1, speed: 2, seen: 3, late: 4, paid: 5, poor: 6, door: 7, clamp: 8, towed: 9, buy: 10, back: 11 };
// Not on the plate register: emergency services, and everything that does not drive on the road.
const FREE_CARS = new Set([407, 416, 427, 490, 523, 528, 544, 596, 597, 598, 599, 601,
  417, 425, 430, 441, 446, 447, 449, 452, 453, 454, 460, 464, 465, 469, 472, 473, 476, 481, 484, 487, 488, 493, 497,
  501, 509, 510, 511, 512, 513, 519, 520, 537, 538, 539, 548, 553, 563, 564, 577, 592, 593, 594, 595]);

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
  return {
    known, inMission,
    clock: () => mem.ReadI32(CLOCK, false, true) >>> 0,
    riot: () => RIOT.some((a) => mem.ReadU8(a, false, true) !== 0),
    allGreen: () => mem.ReadU8(ALL_GREEN, false, true) !== 0,
    points: () => { const at = data(); return at ? mem.ReadI32(at, false, false) : null; },
    setPoints: (v) => { const at = data(); if (at) mem.WriteI32(at, v, false, false); },
    people() {
      const p = pointer(PED_POOL, true), list = p && pointer(p, false), flags = p && pointer(p + 8, false), size = p ? mem.ReadI32(p + 16, false, false) : 0, all = [];
      if (list && flags && size >= 20 && size <= 2000) for (let i = 0; i < size; i++) { const f = mem.ReadU8(flags + i, false, false); if (f < 0x80) all.push(i * 256 + f); }
      return all;
    },
  };
}

// The light of a phase at this time of the game's clock (ms): 0 green, 1 amber, 2 red; and since how many seconds it is red.
function lightAt(ms, phase) {
  const t = Math.floor(ms / 2) % 16384;
  if (phase === 1) return t < 5000 ? { c: 0, red: 0 } : t < 6000 ? { c: 1, red: 0 } : { c: 2, red: (t - 6000) / 500 };
  return t < 6000 ? { c: 2, red: (t + 4384) / 500 } : t < 11000 ? { c: 0, red: 0 } : t < 12000 ? { c: 1, red: 0 } : { c: 2, red: (t - 12000) / 500 };
}
const cityAt = (p) => (p.x < -1000 ? 1 : p.y > 600 ? 2 : 0);   // the countryside belongs to the nearest city
const fineFor = (city, over) => Math.round((CITIES[city].base + CITIES[city].per * over) / 5) * 5;

// The photo of a camera (modlab_gta_flash.addon64): for a few frames the camera of the game stands at the roadside, while the last normal picture stays on the
// screen. No free view from there: the photo is what the player sees. Whatever happens, the camera of the game comes back.
const PHOTO = { most: 700, close: [4, 32], wide: 8.5, lead: 0.09, game: [620, 40] };        // ms; metres to the car; metres of road in the photo; seconds ahead; crop of the player's own view
function makePhoto(nat, { flash = null, camera = () => {}, clock = () => 0, note = () => {} }) {
  const there = !!flash && flash.hello(1) === 1;
  let wanted = true, now = null;
  // where the photo can be taken from: a little ahead of the pole, the pole itself, in front of the car, across the road
  function view(cam, p, dx, dy) {
    const side = (cam[0] - p.x) * dy - (cam[1] - p.y) * dx >= 0 ? 1 : -1, at = (f, r, up) => [p.x + dx * f + dy * r, p.y + dy * f - dx * r, p.z + up], to = [p.x, p.y, p.z];
    for (const c of [[cam[0] + dx * 7, cam[1] + dy * 7, Math.min(cam[2], p.z + 2.6)], at(8.5, 3.5 * side, 1.9), at(9, 0.5 * side, 2.2), at(8.5, -3.5 * side, 1.9), cam, at(-8.5, 3.5 * side, 1.9)]) {
      const d = Math.hypot(c[0] - p.x, c[1] - p.y);
      if (d < PHOTO.close[0] || d > PHOTO.close[1]) continue;
      const g = nat("GET_GROUND_Z_FOR_3D_COORD", c[0], c[1], c[2] + 0.5); if (!(g < c[2] - 0.4)) continue;             // not under the road or in a wall
      if (nat("IS_LINE_OF_SIGHT_CLEAR", ...c, to[0], to[1], to[2] + 0.4, true, false, false, true, false)) return { c, d };
    }
    return null;
  }
  function restore() {
    if (!now) return;
    const q = now; now = null;
    if (q.away) try { nat("RESTORE_CAMERA_JUMPCUT"); } catch (e) { note("not undone: " + e); }
    flash.done();
  }
  return {
    there: () => there, want(on) { wanted = on; if (!on) restore(); }, busy: () => !!now, eye: () => (now && now.away ? now.from : null), stop: restore,
    // cam: the pole; p: the car; dx, dy: the way it goes; v: metres a second
    begin(real, { cam, p, dx, dy, v, city, number, kmh, limit }) {
      if (!there || !wanted || now) return false;
      if (!flash.info(city, number, kmh, limit, clock())) return false;
      const s = view(cam, p, dx, dy);
      if (!s) { flash.take(0, ...PHOTO.game); return true; }
      if (!flash.freeze()) return false;
      const k = v * PHOTO.lead; now = { at: real, from: s.c, to: [p.x + dx * k, p.y + dy * k, p.z + 0.1], crop: Math.round(Math.max(280, Math.min(620, (1000 * 0.625 * PHOTO.wide) / (2 * s.d * 0.7) * 1.78))), away: false };
      return true;
    },
    step(real) {                                            // every frame
      if (!now) return;
      const s = flash.state(), late = real - now.at > PHOTO.most || real < now.at;                    // 1 asked, 2 the picture stands still, 3 waits for the good moment, 4 taken, 5 failed
      if (late || s === 5 || s === 0 || s === 4) return restore();
      if (s === 2 && !now.away) { now.away = true; camera(...now.from); nat("POINT_CAMERA_AT_POINT", ...now.to, 2); flash.take(1, now.crop, 0); }
    },
  };
}

function makeCameras(nat, world, hooks, places = PLACES) {
  const { ticket = () => {}, note = () => {}, levelOn = () => false, photo = () => {}, lens = () => null } = hooks;
  const place = (q) => ({ city: cityAt({ x: q[0], y: q[1] }), x: q[0], y: q[1], z: q[2], dx: q[3], dy: q[4], w: q[5], at: -99 });
  const reds = places.red.map((q) => ({ ...place(q), phase: q[6], cam: q.slice(7, 10) }));
  const speeds = places.speed.map((q) => ({ ...place(q), limit: q[6], cam: q.slice(7, 10) }));
  const same = (a, b) => Math.hypot(a.x - b.x, a.y - b.y) < 1 && a.dx * b.dx + a.dy * b.dy > 0.9;
  const lines = places.lines.map((q) => ({ ...place(q), phase: q[6], cam: null })).filter((l) => !reds.some((r) => same(r, l)));
  [reds, speeds].forEach((l) => l.forEach((q, i) => { q.number = 1 + i % 99; }));
  const all = [...reds, ...speeds, ...lines], books = [0, 1, 2].map(() => ({ open: 0, left: 0, stage: 0, car: null }));
  const bailiff = makeBailiff(nat, world, { ...hooks, kinds: TICKET }, books); let collect = true;
  let near = [], from = null, was = null, last = -99, flash = null, dead = true;

  function choose(p) {                                      // what is near; again after 25 metres
    if (from && Math.hypot(p.x - from.x, p.y - from.y) < 25) return;
    from = { x: p.x, y: p.y };
    const close = (d) => (q) => Math.abs(q.x - p.x) < d && Math.abs(q.y - p.y) < d;
    near = all.filter(close(NEAR));
  }
  const red = (q) => { const l = lightAt(world.clock(), q.phase); return !world.allGreen() && l.c === 2 && l.red >= RED_FOR; };

  // Did the car go over the line of q between two frames? along = also the other way (speed camera).
  function crosses(q, a, b, along) {
    if (Math.abs(b.z - q.z) > 5) return 0;
    const s = (a.x - q.x) * q.dx + (a.y - q.y) * q.dy, e = (b.x - q.x) * q.dx + (b.y - q.y) * q.dy;
    const way = s < 0 && e >= 0 ? 1 : along && s > 0 && e <= 0 ? -1 : 0;
    if (!way) return 0;
    const f = s / (s - e), x = a.x + (b.x - a.x) * f - q.x, y = a.y + (b.y - a.y) * f - q.y, side = x * q.dy - y * q.dx;     // metres beside the middle
    return Math.abs(side) <= q.w ? way : 0;
  }

  function crime(n) {                                       // a little on the way to the next star
    const now = world.points(), s = nat("STORE_WANTED_LEVEL", 0);
    if (now === null || now < 0 || s >= 6 || now >= FROM[6]) return;
    const top = FROM[Math.min(6, s + 1)] - 1;               // only with a difficulty another script turns the points into a star
    const next = levelOn() ? now + n : Math.max(now, Math.min(top, now + n));
    if (next !== now) world.setPoints(next);
  }
  function fine(city, amount) {
    const b = books[city];
    if (!b.open) { b.left = DAY; b.stage = 0; }
    b.open = Math.min(999999, b.open + amount);
    hooks.keep && hooks.keep(books);
  }
  function shoot(q, t) { q.at = t; flash = { cam: q.cam, at: t, hit: false }; }
  function witness(p) {                                     // a police officer who sees it
    for (const h of world.people()) {
      if (nat("GET_PED_TYPE", h) !== COP || nat("IS_CHAR_DEAD", h)) continue;
      const c = nat("GET_CHAR_COORDINATES", h);
      if (Math.hypot(c.x - p.x, c.y - p.y) < 45 && Math.abs(c.z - p.z) < 8 && nat("IS_LINE_OF_SIGHT_CLEAR", c.x, c.y, c.z + 0.8, p.x, p.y, p.z + 0.7, true, false, false, false, false)) return true;
    }
    return false;
  }

  function drives(car, me) { const d = nat("GET_DRIVER_OF_CAR", car); return !(d > 0) || d === me; }     // not as a passenger
  function idle() { bailiff.stop(); was = null; from = null; near = []; flash = null; dead = true; return false; }

  function tick(t) {                                        // every frame, t = seconds of the game's clock
    const dt = t - last; last = t;
    if (dt < 0 || dt > 2) { was = null; for (const q of all) q.at = Math.min(q.at, t); }
    if (!nat("IS_PLAYER_PLAYING", 0) || world.inMission() || world.riot()) return idle();
    if (nat("GET_AREA_VISIBLE") !== 0) { idle(); bailiff.tick(t, 0, 0, null, false, true); return false; }
    dead = false;
    const me = nat("GET_PLAYER_CHAR", 0), p = nat("GET_CHAR_COORDINATES", me), free = nat("IS_PLAYER_CONTROL_ON", 0) && !nat("GET_FADING_STATUS");
    choose(p);
    if (dt > 0 && dt <= 2 && free) { due(dt); if (!collect || books.some((b) => b.stage === 4)) bailiff.tick(t, dt, me, p, free, false); }
    const car = free && nat("IS_CHAR_IN_ANY_CAR", me) ? nat("STORE_CAR_CHAR_IS_IN_NO_SAVE", me) : -1;
    if (!(car > 0) || !drives(car, me) || FREE_CARS.has(nat("GET_CAR_MODEL", car))) { was = null; return true; }
    if (dt > 0 && dt <= 2) bailiff.drove(car, nat("GET_CAR_MODEL", car), dt);
    const now = { x: p.x, y: p.y, z: p.z, car };
    if (was && was.car === car && Math.hypot(now.x - was.x, now.y - was.y) < 12) {
      const v = Math.abs(nat("GET_CAR_SPEED", car)), kmh = Math.round(v * 3.6);
      for (const q of near) {
        const way = crosses(q, was, now, q.limit > 0);
        if (!way || v < SLOW || t - q.at < AGAIN) continue;
        const c = CITIES[q.city];
        const snap = () => photo({ cam: q.cam, p, dx: q.dx * way, dy: q.dy * way, v, city: q.city, number: q.number, kmh, limit: q.limit || 0 });
        if (q.limit) {
          const over = kmh - q.limit;
          if (over <= FREE) continue;
          shoot(q, t); const amount = fineFor(q.city, over);
          fine(q.city, amount); crime(over >= HARD ? POINTS.hard : POINTS.speed); ticket(TICKET.speed, q.city, amount, kmh, q.limit); snap();
          note(c.name + ": " + kmh + " km/h where " + q.limit + " is allowed, fine " + amount);
        } else if (red(q)) {
          if (q.cam) {
            shoot(q, t); fine(q.city, c.red); crime(POINTS.red); ticket(TICKET.red, q.city, c.red, kmh, 0); snap();
            note(c.name + ": red light, fine " + c.red);
          } else if (witness(p)) { q.at = t; crime(POINTS.seen); ticket(TICKET.seen, q.city, 0, kmh, 0); note("red light, seen by the police"); }
        }
        if (q.at === t) for (const o of near) if (o !== q && Math.hypot(o.x - q.x, o.y - q.y) < 45) o.at = t;     // one crossing, one fine
      }
    }
    was = now;
    return true;
  }

  function due(dt) {                                        // the days run while he plays
    books.forEach((b, city) => {
      if (!b.open || b.stage || b.left <= 0) return;
      const before = Math.ceil(b.left / 60);
      b.left -= dt;
      if (b.left > 0) { if (Math.ceil(b.left / 60) !== before) hooks.keep && hooks.keep(books); return; }
      if (!collect) { b.open = Math.min(999999, Math.round(b.open * RAISE)); b.stage = 1; b.left = 0; hooks.keep && hooks.keep(books); ticket(TICKET.late, city, 0, b.open, 0); note(CITIES[city].name + ": not paid in time, now " + b.open); return; }
      const want = Math.round(b.open * RAISE), take = Math.max(0, Math.min(want, nat("STORE_SCORE", 0)));
      if (take) nat("ADD_SCORE", 0, -take);
      b.open = want - take; b.left = b.open ? DAY : 0;
      hooks.keep && hooks.keep(books); ticket(TICKET.late, city, take, b.open, 0);
      note(CITIES[city].name + ": collected " + take + ", still open " + b.open);
    });
  }
  function pay(city) {
    const b = books[city];
    if (!b || !b.open) return false;
    if (b.stage === 4) { ticket(TICKET.towed, city, b.open, 0, 0); return false; }       // that is done at the station
    const can = !world.inMission() && nat("IS_PLAYER_PLAYING", 0) && nat("STORE_SCORE", 0) >= b.open;
    if (!can) { ticket(TICKET.poor, city, b.open, 0, 0); return false; }
    const amount = b.open;
    nat("ADD_SCORE", 0, -amount); if (b.stage === 3) bailiff.loose(); if (b.stage) bailiff.paid(); b.open = b.left = b.stage = 0; b.car = null;
    hooks.keep && hooks.keep(books); ticket(TICKET.paid, city, amount, 0, 0); note(CITIES[city].name + ": paid " + amount);
    return true;
  }

  // From modlab-gta-corrupt-officer: a fine that disappears without paying (not a car that is at the station already), and one that comes back.
  function forgive(city) {
    const b = books[city];
    if (!b || !b.open || b.stage === 4) return false;
    if (b.stage === 3) bailiff.loose(); if (b.stage) bailiff.paid(); b.open = b.left = b.stage = 0; b.car = null; b.k = null;
    hooks.keep && hooks.keep(books); return true;
  }

  function draw(t, eye) {                                   // every frame: a corona or a light lasts one frame
    if (dead) return 0;
    let n = bailiff.draw(); const from = lens();                // from: a photo is being taken there, so only the light of the flash
    if (from) { nat("DRAW_LIGHT_WITH_RANGE", ...from, 255, 255, 255, 30); return n + 1; }
    for (const q of near) if (q.cam && Math.hypot(eye.x - q.x, eye.y - q.y) < 70) { nat("DRAW_CORONA", ...q.cam, 0.1, 0, 0, 255, 60, 0); n++; }
    if (flash) {
      const d = t - flash.at;
      if (d > 0.45 || d < 0) flash = null;
      else if (d < 0.09 || (d > 0.2 && d < 0.29)) {
        nat("DRAW_LIGHT_WITH_RANGE", ...flash.cam, 255, 255, 255, 30); nat("DRAW_CORONA", ...flash.cam, 3, 0, 0, 255, 255, 255); n++;
      }
    }
    return n;
  }
  // The bailiff on or off. Off: a car that was towed comes back on the list of fines, without the car being lost to a bug.
  function setBailiff(on) {
    collect = !on;
    if (!on) { bailiff.stop(); books.forEach((b) => { if (b.stage && b.stage < 4) { b.stage = 0; b.left = DAY; b.car = null; } }); hooks.keep && hooks.keep(books); }
  }
  return { tick, draw, pay, forgive, charge: fine, idle, books, bailiff, setBailiff, reds, speeds, lines, state: () => ({ near, flash, dead }) };
}

// ------------------------------------------------------------------------------------------------------ unpaid fines
// One step at a time, per city, and only while the player is in that city (after FLEE_FOR everywhere):
// 0 time to pay, 1 an officer comes to the door, 2 last minutes to pay, 3 wheel clamp on his car, 4 car towed, to be bought back at the station.
// The car is the one he drove last. It is never made ours: the clamp only holds it still, and it lets go in missions, when paid and when switched off.
const VISIT = { last: 180, meet: 3, from: 14, gives: 60, after: 25, street: 300 };       // seconds to pay after the visit; metres; metres; seconds; seconds after coming outside; seconds after which he is found in the street
const CLAMP_FOR = 12 * 60, FLEE_FOR = 3 * DAY, TOW = [400, 600, 800], CAR_NEAR = 12, TOW_FAR = 70, MODS = 17, IMPOUND = 24;
const OFFICER = [280, 281, 282];                            // the officer's model in each city
// Police stations: where he stands to pay, and where the car is put on the road (x, y, z, heading).
const STATIONS = [
  { city: 0, name: "Los Santos", at: [1543, -1675, 13.5], car: [1533.3, -1672, 13.4, 0] },
  { city: 1, name: "San Fierro", at: [-1605.6, 717.5, 12], car: [-1605, 727.8, 11, 270] },
  { city: 2, name: "Las Venturas", at: [2287, 2426, 10.8], car: [2287, 2416.4, 10.7, 90] },
];

function makeBailiff(nat, world, hooks, books) {
  const { ticket = () => {}, note = () => {}, keep = () => {} } = hooks, B = hooks.kinds;
  let mine = null, officer = null, outsideAt = -99, wasIn = false, asked = null, clampCard = -99, standing = 0, giving = null, held = null;
  const flat = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const there = (car, model) => nat("DOES_VEHICLE_EXIST", car) && !nat("IS_CAR_DEAD", car) && nat("GET_CAR_MODEL", car) === model;

  function forget() {                                       // the officer goes his own way
    if (officer) { const o = officer; officer = null; if (nat("DOES_CHAR_EXIST", o.char)) nat("MARK_CHAR_AS_NO_LONGER_NEEDED", o.char); }
    if (asked !== null) { nat("MARK_MODEL_AS_NO_LONGER_NEEDED", asked); asked = null; }
  }
  function loose() { if (held) { const h = held; held = null; if (there(h.car, h.model)) nat("FREEZE_CAR_POSITION", h.car, false); } }
  function hold(c) { if (!held) { nat("FREEZE_CAR_POSITION", c.car, true); held = { car: c.car, model: c.model }; } }
  function stop() { forget(); loose(); standing = 0; if (giving) { nat("MARK_MODEL_AS_NO_LONGER_NEEDED", giving.model); giving = null; } }

  function drove(car, model, dt) {                          // every frame that he drives a car that can be taken
    if (!mine || mine.car !== car || mine.model !== model) mine = { car, model, for: 0 };
    mine.for += dt;
  }
  function describe(c) {
    const [one, two] = Object.values(nat("GET_CAR_COLOURS", c.car) || {}), mods = [];
    for (let i = 0; i < MODS; i++) { const m = nat("GET_CURRENT_CAR_MOD", c.car, i); mods.push(m > 0 ? m : 0); }
    return { model: c.model, a: one || 0, b: two || 0, paint: Math.max(0, nat("GET_CURRENT_VEHICLE_PAINTJOB", c.car) + 1), mods };
  }

  function spot(p) {                                        // a place near him with a free line, out of the picture if possible
    let best = null;
    for (let i = 0; i < 12; i++) {
      const a = (i * Math.PI) / 6, x = p.x + VISIT.from * Math.cos(a), y = p.y + VISIT.from * Math.sin(a), z = nat("GET_GROUND_Z_FOR_3D_COORD", x, y, p.z + 1.5);
      if (!(Math.abs(z - (p.z - 1)) < 1.5) || !nat("IS_LINE_OF_SIGHT_CLEAR", x, y, z + 1, p.x, p.y, p.z, true, true, false, true, false)) continue;
      if (!nat("IS_POINT_ON_SCREEN", x, y, z + 1, 1)) return { x, y, z };
      best = best || { x, y, z };
    }
    return best;
  }
  function visit(b, city, t, me, p, calm) {
    if (officer) {
      const o = officer, ok = nat("DOES_CHAR_EXIST", o.char) && !nat("IS_CHAR_DEAD", o.char);
      if (!ok || !calm || t - o.since > VISIT.gives) { forget(); return !ok; }              // hitting him does not make the fine go away
      const q = nat("GET_CHAR_COORDINATES", o.char);
      if (flat(p, q) < VISIT.meet && Math.abs(p.z - q.z) < 2) { nat("TASK_STAND_STILL", o.char, 4000); forget(); return true; }
      if (flat(p, q) > 60) forget();
      return false;
    }
    if (!calm || (t - outsideAt > VISIT.after && !(b.wait > VISIT.street))) return false;
    const m = OFFICER[city];
    if (asked === null) { nat("REQUEST_MODEL", m); asked = m; return false; }
    if (asked !== m || !nat("HAS_MODEL_LOADED", m)) return false;
    const s = spot(p);
    if (!s) return false;
    const char = nat("CREATE_CHAR", COP, m, s.x, s.y, s.z);
    officer = { char, since: t }; nat("TASK_GOTO_CHAR", char, me, VISIT.gives * 1000, 2);
    note(CITIES[city].name + ": officer at the door");
    return false;
  }

  function station(p, t, dt, calm) {                        // buying back a car
    const S = STATIONS.find((s) => books[s.city].stage === 4 && Math.abs(p.x - s.at[0]) < 60 && Math.abs(p.y - s.at[1]) < 60);
    if (giving) return give(t);
    if (!S || !calm) { standing = 0; return; }
    const z = nat("GET_GROUND_Z_FOR_3D_COORD", S.at[0], S.at[1], S.at[2] + 2), b = books[S.city];
    if (!nat("LOCATE_CHAR_ON_FOOT_3D", nat("GET_PLAYER_CHAR", 0), S.at[0], S.at[1], Math.abs(z - S.at[2]) < 4 ? z : S.at[2], 1.5, 1.5, 3, true)) { standing = 0; return; }
    if (!standing) ticket(B.buy, S.city, b.open, 0, 0);
    const before = standing; standing += dt;
    if (before < 3 && standing >= 3) {
      if (nat("STORE_SCORE", 0) < b.open) return ticket(B.poor, S.city, b.open, 0, 0);
      nat("REQUEST_MODEL", b.car.model); b.car.mods.forEach((m) => m && nat("REQUEST_VEHICLE_MOD", m));
      giving = { city: S.city, S, model: b.car.model, at: t };
    }
  }
  function give(t) {                                        // he pays only when the car really stands there
    const g = giving, b = books[g.city];
    if (t - g.at > 15 || b.stage !== 4) { giving = null; standing = 0; nat("MARK_MODEL_AS_NO_LONGER_NEEDED", g.model); note("car did not load, nothing paid"); return; }
    if (!nat("HAS_MODEL_LOADED", g.model) || nat("STORE_SCORE", 0) < b.open) return;
    const ready = b.car.mods.filter((m) => m && nat("HAS_VEHICLE_MOD_LOADED", m));
    if (ready.length < b.car.mods.filter((m) => m).length && t - g.at < 5) return;
    const [x, y, z, h] = g.S.car, ground = nat("GET_GROUND_Z_FOR_3D_COORD", x, y, z + 3), car = nat("CREATE_CAR", g.model, x, y, Math.abs(ground - z) < 4 ? ground + 0.6 : z + 0.6);
    nat("SET_CAR_HEADING", car, h); nat("CHANGE_CAR_COLOUR", car, b.car.a, b.car.b);
    if (b.car.paint) nat("GIVE_VEHICLE_PAINTJOB", car, b.car.paint - 1);
    ready.forEach((m) => nat("ADD_VEHICLE_MOD", car, m));
    nat("MARK_CAR_AS_NO_LONGER_NEEDED", car); nat("MARK_MODEL_AS_NO_LONGER_NEEDED", g.model);
    const amount = b.open; nat("ADD_SCORE", 0, -amount);
    b.open = b.left = b.stage = 0; b.car = null; giving = null; mine = { car, model: g.model, for: 99 };
    keep(books); ticket(B.back, g.city, amount, 0, 0); note(CITIES[g.city].name + ": car " + g.model + " bought back for " + amount);
  }

  // Every frame outside missions; inside = the player is in a building.
  function tick(t, dt, me, p, free, inside) {
    if (inside) { wasIn = true; forget(); return; }
    if (wasIn) { wasIn = false; outsideAt = t; }
    if (t < outsideAt) outsideAt = -99;
    const region = cityAt(p), stars = nat("STORE_WANTED_LEVEL", 0), foot = !nat("IS_CHAR_IN_ANY_CAR", me), calm = free && !stars && foot;
    books.forEach((b, city) => {
      if (!b.open || !b.stage) return;
      const here = region === city || b.left <= -FLEE_FOR;
      if (b.stage === 1) {
        if (!here) { b.left -= dt; return; }                // fled to another city: that holds for three days
        b.wait = (b.wait || 0) + dt;
        if (!visit(b, city, t, me, p, calm)) return;
        b.stage = 2; b.left = VISIT.last; b.wait = 0; keep(books); ticket(B.door, city, b.open, VISIT.last / 60, 0);
      } else if (b.stage === 2) {
        b.left -= dt;
        if (b.left > 0 || !here || !mine || mine.for < 10 || !there(mine.car, mine.model) || nat("IS_CHAR_IN_CAR", me, mine.car)) return;
        const c = nat("GET_CAR_COORDINATES", mine.car);
        if (flat(c, p) < CAR_NEAR || flat(c, p) > 150 || nat("IS_CAR_ON_SCREEN", mine.car) || cityAt(c) !== region || books.some((o) => o.stage === 3)) return;
        b.car = describe(mine); b.k = { car: mine.car, model: mine.model }; b.stage = 3; b.left = CLAMP_FOR; hold(mine); clampCard = t; keep(books);
        ticket(B.clamp, city, b.open, CLAMP_FOR / 60, 0); note(CITIES[city].name + ": clamp on car " + mine.model);
      } else if (b.stage === 3) {
        b.left -= dt;
        const k = b.k;                                      // he may drive another car in the meantime
        if (!k || !b.car || !there(k.car, k.model)) {
          // Gone while he was far away: towed. Gone beside him (garage, wreck, a new game): the clamp looks for another car.
          const far = b.far === true; held = null; b.far = false;
          if (far) towed(b, city); else { b.stage = 2; b.left = 0; b.car = b.k = null; if (mine && k && mine.car === k.car) mine = null; keep(books); }
          return;
        }
        const c = nat("GET_CAR_COORDINATES", k.car), d = flat(c, p); b.far = d > 80; hold(k);
        if (d < 6 && t - clampCard > 20) { clampCard = t; ticket(B.clamp, city, b.open, Math.max(1, Math.ceil(b.left / 60)), 0); }
        if (b.left <= 0 && d > TOW_FAR && !nat("IS_CAR_ON_SCREEN", k.car)) { held = null; nat("DELETE_CAR", k.car); towed(b, city); }
      }
    });
    station(p, t, dt, calm);
  }
  function towed(b, city) { b.stage = 4; b.left = 0; b.open += TOW[city]; b.far = false; if (mine && b.k && mine.car === b.k.car) mine = null; b.k = null; keep(books); ticket(B.towed, city, b.open, 0, 0); note(CITIES[city].name + ": car towed, " + b.open + " to get it back"); }
  function paid() { loose(); forget(); }
  // Corona at the front wheel while the clamp is on, so that he sees which car it is.
  function draw() {
    if (!held || !there(held.car, held.model)) return 0;
    const c = nat("GET_CAR_COORDINATES", held.car), h = (nat("GET_CAR_HEADING", held.car) * Math.PI) / 180;
    nat("DRAW_CORONA", c.x - Math.sin(h) * 1.4 - Math.cos(h) * 1.1, c.y + Math.cos(h) * 1.4 - Math.sin(h) * 1.1, c.z - 0.2, 0.35, 0, 0, 255, 200, 0);
    return 1;
  }
  return { tick, stop, drove, paid, draw, loose, state: () => ({ mine, officer, held, giving, standing }) };
}

// The add-on that takes the photo and shows it. Not there: no photo.
function flashLink(note) {
  const name = "modlab_gta_flash.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib), found = ["hello", "info", "freeze", "take", "state", "done"].map((n) => get("flash_" + n));
      if (!found.every((a) => a)) continue;
      const [hello, info, freeze, take, state, done] = found.map((a) => Memory.Fn.X64I32(a));
      return { hello, info, freeze, take, state, done };
    } catch (e) { /* the next path */ }
  }
  note("no photo part found, only the text"); return null;
}
// the fixed camera by its own six numbers: the command would force the game to load
function fixedCamera(x, y, z) {
  const real = new DataView(new ArrayBuffer(4)), mem = placed(Memory), put = (at, v) => { real.setFloat32(0, v); mem.WriteI32(at, real.getInt32(0), false, true); };
  for (let i = 0; i < 3; i++) put(0x53e2ae4 + 4 * i, 0);
  [x, y, z].forEach((v, i) => put(0x53e2ad8 + 4 * i, v)); mem.WriteU8(0x53e2422, 0, false, true);
}
function library() {
  const name = "modlab_gta_menu.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib);
      const found = ["modlab_order", "modlab_tell", "modlab_load", "modlab_save", "modlab_mark", "modlab_ticket", "modlab_menu_open"].map((n) => get(n));
      if (found.every((a) => a)) return found.map((a) => Memory.Fn.X64I32(a));
    } catch (e) { /* the next path */ }
  }
  return null;
}

function main() {
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab cameras: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  const menu = library();
  if (!menu) return note("no menu found, nothing done");
  const [order, tell, load, save, mark, ticket, open] = menu;
  const keep = (books) => books.forEach((b, i) => {
    save(CHANNEL, 1 + i, b.open); save(CHANNEL, 4 + i, Math.ceil(b.left)); save(CHANNEL, 7 + i, b.stage); mark(CHANNEL, i, b.stage === 4 ? -b.open : b.open);
    const c = b.stage === 4 ? b.car : null, list = c ? [c.model, c.a + 1, c.b + 1, c.paint, ...c.mods] : [];
    for (let k = 0; k < 4 + MODS; k++) save(IMPOUND, i * (4 + MODS) + k, list[k] || 0);
  });
  const picture = makePhoto(native, { flash: flashLink(note), camera: fixedCamera, note, clock: () => { const c = native("GET_TIME_OF_DAY"); return c.hours * 60 + c.minutes; } });
  const cams = makeCameras(native, world, { ticket, note, keep, levelOn: () => load(WANTED, 2) !== 1, lens: picture.eye,
    photo: (q) => { try { if (!open()) picture.begin(Date.now(), q); } catch (e) { picture.stop(); note("no photo: " + e); } } });
  cams.books.forEach((b, i) => { b.open = Math.max(0, load(CHANNEL, 1 + i)); b.left = b.open ? load(CHANNEL, 4 + i) : 0; b.stage = b.open ? load(CHANNEL, 7 + i) : 0;
    const v = Array.from({ length: 4 + MODS }, (_, k) => load(IMPOUND, i * (4 + MODS) + k));
    if (b.stage === 4 && v[0] >= 400 && v[0] <= 611) b.car = { model: v[0], a: v[1] - 1, b: v[2] - 1, paint: v[3], mods: v.slice(4) };
    else if (b.stage >= 3) { b.stage = 2; b.left = 0; }     // a clamp does not survive a restart: he looks for the car again
    if (!(b.stage >= 0 && b.stage <= 4)) b.stage = 0;
    if (!b.stage && b.open) b.left = Math.max(1, b.left);
    mark(CHANNEL, i, b.stage === 4 ? -b.open : b.open);
  });
  let bailiff = load(CHANNEL, 10) !== 2;
  if (bailiff) cams.setBailiff(true);
  let photo = load(CHANNEL, 11) !== 2;
  picture.want(photo);
  let on = load(CHANNEL, 0) !== 2, next = 0, errors = 0;
  order(CHANNEL);
  note("ready, " + (on ? "on" : "off") + ", " + cams.reds.length + " red-light lines and " + cams.speeds.length + " speed cameras, open fines " + cams.books.map((b) => b.open).join("/"));
  while (true) {
    wait(on ? 0 : 200);
    try {
      const real = Date.now(), opened = open() !== 0;
      if (Math.abs(real - next) > 100) {
        next = real;
        const o = order(CHANNEL);
        if (o === 1) { on = !on; save(CHANNEL, 0, on ? 1 : 2); if (!on) { picture.stop(); cams.idle(); } note(on ? "on" : "off"); }
        else if (o >= 2 && o <= 4) cams.pay(o - 2);
        else if (o === 5) { bailiff = !bailiff; save(CHANNEL, 10, bailiff ? 1 : 2); cams.setBailiff(bailiff); note("bailiff " + (bailiff ? "on" : "off")); }
        else if (o === 9) { photo = !photo; save(CHANNEL, 11, photo ? 1 : 2); picture.want(photo); note("photo " + (photo ? "on" : "off")); }
        else if (o >= 6 && o <= 8) cams.forgive(o - 6);
        else if (o >= 100 && (o - 100) % 10 < 3) { cams.charge((o - 100) % 10, Math.floor((o - 100) / 10)); note("fine from outside: " + Math.floor((o - 100) / 10)); }
        tell(CHANNEL, +on + 2 * +bailiff + 4 * +photo + 8 * +picture.there());
      }
      picture.step(Date.now());
      if (on) {
        const t = native("GET_GAME_TIMER") / 1000;
        cams.tick(t);
        if (!opened) cams.draw(t, native("GET_CHAR_COORDINATES", native("GET_PLAYER_CHAR", 0)));
      }
      errors = Math.max(0, errors - 0.001);
    } catch (e) {
      try { picture.stop(); } catch (x) { note("not undone: " + x); }
      cams.idle(); note("error: " + e);
      if (++errors > 5) { tell(CHANNEL, 0); return note("stopped"); }
      wait(1000);
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makePhoto, makeCameras, main, lightAt, cityAt, fineFor, PLACES, CITIES, DAY, TICKET, STATIONS, TOW };
else main();
