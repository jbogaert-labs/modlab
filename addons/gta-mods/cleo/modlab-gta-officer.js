// ModLab corrupt officer (San Andreas DE): pay him every "month" (two days in the game) and the fines of the cameras disappear, the wheel clamp too.
// Every month he can ask for more, and the greedier he gets, the bigger the chance that he sells the player: three stars and all the fines he had
// hidden back at once. F2 > Police. Off: fines work as before. He works for modlab-gta-cameras; without that script nothing happens.
//
// Nothing is created in the world and nothing is written into the game or a save; what was agreed is in the menu's keep file.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80]];
function placed(mem) {            // the memory of the game with the addresses of this file, whichever build runs
  if (mem.ReadI32(mem.ReadI32(0x3c, false, true) + 8, false, true) !== EPIC_STAMP) return mem;
  const to = (a) => {
    const b = a < 0x1000 ? [0, 0, 0] : EPIC.find((q) => a >= q[0] && a < q[0] + q[1]);
    if (!b) throw new Error("no place for " + a.toString(16) + " in this build");
    return a - b[0] + b[2];
  };
  const out = { epic: true };
  for (const n of ["ReadU8", "ReadU16", "ReadI32"]) out[n] = (a, protect, image) => mem[n](image ? to(a) : a, protect, image);
  for (const n of ["WriteU8", "WriteU16", "WriteI32"]) out[n] = (a, v, protect, image) => mem[n](image ? to(a) : a, v, protect, image);
  return out;
}
const SCRIPT_SPACE = 0x51beae0, MISSION_FLAG = 0x521c91c;
const cityAt = (p) => (p.x < -1000 ? 1 : p.y > 600 ? 2 : 0), CITIES = ["Los Santos", "San Fierro", "Las Venturas"];

function makeWorld(mem) {                                   // only reads
  const i32 = (at) => mem.ReadI32(at, false, true);
  return {
    known: () => { const pe = i32(0x3c); return [TIME_STAMP, EPIC_STAMP].includes(i32(pe + 8)) && i32(pe + 0x50) === IMAGE_SIZE; },
    inMission: () => { const o = i32(MISSION_FLAG); return o > 0 && o < MISSION_FLAG - SCRIPT_SPACE && i32(SCRIPT_SPACE + o) === 1; },
  };
}

function functions(name, wanted) {
  const dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib), found = wanted.map((n) => get(n));
      if (found.every((a) => a)) return found.map((a) => Memory.Fn.X64I32(a));
    } catch (e) { /* the next path */ }
  }
  return null;
}
const library = () => functions("modlab_gta_menu.addon64", ["modlab_order", "modlab_tell", "modlab_post", "modlab_load", "modlab_save", "modlab_mark", "modlab_ticket", "modlab_menu_open"]);

const CHANNEL = 26, FINES = 23;                             // of the menu; slots 0 choice (2 = off), 1 state, 2 seconds left, 3 price, 4 greed, 5 hidden fines, 6 betrays at this many seconds left, 7 fines seen
const STATE = { none: 0, offer: 1, deal: 2, due: 3, away: 4 };
const DAY = 24 * 60, MONTH = 2 * DAY, PAY_IN = 12 * 60, AWAY = 2 * DAY, OFFER_AFTER = 2;       // seconds; fines before he makes himself known
const PRICE = { base: 1000, part: 0.01, most: 25000, more: [1.1, 1.5] };
const BETRAY = [0, 0, 0.1, 0.2, 0.35, 0.5], ANGRY = 0.15, STARS = 3, HIDDEN_MOST = 20000, ERASE = 4;   // chance per step of greed; extra when he is not paid; stars; most that comes back; seconds after the flash
const TICKET = { poor: 6, offer: 17, deal: 18, fixed: 19, due: 20, greedy: 21, betrayed: 22, over: 23 };

function makeDeal(hooks, random = Math.random) {
  const { ticket = () => {}, note = () => {}, keep = () => {} } = hooks;
  const d = { state: 0, left: 0, price: 0, greed: 0, hidden: 0, betray: 0, seen: 0 };
  let known = null, sent = [null, null, null], saved = 0;
  const store = () => { saved = 0; keep(d); }, round = (v) => Math.max(100, Math.round(v / 100) * 100);
  const chance = () => BETRAY[Math.min(d.greed, BETRAY.length - 1)];

  function end(why) { d.state = STATE.none; d.left = d.price = d.greed = d.betray = d.hidden = d.seen = 0; store(); note("deal over: " + why); }
  function betray(g) {
    const back = Math.min(HIDDEN_MOST, d.hidden), city = cityAt(g.p);
    d.state = STATE.away; d.left = AWAY; d.price = d.greed = d.betray = d.hidden = d.seen = 0; store();
    if (back) hooks.charge(city, back);
    hooks.stars(STARS); ticket(TICKET.betrayed, city, back, 0, 0); note("betrayed in " + CITIES[city] + ", fines back: " + back);
  }
  // Accept the offer, or pay for the next month. 1 done, 2 not enough money, 3 not now, 6 nothing to pay
  function pay(g) {
    if (d.state !== STATE.offer && d.state !== STATE.due) return 6;
    if (!g.free) return 3;
    if (g.money < d.price) { ticket(TICKET.poor, cityAt(g.p), d.price, 0, 0); return 2; }
    hooks.money(-d.price); const first = d.state === STATE.offer, paid = d.price;
    d.state = STATE.deal; d.left = MONTH; d.betray = random() < chance() ? Math.round(MONTH * (0.15 + 0.7 * random())) : 0;
    store(); ticket(TICKET.deal, cityAt(g.p), paid, Math.round(MONTH / 60), first ? 1 : 0); note((first ? "deal" : "next month") + " for " + paid + ", greed " + d.greed);
    return 1;
  }
  function leave(g) {                                       // the player stops it: he may take that badly
    if (d.state !== STATE.deal && d.state !== STATE.due && d.state !== STATE.offer) return 6;
    if (!g.free) return 3;
    if (d.state !== STATE.offer && random() < chance()) { d.state = STATE.deal; d.left = Math.max(d.left, 120); d.betray = Math.max(1, d.left - 60); store(); ticket(TICKET.over, cityAt(g.p), 0, 1, 0); note("stopped, he is angry"); return 1; }
    ticket(TICKET.over, cityAt(g.p), 0, 0, 0); end("stopped"); return 1;
  }

  // g: free (outside, no mission, in control), p, money, fines [amount per city], steps [per city]
  function tick(t, dt, g) {
    const total = g.fines.map((v, c) => (g.steps[c] === 4 ? 0 : v));
    if (known && d.state === STATE.none) total.forEach((v, c) => { if (v > known[c]) { d.seen++; store(); } });
    known = total;
    if (!g.free) return;                                    // the month only runs while he walks around free
    if (d.state === STATE.none) {
      if (d.seen < OFFER_AFTER) return;
      d.state = STATE.offer; d.price = round(Math.min(PRICE.most, PRICE.base + PRICE.part * g.money)); d.greed = 0; store();
      ticket(TICKET.offer, cityAt(g.p), d.price, 0, 0); note("offer for " + d.price); return;
    }
    if (d.state === STATE.offer) return;
    d.left -= dt; saved += dt; if (saved > 60) store();
    if (d.state === STATE.away) { if (d.left <= 0) end("he can be found again"); return; }
    total.forEach((v, c) => {                               // a new fine: a moment to see it, then it is gone
      if (!v) { sent[c] = null; return; }
      if (sent[c] === null || t < sent[c].t) { sent[c] = { t, told: false }; return; }
      if (t - sent[c].t < ERASE) return;
      sent[c].t = t; hooks.erase(c);
      if (!sent[c].told) { sent[c].told = true; d.hidden = Math.min(999999, d.hidden + v); store(); ticket(TICKET.fixed, c, v, 0, 0); note("fine of " + v + " in " + CITIES[c] + " disappears"); }
    });
    if (d.state === STATE.deal) {
      if (d.betray && d.left <= d.betray) { if (!g.stars) betray(g); return; }
      if (d.left > 0) return;
      d.state = STATE.due; d.left = PAY_IN;
      const [a, b] = PRICE.more, more = random() < 0.75 ? a + (b - a) * random() : 1, was = d.price;
      d.price = round(Math.min(PRICE.most * 3, d.price * more)); if (d.price > was) d.greed++;
      store(); ticket(d.price > was ? TICKET.greedy : TICKET.due, cityAt(g.p), d.price, PAY_IN / 60, chance() >= 0.2 ? 1 : 0); note("month over, wants " + d.price + ", greed " + d.greed);
      return;
    }
    if (d.left > 0) return;                                 // not paid in time
    if (random() < chance() + ANGRY) { if (!g.stars) betray(g); else d.left = 1; return; }
    ticket(TICKET.over, cityAt(g.p), 0, 0, 0); end("not paid");
  }
  return { d, tick, pay, leave };
}

function main() {
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab corrupt officer: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  const menu = library();
  if (!menu) return note("no menu found, nothing done");
  const [order, tell, post, load, save, mark, ticket] = menu;
  const keep = (d) => [d.state, Math.ceil(d.left), d.price, d.greed, d.hidden, d.betray, d.seen].forEach((v, i) => save(CHANNEL, i + 1, v));
  const deal = makeDeal({
    ticket, note, keep, erase: (c) => post(FINES, 6 + c), charge: (c, v) => post(FINES, 100 + c + 10 * v), money: (v) => native("ADD_SCORE", 0, v),
    stars: (n) => native("ALTER_WANTED_LEVEL_NO_DROP", 0, n),
  }), d = deal.d;
  ["state", "left", "price", "greed", "hidden", "betray", "seen"].forEach((k, i) => { d[k] = Math.max(0, load(CHANNEL, i + 1)); });
  if (d.state > 4) d.state = 0;
  let on = load(CHANNEL, 0) !== 2, last = null, errors = 0;
  order(CHANNEL);
  note("ready, " + (on ? "on" : "off") + ", state " + d.state);
  while (true) {
    wait(250);
    try {
      const t = native("GET_GAME_TIMER") / 1000, dt = last === null || t < last || t - last > 5 ? 0 : t - last, playing = !!native("IS_PLAYER_PLAYING", 0); last = t;
      const g = { free: false, p: { x: 0, y: 0, z: 0 }, money: 0, stars: 0, fines: [0, 1, 2].map((c) => Math.max(0, load(FINES, 1 + c))), steps: [0, 1, 2].map((c) => load(FINES, 7 + c)) };
      if (playing) {
        g.p = native("GET_CHAR_COORDINATES", native("GET_PLAYER_CHAR", 0)); g.money = native("STORE_SCORE", 0); g.stars = native("STORE_WANTED_LEVEL", 0);
        g.free = !world.inMission() && !!native("IS_PLAYER_CONTROL_ON", 0) && !native("GET_FADING_STATUS") && native("GET_AREA_VISIBLE") === 0;
      }
      const o = order(CHANNEL);
      if (o === 1) { on = !on; save(CHANNEL, 0, on ? 1 : 2); note(on ? "on" : "off"); }
      else if (on && o === 2) deal.pay(g); else if (on && o === 3) deal.leave(g);
      if (on) deal.tick(t, dt, g);
      tell(CHANNEL, +on); mark(CHANNEL, 0, d.state); mark(CHANNEL, 1, d.price); mark(CHANNEL, 2, Math.max(0, Math.ceil(d.left / 60))); mark(CHANNEL, 3, d.greed);
      errors = Math.max(0, errors - 0.01);
    } catch (e) {
      note("error: " + e);
      if (++errors > 5) { tell(CHANNEL, 0); return note("stopped"); }
      wait(1000);
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makeDeal, main, STATE, MONTH, PAY_IN, AWAY, TICKET, BETRAY, HIDDEN_MOST };
else main();
