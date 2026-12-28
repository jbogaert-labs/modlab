// The handling script against a made-up copy of the game's memory. Run: node handling_test.js
const fs = require("fs"), assert = require("assert"), path = require("path");
globalThis.MODLAB_TEST = true; globalThis.log = () => {};
(0, eval)(fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-handling.js"), "utf8"));
const { MODES, BUILDS, ROW, makeHandling } = globalThis.MODLAB;

for (const [key, { TABLE, STEER, PLAYERS, CAR_VTABLE }] of Object.entries(BUILDS)) {
const STAMP = Number(key);
console.log("build " + STAMP.toString(16));

const IMAGE = 0x5ca4400, view = new DataView(new ArrayBuffer(IMAGE)), BASE = 0x140000000, CAR = 0x1000000, PED = 0x1100000;
const at = (p, ib) => (ib ? p : p >= BASE ? p - BASE : p);
const mem = {
  ReadU8: (p, _, ib) => view.getUint8(at(p, ib)), ReadI32: (p, _, ib) => view.getInt32(at(p, ib), true), ReadU32: (p, _, ib) => view.getUint32(at(p, ib), true),
  ReadFloat: (p, _, ib) => view.getFloat32(at(p, ib), true), WriteFloat: (p, v, _, ib) => view.setFloat32(at(p, ib), v, true), WriteI32: (p, v, _, ib) => view.setInt32(at(p, ib), v, true),
};
const TURN = 0x0c, GRIP = 0x28, BRAKE = 0x94, LOCK = 0xa0, SLIDE = 0xa4, BALANCE = 0xa8, SPRING = 0xac, DAMPING = 0xb0;
const START = { [TURN]: 3000, [GRIP]: .7, [BRAKE]: 8, [LOCK]: 30, [SLIDE]: .8, [BALANCE]: .5, [SPRING]: 1, [DAMPING]: .1 };
function table(change = {}) {
  for (let i = 0; i < 162; i++) {
    view.setInt32(TABLE + i * ROW, i, true); view.setFloat32(TABLE + i * ROW + 4, 1500, true);
    for (const [f, v] of Object.entries({ ...START, ...change })) view.setFloat32(TABLE + i * ROW + Number(f), v, true);
  }
}
const field = (i, f) => view.getFloat32(TABLE + i * ROW + f, true), near = (a, b) => Math.abs(a - b) < 1e-3 * Math.abs(b);
const code = () => STEER.map(([p]) => view.getInt32(p + 4, true));

view.setInt32(0x3c, 0x100, true); view.setUint32(0x108, STAMP, true); view.setUint32(0x150, IMAGE, true);
for (const [p, to] of STEER) { view.setUint8(p, 0xf3); view.setInt32(p + 4, to - p - 8, true); }
const kept = new Int32Array(2048), store = (k, bits, set) => (set ? (kept[k] = bits) : kept[k]);

let game = makeHandling(mem, store);
assert(!game.loaded()); table(); assert(game.known() && game.loaded());
view.setUint32(0x108, 1, true); assert(!game.known()); view.setUint32(0x108, STAMP, true);
view.setUint8(STEER[0][0], 0x90); assert(!game.known()); view.setUint8(STEER[0][0], 0xf3);
console.log("OK   another version of the game or changed code is refused");

const before = code();
view.setInt32(TABLE + 7 * ROW + 0xcc, 0x01000000, true);                // a motorcycle
assert.strictEqual(game.begin(), 161);
game.set(3); assert(near(field(9, GRIP), .7 * MODES[3].grip) && near(field(9, TURN), 3000 * MODES[3].turn) && near(field(9, LOCK), 27));
assert(near(field(7, GRIP), .7) && code().every((v, i) => v !== before[i]));
game.set(0); assert(near(field(9, GRIP), .7) && near(field(9, TURN), 3000)); assert.deepStrictEqual(code(), before);
console.log("OK   settings change cars only, and 'as installed' brings everything back");

game.set(2); const heavy = field(9, GRIP);
game = makeHandling(mem, store); assert(game.known() && game.kept() === 2); game.begin(); game.set(2);
assert(near(field(9, GRIP), heavy)); game.set(0); assert(near(field(9, GRIP), .7));
console.log("OK   a script that starts again does not count its own numbers twice");

game.set(1); table(); assert.strictEqual(game.keep(), 161); assert(!near(field(9, BRAKE), 8)); game.set(0);
console.log("OK   the game filled its table again: the setting stays");

const pointer = (p, v) => { view.setUint32(p, v % 2 ** 32, true); view.setUint32(p + 4, Math.floor(v / 2 ** 32), true); };
assert.deepStrictEqual(game.numbers(), [0, 0, 0]);
pointer(PLAYERS, BASE + PED); view.setUint32(PED + 0x634, 0x100, true); pointer(PED + 0x7c8, BASE + CAR);
pointer(CAR, BASE + CAR_VTABLE); pointer(CAR + 0x5b0, BASE + TABLE + 9 * ROW); view.setFloat32(CAR + 0xc8, 3000, true);
game.set(3); assert.deepStrictEqual(game.numbers(), [7000, 300000, 10000]);
assert(game.ownCar() && near(view.getFloat32(CAR + 0xc8, true), 4200) && !game.ownCar());
console.log("OK   the own model gets the numbers without a setting, the player's car its turning resistance");
}
console.log("all passed");
