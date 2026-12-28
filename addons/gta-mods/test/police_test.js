// Tougher police and the clean screen with a fake game: node test/police_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
const load = (n) => { (0, eval)("{" + fs.readFileSync(`${__dirname}/../cleo/modlab-gta-${n}.js`, "utf8") + "}"); return globalThis.MODLAB; };
const police = load("police"), BASE = 0x140000000, DATA = 0x1f000001000;

// Who the game sends: 4 stars or mark 8 = SWAT, 5 or mark 16 = FBI, 6 = army.
function units() {
  const m = new Map([[DATA + 0x2c, 0], [DATA + 0x1e, 0x41]]), read = (a) => (a === 0x53eb728 ? 0x1000 : a === 0x53eb72c ? 0x1f0 : m.get(a) || 0);
  const forces = police.makeForces({ ReadI32: read, ReadU8: read, WriteU8: (a, v) => m.set(a, v), WriteI32: (a, v) => m.set(a, v) });
  return (stars, second, on = true) => {
    m.set(DATA + 0x2c, stars); forces.set(stars, second, on);
    const marks = m.get(DATA + 0x1e); assert.equal(marks & 0x41, 0x41, "another mark was touched");
    return stars === 4 || marks & 8 ? "SWAT" : stars === 5 || marks & 16 ? "FBI" : stars === 6 ? "army" : "police";
  };
}
let who = units();
assert.equal([1, 2, 3, 4, 5, 5, 6, 6].map((s, i) => who(s, i % 2 ? 30 : 5)).join(), "police,police,police,SWAT,SWAT,FBI,FBI,army");
who = units(); who(5, 5); assert.equal(who(3, 6), "police"); assert.equal(who(3, 5, false), "police");
console.log("OK   units at every number of stars");

const seventh = police.makeSeventh(); let on = null;
for (let s = 0; s < 120; s++) if (seventh(6, s).on && on === null) on = s;
assert(on >= 20 && on <= 40, "seventh star after " + on); assert.equal(police.makeSeventh()(5, 100).on, false);
console.log("OK   seventh star after", on, "seconds of six");

// Another version of the game: nothing may be written.
const wrote = [], other = police.makeTuning({ ReadI32: () => 0, ReadU8: () => 0, ReadU16: () => 0, ReadFloat: () => 0, WriteU8: () => wrote.push(1), WriteI32: () => wrote.push(1), WriteFloat: () => wrote.push(1) });
assert(!other.state()); assert.equal(wrote.length, 0);
console.log("OK   unknown game version: nothing written");

const calls = [], screen = load("hud").makeScreen((n, v) => calls.push(n + " " + v), () => {});
screen.keep(); assert.equal(calls.length, 0); screen.toggle(); screen.keep(); assert(calls.length === 4 && calls.every((c) => c.endsWith("false")));
calls.length = 0; screen.toggle(); screen.keep(); assert.deepEqual(calls, ["DISPLAY_HUD true", "DISPLAY_RADAR true"]);
console.log("OK   clean screen");
