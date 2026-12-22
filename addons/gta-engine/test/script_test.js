// Test of the CLEO script with a fake game: node test/script_test.js
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-engine.js"), "utf8");
const logs = [], values = {}, game = {
  GET_PLAYER_CHAR: () => 7, IS_PLAYER_PLAYING: () => true, IS_CHAR_IN_ANY_CAR: () => true, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => 9,
  GET_CAR_HEALTH: () => 900, GET_CAR_MODEL: () => 445, GET_CAR_SPEED: () => 12.3456, GET_PAD_STATE: (p, b) => (b === 16 ? 200 : 0),
  IS_CAR_IN_AIR_PROPER: () => false, IS_CAR_IN_WATER: () => false, GET_PLAYER_IN_CAR_CAMERA_MODE: () => 0,
  GET_ACTIVE_CAMERA_COORDINATES: () => ({ x: 0, y: 0, z: 0 }), GET_ACTIVE_CAMERA_POINT_AT: () => ({ x: 0, y: 1, z: 0 }),
  GET_CAR_COORDINATES: () => ({ x: 3, y: 4, z: 0 }),
};
let calls = 0;
const native = (n, ...a) => { calls++; if (!game[n]) throw new Error("unknown command"); return game[n](...a); };
const ctx = { MODLAB_TEST: true, native, log: (s) => logs.push(s), console, Math };
ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const { KEY, frame } = ctx.MODLAB_ENGINE;
let commits = 0;
const dll = { set: (k, v) => { assert(Number.isInteger(v)); values[k] = v; }, commit: () => ++commits };
frame(dll);
assert.deepStrictEqual(values, { 0: 1, 1: 445, 2: 12346, 3: 200, 4: 0, 5: 900, 6: 500, 7: 600, 8: 1, 9: 0 });
// a command that does not exist is reported once, the rest keeps working
delete game.GET_PLAYER_IN_CAR_CAMERA_MODE; delete game.GET_ACTIVE_CAMERA_COORDINATES;
frame(dll); frame(dll);
assert(values[KEY.INTERIOR] === 0 && values[KEY.DISTANCE] === 600 && values[KEY.PAN] === 0 && logs.length === 2, logs.join());
game.IS_CAR_IN_WATER = () => true;
frame(dll);
assert(values[KEY.IN_CAR] === 0);
game.IS_CHAR_IN_ANY_CAR = () => false;
values[KEY.IN_CAR] = 1; frame(dll);
assert(values[KEY.IN_CAR] === 0 && commits === 5);
// the keys of the script and the DLL are the same
const cpp = fs.readFileSync(path.join(__dirname, "../modlab_gta_engine.cpp"), "utf8");
const order = cpp.match(/enum Key \{ (.*?), KEYS \}/)[1].split(", ");
assert.deepStrictEqual(order.map((n) => KEY[n]), order.map((_, i) => i));
console.log("OK   engine script: values per frame, missing commands, leaving the car, same keys as the DLL");
