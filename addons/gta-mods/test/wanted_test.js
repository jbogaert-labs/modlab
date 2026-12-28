// The bar, the map and the difficulty of the police, with the rules of the game: node test/wanted_test.js
// The game makes stars out of points and takes off two points a second when no officer is within 18 metres.
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
(0, eval)("{" + fs.readFileSync(`${__dirname}/../cleo/modlab-gta-wanted.js`, "utf8") + "}");
const { makeWanted, starOf, FROM, SET, LEVELS } = globalThis.MODLAB;

function game(most = 6) {
  const g = { t: 100, points: 0, stars: 0, mission: false, control: true, fading: false, area: 0, ignored: false, wall: false, cops: new Map(), blips: new Map(), rects: [], next: 1, calls: {}, writes: 0 };
  const me = { x: 0, y: 0, z: 10 }, cop = (h) => { assert(g.cops.has(h), "an officer who is gone"); return g.cops.get(h); };
  const blip = (b) => { assert(g.blips.has(b), "a dot that is gone"); return g.blips.get(b); }, dot = (q) => { g.blips.set(g.next, q); return g.next++; };
  const F = {
    IS_PLAYER_PLAYING: () => true, IS_PLAYER_CONTROL_ON: () => g.control, GET_FADING_STATUS: () => g.fading, GET_AREA_VISIBLE: () => g.area, GET_PLAYER_CHAR: () => 1, STORE_WANTED_LEVEL: () => g.stars,
    GET_CHAR_COORDINATES: (h) => { const { x, y, z } = h === 1 ? me : cop(h); return { x, y, z }; }, GET_PED_TYPE: (h) => (cop(h).citizen ? 4 : 6), IS_CHAR_DEAD: (h) => !!cop(h).dead, IS_CHAR_IN_ANY_CAR: (h) => !!cop(h).car,
    IS_LINE_OF_SIGHT_CLEAR: () => !g.wall, ALTER_WANTED_LEVEL: (_, s) => { g.stars = Math.min(s, most); g.points = SET[g.stars]; }, ADD_BLIP_FOR_CHAR: (h) => dot({ h: cop(h) && h }), ADD_BLIP_FOR_COORD: () => dot({}),
    CHANGE_BLIP_COLOUR: (b, c) => { blip(b).colour = c; }, CHANGE_BLIP_SCALE: blip, CHANGE_BLIP_DISPLAY: blip, REMOVE_BLIP: (b) => { blip(b); g.blips.delete(b); }, USE_TEXT_COMMANDS: () => {},
    DRAW_RECT: (...a) => { assert(a.every(Number.isFinite) && a[2] > 0 && a[2] <= 17.01); g.rects.push(a); },
  };
  const world = {
    inMission: () => g.mission, people: () => [...g.cops.keys()], helis: () => [], points: () => g.points, ignored: () => g.ignored,
    setPoints: (v) => { assert(Number.isInteger(v) && v >= 0 && v < FROM[6]); assert.equal(starOf(v), g.stars, "points that do not fit the stars"); g.points = v; g.writes++; },
  };
  g.w = makeWanted((c, ...a) => { assert(F[c], c); g.calls[c] = (g.calls[c] || 0) + 1; return F[c](...a); }, world);
  g.crime = (p) => { g.points += p; g.stars = Math.min(most, starOf(g.points)); };
  g.cop = (x, more = {}) => { const h = 300 + g.next++; g.cops.set(h, { x, y: 0, z: 10, ...more }); return h; };
  let rest = 0;
  g.step = () => {
    g.t += 0.1; rest += 0.1;
    if (rest >= 1) { rest -= 1; if (![...g.cops.values()].some((c) => !c.dead && !c.citizen && Math.abs(c.x) < 18)) { g.points = Math.max(0, g.points - 2); g.stars = starOf(g.points); } }
    g.w.tick(g.t); g.rects = []; g.w.draw();
    if (g.mission || g.area || !g.control || g.fading || !g.stars) assert.equal(g.blips.size, 0, "a dot where the game can save");
  };
  g.run = (s) => { for (let i = 0; i < s * 10; i++) g.step(); };
  g.colours = (...hs) => hs.map((h) => [...g.blips.values()].find((b) => b.h === h)?.colour ?? "-").join("");
  return g;
}

{ const g = game(); g.crime(900); g.cop(10); g.run(20); assert.deepEqual(g.calls, {}); console.log("OK   everything off: not one command to the game"); }
{ const g = game(); g.w.set(true, true, 0); g.crime(30); g.step(); assert.equal(g.rects.length, 7); g.crime(900); g.cop(10); g.run(5); assert(g.stars === 3 && !g.writes && !g.calls.ALTER_WANTED_LEVEL); console.log("OK   bar and map alone write nothing"); }
for (const [level, seconds] of [[1, 31], [2, 65], [3, 132]]) {
  const g = game(); g.w.set(true, true, level); g.crime(560); g.cop(30); g.run(60); assert.equal(g.stars, 3, "a star went off while they see him");
  g.w.set(true, true, 0); g.points = 1190; g.w.set(true, true, level); g.run(1); g.wall = true;
  let s = 0; while (g.stars && s < 300) { g.step(); s += 0.1; }
  assert(Math.abs(s - 3 - seconds) < 4, `${LEVELS[level].name}: ${s}`); g.step(); assert.equal(g.points, 0); console.log("OK  ", LEVELS[level].name + ": three full stars are gone after", Math.round(s), "s of hiding");
}
{ const crimes = [1, 2, 3].map((level) => { const g = game(); g.w.set(true, false, level); g.run(0.2); let n = 0; while (!g.stars && n < 9) { g.crime(30); n++; g.run(1); } return n; }); assert.deepEqual(crimes, [2, 1, 1]); }
{ const g = game(2); g.w.set(true, false, 3); g.step(); for (let i = 0; i < 30; i++) { g.crime(80); g.run(1); } assert(g.stars <= 2); console.log("OK   the game allows two stars: no more, and no wrong points"); }
{ const g = game(); g.w.set(true, true, 3); g.step(); for (let i = 0; i < 200 && g.stars < 6; i++) { g.crime(80); g.step(); } assert.equal(g.stars, 6); const w = g.writes; g.run(30); assert.equal(g.writes, w); console.log("OK   six stars: nothing is written any more"); }
{
  const g = game(); g.w.set(true, true, 2); g.crime(900); g.cop(10); g.run(3); assert(g.blips.size);
  for (const k of ["mission", "ignored", "fading"]) { g[k] = true; const w = g.writes; g.run(5); assert(!g.blips.size && !g.rects.length && g.writes === w, k); g[k] = false; g.run(k === "mission" ? 12 : 2); assert(g.blips.size, k); }
  g.area = 5; g.run(1); assert(!g.blips.size); console.log("OK   mission, film and building: no dot, no bar, no points");
}
{
  const g = game(); g.w.set(true, true, 2); g.crime(900); const a = g.cop(10), b = g.cop(60), c = g.cop(140), d = g.cop(20, { citizen: true }); g.run(1); assert.equal(g.colours(a, b, c, d), "02--");
  g.cops.get(a).dead = true; g.step(); assert.equal(g.colours(a, b), "-2"); g.cops.delete(b); g.step(); g.wall = true; g.run(5); assert([...g.blips.values()].some((x) => x.colour === 4));
  g.w.set(true, true, 1); g.step(); assert.equal(g.colours(c), "2"); g.w.set(false, false, 0); g.step(); assert(!g.blips.size); console.log("OK   map: who sees him, who searches, where he was last seen");
}
{ const g = game(); g.w.set(true, true, 2); g.crime(900); g.cop(100, { car: true, z: 60 }); g.run(8); assert(g.w.state().seen, "helicopter"); g.t = 5; g.run(3); g.t += 500; g.run(1); assert.equal(g.stars, 3); console.log("OK   helicopter, and another save"); }
{
  let r = 7; const R = () => (r = (r * 16807) % 2147483647) / 2147483647;
  for (let k = 0; k < 40; k++) {
    const g = game(); g.w.set(true, true, k % 4);
    for (let i = 0; i < 1500; i++) {
      const q = R();
      if (q < 0.03) g.crime([5, 15, 30, 45, 80][Math.floor(R() * 5)]); else if (q < 0.05) g.cop(R() * 180, { car: R() < 0.5 }); else if (q < 0.06) g.wall = !g.wall; else if (q < 0.064) g.mission = !g.mission;
      else if (q < 0.068) g.area = g.area ? 0 : 3; else if (q < 0.072) g.control = !g.control; else if (q < 0.08) g.cops.delete([...g.cops.keys()][0]); else if (q < 0.083) g.w.set(R() < 0.5, R() < 0.5, Math.floor(R() * 4));
      g.step();
    }
    g.w.idle(); assert(!g.blips.size);
  }
  console.log("OK   40 random rides: no wrong points, no dot left behind");
}
