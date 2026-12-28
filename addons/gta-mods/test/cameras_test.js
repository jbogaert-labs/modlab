// Speed cameras, red lights, fines and the bailiff with a fake game: node test/cameras_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
// red: x, y, z, direction, half the width, phase, camera; speed: the same with the limit; lines: all stop lines
const PLACES = {
  red: [[1500, -1510, 10, 0, 1, 8, 1, 1509, -1509, 14], [1490, -1500, 10, 1, 0, 8, 2, 1491, -1509, 14], [-2000, -10, 10, 0, 1, 8, 1, -1991, -9, 14]],
  speed: [[1700, -1300, 10, 1, 0, 9, 70, 1701, -1310, 14], [2000, 1700, 10, 0, 1, 9, 90, 2010, 1701, 14]],
  lines: [[1500, -1510, 10, 0, 1, 8, 1], [1200, -1200, 10, 0, 1, 8, 1]],
};
const code = fs.readFileSync(`${__dirname}/../cleo/modlab-gta-cameras.js`, "utf8").replace(/^import PLACES .*$/m, `const PLACES = ${JSON.stringify(PLACES)};`);
(0, eval)("{" + code + "}");
const M = globalThis.MODLAB, { TICKET, DAY } = M, RED = { 1: 20000, 2: 4000 }, GREEN = { 1: 2000, 2: 16000 };

// the traffic lights: never green for both, and red after amber
for (let ms = 0; ms < 40000; ms += 10) assert(M.lightAt(ms, 1).c === 2 || M.lightAt(ms, 2).c === 2);
console.log("OK   lights: one direction always waits");

function road() {
  const g = { t: 100, clock: 0, p: { x: 0, y: 0, z: 0 }, car: 77, model: 411, v: 20, money: 10000, stars: 0, points: 0, mission: false, riot: false, area: 0, control: true, level: false,
    cops: [], sight: true, tickets: [], draws: [], saves: 0, driver: 1, green: false };
  const F = {
    IS_PLAYER_PLAYING: () => true, GET_AREA_VISIBLE: () => g.area, GET_PLAYER_CHAR: () => 1, IS_PLAYER_CONTROL_ON: () => g.control, GET_FADING_STATUS: () => false,
    GET_CHAR_COORDINATES: (h) => (h === 1 ? { ...g.p } : g.cops[h - 100]), IS_CHAR_IN_ANY_CAR: () => g.car > 0, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => g.car, GET_DRIVER_OF_CAR: () => g.driver,
    GET_CAR_MODEL: () => g.model, GET_CAR_SPEED: () => g.v, STORE_WANTED_LEVEL: () => g.stars, GET_PED_TYPE: () => 6, IS_CHAR_DEAD: () => false, IS_LINE_OF_SIGHT_CLEAR: () => g.sight,
    STORE_SCORE: () => g.money, ADD_SCORE: (_, v) => { g.money += v; }, DRAW_CORONA: (...a) => g.draws.push(a), DRAW_LIGHT_WITH_RANGE: (...a) => { assert(a.every(Number.isFinite)); g.draws.push(a); g.flashed = true; },
  };
  const world = { inMission: () => g.mission, riot: () => g.riot, allGreen: () => g.green, clock: () => g.clock, points: () => g.points, setPoints: (v) => { g.points = v; }, people: () => g.cops.map((_, i) => 100 + i) };
  g.s = M.makeCameras((c, ...a) => { assert(F[c], c); return F[c](...a); }, world, { ticket: (...a) => g.tickets.push(a), levelOn: () => g.level, keep: () => g.saves++ });
  g.drive = (q, way = 1, side = 0) => {                     // over the line of q, from 30 m before to 15 m after it
    for (let s = -30; s <= 15; s += g.v / 30) {
      g.p = { x: q.x + q.dx * way * s + q.dy * side, y: q.y + q.dy * way * s - q.dx * side, z: q.z + 0.6 };
      g.t += 1 / 30; g.s.tick(g.t); g.s.draw(g.t, g.p);
    }
  };
  g.wait = (seconds) => { for (let i = 0; i < seconds * 2; i++) { g.t += 0.5; g.s.tick(g.t); } };
  return g;
}

for (const i of PLACES.red.keys()) {
  let g = road(), q = g.s.reds[i];
  g.clock = RED[q.phase]; g.drive(q, 1, 2); assert.deepEqual(g.tickets.map((t) => t.slice(0, 2)), [[TICKET.red, q.city]]);
  g = road(); q = g.s.reds[i]; g.clock = GREEN[q.phase]; g.drive(q, 1, 2); assert.equal(g.tickets.length, 0);
  g = road(); g.green = true; g.clock = RED[q.phase]; g.drive(g.s.reds[i]); assert.equal(g.tickets.length, 0);
}
for (const i of PLACES.speed.keys()) for (const way of [1, -1]) {
  let g = road(), q = g.s.speeds[i];
  g.v = (q.limit + 30) / 3.6; g.drive(q, way, 5); assert.deepEqual(g.tickets, [[TICKET.speed, q.city, M.fineFor(q.city, 30), q.limit + 30, q.limit]]); assert(g.flashed);
  g = road(); g.v = (q.limit + 5) / 3.6; g.drive(g.s.speeds[i], way, 5); assert.equal(g.tickets.length, 0);
}
console.log("OK   a fine for red and for speeding, in both directions, and none otherwise");

for (const [name, set] of Object.entries({ mission: { mission: true }, riots: { riot: true }, inside: { area: 1 }, "on foot": { car: 0 }, passenger: { driver: 5 }, "police car": { model: 596 }, film: { control: false } })) {
  const g = Object.assign(road(), set); g.v = 60;
  g.drive(g.s.speeds[0]); g.clock = RED[1]; g.drive(g.s.reds[0]); assert(!g.tickets.length && !g.points && g.money === 10000, name);
}
console.log("OK   nothing in missions, riots, buildings and films, on foot, as a passenger or in a police car");

{
  const g = road(), q = g.s.speeds[0]; g.v = 40; g.drive(q); g.drive(q); assert.equal(g.tickets.length, 1, "twice right after each other");
  for (let i = 0; i < 20; i++) { g.t += 30; g.drive(q); } assert.equal(g.points, 49, "cameras alone give no star");
  g.money = 1e6; const open = g.s.books[0].open; assert(g.s.pay(0)); assert.equal(g.money, 1e6 - open); assert(!g.s.pay(0));
  g.t += 30; g.drive(q); const fine = g.s.books[0].open; g.money = 100; assert(!g.s.pay(0)); assert.equal(g.money, 100);
  g.mission = true; g.wait(DAY); assert.equal(g.s.books[0].open, fine, "the days run in a mission"); g.mission = false;
  g.v = 0; g.wait(DAY + 5); assert.equal(g.s.books[0].open, Math.round(fine * 1.5) - 100); assert.equal(g.money, 0);
}
console.log("OK   paying, too little money, and half as much again when it is late");

{
  const g = road(), q = g.s.lines.find((l) => l.x === 1200); g.clock = RED[1]; g.drive(q); assert(!g.tickets.length);
  g.cops = [{ x: q.x + 5, y: q.y + 20, z: q.z }]; g.t += 30; g.drive(q); assert.equal(g.tickets[0][0], TICKET.seen); assert(!g.s.books[0].open && g.points === 35);
  g.sight = false; g.t += 30; g.drive(q); assert.equal(g.tickets.length, 1);
}
console.log("OK   without a camera only an officer who sees it");

function street() {                                         // unpaid fines: the officer, the clamp, the tow truck and the station
  const g = { t: 100, p: { x: 2000, y: -1500, z: 14 }, area: 0, mission: false, stars: 0, money: 50000, in: 0, cars: new Map(), men: new Map(), models: new Set(), frozen: new Set(), cards: [], id: 500, looks: false, clear: true, never: false };
  const car = (h) => { assert(g.cars.has(h), "a car that is gone"); return g.cars.get(h); }, man = (h) => { if (h === 1) return g.p; assert(g.men.has(h), "a man who is gone"); return g.men.get(h); };
  const place = ({ x, y, z }) => ({ x, y, z });
  g.add = (x, y, model = 411) => { g.cars.set(++g.id, { x, y, z: g.p.z, model, h: 0, c: [3, 4], paint: 1, mods: { 3: 1010, 12: 1080 } }); return g.id; };
  const F = {
    IS_PLAYER_PLAYING: () => true, GET_AREA_VISIBLE: () => g.area, GET_PLAYER_CHAR: () => 1, IS_PLAYER_CONTROL_ON: () => true, GET_FADING_STATUS: () => false, GET_CHAR_COORDINATES: (h) => place(man(h)),
    IS_CHAR_IN_ANY_CAR: () => g.in > 0, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => g.in, GET_DRIVER_OF_CAR: () => 1, GET_CAR_MODEL: (h) => car(h).model, GET_CAR_SPEED: () => 0, STORE_WANTED_LEVEL: () => g.stars,
    STORE_SCORE: () => g.money, ADD_SCORE: (_, v) => { g.money += v; }, DOES_VEHICLE_EXIST: (h) => g.cars.has(h), IS_CAR_DEAD: (h) => !car(h), DOES_CHAR_EXIST: (h) => g.men.has(h), IS_CHAR_DEAD: (h) => !!man(h).dead,
    FREEZE_CAR_POSITION: (h, on) => { car(h); on ? g.frozen.add(h) : g.frozen.delete(h); }, GET_CAR_COLOURS: (h) => ({ color1: car(h).c[0], color2: car(h).c[1] }), GET_CURRENT_CAR_MOD: (h, i) => car(h).mods[i] || -1,
    GET_CURRENT_VEHICLE_PAINTJOB: (h) => car(h).paint, GET_GROUND_Z_FOR_3D_COORD: () => g.p.z - 1, IS_LINE_OF_SIGHT_CLEAR: () => g.clear, IS_POINT_ON_SCREEN: () => false, IS_CAR_ON_SCREEN: () => g.looks,
    REQUEST_MODEL: (m) => g.models.add(m), HAS_MODEL_LOADED: (m) => g.models.has(m) && !g.never, MARK_MODEL_AS_NO_LONGER_NEEDED: (m) => assert(g.models.delete(m), "a model let go twice"),
    REQUEST_VEHICLE_MOD: () => {}, HAS_VEHICLE_MOD_LOADED: () => true, CREATE_CHAR: (_, m, x, y, z) => { assert(g.models.has(m)); g.men.set(++g.id, { x, y, z, ours: true }); return g.id; },
    TASK_GOTO_CHAR: (h) => { man(h).walks = true; }, TASK_STAND_STILL: (h) => { man(h).walks = false; }, MARK_CHAR_AS_NO_LONGER_NEEDED: (h) => { man(h).ours = false; }, GET_CAR_COORDINATES: (h) => place(car(h)),
    GET_CAR_HEADING: (h) => car(h).h, SET_CAR_HEADING: (h, v) => { car(h).h = v; }, IS_CHAR_IN_CAR: (_, h) => g.in === h, DELETE_CAR: (h) => { car(h); g.cars.delete(h); g.frozen.delete(h); },
    CREATE_CAR: (m, x, y) => { assert(g.models.has(m)); const h = g.add(x, y, m); Object.assign(car(h), { c: [0, 0], paint: -1, mods: {} }); return h; }, CHANGE_CAR_COLOUR: (h, a, b) => { car(h).c = [a, b]; },
    GIVE_VEHICLE_PAINTJOB: (h, v) => { car(h).paint = v; }, ADD_VEHICLE_MOD: (h, m) => { car(h).mods[m] = m; }, MARK_CAR_AS_NO_LONGER_NEEDED: car, DRAW_CORONA: () => {}, DRAW_LIGHT_WITH_RANGE: () => {},
    LOCATE_CHAR_ON_FOOT_3D: (_, x, y) => !g.in && Math.hypot(g.p.x - x, g.p.y - y) < 1.5,
  };
  const world = { inMission: () => g.mission, riot: () => false, allGreen: () => false, clock: () => 0, points: () => 0, setPoints() {}, people: () => [] };
  g.s = M.makeCameras((c, ...a) => { assert(F[c], c); return F[c](...a); }, world, { ticket: (...a) => { assert(a.length === 5 && a.every(Number.isInteger)); g.cards.push(a[0]); }, keep() {} });
  g.s.setBailiff(true); g.book = g.s.books[0];
  g.run = (seconds, until = () => false) => {
    for (let i = 0; i < seconds * 10; i++) {
      g.t += 0.1;
      for (const c of g.men.values()) if (c.walks) { const d = Math.hypot(g.p.x - c.x, g.p.y - c.y); if (d > 2) { c.x += ((g.p.x - c.x) / d) * 0.15; c.y += ((g.p.y - c.y) / d) * 0.15; } }
      g.s.tick(g.t); g.s.draw(g.t, g.p); if (until()) return true;
    }
    return false;
  };
  g.outside = () => { g.area = 3; g.run(1); g.area = 0; };
  g.ride = () => { const h = g.add(g.p.x + 3, g.p.y); g.in = h; g.run(12); g.in = 0; return h; };
  g.late = () => { Object.assign(g.book, { open: 500, left: 5, stage: 0 }); g.run(6); };
  g.clamp = () => { const h = g.ride(); g.late(); g.outside(); assert(g.run(24, () => g.book.stage === 2), "no officer"); g.p.x += 40; g.run(181); assert(g.book.stage === 3 && g.frozen.has(h), "no clamp"); return h; };
  g.station = () => { const [x, y, z] = M.STATIONS[0].at; Object.assign(g.p, { x, y, z: z + 1 }); };
  return g;
}
{
  const g = street(), h = g.clamp(); assert.equal(g.book.open, 750); assert([...g.men.values()].every((m) => !m.ours));
  g.mission = true; g.run(5); assert(!g.frozen.size, "the clamp holds in a mission"); g.mission = false; g.run(1); assert(g.frozen.has(h));
  g.s.pay(0); assert(!g.frozen.size && g.money === 49250 && !g.book.open); g.run(100); assert(!g.frozen.size && g.cars.has(h));
  console.log("OK   officer at the door, wheel clamp, and off when paid or in a mission");
}
{
  const g = street(), h = g.clamp(); g.run(721); assert(g.cars.has(h), "towed beside him"); g.p.x += 60; g.looks = true; g.run(5); assert(g.cars.has(h), "towed while he looks");
  g.looks = false; g.run(1); assert(!g.cars.has(h) && g.book.stage === 4 && g.book.open === 1150); assert(!g.s.pay(0), "paid in F2");
  g.station(); g.money = 10; g.run(5); assert(g.book.stage === 4 && g.money === 10); g.p.x += 5; g.run(1); g.p.x -= 5; g.money = 5000;
  g.never = true; g.run(20); assert(g.money === 5000 && g.book.stage === 4, "paid for a car that did not load"); g.p.x += 5; g.run(1); g.p.x -= 5; g.never = false; g.run(6);
  const c = [...g.cars.values()].at(-1); assert(g.book.stage === 0 && g.money === 3850); assert.deepEqual([c.model, c.c, c.paint, Object.values(c.mods).sort()], [411, [3, 4], 1, [1010, 1080]]); assert(!g.models.size);
  console.log("OK   towed, and the same car bought back at the station");
}
{
  const g = street(), h = g.clamp(); g.run(1); g.cars.delete(h); g.frozen.delete(h); g.run(1); assert(g.book.stage === 2 && !g.book.car, "a car in the garage is not towed");
  const other = g.ride(); g.p.x += 40; g.run(2); assert(g.frozen.has(other)); g.s.setBailiff(false); assert(!g.frozen.size && g.book.stage === 0 && g.book.open > 0);
  const s = street(); s.ride(); s.late(); s.stars = 2; s.outside(); s.run(60); assert(!s.men.size, "an officer while he is wanted"); s.stars = 0; s.clear = false; s.outside(); s.run(20); assert(!s.men.size, "an officer in a wall");
  s.clear = true; s.outside(); s.run(1); assert.equal(s.men.size, 1); s.mission = true; s.run(1); assert([...s.men.values()].every((m) => !m.ours) && !s.models.size);
  console.log("OK   switched off, stars, no room and a mission: nothing is left behind");
}
{
  // the photo: the camera of the game always comes back
  const did = [], flash = { hello: () => 1, info: () => 1, freeze: () => 1, take: () => did.push("take"), done: () => did.push("done"), state: () => flash.now, now: 1 };
  const nat = (c) => { did.push(c); return c === "GET_GROUND_Z_FOR_3D_COORD" ? 0 : true; }, shot = { cam: [10, 5, 14], p: { x: 0, y: 0, z: 10 }, dx: 1, dy: 0, v: 20, city: 0, number: 1, kmh: 100, limit: 70 };
  const photo = M.makePhoto(nat, { flash, camera: () => did.push("camera") });
  assert(photo.begin(0, shot) && photo.busy()); flash.now = 2; photo.step(30); assert(did.includes("camera") && did.includes("take") && photo.eye()); flash.now = 4; photo.step(60);
  assert(!photo.busy() && did.includes("RESTORE_CAMERA_JUMPCUT") && did.at(-1) === "done"); flash.now = 1; photo.begin(100, shot); flash.now = 2; photo.step(130); photo.step(900); assert(!photo.busy(), "stuck in a photo");
  assert(!M.makePhoto(nat, {}).there() && !M.makePhoto(nat, {}).begin(0, shot)); console.log("OK   photo: taken, too late, and without the photo add-on");
}
