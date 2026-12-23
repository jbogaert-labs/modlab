// Test of the CLEO script with a fake game: node test/script_test.js
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-dash.js"), "utf8");
const logs = [], game = {
  GET_PLAYER_CHAR: () => 7, IS_PLAYER_PLAYING: () => true, IS_CHAR_IN_ANY_CAR: () => true, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => 9,
  IS_PLAYER_CONTROL_ON: () => true, GET_CAR_MODEL: () => 445, GET_CAR_SPEED: () => 12.3456, IS_CAR_IN_AIR_PROPER: () => false,
  GET_CAR_HEADING: () => 90, GET_CAR_SPEED_VECTOR: () => ({ x: -12, y: 3, z: 0 }),        // heading 90 is west
};
const native = (n, ...a) => { if (!game[n]) throw new Error("unknown command"); return game[n](...a); };
const ctx = { MODLAB_TEST: true, native, log: (s) => logs.push(s), Math };
ctx.globalThis = ctx;
vm.runInNewContext(src, ctx);
const { kind, frame } = ctx.MODLAB_DASH;
let last;
const now = () => { frame({ frame: (...v) => { assert(v.every(Number.isInteger)); last = v; } }); return last; };
assert.deepStrictEqual(now(), [1, 9, 12346, 0]);
game.GET_CAR_SPEED_VECTOR = () => ({ x: 12, y: 0, z: 0 });
game.IS_CAR_IN_AIR_PROPER = () => true;
assert.deepStrictEqual(now(), [1, 9, 12346, 3]);        // backwards, in the air
game.GET_CAR_SPEED_VECTOR = () => ({ x: 4, y: 12, z: 0 });
assert.strictEqual(now()[3], 2);                        // sideways is not backwards
assert.deepStrictEqual([522, 403, 481, 473, 520, 411].map(kind), [2, 3, 0, 0, 0, 1]);
delete game.GET_CAR_HEADING; delete game.IS_PLAYER_CONTROL_ON;
now(); now();
assert.strictEqual(logs.length, 2, logs.join());        // reported once each, the rest works on
assert.strictEqual(last[0], 1);
game.IS_CHAR_IN_ANY_CAR = () => false;
assert.strictEqual(now()[0], -1);
game.IS_CHAR_IN_ANY_CAR = () => true;
const again = { MODLAB_TEST: true, native, log: () => {}, Math };        // a new start knows the command again
again.globalThis = again;
vm.runInNewContext(src, again);
game.IS_PLAYER_CONTROL_ON = () => false;
again.MODLAB_DASH.frame({ frame: (...v) => { last = v; } });
assert.strictEqual(last[0], -1);                        // cutscene
console.log("OK   script: values per frame");
