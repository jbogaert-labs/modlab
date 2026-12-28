// Test of the CLEO script with a fake game: node test/script_test.js
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-engine.js"), "utf8");
const logs = [], values = {}, game = {
  GET_PLAYER_CHAR: () => 7, IS_PLAYER_PLAYING: () => true, IS_CHAR_IN_ANY_CAR: () => true, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => 9,
  GET_CAR_HEALTH: () => 900, GET_CAR_MODEL: () => 445, GET_CAR_SPEED: () => 12.3456, GET_PAD_STATE: (p, b) => (b === 16 ? 200 : 0),
  IS_CAR_IN_AIR_PROPER: () => false, IS_CAR_IN_WATER: () => false, GET_PLAYER_IN_CAR_CAMERA_MODE: () => 0,
  GET_ACTIVE_CAMERA_COORDINATES: () => ({ x: 0, y: 0, z: 0 }), GET_ACTIVE_CAMERA_POINT_AT: () => ({ x: 0, y: 1, z: 0 }),
  GET_CAR_COORDINATES: () => ({ x: 3, y: 4, z: 0 }), GET_RANDOM_CAR_IN_SPHERE_NO_SAVE: () => -1,
  HAS_CUTSCENE_LOADED: () => false, GET_FADING_STATUS: () => false, IS_PLAYER_CONTROL_ON: () => true,
  GET_CAR_HEADING: () => 90, GET_CAR_SPEED_VECTOR: () => ({ x: -8, y: 6, z: 0 }),      // drives west, slides north
};
let calls = 0;
const native = (n, ...a) => { calls++; if (!game[n]) throw new Error("unknown command"); return game[n](...a); };
const ctx = { MODLAB_TEST: true, Memory: { ReadI32: () => 0, ReadU8: () => 0 }, native, log: (s) => logs.push(s), console, Math };
ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const { KEY, frame } = ctx.MODLAB_ENGINE;
let commits = 0;
const all = {}, own = [445];
const dll = {
  set: (k, v) => { assert(Number.isInteger(v)); all[k] = v; if (k < 32) values[k] = v; },
  commit: () => ++commits, has: (m) => (own.includes(m) ? 1 : 0),
};
frame(dll);
assert.deepStrictEqual(values, { 0: 1, 1: 445, 2: 12346, 3: 200, 4: 0, 5: 900, 6: 500, 7: 600, 8: 1, 9: 0, 10: 9, 11: 7407, 12: 100 });
// silence in films
game.IS_PLAYER_CONTROL_ON = () => false; frame(dll); assert(values[KEY.QUIET] === 35);
game.HAS_CUTSCENE_LOADED = () => true; frame(dll); assert(values[KEY.QUIET] === 0);
game.HAS_CUTSCENE_LOADED = () => false; game.IS_PLAYER_CONTROL_ON = () => true; frame(dll); assert(values[KEY.QUIET] === 100);
// a bike has no car tyres, and without the command there is no slide
game.GET_CAR_MODEL = () => 522; frame(dll);
assert(values[KEY.SLIDE] === -1);
game.GET_CAR_MODEL = () => 445;
// a command that does not exist is reported once, the rest keeps working
delete game.GET_PLAYER_IN_CAR_CAMERA_MODE; delete game.GET_ACTIVE_CAMERA_COORDINATES;
frame(dll); frame(dll);
assert(values[KEY.INTERIOR] === 0 && values[KEY.DISTANCE] === 600 && values[KEY.PAN] === 0 && logs.length === 2, logs.join());
game.IS_CAR_IN_WATER = () => true;
frame(dll);
assert(values[KEY.IN_CAR] === 0);
game.IS_CHAR_IN_ANY_CAR = () => false;
values[KEY.IN_CAR] = 1; frame(dll);
assert(values[KEY.IN_CAR] === 0 && commits === 9);
// traffic: read from the list of vehicles in memory, and without that list by searching
for (const mode of ["list", "epic", "other", "search"]) {
  const cars = new Map(), id = (i) => i * 256 + 5, size = 110, HI = 2;
  const flagsAt = 0x300000000, poolAt = 0x200000000, mem = new Map();
  const Memory = {
    ReadI32: (a, vp, image) => { if (mode === "search") throw new Error("no memory"); assert(vp === false);
      const stamp = mode === "epic" ? 0x66fc8849 : mode === "other" ? 7 : 0x66fc70b2, pool = mode === "epic" ? 0x572b5c0 : 0x572b598;
      if (image) return { 0x3c: 0x100, 0x108: stamp, 0x150: 0x5ca4400, [pool]: 0, [pool + 4]: 2 }[a] ?? assert.fail("reads " + a.toString(16));
      return a === poolAt + 8 ? 0 : a === poolAt + 12 ? 3 : a === poolAt + 16 ? size : a === poolAt ? 0 : 4; },
    ReadU8: (a) => (cars.has(id(a - flagsAt)) ? 5 : 0x85),
  };
  const ctx2 = { ...ctx, Memory };
  ctx2.globalThis = ctx2;
  for (const k of Object.keys(all)) delete all[k];
  own.push(445, 522);
  vm.runInNewContext(src, ctx2);
  const { SLOT, OTHERS, seen, frame: frame2 } = ctx2.MODLAB_ENGINE;
  for (let i = 0; i < 30; i++) cars.set(id(i), { model: i % 3 ? 445 : 522, x: 5 + i * 1.5 + (i > 23 ? 25 : 0), driver: 1 });
  cars.set(id(50), { model: 445, x: 3, driver: -1 });
  cars.set(id(51), { model: 400, x: 3, driver: 1 });
  let next = 0;
  Object.assign(game, {
    GET_ACTIVE_CAMERA_COORDINATES: () => ({ x: 0, y: 0, z: 0 }), IS_CAR_IN_WATER: () => false, IS_CHAR_IN_ANY_CAR: () => false,
    GET_CAR_COORDINATES: (c) => ({ x: cars.get(c).x, y: 0, z: 0 }), GET_CAR_MODEL: (c) => cars.get(c).model,
    DOES_VEHICLE_EXIST: (c) => cars.has(c), GET_DRIVER_OF_CAR: (c) => cars.get(c).driver,
    GET_RANDOM_CAR_IN_SPHERE_NO_SAVE: (x, y, z, r, m) => {
      const fit = [...cars].filter(([, c]) => c.model === m && Math.hypot(c.x - x, y) < r);
      return fit.length ? fit[next++ % fit.length][0] : -1;
    },
  });
  const slots = () => Array.from({ length: OTHERS }, (_, i) => (all[(i + 1) * SLOT] ? all[(i + 1) * SLOT + KEY.ID] : 0));
  const run = (n) => { for (let i = 0; i < n; i++) frame2(dll); };
  run(mode === "list" || mode === "epic" ? 6 : 8000);           // the list finds every car at once
  assert.deepStrictEqual(slots().sort((a, b) => a - b), Array.from({ length: 24 }, (_, i) => id(i)));
  const before = slots();
  cars.get(id(24)).x = 41;                   // a little closer than the farthest one: no reason to swap
  run(6);
  assert.deepStrictEqual(slots(), before);
  cars.delete(id(2));                        // gone: silent at once, its place goes to the next car, the others keep theirs
  frame2(dll);
  assert.deepStrictEqual(slots(), before.map((c) => (c === id(2) ? 0 : c)));
  run(6);
  assert.deepStrictEqual(slots(), before.map((c) => (c === id(2) ? id(24) : c)));
  calls = 0; run(100);
  console.log("     " + mode + ": " + Math.round(calls / 100) + " commands per frame with 24 cars");
  for (const c of cars.values()) c.x += 500;  // all far away
  run(6);
  assert(seen.size === 0 && slots().every((c) => c === 0));
}
// messages: only when the player can see them, never lost, and an older one goes when the sound is switched on or off
{
  const shown = [], codes = [3, 0, 0, 0, 1, 0]; ctx.showTextBox = (s) => shown.push(s); let playing = false; game.IS_PLAYER_PLAYING = () => playing;
  const { tick } = ctx.MODLAB_ENGINE, d = { tick: () => codes.shift() || 0 };
  tick(d); tick(d); assert(shown.length === 0); game.HAS_CUTSCENE_LOADED = () => true; playing = true; tick(d); assert(shown.length === 0);
  game.HAS_CUTSCENE_LOADED = () => false; tick(d); assert(shown.length === 1 && /waiting/.test(shown[0])); tick(d); tick(d);
  assert(shown.length === 2 && shown[1] === "Engine sound: ON"); assert(shown.every((s) => s.length < 100));
}
// flames: only with a new pop, at the back of the car on both sides, and none is left behind
{
  const fx = { MODLAB_TEST: true, Math }; fx.globalThis = fx;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-flames.js"), "utf8"), fx);
  const open = new Set(), made = []; let inCar = true, count = 5, next = 1, most = 0, t = 1000;
  const nat = (c, ...a) => ({
    IS_PLAYER_PLAYING: () => true, GET_PLAYER_CHAR: () => 1, IS_CHAR_IN_ANY_CAR: () => inCar, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => 7, GET_CAR_MODEL: () => 411,
    GET_MODEL_DIMENSIONS: () => ({ left: -1, bottom: -2.5, back: -0.7, right: 1, top: 2.6, front: 0.6 }),
    CREATE_FX_SYSTEM_ON_CAR_WITH_DIRECTION: () => { made.push(a); open.add(next); most = Math.max(most, open.size); return next++; },
    KILL_FX_SYSTEM_NOW: () => assert(open.delete(a[0])), STOP_FX_SYSTEM: () => assert(open.has(a[0])), PLAY_FX_SYSTEM: () => assert(open.has(a[0])),
  })[c]();
  const f = fx.MODLAB.makeFlames(nat, () => count, assert.fail), loop = (n, each) => { for (let i = 0; i < n; i++) { t += 50; if (each) each(); f.tick(t); } };
  loop(20); assert(made.length === 0);
  count++; loop(1); assert(made.length === 2 && made[0][0] === "gunflash" && made[0][2] === 0.54 && made[1][2] === -0.54 && made[0][3] === -2.55 && Math.abs(made[0][4] + 0.43) < 1e-9);
  loop(20); assert(open.size === 0 && made.length === 6);
  loop(200, () => count++); assert(most <= fx.MODLAB.MOST); loop(20); assert(open.size === 0);
  inCar = false; const before = made.length; count++; loop(5); assert(made.length === before);
}
// the keys of the script and the DLL are the same
const cpp = fs.readFileSync(path.join(__dirname, "../modlab_gta_engine.cpp"), "utf8");
const order = cpp.match(/enum Key \{ (.*?), KEYS \}/)[1].split(", ");
assert.deepStrictEqual(order.map((n) => KEY[n]), order.map((_, i) => i));
console.log("OK   engine script: values per frame, missing commands, leaving the car, traffic in both builds, flames, same keys as the DLL");
