// The prison with a fake game, stopped at every moment: node test/prison_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
(0, eval)("{" + fs.readFileSync(`${__dirname}/../cleo/modlab-gta-prison.js`, "utf8") + "}");
const M = globalThis.MODLAB, { TICKET, CELLS } = M, PLACES = [{ x: 1543, y: -1675, z: 13.5 }, { x: -1605, y: 717, z: 12 }, { x: 2287, y: 2426, z: 10.8 }];

function game(city = 0) {
  const home = PLACES[city];
  const g = { t: 100, home, p: { ...home }, h: 90, area: 0, areas: [], control: true, stars: 0, playing: true, dead: false, mission: false, money: 50000, hour: 20, black: 0, fade: 0, frozen: false, wide: false, camera: false, ignore: false,
    men: new Map(), models: new Set(), cards: [], words: [], floor: true, skip: false, loading: 0 };
  const man = (h) => { if (h === 1) return g; assert(g.men.has(h), "a man who is gone"); return g.men.get(h); };
  const F = {
    GET_PLAYER_CHAR: () => 1, IS_PLAYER_PLAYING: () => g.playing, IS_CHAR_DEAD: () => g.dead, IS_PLAYER_CONTROL_ON: () => g.control, SET_PLAYER_CONTROL: (_, on) => { g.control = on; }, GET_FADING_STATUS: () => g.t < g.fade, GET_AREA_VISIBLE: () => g.area,
    SET_AREA_VISIBLE: (a) => { g.area = a; g.areas.push(a); g.loading = g.t + 1; }, SET_CHAR_AREA_VISIBLE: man, STORE_WANTED_LEVEL: () => g.stars, IS_CHAR_IN_ANY_CAR: () => false, GET_CHAR_COORDINATES: () => ({ ...g.p }), GET_CHAR_HEADING: () => g.h,
    SET_CHAR_HEADING: (h, v) => { man(h).h = v; }, SET_CHAR_COORDINATES: (h, x, y, z) => { assert.equal(h, 1); g.p = { x, y, z: z + 1 }; }, REQUEST_COLLISION: () => {}, STORE_SCORE: () => g.money, ADD_SCORE: (_, v) => { g.money += v; assert(g.money >= 0); },
    GET_GROUND_Z_FOR_3D_COORD: () => (g.t < g.loading || (g.area && !g.floor) ? 0 : g.area ? CELLS.find((c) => c.area === g.area).at[2] : home.z - 1), DO_FADE: (ms, light) => { g.black = light ? 0 : 1; g.fade = g.t + ms / 1000; },
    IS_MODEL_AVAILABLE: () => true, REQUEST_MODEL: (m) => g.models.add(m), HAS_MODEL_LOADED: (m) => g.models.has(m) && !g.never, MARK_MODEL_AS_NO_LONGER_NEEDED: (m) => assert(g.models.delete(m), "a model let go twice"),
    FREEZE_CHAR_POSITION: (_, on) => { g.frozen = on; }, SET_EVERYONE_IGNORE_PLAYER: (_, on) => { g.ignore = on; }, SET_CURRENT_CHAR_WEAPON: man, CREATE_CHAR: (_, m) => { assert(g.models.has(m)); g.men.set(50, {}); return 50; }, DOES_CHAR_EXIST: (h) => g.men.has(h),
    DELETE_CHAR: (h) => { man(h); g.men.delete(h); }, DISABLE_CHAR_SPEECH: man, SWITCH_WIDESCREEN: (on) => { g.wide = on; }, RESTORE_CAMERA_JUMPCUT: () => { g.camera = false; }, SET_CAMERA_BEHIND_PLAYER: () => {}, POINT_CAMERA_AT_POINT: () => { g.camera = true; },
    CLEAR_PRINTS: () => {}, PRINT_NOW: (k) => { assert(M.WORDS[k]); g.words.push(k); }, TASK_GO_STRAIGHT_TO_COORD: man, TASK_TURN_CHAR_TO_FACE_CHAR: man, TASK_PLAY_ANIM: man, CLEAR_CHAR_TASKS: man, CLEAR_CHAR_TASKS_IMMEDIATELY: man,
    GET_TIME_OF_DAY: () => ({ hours: g.hour, minutes: 5 }), SET_TIME_OF_DAY: (h) => { assert(h >= 0 && h < 24); g.hour = h; },
  };
  g.jail = M.makePrison((c, ...a) => { assert(F[c], c); return F[c](...a); }, { inMission: () => g.mission }, { ticket: (...a) => { assert(a.length === 5 && a.every(Number.isInteger)); g.cards.push(a); }, idle: () => g.t >= g.loading, skip: () => g.skip });
  g.run = (seconds, until = () => false) => { for (const end = g.t + seconds; g.t < end;) { g.t += 0.05; g.jail.tick(g.t); if (until()) return true; } return false; };
  g.arrest = (stars = 4) => { g.stars = stars; g.run(1); g.playing = false; g.run(3); g.stars = 0; g.playing = true; };
  g.kinds = () => g.cards.map((c) => c[0]);
  g.clean = (why) => {
    assert.deepEqual([g.area, g.control, g.black, g.frozen, g.wide, g.camera, g.ignore, g.men.size, g.models.size, g.jail.state().playing], [0, true, 0, false, false, false, false, 0, 0, false], why);
    assert(Math.hypot(g.p.x - home.x, g.p.y - home.y) < 1 && Math.abs(g.p.z - home.z) < 0.1 && g.h === 90, why + ": not where he was");
  };
  return g;
}

for (const [city, c] of CELLS.entries()) for (const [stars, bail] of Object.entries(M.BAIL)) {
  const g = game(city); g.arrest(+stars); assert(g.run(60, () => g.cards.length === 2)); g.run(1); g.clean("bail");
  assert.deepEqual(g.cards, [[TICKET.jailed, city, bail, 0, 0], [TICKET.paid, city, bail, 0, 0]]); assert.equal(g.money, 50000 - bail); assert.deepEqual(g.areas, [c.area, 0]); assert.deepEqual(g.words, ["MLPR0" + (city + 1), "MLPR04"]);
  g.run(100); assert.equal(g.cards.length, 2);
}
console.log("OK   locked up in each city, bail paid, and outside again");
{ const g = game(); g.money = 3999; g.arrest(); g.run(60); assert.deepEqual(g.kinds(), [TICKET.jailed, TICKET.served]); assert(g.money === 3999 && g.hour === 8); g.clean("served"); console.log("OK   no money: twelve hours later"); }
for (const [name, set] of Object.entries({ "three stars": (g) => g.arrest(3), "shot dead": (g) => { g.dead = true; g.arrest(5); }, "a mission": (g) => { g.mission = true; g.arrest(5); g.mission = false; }, "stars long ago": (g) => { g.stars = 5; g.run(1); g.stars = 0; g.run(9); g.playing = false; g.run(1); g.playing = true; } })) {
  const g = game(); set(g); g.dead = false; g.run(60); assert(!g.cards.length && !g.areas.length && g.money === 50000, name);
}
console.log("OK   not with three stars, dead, in a mission or without stars");
for (const [name, set] of [["model", { never: true }], ["floor", { floor: false }]]) { const g = Object.assign(game(), set); g.arrest(); g.run(90); assert.deepEqual(g.kinds(), [TICKET.jailed, TICKET.paid], name); assert(!g.words.length); g.clean(name); }
for (let at = 0.1; at < 26; at += 0.3) {
  for (const how of ["skip", "mission", "dead", "off", "save"]) {
    const g = game(); g.arrest(); assert(g.run(9, () => g.jail.state().playing)); g.run(at);
    if (how === "skip") g.skip = true; else if (how === "mission") g.mission = true; else if (how === "dead") { g.playing = false; g.dead = true; } else if (how === "off") g.jail.reset(); else { g.t -= 50; g.area = 0; g.p = { ...g.home }; g.h = 90; g.men.clear(); }
    g.run(how === "skip" ? 25 : 0.2); g.mission = false; g.playing = true; g.dead = false; g.run(2); if (how === "skip") assert.equal(g.cards.length, 2); g.clean(`${how} after ${at.toFixed(1)} s`);
  }
}
console.log("OK   skipped, mission, death, switched off and another save at every moment: everything as it was");
