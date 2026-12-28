// Bounty hunters with a fake game that refuses handles that are gone: node test/hunters_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
(0, eval)("{" + fs.readFileSync(`${__dirname}/../cleo/modlab-gta-hunters.js`, "utf8") + "}");
const M = globalThis.MODLAB;

function street({ open = true, road = true } = {}, seed = 5) {
  let r = seed; const R = () => (r = (r * 16807) % 2147483647) / 2147483647, z = 13;
  const g = { t: 100, me: { x: 2000, y: -1700, z }, men: new Map(), cars: new Map(), models: new Set(), id: 9, stars: 0, playing: true, dead: false, free: true, busy: false, mission: false, wealth: 1e6, cards: [], kills: 0, seen: false, room: [50, 50], table: true, loaded: true };
  const man = (h) => { assert(g.men.has(h), "a man who is gone"); return g.men.get(h); }, car = (h) => { assert(g.cars.has(h), "a car that is gone"); return g.cars.get(h); }, place = (q) => ({ x: q.x, y: q.y, z: q.z });
  const born = (list, q) => { list.set(++g.id, q); return g.id; };
  const F = {
    GET_PLAYER_CHAR: () => 1, GET_CHAR_COORDINATES: (h) => place(h === 1 ? g.me : man(h)), DOES_CHAR_EXIST: (h) => g.men.has(h), DOES_VEHICLE_EXIST: (h) => g.cars.has(h), IS_CHAR_DEAD: (h) => (h === 1 ? g.dead : !!man(h).dead), IS_CAR_DEAD: (h) => !car(h),
    GET_GROUND_Z_FOR_3D_COORD: () => z - 1, IS_LINE_OF_SIGHT_CLEAR: () => open, IS_AREA_OCCUPIED: () => false, IS_POINT_ON_SCREEN: () => g.seen, REQUEST_MODEL: (m) => { assert(!g.models.has(m)); g.models.add(m); }, HAS_MODEL_LOADED: () => g.loaded,
    MARK_MODEL_AS_NO_LONGER_NEEDED: (m) => assert(g.models.delete(m), "a model let go twice"), GET_WEAPONTYPE_MODEL: (w) => 300 + w, GET_CLOSEST_CAR_NODE_WITH_HEADING: (x, y) => (road ? { nodeX: x, nodeY: y, nodeZ: z - 2 } : { nodeX: 0, nodeY: 0, nodeZ: 0 }),
    CREATE_CAR: (m, x, y, h) => { assert(g.models.has(m)); return born(g.cars, { x, y, z: h + 1 }); }, CREATE_CHAR: (_, m, x, y, h) => { assert(g.models.has(m)); return born(g.men, { x, y, z: h + 1 }); },
    CREATE_CHAR_INSIDE_CAR: (c) => born(g.men, { ...car(c), car: c }), CREATE_CHAR_AS_PASSENGER: (c, _, __, seat) => { assert(seat >= 0 && seat <= 2); return born(g.men, { ...car(c), car: c }); },
    SET_CAR_HEADING: car, GIVE_WEAPON_TO_CHAR: man, SET_CHAR_ACCURACY: man, SET_CHAR_RELATIONSHIP: man, SET_CHAR_MONEY: man, STORE_WANTED_LEVEL: () => g.stars, GET_CAR_COORDINATES: (h) => place(car(h)), IS_CHAR_IN_CAR: (h, c) => (h === 1 ? g.inside === c : man(h).car === c),
    IS_CHAR_IN_ANY_CAR: (h) => !!man(h).car, SET_CAR_CRUISE_SPEED: (c, v) => { car(c).v = v; }, SET_CAR_STRAIGHT_LINE_DISTANCE: car, TASK_CAR_DRIVE_TO_COORD: (_, c, x, y) => { car(c).to = { x, y }; }, TASK_LEAVE_ANY_CAR: (h) => { man(h).car = 0; },
    TASK_KILL_CHAR_ON_FOOT: (h) => { g.kills++; man(h).task = 1; }, CLEAR_CHAR_TASKS: (h) => { man(h).task = 0; }, GET_SCRIPT_TASK_STATUS: () => 1, DELETE_CHAR: (h) => { man(h); g.men.delete(h); }, DELETE_CAR: (h) => { car(h); g.cars.delete(h); }, MARK_CAR_AS_NO_LONGER_NEEDED: (h) => { car(h); g.cars.delete(h); },
  };
  g.h = M.makeHunters((c, ...a) => { assert(F[c], c); return F[c](...a); }, { room: () => g.room, table: () => g.table, inMission: () => g.mission }, { ticket: (...a) => { assert(a.length === 5 && a.every(Number.isInteger)); g.cards.push(a[0]); } }, R);
  g.run = (s, until = () => false) => {
    for (let i = 0; i < s * 4; i++) {
      g.t += 0.25;
      for (const [h, c] of g.cars) {
        if (c.to && c.v) { const d = Math.hypot(c.to.x - c.x, c.to.y - c.y) || 1, m = Math.min(d, c.v * 0.25); c.x += ((c.to.x - c.x) / d) * m; c.y += ((c.to.y - c.y) / d) * m; }
        for (const q of g.men.values()) if (q.car === h) Object.assign(q, { x: c.x, y: c.y });
      }
      g.h.tick(g.t, 0.25, { playing: g.playing, free: g.free, p: { ...g.me }, wealth: g.wealth, busy: g.busy }); if (until()) return true;
    }
    return false;
  };
  g.team = () => g.h.state().team; g.clean = () => !g.men.size && !g.cars.size && !g.models.size; g.come = () => { g.h.s.next = 1; return g.run(60, () => g.team()); };
  return g;
}

assert.deepEqual([[5000, 0], [1e5, 0], [1e6, 100]].map((q) => M.danger(...q)), [0, 0.25, 1]);
{ const g = street(); g.wealth = 9000; g.run(4000); assert(!g.team() && g.clean()); console.log("OK   poor and unknown: nobody comes"); }
{
  const g = street(); g.h.s.heat = 100; assert(g.come()); assert(g.cars.size === 1 && g.men.size === 4 && !g.models.size); assert(g.run(20, () => g.kills >= 4)); g.run(20); assert.equal(g.kills, 4, "one order per man");
  const c = [...g.cars.values()][0]; assert(Math.hypot(c.x - g.me.x, c.y - g.me.y) > 8, "over him"); for (const m of g.men.values()) m.dead = true; g.run(1); assert.equal(g.cards.at(-1), M.TICKET.beaten);
  g.run(30); assert.equal(g.men.size, 4, "gone while he stands there"); g.me.x += 80; g.run(1); assert(g.clean()); console.log("OK   four in a car: they stop, get out, and are cleared away later");
}
{ const g = street({ road: false }); g.h.s.heat = 60; assert(g.come() && !g.cars.size && g.men.size === 2); g.mission = true; g.free = false; g.run(0.5); assert(g.clean()); console.log("OK   on foot, and gone at once in a mission"); }
{
  let g = street({ open: false }); assert(!g.come() && g.clean() && g.h.s.next > 5); g = street();
  for (const [change, back] of [[{ room: [2, 0] }, { room: [50, 50] }], [{ table: false }, { table: true }], [{ loaded: false }, { loaded: true }], [{ stars: 2 }, { stars: 0 }], [{ busy: true }, { busy: false }]]) { Object.assign(g, change); assert(!g.come() && !g.men.size, JSON.stringify(change)); Object.assign(g, back); }
  console.log("OK   not without room, with stars or in the air");
}
{ const g = street(); assert(g.come()); g.h.s.heat = 50; g.dead = true; g.playing = false; g.run(3); assert(g.cards.at(-1) === M.TICKET.got && g.h.s.heat === 25); g.dead = false; g.playing = true; g.me.x -= 900; g.run(2); assert(g.clean()); }
{ const g = street(); assert(g.come()); g.inside = [...g.cars.keys()][0]; g.h.clear(); assert(g.clean()); }
{ const g = street(); assert(g.come()); g.men.clear(); g.cars.clear(); g.h.forget(); g.run(5); assert(!g.team()); console.log("OK   killed by them, their car taken, another save"); }
{
  let teams = 0;
  for (let n = 1; n < 100; n++) {
    const g = street({ road: n % 3 > 0 }, n * 77); let r = n; const R = () => (r = (r * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 200; i++) {
      const q = R();
      if (q < 0.1) g.h.s.next = 1; else if (q < 0.15) g.mission = !g.mission; else if (q < 0.25) g.stars = Math.floor(R() * 4); else if (q < 0.3) { g.playing = false; g.dead = R() < 0.5; } else if (q < 0.4) { g.playing = true; g.dead = false; } else if (q < 0.5) g.me.x += R() * 100 - 50;
      else if (q < 0.55 && g.men.size) [...g.men.values()][0].dead = true; else if (q < 0.57) g.men.delete([...g.men.keys()][0]); else if (q < 0.59 && g.cars.size) { g.cars.delete([...g.cars.keys()][0]); for (const m of g.men.values()) m.car = 0; }
      g.seen = R() < 0.3; g.free = g.playing && !g.mission; g.run(2); if (g.team()) teams++; if (g.mission && g.playing) assert(g.clean());
    }
    g.h.clear(); assert(g.clean());
  }
  assert(teams > 100); console.log("OK   99 random lives: nobody and nothing left behind");
}
