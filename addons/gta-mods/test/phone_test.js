// The phone with a fake game that refuses everything about people, cars and models that are gone: node test/phone_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
const load = (n) => { (0, eval)("{" + fs.readFileSync(`${__dirname}/../cleo/modlab-gta-${n}.js`, "utf8") + "}"); return globalThis.MODLAB; };
const B = load("business"), M = load("phone"), { FRIENDS, SAYS, GROUP_RANGE, ARMS, LABS, FINES, OFFICER, APP } = M, [A, Z] = FRIENDS.map((f) => f.model);

// ------------------------------------------------------------------ friends
function town(o = {}) {
  const w = { t: 1000, gt: 1000, mission: false, playing: true, control: true, area: 0, fade: false, seen: false, node: true, ground: true, clear: true, stuck: false, chars: new Map(), cars: new Map(), blips: new Set(), minds: new Set(), models: new Set(), group: new Set(),
    range: GROUP_RANGE[1], next: 512, act: 0, shown: [], said: [], posts: [], log: [], puts: 0, tasks: 0, calls: 0, noload: 0, ...o };
  w.add = (model, x, y, z, more) => { const id = w.next += 256; w.chars.set(id, { model, x, y, z, hp: 100, car: 0, task: {}, hurt: new Set(), ...more }); return id; };
  w.me = w.add(0, 100, 100, 11);
  const C = (id) => { assert(w.chars.has(id), "somebody who is gone: " + id); return w.chars.get(id); }, V = (id) => { assert(w.cars.has(id), "a car that is gone"); return w.cars.get(id); }, taken = (v, i) => [...w.chars.values()].some((q) => q.car === v && q.seat === i);
  const F = {
    GET_PLAYER_CHAR: () => w.me, GET_GAME_TIMER: () => w.gt, IS_PLAYER_PLAYING: () => w.playing, IS_PLAYER_CONTROL_ON: () => w.control, GET_AREA_VISIBLE: () => w.area, GET_FADING_STATUS: () => w.fade, GET_TIME_OF_DAY: () => ({ hours: 12, minutes: 30 }),
    GET_PLAYER_GROUP: () => 7, IS_PLAYER_USING_JETPACK: () => false, DOES_CHAR_EXIST: (c) => w.chars.has(c), GET_CHAR_MODEL: (c) => C(c).model, GET_CHAR_COORDINATES: (c) => { const q = C(c); return { x: q.x, y: q.y, z: q.z }; }, GET_CHAR_HEADING: () => 0,
    GET_CHAR_HEALTH: (c) => C(c).hp, GET_CHAR_ARMOUR: () => 0, IS_CHAR_DEAD: (c) => C(c).hp <= 0, IS_CHAR_IN_ANY_CAR: (c) => C(c).car > 0, IS_CHAR_IN_CAR: (c, v) => { V(v); return C(c).car === v; }, STORE_CAR_CHAR_IS_IN_NO_SAVE: (c) => { assert(C(c).car); return C(c).car; },
    IS_CHAR_IN_AIR: () => !!w.air, IS_CHAR_IN_WATER: () => false, IS_CHAR_DUCKING: () => false, IS_CHAR_SHOOTING: () => false, IS_CHAR_ON_SCREEN: (c) => { C(c); return w.seen; }, IS_CHAR_GETTING_IN_TO_A_CAR: () => false,
    GET_SCRIPT_TASK_STATUS: (c, n) => (C(c).task[n] ? 1 : 7), IS_POINT_ON_SCREEN: () => false, GET_GROUND_Z_FOR_3D_COORD: () => (w.ground ? 10 : 0), IS_LINE_OF_SIGHT_CLEAR: (x, y, z, a, b) => w.clear || (x === a && y === b),
    GET_CLOSEST_CHAR_NODE: (x, y) => { assert(Math.abs(x) < 3000); return w.node ? { nodeX: x + 2, nodeY: y, nodeZ: 10 } : undefined; },
    IS_MODEL_AVAILABLE: () => true, REQUEST_MODEL: (m) => { assert(!w.models.has(m), "asked twice"); w.models.add(m); }, HAS_MODEL_LOADED: (m) => w.models.has(m) && w.noload !== m, MARK_MODEL_AS_NO_LONGER_NEEDED: (m) => assert(w.models.delete(m), "a model let go twice"),
    TASK_USE_MOBILE_PHONE: (c, v) => { assert(!v || w.models.has(330)); C(c).task[1833] = v; }, CREATE_CHAR: (_, m, x, y, z) => { assert(w.models.has(m)); return w.add(m, x, y, z, { made: true }); },
    DELETE_CHAR: (c) => { C(c); w.chars.delete(c); w.group.delete(c); }, MARK_CHAR_AS_NO_LONGER_NEEDED: (c) => { C(c).made = false; }, GIVE_WEAPON_TO_CHAR: (c) => { C(c); assert(w.models.has(352)); }, SET_CURRENT_CHAR_WEAPON: (c, n) => { C(c).weapon = n; }, SET_CHAR_HEALTH: (c, n) => { C(c).hp = n; },
    LOAD_CHAR_DECISION_MAKER: () => { w.minds.add(++w.next); return w.next; }, SET_CHAR_DECISION_MAKER: (c, d) => { C(c).mind = d; }, REMOVE_DECISION_MAKER: (d) => { assert(![...w.chars.values()].some((q) => q.mind === d), "taken away while in use"); assert(w.minds.delete(d)); },
    ADD_BLIP_FOR_CHAR: (c) => { C(c); w.blips.add(++w.next); return w.next; }, DOES_BLIP_EXIST: (b) => w.blips.has(b), REMOVE_BLIP: (b) => assert(w.blips.delete(b)), SET_BLIP_AS_FRIENDLY: () => {},
    IS_GROUP_MEMBER: (c) => { C(c); return w.group.has(c); }, SET_GROUP_MEMBER: (_, c) => { C(c); assert(!w.group.has(c)); w.group.add(c); }, REMOVE_CHAR_FROM_GROUP: (c) => { C(c); assert(w.group.delete(c)); }, SET_GROUP_SEPARATION_RANGE: (_, r) => { w.range = r; },
    CLEAR_CHAR_TASKS: (c) => { C(c).task = {}; }, CLEAR_CHAR_TASKS_IMMEDIATELY: (c) => { C(c).task = {}; }, TASK_GOTO_CHAR: (c, d) => { C(d); C(c).task[1497] = 1; }, TASK_KILL_CHAR_ON_FOOT: (c, x) => { C(x); C(c).task[1506] = 1; w.tasks++; }, TASK_DRIVE_BY: (c, x) => { C(x); C(c); w.tasks++; },
    TASK_WANDER_STANDARD: (c) => { C(c).wanders = true; }, SET_CHAR_COORDINATES: (c, x, y, z) => { Object.assign(C(c), { x, y, z: z + 1 }); w.puts++; }, HAS_CHAR_BEEN_DAMAGED_BY_CHAR: (c, x) => { C(x); return C(c).hurt.has(x); },
    GET_MAXIMUM_NUMBER_OF_PASSENGERS: (v) => V(v).seats, IS_CAR_PASSENGER_SEAT_FREE: (v, i) => { assert(i < V(v).seats); return !taken(v, i); }, TASK_LEAVE_ANY_CAR: (c) => { if (!w.stuck) C(c).car = 0; }, TASK_ENTER_CAR_AS_PASSENGER: (c, v, _, i) => { V(v); C(c); if (!w.stuck) Object.assign(C(c), { car: v, seat: i }); },
    WARP_CHAR_INTO_CAR_AS_PASSENGER: (c, v, i) => { V(v); assert(!taken(v, i)); Object.assign(C(c), { car: v, seat: i }); }, WARP_CHAR_FROM_CAR_TO_COORD: (c, x, y, z) => { assert(C(c).car); Object.assign(C(c), { car: 0, x, y, z }); },
    GET_OFFSET_FROM_CHAR_IN_WORLD_COORDS: (c, x, y, z) => ({ x: C(c).x + x, y: C(c).y + y, z: C(c).z + z }),
  };
  for (const n of ["SET_CHAR_HEADING", "SET_CHAR_SUFFERS_CRITICAL_HITS", "SET_CHAR_ACCURACY", "SET_CHAR_SHOOT_RATE", "LISTEN_TO_PLAYER_GROUP_COMMANDS", "SET_CHAR_NEVER_LEAVES_GROUP"]) F[n] = (c) => { C(c); };
  const nat = (n, ...a) => { w.calls++; assert(F[n], n); a.forEach((x) => assert(typeof x === "boolean" || Number.isFinite(x), n)); return F[n](...a); };
  const world = { inMission: () => w.mission, around: (p, r) => [...w.chars].filter(([, q]) => Math.hypot(q.x - p.x, q.y - p.y) < r).map(([k]) => k) };
  const screen = { tick: (a, help, clock) => { w.allow = a; w.help = help; w.clock = clock; const x = w.act; w.act = 0; return 1 + 256 * x; }, show: (n) => { w.shown.push(n); return 1; }, away: () => { w.away = true; } };
  w.phone = M.makePhone({ world, screen, nat, note: (s) => { w.log.push(s); assert(!/not undone|call: |helper: /.test(s), s); }, say: (s) => { assert(/^[ -}]{1,240}$/.test(s)); w.said.push(s); }, now: () => w.t });
  w.run = (ms, until) => {
    for (const e = w.t + ms; w.t < e && !(until && until());) {
      w.t += 100; w.gt += 100;
      for (const q of w.chars.values()) if (q.task[1497] && !w.stuck) { const m = w.chars.get(w.me), d = Math.hypot(m.x - q.x, m.y - q.y); if (d < 5) delete q.task[1497]; else { q.x += (m.x - q.x) / d * 0.6; q.y += (m.y - q.y) / d * 0.6; } }
      w.phone.beat();
    }
  };
  w.ask = (n, what = 1) => { w.act = 10 * (n + 1) + what; };
  w.friend = (n = 0) => w.phone.team().find((q) => q.who === n);
  w.clean = (name) => { assert(![...w.chars.values()].some((q) => q.made), name + ": a friend stays"); assert(!w.blips.size && !w.minds.size && !w.group.size && w.range === GROUP_RANGE[1], name + ": something of him stays"); assert(!w.models.size, name + ": a model stays"); assert(!w.playing || !w.chars.get(w.me).task[1833], name + ": still on the phone"); };
  w.run(6000); return w;
}
const called = (o, n = 0) => { const w = town(o); w.ask(n); w.run(5500); return w; }, both = () => { const w = called(); w.run(12000); w.ask(1); w.run(17000); return w; };

{ const w = town(); assert(w.allow === 1 && w.clock === 750 && w.said.length === 1); w.clean("rest"); w.run(5000); assert.equal(w.said.length, 1); }
{
  const w = called(); assert(w.friend() && w.shown[0] === SAYS.coming && !w.models.size && w.help === 1); w.run(15000); assert(w.friend().state === "along" && w.group.size === 1 && w.range === GROUP_RANGE[0] && w.help === 2);
  w.calls = 0; w.run(10000); assert(w.calls < 2500, "too much work: " + w.calls); w.ask(0, 3); w.run(7000); assert.equal(w.shown.at(-1), SAYS.later); w.clean("sent away");
}
console.log("OK   a friend comes, walks along and goes");
for (const [name, set] of [["mission", (w) => { w.mission = true; }], ["inside", (w) => { w.area = 3; }], ["dead", (w) => { w.playing = false; w.chars.get(w.me).hp = 0; }]]) for (const at of [500, 2700, 3000, 5000, 20000]) for (const seen of [false, true]) {
  const w = town(); w.ask(0); w.run(at); w.seen = seen; set(w); w.run(100); assert(!w.blips.size && !w.group.size && w.range === GROUP_RANGE[1], name + ": not let go at once"); w.run(600); w.clean(`${name} after ${at} ms`);
}
{ const w = town(); w.mission = true; w.run(200); assert.equal(w.allow, 3); w.mission = false; w.run(3000); assert.equal(w.allow, 3); w.run(3000); assert.equal(w.allow, 1); w.area = 1; w.run(100); assert.equal(w.allow, 2); w.control = false; w.run(100); assert.equal(w.allow, 0); }
console.log("OK   nothing of him is left when a mission starts, inside a building or after death");
{
  const w = called(); w.run(15000); const x = w.add(30, 110, 100, 11), m = w.chars.get(w.me); m.hurt.add(x); w.run(1000); assert(!w.friend().enemy); m.hp -= 5; w.run(500); assert(w.friend().enemy === x && !w.group.size);
  w.tasks = 0; w.run(10000); assert(w.tasks <= 1); w.chars.get(x).hp = 0; w.run(8000); assert(!w.friend().enemy && w.group.size === 1);
}
{ const w = both(), m = w.chars.get(w.me), a = w.friend(0), b = w.friend(1); assert(a && b && w.help === 2 + 8); m.hurt.add(a.c); w.chars.get(b.c).hurt.add(a.c); m.hp -= 5; w.chars.get(b.c).hp -= 5; w.run(600); assert(!a.enemy && !b.enemy); }
{ const w = called(); w.run(15000); w.chars.get(w.friend().c).hp = 0; w.run(500); assert(!w.friend() && w.said.at(-1).includes("down")); w.clean("he died"); w.ask(0); w.run(9000); assert(!w.friend() && w.shown.at(-1) === SAYS.nobody); w.run(60000); w.ask(0); w.run(9000); assert(w.friend()); }
console.log("OK   they shoot back at who hurt them, not at each other, and can die");
for (const stuck of [false, true]) for (const seats of [0, 1, 3]) {
  const w = both(), m = w.chars.get(w.me), inside = () => [...w.chars.values()].filter((q) => q.made && q.car === 9).length; w.stuck = stuck; w.cars.set(9, { seats }); m.car = 9; w.run(34000); assert.equal(inside(), Math.min(2, seats), `${seats} seats, stuck ${stuck}`);
  m.car = 0; w.run(15000); assert(!inside() && w.group.size === 2);
}
{ const w = called(); w.run(15000); w.cars.set(9, { seats: 0 }); const m = w.chars.get(w.me); m.car = 9; m.x = 600; w.run(10000); w.clean("left behind"); }
{ const w = called(); w.run(15000); w.chars.get(w.me).x += 80; w.run(8000); assert(w.puts === 1 && w.friend()); }
{ const w = town({ stuck: true }); w.ask(0); w.run(100000); assert(w.puts > 0); }
{ const w = town({ stuck: true, seen: true }); w.ask(0); w.run(130000); w.clean("he cannot get there"); }
console.log("OK   in and out of the car, and catching up");
for (const o of [{ ground: false }, { node: false, clear: false }, { air: true }]) { const w = called(o); assert(!w.friend() && w.shown[0] === SAYS.far); w.clean("no place"); } assert(called({ node: false }).friend());
{ const w = town(); w.noload = A; w.ask(0); w.run(12000); assert(!w.friend() && w.shown[0] === SAYS.nobody); w.clean("does not load"); }
{ const w = town(); w.ask(0); w.run(1000); w.act = 99; w.run(5000); assert(!w.friend()); w.clean("hung up"); }
{ const w = town(); w.chars.get(w.me).task[1833] = 1; w.ask(0); w.run(5000); assert(w.shown[0] === SAYS.busy && !w.friend() && w.chars.get(w.me).task[1833] === 1); }
for (const w of [called(), both()]) { w.run(9000); w.gt = 50; w.chars = new Map([[w.me, w.chars.get(w.me)]]); w.blips.clear(); w.minds.clear(); w.group.clear(); w.run(1000); assert(!w.phone.team().length); }
{ const w = called(); w.run(9000); w.chars.delete(w.friend().c); w.group.clear(); w.run(500); assert(!w.friend()); w.clean("taken away by the game"); }
{ const w = both(); assert.deepEqual([...w.chars.values()].filter((q) => q.made).map((q) => q.model), [A, Z]); w.phone.stop(); w.clean("stopped"); }
console.log("OK   no place, no model, hanging up, another save");

// ------------------------------------------------------------------ pages
function desk({ money = 60000, keep = {}, other = () => {}, ...o } = {}) {
  const w = { t: 1e6, money, keep, stars: 0, car: false, armour: 0, loads: true, ready: true, guns: [], models: new Set(), posts: [], said: [], answers: [], apps: [0, 1, 2, 3, 4].map(() => ({ rows: [], take: 0 })), ...o };
  const F = {
    GET_PLAYER_CHAR: () => 1, STORE_SCORE: () => w.money, ADD_SCORE: (_, n) => { w.money += n; assert(w.money >= 0); }, STORE_WANTED_LEVEL: () => w.stars, IS_CHAR_IN_ANY_CAR: () => w.car, GET_CHAR_ARMOUR: () => w.armour, ADD_ARMOUR_TO_CHAR: (_, n) => { w.armour += n; },
    GET_WEAPONTYPE_MODEL: (n) => 300 + n, IS_MODEL_AVAILABLE: () => true, REQUEST_MODEL: (m) => w.models.add(m), HAS_MODEL_LOADED: (m) => w.loads && w.models.has(m), MARK_MODEL_AS_NO_LONGER_NEEDED: (m) => assert(w.models.delete(m)), GIVE_WEAPON_TO_CHAR: (_, n, k) => { assert(w.models.has(300 + n)); w.guns.push([n, k]); },
  };
  const board = {
    alive: () => 1, row: (a, i, price, kind) => { if (i < 0) w.apps[a].rows = []; else { assert(i < 12); w.apps[a].rows[i] = { text: "", price, kind }; } }, take: (a) => { const v = w.apps[a].take; w.apps[a].take = 0; return v; }, answer: (a, c) => w.answers.push([a, c]),
    text: (a, i, p, c) => { assert(p < 4); for (let j = 0; j < 4; j++) { const q = c >> 8 * j & 255; if (q) w.apps[a].rows[i].text += String.fromCharCode(q); } },
  };
  const pages = M.makePages({ board, post: (c, n) => { w.posts.push([c, n]); other(w, c, n); }, load: (c, n) => w.keep[c + "." + n] || 0, nat: (n, ...a) => { assert(F[n], n); return F[n](...a); }, note: () => {}, say: (s) => w.said.push(s), now: () => w.t });
  w.run = (ms = 500) => { for (let i = 0; i < ms; i += 100) { w.t += 100; pages.step(w.ready); } };
  w.choose = (a, i) => { w.apps[a].take = i; w.run(2000); };
  w.rows = (a) => w.apps[a].rows.map((q) => { assert(q.text.length <= 15, q.text); return q.text + (q.kind === 1 ? "|" + q.price : q.kind ? "*" : ""); }).join();
  w.run(); return w;
}
{
  const pays = (w, c, n) => { if (c === FINES.channel) { w.money -= w.keep["23." + (n - 1)]; w.keep["23." + (n - 1)] = 0; } };
  const w = desk({ keep: { "23.1": 400, "23.3": 200, "23.9": 4 }, other: pays }); assert.equal(w.rows(APP.fines), "FINE LS|400,LV CAR: STATION"); w.choose(APP.fines, 2); assert(!w.posts.length);
  w.choose(APP.fines, 1); assert.deepEqual([w.posts, w.money, w.answers], [[[23, 2]], 59600, [[APP.fines, 1]]]); w.keep = {}; w.run(); assert.equal(w.rows(APP.fines), "NO FINES");
  const poor = desk({ money: 100, keep: { "23.2": 400 } }); poor.choose(APP.fines, 1); assert(!poor.posts.length && poor.answers[0][1] === 2);
  const deaf = desk({ keep: { "23.2": 400 } }); deaf.choose(APP.fines, 1); assert(deaf.posts.length === 1 && deaf.answers[0][1] === 3 && deaf.money === 60000);
  assert.equal(OFFICER.channel, 26); const cop = (s, more) => desk({ keep: { "26.1": s, "26.2": 1500, "26.3": 3000, ...more }, other: (g, c, n) => { g.keep["26.1"] = n === 2 ? 2 : 0; } });
  assert.deepEqual([0, 1, 2, 3, 4].map((s) => cop(s).rows(APP.officer)), ["", "PAY THE COP|3000", "COP: 25H LEFT,NO MORE DEAL*", "PAY THE COP|3000,NO MORE DEAL*", ""]); assert.equal(cop(1, { "26.0": 2 }).rows(APP.officer), "");
  const c = cop(3); c.choose(APP.officer, 1); assert.deepEqual([c.posts, c.answers], [[[26, 2]], [[2, 1]]]); c.choose(APP.officer, 2); assert.deepEqual(c.posts[1], [26, 3]); console.log("OK   fines and the officer");
}
{
  const w = desk(); assert(w.apps[APP.weapons].rows.length === ARMS.length); w.rows(APP.weapons); w.choose(APP.weapons, 8); assert(w.guns.join() === "31,150" && w.money === 54200 && w.answers.join() === "3,1" && !w.models.size);
  w.choose(APP.weapons, 1); assert(w.armour === 100 && w.money === 53900); w.choose(APP.weapons, 1); assert.equal(w.money, 53900);
  for (const [o, code] of [[{ stars: 1 }, 3], [{ car: true }, 3], [{ money: 10 }, 2], [{ loads: false }, 3]]) { const g = desk(o), had = g.money; g.choose(APP.weapons, 2); g.run(6000); assert(!g.guns.length && g.money === had && !g.models.size && g.answers.join() === "3," + code); }
  const g = desk({ loads: false }); g.choose(APP.weapons, 2); g.ready = false; g.run(); assert(!g.models.size && !g.guns.length); console.log("OK   weapons");
}
{
  assert.equal(LABS.channel, B.CHANNEL); assert.deepEqual(LABS.list.map((l) => l[1]), B.LABS.map((l) => l.supplies)); assert.deepEqual([LABS.keep, LABS.full, LABS.show, LABS.bring, LABS.off], [B.KEEP.labs, B.FULL, B.ORDER.show, B.ORDER.bring, B.KEEP.off]);
  const w = desk({ keep: { "29.1": 1, "29.2": 4, "29.3": 16, "29.16": 1, "29.17": 20 }, other: (g, c, n) => { if (n >= 100) { g.keep["29.2"] = 20; g.money -= 2000; } } }); assert.equal(w.rows(APP.stock), "LS 16/20 BOX*,LS SUPPLIES|2000,FARM 0/20 BOX*");
  w.choose(APP.stock, 3); w.choose(APP.stock, 2); assert.deepEqual([w.posts, w.answers, w.money], [[[29, 13], [29, 100]], [[4, 4], [4, 1]], 58000]); assert.equal(w.rows(APP.stock), "LS 16/20 BOX*,FARM 0/20 BOX*");
  assert.equal(desk().rows(APP.stock), "NO LABS YET"); assert.equal(desk({ keep: { "29.0": 1 } }).rows(APP.stock), "LABS ARE OFF"); console.log("OK   the labs");
}
