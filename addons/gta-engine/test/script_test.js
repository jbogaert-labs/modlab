// Test of the CLEO script with a fake game: node test/script_test.js
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-engine.js"), "utf8");
const logs = [], values = {}, game = {
  GET_PLAYER_CHAR: () => 7, IS_PLAYER_PLAYING: () => true, IS_CHAR_IN_ANY_CAR: () => true, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => 9,
  GET_CAR_HEALTH: () => 900, GET_CAR_MODEL: () => 445, GET_CAR_SPEED: () => 12.3456, GET_PAD_STATE: (p, b) => (b === 16 ? 200 : 0),
  IS_CAR_IN_AIR_PROPER: () => false, IS_CAR_IN_WATER: () => false, GET_PLAYER_IN_CAR_CAMERA_MODE: () => 0,
  GET_ACTIVE_CAMERA_COORDINATES: () => ({ x: 0, y: 0, z: 0 }), GET_ACTIVE_CAMERA_POINT_AT: () => ({ x: 0, y: 1, z: 0 }),
  GET_CAR_COORDINATES: () => ({ x: 3, y: 4, z: 0 }), GET_RANDOM_CAR_IN_SPHERE_NO_SAVE: () => -1,
  GET_CAR_HEADING: () => 90, GET_CAR_SPEED_VECTOR: () => ({ x: -8, y: 6, z: 0 }),      // drives west, slides north
};
let calls = 0;
const native = (n, ...a) => { calls++; if (!game[n]) throw new Error("unknown command"); return game[n](...a); };
const ctx = { MODLAB_TEST: true, native, log: (s) => logs.push(s), console, Math };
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
assert.deepStrictEqual(values, { 0: 1, 1: 445, 2: 12346, 3: 200, 4: 0, 5: 900, 6: 500, 7: 600, 8: 1, 9: 0, 10: 9, 11: 7407 });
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
assert(values[KEY.IN_CAR] === 0 && commits === 6);
// traffic: cars nearby with a sound of their own get a slot and keep it; parked, far, wrecked and other cars do not
const ctx2 = { ...ctx };
ctx2.globalThis = ctx2;
vm.runInNewContext(src, ctx2);
const { SLOT, OTHERS, seen, frame: frame2 } = ctx2.MODLAB_ENGINE, cars = new Map();
// The other three are well past the sixth: a car with a slot counts as 20% closer, so one just behind it could keep a slot
// it got before the sixth was found.
for (let i = 0; i < 9; i++) cars.set(100 + i, { model: 445, x: 5 + i * 4 + (i > 5 ? 8 : 0), driver: 1 });
cars.set(200, { model: 445, x: 3, driver: -1 });
cars.set(201, { model: 400, x: 3, driver: 1 });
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
for (let i = 0; i < 2000; i++) frame2(dll);
assert.deepStrictEqual(slots().sort(), [100, 101, 102, 103, 104, 105]);
const before = slots();
cars.get(106).x = 24;                       // a little closer than the farthest one: no reason to swap
frame2(dll);
assert.deepStrictEqual(slots(), before);
cars.delete(102);                           // gone: its slot goes to the next car, the others keep theirs
frame2(dll);
assert.deepStrictEqual(slots(), before.map((c) => (c === 102 ? 106 : c)));
own.length = 0;                             // switched off with the key
for (let i = 0; i < 130; i++) frame2(dll);
assert(seen.size === 0 && slots().every((c) => c === 0));
// the keys of the script and the DLL are the same
const cpp = fs.readFileSync(path.join(__dirname, "../modlab_gta_engine.cpp"), "utf8");
const order = cpp.match(/enum Key \{ (.*?), KEYS \}/)[1].split(", ");
assert.deepStrictEqual(order.map((n) => KEY[n]), order.map((_, i) => i));
console.log("OK   engine script: values per frame, missing commands, leaving the car, traffic, same keys as the DLL");
