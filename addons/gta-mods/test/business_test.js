// Labs, heists, smuggling and the race with a fake game that refuses handles that are gone: node test/business_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
(0, eval)("{" + fs.readFileSync(`${__dirname}/../cleo/modlab-gta-business.js`, "utf8") + "}");
const M = globalThis.MODLAB, { LABS, PLANS, JOBS, DEALERS, KEEP } = M;

// luck: 0.99 nothing bad happens, 0.01 everything does. keep: what the menu has kept
function town({ luck = 0.99, keep = {}, money = 1e6, day = 7 } = {}) {
  const g = { t: 100, me: { x: 0, y: 0, z: 0 }, money, stars: 0, playing: true, mission: false, free: true, inside: 0, speed: 0, ammo: 5, ground: true, luck, day, keep, said: [], id: 9, cars: new Map(), men: new Map(), blips: new Set(), models: new Set(), angry: 0 };
  const car = (h) => { assert(g.cars.has(h), "a car that is gone"); return g.cars.get(h); }, man = (h) => { assert(g.men.has(h), "a man who is gone"); return g.men.get(h); }, place = (q) => ({ x: q.x, y: q.y, z: q.z });
  const blip = () => { g.blips.add(++g.id); return g.id; };
  const F = {
    GET_PLAYER_CHAR: () => 1, GET_CHAR_COORDINATES: (h) => place(h === 1 ? g.me : man(h)), IS_CHAR_IN_ANY_CAR: () => !!g.inside, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => g.inside, GET_DRIVER_OF_CAR: () => 1,
    STORE_SCORE: () => g.money, ADD_SCORE: (_, v) => { assert(Number.isInteger(v)); g.money += v; assert(g.money >= 0); }, STORE_WANTED_LEVEL: () => g.stars, ALTER_WANTED_LEVEL_NO_DROP: (_, n) => { g.stars = Math.max(g.stars, n); },
    GET_GROUND_Z_FOR_3D_COORD: (x, y, z) => (g.ground ? z - 2.4 : 0), DRAW_SPHERE: (...a) => assert(a.length === 4 && a.every(Number.isFinite)), DOES_BLIP_EXIST: (b) => g.blips.has(b), REMOVE_BLIP: (b) => assert(g.blips.delete(b)),
    ADD_BLIP_FOR_COORD: blip, ADD_BLIP_FOR_CAR: (h) => { car(h); return blip(); }, ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD: blip,
    REQUEST_MODEL: (m) => { assert(!g.models.has(m)); g.models.add(m); }, HAS_MODEL_LOADED: (m) => g.models.has(m), MARK_MODEL_AS_NO_LONGER_NEEDED: (m) => assert(g.models.delete(m), "a model let go twice"), GET_WEAPONTYPE_MODEL: (w) => 300 + w,
    CLEAR_AREA: (...a) => assert.equal(a.length, 5), CREATE_CAR: (m, x, y, z) => { assert(g.models.has(m)); g.cars.set(++g.id, { x, y, z, proof: false }); return g.id; }, CREATE_CHAR: (_, m, x, y, z) => { assert(g.models.has(m)); g.men.set(++g.id, { x, y, z }); return g.id; },
    DOES_VEHICLE_EXIST: (h) => g.cars.has(h), IS_CAR_DEAD: (h) => !!car(h).dead, GET_CAR_COORDINATES: (h) => place(car(h)), GET_CAR_SPEED: () => g.speed, IS_CAR_STOPPED: () => g.speed === 0, SET_CAR_HEADING: car, LOCK_CAR_DOORS: car, FREEZE_CAR_POSITION: car,
    SET_CAR_PROOFS: (h, ...a) => { assert.equal(a.length, 5); car(h).proof = a[0]; }, MARK_CAR_AS_NO_LONGER_NEEDED: (h) => { assert(!car(h).gone, "a car let go twice"); assert(car(h).dead || !car(h).proof, "a truck that nothing can hurt stays behind"); car(h).gone = true; },
    DOES_CHAR_EXIST: (h) => g.men.has(h), IS_CHAR_DEAD: (h) => !!man(h).dead, MARK_CHAR_AS_NO_LONGER_NEEDED: (h) => assert(g.men.delete(h)), SET_CHAR_HEADING: man, SET_CHAR_ACCURACY: man, SET_CHAR_RELATIONSHIP: man, TASK_KILL_CHAR_ON_FOOT: (h) => { man(h); g.angry++; },
    GIVE_WEAPON_TO_CHAR: (h, w) => { if (h === 1) { assert(g.models.has(w === 39 ? 363 : 364)); g.ammo = 5; } }, GET_AMMO_IN_CHAR_WEAPON: () => g.ammo,
  };
  const io = {
    nat: (n, ...a) => { assert(F[n], n); return F[n](...a); }, note: () => {}, say: (s) => { assert(/^[ -}]{1,240}$/.test(s) && !/undefined|NaN|null/.test(s), s); g.said.push(s); }, chance: () => g.luck, day: () => g.day,
    load: (n) => { assert(n >= 0 && n < 64); return g.keep[n] || 0; }, save: (n, v) => { assert(n >= 0 && n < 64 && Number.isInteger(v), n + " " + v); g.keep[n] = v; },
  };
  g.start = () => {                                        // the game is closed and opened again
    g.blips.clear(); g.models.clear(); g.men.clear(); g.all = M.makeBusiness(io, [0, 1, 2, 3].map((i) => !((g.keep[0] || 0) >> i & 1))); [g.labs, g.heists, g.smuggling, g.race] = g.all.parts(); };
  g.start();
  g.run = (s, until) => {
    for (let k = 0; k < s * 10; k++) {
      g.t += 0.1; const wait = g.all.step(g.t, 0.1, { playing: g.playing, mission: g.mission, free: g.playing && !g.mission && g.free, p: { ...g.me } }); assert(wait >= 0 && wait <= 250);
      if (until && until()) return true;
    }
    return false;
  };
  g.go = (q) => {                                           // on foot or in the car he sits in, in steps the game could make
    for (let n = 0; n < 900; n++) { const d = Math.hypot(q[0] - g.me.x, q[1] - g.me.y), s = Math.min(1, 100 / Math.max(d, 1e-9)); g.me = { x: g.me.x + (q[0] - g.me.x) * s, y: g.me.y + (q[1] - g.me.y) * s, z: q[2] }; if (g.inside) Object.assign(g.cars.get(g.inside), g.me); g.run(0.2); if (d < 100) break; }
  };
  g.ring = (q, turn = 0) => { g.go([q[0] + 9, q[1], q[2]]); g.run(1); for (let k = 0; ; k++) { g.go(q); if (k === turn) break; g.go([q[0] + 9, q[1], q[2]]); } g.run(5); };
  g.clean = () => { g.go([0, 5000, 0]); assert(!g.models.size, "a model stays"); assert(!g.men.size, "a man stays"); assert(!g.blips.size, "a mark stays"); };
  g.heard = (text) => g.said.some((s) => s.includes(text));
  return g;
}

// ---- labs
LABS.forEach((l, i) => {
  const g = town(); g.ring(l.ring); const b = g.labs.books[i]; assert(b.own && g.money === 1e6 - l.price && b.sup + b.goods === M.FULL);
  g.run(M.FULL * (l.cook || M.COOK) + 30); assert(b.goods === M.FULL && !b.sup && g.heard("is full")); assert.equal(g.all.marks()[i], M.FULL);
  let had = g.money; g.ring(l.ring); const j = g.labs.job(); assert(j.sell && j.boxes === 20 && new Set(j.drops.map(String)).size === 3); assert(g.keep[KEEP.labs + 5 * i + 3] === 20 && !g.keep[KEEP.labs + 5 * i + 2]);
  g.go(l.yard); g.run(1); g.inside = j.van; for (const q of j.drops.slice()) { g.speed = 9; g.go(q); g.run(3); assert.equal(g.money, had); g.speed = 0; g.run(3); assert(g.money > had, "not paid"); had = g.money; }
  assert(!g.labs.job() && g.money === 1e6 - l.price + 20 * j.box && !g.keep[KEEP.labs + 5 * i + 3]); g.inside = 0;
  g.ring(l.ring); const f = g.labs.job(); assert(f && !f.sell); g.go(f.spot); g.run(1); g.inside = f.van; g.go(l.yard); g.run(3); g.inside = 0; assert(!g.labs.job() && b.sup >= 19); g.clean();
});
console.log("OK   labs: buying, cooking, selling and fetching supplies in every place");
{
  const l = LABS[0], g = town({ money: 2000 }); g.ring(l.ring); assert(!g.labs.books[0].own && g.money === 2000 && g.heard("Not enough money"));
  g.money = 5000; g.ring(l.ring); g.run(500); g.ring(l.ring); const n = g.labs.job().boxes; g.start(); assert.equal(g.labs.books[0].goods, n); g.start(); assert.equal(g.labs.books[0].goods, n); console.log("OK   the game closed on the way: the boxes are back once");
}
{
  const l = LABS[1], g = town(); g.all.order(M.ORDER.bring + 1); assert.equal(g.money, 1e6); g.ring(l.ring); g.run(500); const had = g.money, b = g.labs.books[1]; assert(b.sup < 15);
  g.all.order(M.ORDER.bring + 1); assert(b.sup === M.FULL && g.money === had - l.supplies && g.keep[KEEP.labs + 6] === M.FULL); g.all.order(M.ORDER.bring + 1); g.all.order(M.ORDER.bring + 9); assert.equal(g.money, had - l.supplies);
  b.sup = 3; g.money = 10; g.all.order(M.ORDER.bring + 1); assert(b.sup === 3 && g.money === 10); g.money = 1e5; g.all.order(1); g.all.order(M.ORDER.bring + 1); assert(b.sup === 3 && g.money === 1e5); console.log("OK   supplies ordered by phone");
}
for (const [name, act, back] of [["a mission", (g) => { g.mission = true; }, true], ["dead", (g) => { g.playing = false; }, false], ["wrecked", (g) => { g.cars.get(g.labs.job().van).dead = true; g.inside = 0; }, false],
  ["travelled", (g) => { g.me = { x: 2000, y: 2000, z: 5 }; }, true], ["called off", (g) => g.all.order(5), true], ["switched off", (g) => g.all.order(1), true], ["left behind", (g) => { g.inside = 0; g.go([0, 0, 0]); g.run(70); }, false]]) {
  const g = town(), l = LABS[0]; g.ring(l.ring); g.run(500); g.ring(l.ring); const n = g.labs.job().boxes; g.go(l.yard); g.run(1); g.inside = g.labs.job().van; g.run(0.3);
  const had = g.money; act(g); g.run(1); assert(!g.labs.job() && !g.all.kit().job && g.money === had, name); assert(back ? g.labs.books[0].goods >= n : g.labs.books[0].goods < n, name); assert(!g.keep[KEEP.labs + 3]);
  g.inside = 0; g.mission = false; g.playing = true; g.clean();
}
console.log("OK   what stops a delivery, and who keeps the boxes");
{
  const g = town({ luck: 0.01 }), l = LABS[0]; g.ring(l.ring); g.run(500); g.ring(l.ring); g.go(l.yard); g.run(1); g.inside = g.labs.job().van; g.go(g.labs.job().drops[0]); g.run(4); assert.equal(g.stars, 2); const had = g.money; g.go(g.labs.job().drops[0]); g.run(5);
  assert(g.money === had && g.heard("Lose the police first")); g.stars = 0; g.run(3); assert(g.money > had); console.log("OK   a tip to the police");
  for (const d of [1, 2, 3, 4]) assert(M.boxIn(l, 1, d) > 0.85 * 1.39 * l.box && M.boxIn(l, 0, d) <= 1.2 * l.box);
}
const raided = () => { const g = town({ luck: 0.01 }); g.ring(LABS[0].ring); assert(g.run(7200, () => g.labs.attack()) && g.t > 2100); return g; };
{
  let g = raided(); const y = LABS[0].yard; g.free = false; g.run(1); assert(!g.blips.size, "a mark while he may be saving"); g.free = true; g.go([y[0] + 20, y[1], y[2]]); g.run(1); const a = g.labs.attack(), n = g.labs.books[0].goods; assert(a.men.length === 5 && g.angry === 5); a.men.forEach((c) => { g.men.get(c).dead = true; }); g.run(1); assert(!g.labs.attack() && g.labs.books[0].goods === n); g.clean();
  g = raided(); const had = g.labs.books[0].goods; g.go([900, -1900, 12]); g.run(310); assert(!g.labs.attack() && g.labs.books[0].goods <= Math.floor(had / 2) + 1 && g.labs.books[0].own);
  g = raided(); g.mission = true; g.run(1); assert(!g.labs.attack() && g.labs.books[0].goods >= 5);
  g = town({ luck: 0.01 }); g.ring(LABS[0].ring); g.ring(LABS[0].ring, 2); assert.equal(g.labs.books[0].men, 3); g.run(7500); assert(!g.angry && g.labs.books[0].men < 3 && g.heard("guards beat off")); console.log("OK   attacks: beaten off, too late, a mission, and guards");
}

// ---- heists
function heist(i, kind, opt) {
  const g = town(opt), p = PLANS[i]; g.ring(p.ring); const j = g.heists.job(); assert(j && j.kind === kind, kind); g.go(p.shop); g.run(3); assert.equal(j.step, "drive"); g.go([p[kind].spots[0][0] + 60, p[kind].spots[0][1], p[kind].spots[0][2]]); g.run(1);
  assert(j.step === "blow" && j.trucks.length === p[kind].spots.length && j.guards.length === JOBS[kind].guards, `${i} ${kind} ${j.guards.length}`); return g;
}
const empty = (g) => { for (const k of g.heists.job().trucks) { g.go([k.at[0] + 1, k.at[1], k.at[2]]); g.cars.get(k.car).dead = true; g.run(12); } g.run(1); };
PLANS.forEach((p, i) => {
  let g = heist(i, "small"); empty(g); assert(g.heists.job().step === "home" && g.stars === 3 && g.angry === 3); g.go(p.ring); g.run(3); assert(g.heists.job(), "paid with the police behind him"); g.stars = 0; g.run(3); assert(!g.heists.job() && g.money === 1e6 + 40000);
  g.go([p.ring[0] + 9, p.ring[1], p.ring[2]]); g.ring(p.ring); assert(!g.heists.job() && g.heard("Too hot")); assert(g.all.marks()[4 + i] > 1000); g.start(); assert(g.heists.done[i].rest > 1000); g.run(1500); assert.equal(g.all.marks()[4 + i], 1000);
  g = heist(i, "big", { keep: g.keep }); empty(g); g.stars = 0; g.go(p.ring); g.run(3); assert.equal(g.money, 1e6 + 400000); g.clean();
});
console.log("OK   heists: small and big in the three cities");
{
  let g = heist(0, "small"); g.mission = true; g.run(3); assert(!g.heists.job() && g.money === 990000 && g.heists.owed() === 10000, "paid in a mission"); g.start(); g.mission = false; g.run(1); assert(g.money === 1e6 && !g.heists.owed()); g.clean();
  g = heist(1, "small"); g.all.order(2); g.run(1); assert(g.money === 1e6 && !g.all.on[1] && g.keep[0] === 2); g.start(); assert.deepEqual(g.all.on, [true, false, true, true]); g.clean();
  g = heist(0, "small"); g.go([g.heists.job().trucks[0].at[0], g.heists.job().trucks[0].at[1], 12]); g.cars.get(g.heists.job().trucks[0].car).dead = true; g.run(1); g.all.order(5); g.run(1); assert.equal(g.money, 990000);
  g = heist(0, "small"); g.playing = false; g.run(1); assert(!g.heists.job() && g.money === 990000); g.playing = true; g.clean();
  g = heist(2, "small"); g.ammo = 0; g.run(21); assert.equal(g.heists.job().step, "shop"); g.go(PLANS[2].shop); g.run(3); assert(g.heists.job().step === "blow" && g.heists.job().trucks.length === 1);
  g = town({ money: 500 }); g.ring(PLANS[0].ring); assert(!g.heists.job() && g.money === 500); g = town(); g.ring(PLANS[0].ring); g.ring(LABS[0].ring); assert(!g.labs.books[0].own && g.heard("First finish")); console.log("OK   the stake: back before the first truck is open, gone after it");
}

// ---- smuggling
{
  for (let d = 0; d < 40; d++) for (const g of [0, 1, 2]) for (const c of [0, 1, 2]) if (c !== g) assert(M.priceIn(g, c, d) > M.priceIn(g, g, d));
  const g = town(); g.ring(DEALERS[0].at, 1); const cost = 30 * M.priceIn(0, 0, 7); assert(g.smuggling.load().packs[0] === 30 && g.money === 1e6 - cost); g.ring(DEALERS[1].at); assert(!g.smuggling.load() && g.money === 1e6 - cost + 30 * M.priceIn(0, 1, 7));
  for (const [act, stays] of [[(h) => { h.playing = false; h.run(1); h.playing = true; }, false], [(h) => { h.me = { x: -2000, y: 0, z: 0 }; }, false], [(h) => { h.mission = true; h.run(1); h.me = { x: -2000, y: 0, z: 0 }; h.mission = false; }, true], [(h) => h.go([-1200, 0, 0]), true]]) {
    const h = town({ luck: 0.01 }); h.ring(DEALERS[0].at); act(h); h.run(1); assert.equal(!!h.smuggling.load(), stays, String(act)); h.playing = true;
  }
  const h = town({ luck: 0.01 }); h.ring(DEALERS[0].at); h.go([-1200, 0, 0]); assert.equal(h.stars, 2); console.log("OK   smuggling");
}

// ---- race
const drive = (g, stop) => { g.cars.set(5, { ...g.me }); g.inside = 5; g.go(M.START); g.run(3); assert(g.race.race() && g.all.kit().job === "race"); for (const q of M.POINTS.slice(0, stop)) { g.run(5); g.go(q); } g.inside = 0; g.cars.clear(); };
{
  const g = town(); drive(g); assert(!g.race.race() && g.money === 1e6 + M.RECORD && g.keep[KEEP.best] > 60000); g.keep[KEEP.best] -= 1000; const had = g.money; drive(g); assert.equal(g.money, had + M.PRIZE); g.clean();
  const h = town(); drive(h, 3); h.run(20); assert(h.race.race()); h.run(10); assert(!h.race.race() && h.money === 1e6); h.clean(); const k = town(); drive(k, 2); k.mission = true; k.run(1); assert(!k.race.race()); k.mission = false; k.clean(); console.log("OK   the race");
}

// ---- together
{
  const g = town(); g.all.order(M.ORDER.show + 6); g.run(1); assert(g.blips.size === 1 && g.all.marks()[M.MARK.shown] === 7); g.free = false; g.run(1); assert(!g.blips.size); g.free = true; g.run(1); assert.equal(g.blips.size, 1); g.go(PLANS[2].ring); assert.equal(g.all.marks()[M.MARK.shown], 0);
  g.all.order(M.ORDER.show + 9); g.all.order(3); g.all.order(M.ORDER.show + 8); g.run(1); assert(g.all.marks()[M.MARK.shown] === 0 && g.all.state() === 11); g.all.order(99); g.clean(); assert.equal(g.all.marks().length, 9);
  const h = town(); h.ground = false; h.ring(LABS[0].ring); assert(!h.said.length && h.money === 1e6); console.log("OK   places on the map, switches, and no ring without ground");
  let r = 7; const R = () => (r = (r * 16807) % 2147483647) / 2147483647, f = town(); f.go(LABS[0].ring);
  for (let n = 0; n < 6000; n++) {                          // anything in any order: nothing may break or stay behind
    const spots = f.all.parts().flatMap((q) => q.places), w = R();
    if (w < 0.3) f.go(spots[Math.floor(R() * spots.length)]); else if (w < 0.4) f.all.order(Math.floor(R() * 24)); else if (w < 0.45) f.mission = !f.mission; else if (w < 0.5) f.playing = !f.playing; else if (w < 0.55) f.free = !f.free; else if (w < 0.6) f.start();
    else if (w < 0.7) f.stars = 0; else if (w < 0.75) for (const c of f.cars.values()) c.dead = c.dead || R() < 0.3; else if (w < 0.8) f.inside = f.inside ? 0 : [...f.cars.keys()].find((c) => !f.cars.get(c).dead) || 0;
    const j = f.heists.job() || f.labs.job(); if (j && R() < 0.4) f.go(j.kind ? [PLANS[j.i].shop, ...PLANS[j.i][j.kind].spots, PLANS[j.i].ring][Math.floor(R() * 3)] : j.spot);
    f.luck = R(); f.run(3); assert(f.all.parts()[0].books.every((b) => b.goods >= 0 && b.goods <= 20 && b.sup >= 0 && b.sup <= 20)); if (f.money < 2e5) f.money = 1e6;
  }
  f.playing = f.free = true; f.mission = false; f.inside = 0; f.all.clear(); f.go([0, 5000, 0]); assert(!f.models.size && !f.men.size && !f.blips.size); console.log("OK   6000 steps of anything");
}

// ---- the real loop, with the menu
{
  const calls = [], keep = {}, logs = [], menu = { modlab_order: () => (calls.length === 40 ? 1 : 0), modlab_tell: (c, s) => calls.push([c, s]), modlab_load: (c, n) => keep[n] || 0, modlab_save: (c, n, v) => { assert.equal(c, M.CHANNEL); keep[n] = v; return 1; }, modlab_mark: (c, i, v) => calls.push([c, i, v]), modlab_menu_open: () => 0 };
  let k = 0, loops = 0; const run = (nat, lib = () => ({ getProcedure: (n) => menu[n] })) => {
    loops = 0; Object.assign(globalThis, { __dirname: "C:\\x\\CLEO", log: (s) => logs.push(s), wait: () => { k += 1; if (++loops > 60) throw Error("end"); }, showTextBox: () => {}, native: nat, DynamicLibrary: { Load: lib }, Memory: { ReadI32: (a) => (a === 0x3c ? 0x100 : a === 0x108 ? 0x66fc70b2 : a === 0x150 ? 0x5ca4400 : 0), Fn: { X64I32: (f) => f } } });
    const now = Date.now; let clockNow = 0; Date.now = () => (clockNow += 300); try { M.main(); } catch (e) { assert.equal(e.message, "end"); } finally { Date.now = now; }
  };
  run((n) => (n === "GET_GAME_TIMER" ? k * 100 : n === "GET_CHAR_COORDINATES" ? { x: 0, y: 0, z: 0 } : n.startsWith("IS_PLAYER") ? 1 : 0)); assert(calls.some((c) => c[0] === 29 && c[1] === 15) && calls.some((c) => c.length === 2 && c[1] === 14) && keep[0] === 1, logs.join());
  run((n) => { if (n === "IS_PLAYER_PLAYING") throw Error("broken"); return n === "GET_GAME_TIMER" ? k * 100 : 0; }); assert(logs.at(-1).endsWith("stopped") && loops < 60);
  run(() => 0, () => { throw Error("no file"); }); assert(logs.at(-1).includes("no menu found")); console.log("OK   the loop: switches, errors and no menu");
}
