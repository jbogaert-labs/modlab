// The fighting styles with a fake player: node test/fight_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
(0, eval)(fs.readFileSync(__dirname + "/../cleo/modlab-gta-fight.js", "utf8"));
const { makeWorld, makeFight, keep, kept, STYLES } = globalThis.MODLAB;
const BASE = 0x140000000, PED = 0x20000000, TASKS = 0x30000000, ATTACK = 0x40000000, STYLE = PED + 0xa2d, MOVES = PED + 0xa2e;

function game() {
  const m = new Map(), get = (a) => m.get(a) || 0, at = (a, rel) => (rel ? a + BASE : a);
  const put = (a, v) => { for (let i = 0; i < 4; i++) m.set(a + i, (v >>> (8 * i)) & 255); }, int = (a) => get(a) | get(a + 1) << 8 | get(a + 2) << 16 | get(a + 3) << 24;
  const mem = { ReadU8: (a, v, r) => get(at(a, r)), WriteU8: (a, x, v, r) => m.set(at(a, r), x), ReadI32: (a, v, r) => int(at(a, r)), WriteI32: (a, x, v, r) => put(at(a, r), x) };
  put(BASE + 0x3c, 0x100); put(BASE + 0x108, 0x66fc70b2); put(BASE + 0x150, 0x5ca4400);
  m.set(BASE + 0x136005c, 0x94); m.set(BASE + 0x136068d, 0x0b); put(BASE + 0x531b458, 0x3fccccce); m.set(BASE + 0x531b48f, 200);
  put(BASE + 0x53eb720, PED); put(PED + 0x5e8, TASKS); put(TASKS + 0x30, ATTACK); put(ATTACK, 0x4431d950 | 0); m.set(STYLE, 4); m.set(MOVES, 15);
  const g = { get, said: [], asked: [], is: { IS_PLAYER_PLAYING: true, GET_PLAYER_CHAR: 1, GET_CHAR_MODEL: 0, GET_CURRENT_CHAR_WEAPON: 0, IS_CHAR_IN_ANY_CAR: false, GET_AREA_VISIBLE: 0, HAS_ANIMATION_LOADED: true, IS_PLAYER_CONTROL_ON: true, IS_PLAYER_TARGETTING_ANYTHING: true } };
  g.world = makeWorld(mem);
  g.fight = makeFight((n, ...a) => { if (/ANIMATION$/.test(n)) g.asked.push(n + " " + a); return g.is[n]; }, g.world, (s) => g.said.push(s), () => {});
  g.blow = (n) => { put(ATTACK + 0x28, n < 0 ? 0 : 0x50000000); m.set(ATTACK + 0x38, 4); m.set(ATTACK + 0x39, Math.max(n, 0)); g.fight.check(); return get(STYLE); };
  g.learn = (s) => m.set(STYLE, s);
  g.untouched = () => get(BASE + 0x136005c) === 0x94 && get(BASE + 0x136068d) === 0x0b && int(BASE + 0x531b458) === 0x3fccccce && get(BASE + 0x531b48f) === 200;
  return g;
}

for (const s of [4, 5, 6, 7, 15, 16]) assert.equal(kept(15 | keep(s)), s);
assert.equal(kept(15), undefined);
console.log("OK   the own style survives in the save");

let g = game();
assert(g.world.known()); assert.equal(g.fight.check(), false); assert(g.untouched()); assert.equal(g.get(STYLE), 4);
console.log("OK   nothing chosen: nothing changed");
g.fight.next(5);
assert.equal(g.said.at(-1), "Fighting style: MMA"); assert(g.fight.check()); assert(!g.untouched()); assert.equal(kept(g.get(MOVES)), 4);
const combo = [g.blow(-1), g.blow(0), g.blow(1), g.blow(2), g.blow(-1)];
assert.deepEqual(combo, [5, 7, 7, 7, 7]); assert.deepEqual([g.blow(0), g.blow(1)], [5, 6]);
console.log("OK   MMA: two combos that take turns");
g.is.GET_AREA_VISIBLE = 3; assert.equal(g.fight.check(), false); assert(g.untouched()); assert.equal(g.get(STYLE), 4); assert.equal(g.get(MOVES), 15);
console.log("OK   inside, where a game is saved, everything is as it was");
g.is.GET_AREA_VISIBLE = 0; assert(g.fight.check()); g.is.GET_CURRENT_CHAR_WEAPON = 22; assert.equal(g.fight.check(), false); assert.equal(g.get(STYLE), 4);
g.is.GET_CURRENT_CHAR_WEAPON = 0; assert(g.fight.check()); g.fight.off(); assert(g.untouched()); assert.equal(g.get(STYLE), 4); assert.equal(g.get(MOVES), 15);
console.log("OK   with a weapon and after stopping everything is as it was");

g = game();
for (const s of STYLES.slice(1)) { g.fight.next(); assert.equal(g.said.at(-1), "Fighting style: " + s.name); }
g.fight.next(); assert.equal(g.said.at(-1), "Fighting style: Own style"); assert.equal(g.fight.check(), false); assert(g.untouched());
console.log("OK   K goes round");
g.fight.next(1); g.fight.check(); g.is.IS_PLAYER_PLAYING = false; assert.equal(g.fight.check(), false); assert(g.untouched()); g.is.IS_PLAYER_PLAYING = true;
g.fight.next(0); g.fight.check(); g.learn(6); g.fight.check(); assert.equal(g.fight.state(), 0); assert.equal(g.get(STYLE), 6);
console.log("OK   death, and a style learned in a gym becomes the own style");
g = game(); g.fight.hint(); g.fight.hint(); assert.equal(g.said.length, 1);
g.is.GET_CURRENT_CHAR_WEAPON = 22; g.fight.next(); assert.equal(g.said.length, 1); g.fight.next(2); assert.equal(g.said.at(-1), "Put your weapon away first");
console.log("OK   hints");
