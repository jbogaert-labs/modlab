// The corrupt officer: offer, months, greed and betrayal: node test/officer_test.js
const assert = require("assert"), fs = require("fs");
globalThis.MODLAB_TEST = 1;
(0, eval)("{" + fs.readFileSync(`${__dirname}/../cleo/modlab-gta-officer.js`, "utf8") + "}");
const M = globalThis.MODLAB, { STATE, TICKET, MONTH } = M;

function life(random) {
  const g = { t: 0, fines: [0, 0, 0], steps: [0, 0, 0], free: true, p: { x: 2000, y: -1000, z: 5 }, money: 100000, stars: 0, cards: [], back: [], betrayed: 0 };
  g.deal = M.makeDeal({
    ticket: (...a) => { assert(a.length === 5 && a.every(Number.isInteger)); g.cards.push(a); }, erase: (c) => { g.fines[c] = 0; }, charge: (c, v) => { g.fines[c] += v; g.back.push(v); },
    keep: (d) => assert(["state", "price", "greed", "hidden", "betray", "seen"].every((k) => Number.isInteger(d[k]) && d[k] >= 0), JSON.stringify(d)), money: (v) => { g.money += v; assert(g.money >= 0); }, stars: (n) => { g.betrayed++; g.stars = n; },
  }, typeof random === "function" ? random : () => random);
  g.d = g.deal.d; g.run = (s) => { for (let i = 0; i < s * 4; i++) { g.t += 0.25; g.deal.tick(g.t, 0.25, g); } }; g.fine = (c, v) => { g.fines[c] += v; g.run(1); }; g.count = (k) => g.cards.filter((c) => c[0] === k).length;
  g.start = () => { g.fine(0, 50); g.fine(0, 50); g.run(1); assert.equal(g.deal.pay(g), 1); }; g.run(1);
  return g;
}

{
  const g = life(0.99); g.fine(1, 200); assert.equal(g.d.state, STATE.none); g.fine(0, 100); g.run(1); assert(g.d.state === STATE.offer && g.d.price === 2000); g.run(600); assert.equal(g.fines[1], 200, "a fine disappeared without a deal");
  g.money = 10; assert.equal(g.deal.pay(g), 2); g.money = 5000; g.free = false; assert.equal(g.deal.pay(g), 3); g.free = true; assert(g.deal.pay(g) === 1 && g.money === 3000); assert(g.deal.pay(g) === 6 && g.money === 3000, "paid twice");
  g.run(3); assert.equal(g.fines[1], 200); g.run(3); assert.deepEqual(g.fines, [0, 0, 0]); assert.equal(g.d.hidden, 300);
  g.steps[1] = 4; g.fine(1, 1000); g.run(20); assert.equal(g.fines[1], 1000, "a car at the station"); g.fines[1] = 0; g.steps[1] = 0;
  g.free = false; const left = g.d.left; g.run(100); assert.equal(g.d.left, left, "the month runs in a mission"); g.free = true; g.run(MONTH); assert(g.d.state === STATE.due && g.deal.pay(g) === 1); console.log("OK   offer, fines that disappear, and the next month");
}
{ const g = life(0.5); g.start(); let last = 0; for (let i = 0; i < 5; i++) { g.run(MONTH + 1); assert(g.d.price > last); last = g.d.price; assert.equal(g.deal.pay(g), 1); } assert(g.count(TICKET.greedy) >= 3); console.log("OK   he gets greedier"); }
{
  let r = 0.5; const g = life(() => r); g.start(); g.d.greed = 4; g.d.hidden = 30000; g.run(MONTH + 1); r = 0.01; assert(g.deal.pay(g) === 1 && g.d.betray > 0);
  g.free = false; g.run(MONTH); g.free = true; g.stars = 2; g.run(MONTH); assert(!g.betrayed, "in a mission or with stars"); g.stars = 0; g.run(1);
  assert(g.betrayed === 1 && g.back[0] === M.HIDDEN_MOST && g.d.state === STATE.away); g.run(M.AWAY + 1); assert.equal(g.d.state, STATE.none); console.log("OK   betrayal: stars and the fines back, once, never in a mission");
}
for (const [r, state, times] of [[0.99, STATE.none, 0], [0.01, STATE.away, 1]]) { const g = life(r); g.start(); g.run(MONTH + 1); g.run(M.PAY_IN + 2); assert(g.d.state === state && g.betrayed === times); }
{ const g = life(0.99); assert.equal(g.deal.leave(g), 6); g.start(); assert(g.deal.leave(g) === 1 && g.d.state === STATE.none && !g.betrayed); console.log("OK   not paid in time, and stopping"); }
