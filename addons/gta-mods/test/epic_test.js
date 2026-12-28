// The scripts in the build of the Epic Games Store, with a fake image: node test/epic_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
const read = (n) => fs.readFileSync(`${__dirname}/../../${n}.js`, "utf8"), load = (n) => { (0, eval)("{" + read(`gta-mods/cleo/modlab-gta-${n}`).replace(/^import PLACES .*$/m, "const PLACES = null;") + "}"); return globalThis.MODLAB; };

function image(stamp) {
  const m = new Map(), get = (a) => m.get(a) || 0, put = (a, v, n) => { for (let i = 0; i < n; i++) m.set(a + i, (v >>> (8 * i)) & 255); };
  put(0x3c, 0x100, 4); put(0x108, stamp, 4); put(0x150, 0x5ca4400, 4);
  const only = (image) => assert(image, "an address outside the image");
  return {
    m, put,
    mem: {
      ReadU8: (a, p, i) => { only(i); return get(a); }, ReadU16: (a, p, i) => { only(i); return get(a) | get(a + 1) << 8; },
      ReadI32: (a, p, i) => { only(i); return get(a) | get(a + 1) << 8 | get(a + 2) << 16 | get(a + 3) << 24; },
      WriteU8: (a, v, p, i) => { only(i); put(a, v, 1); }, WriteU16: (a, v, p, i) => { only(i); put(a, v, 2); }, WriteI32: (a, v, p, i) => { only(i); put(a, v, 4); },
    },
  };
}
const EPIC = 0x66fc8849;

let M = load("police"), g = image(EPIC);
const CODE = -0x720;        // all code of the police lies this much lower
for (const p of M.PATCHES) M.bytesOf(p[0] === M.SPEED[0] ? M.SPEED[1] : p[1]).forEach((b, i) => g.m.set(p[0] + CODE + i, b));
g.put(0x5685130, 1, 4); g.put(0x5685130 + 0x22, 100, 2);
const before = new Map(g.m), police = M.makeTuning(M.placed(g.mem));
assert.equal(police.state(), "original"); police.set(M.TOUGH); assert.equal(police.state(), "ours"); assert.equal(g.m.get(0x5685152), 130);
assert.deepEqual([0, 1, 2, 3].map((i) => g.m.get(0x1053232 + i)), M.SPEED[3]);
police.set(M.OFF); for (const [a, v] of before) assert.equal(g.m.get(a), v, a.toString(16));
assert([...g.m.keys()].every((a) => before.has(a) || g.m.get(a) === 0)); console.log("OK   police: on, and everything back");
g.m.set(0x1053232, 1); assert.equal(police.state(), null); console.log("OK   police: other code is left alone");
assert.throws(() => M.placed(g.mem).ReadU8(0x53eb800, false, true), /no place/); console.log("OK   an address without a place in this build is never used");
g = image(0x66fc70b2); assert.equal(M.placed(g.mem), g.mem); console.log("OK   the other build is read as before");

M = load("build"); g = image(EPIC); g.put(0x1159252, 0x850f, 2); g.put(0x11f2ab3, 0x840f, 2); g.put(0x521af80, 0x40, 4); g.put(0x51beae0 + 0x40, 1, 4);
let world = M.makeWorld(M.placed(g.mem));
assert(world.known() && world.inMission() && world.blows(false) && world.digits(false)); assert.equal(g.m.get(0x1159252), 0x90); assert.equal(g.m.get(0x11f2ab3), 0x90);
console.log("OK   build mode");

M = load("fight"); g = image(EPIC); g.put(0x135f98c, 0x94, 1); g.put(0x135ffbd, 0x0b, 1);
assert(M.makeWorld(M.placed(g.mem)).known()); g.put(0x135ffbd, 0x0a, 1); assert(!M.makeWorld(M.placed(g.mem)).known()); console.log("OK   fighting styles");

g = image(EPIC); [[-1, -1, 0, 20], [20, 28, 90, 100]].forEach((row, r) => row.forEach((v, i) => g.put(0x42fda70 + (62 + r) * 16 + i * 4, v, 4)));
new Function("Memory", "log", read("gta-effects/cleo/modlab-gta-bumps"))(g.mem, () => {}); assert.equal(g.m.get(0x42fda70 + 62 * 16 + 12), 2); console.log("OK   silent bumps");

// the police scripts: people and cars are found through their lists, and those lie outside the image
const POOL = 0x1f000001000, inside = (g) => {
  const far = (n) => (a, p, i) => (i ? g.mem[n](a, p, i) : g.far(a, n)); return { ...g.mem, ReadU8: far("ReadU8"), ReadU16: far("ReadU16"), ReadI32: far("ReadI32"), ReadFloat: far("ReadFloat") };
};
const list = { [POOL]: 0x2000, [POOL + 4]: 0x1f0, [POOL + 8]: 0x3000, [POOL + 12]: 0x1f0, [POOL + 16]: 140 };            // where they are, which are taken, how many
for (const [n, put] of [["wanted", [0x53eb740 + 8, 0x572b5c8]], ["cameras", [0x53eb740 + 8, 0x572b5c8]], ["officer", []], ["business", []], ["prison", [0x56b0a50]], ["hunters", [0x572b5c8]], ["phone", [0x572b5c8]]]) {
  M = load(n); g = image(EPIC); g.put(0x521af80, 0x40, 4); g.put(0x51beae0 + 0x40, 1, 4); for (const a of put) { g.put(a, 0x1000, 4); g.put(a + 4, 0x1f0, 4); }
  g.far = (a) => list[a] ?? (a >= 0x1f000003000 ? (a === 0x1f000003007 ? 1 : 0x80) : 0);
  world = M.makeWorld(M.placed(inside(g))); assert(world.known() && world.inMission(), n); g.put(0x521af80, 0, 4); assert(!world.inMission(), n);
  if (world.people) { assert.deepEqual(world.people(), [7 * 256 + 1], n); assert.equal(world.points(), 0x2000, n); }
  if (world.around) { const at = 0x1f000002000 + 7 * 0xb10 + 0x18; Object.assign(list, { [at]: 0x5000, [at + 4]: 0x1f0, [0x1f000005030]: 5, [0x1f000005034]: 0 }); assert.deepEqual([world.around({ x: 0, y: 0 }, 9), world.around({ x: 0, y: 0 }, 4)], [[7 * 256 + 1], []]); }
  if (world.helis) assert.deepEqual(world.helis(), []);
  if (world.room) { assert.equal(world.room()[0], 83); assert.equal(world.table(), false); }
  if (world.idle) { assert(!world.idle()); list[POOL] = 0x5568; assert(world.idle()); list[POOL] = 0x2000; world.camera(1, 2, 3); assert(g.m.get(0x53e2b1a) === 0x80 && g.m.get(0x53e2b1b) === 0x3f && !g.m.has(0x53e2ad8)); }
  if (world.clock) { g.put(0x523a518, 12345, 4); g.put(0x572b475, 1, 1); g.put(0x51bd0d9, 1, 1); assert(world.clock() === 12345 && world.riot() && world.allGreen()); }
  g.put(0x108, 1, 4); assert(!M.makeWorld(M.placed(inside(g))).known(), n);
}
console.log("OK   difficulty, cameras, prison, officer, hunters, business and phone");
