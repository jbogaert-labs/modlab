// ModLab shady business (San Andreas DE): four ways to earn money, each with its own switch in F2 > Money.
//   Labs:      buy a drug lab in Los Santos, San Fierro or Las Venturas, or the weed farm at Leafy Hollow. Bring supplies, let it run, sell to three buyers.
//   Heists:    pay a planner, pick up explosives, blow armoured trucks open, lose the police and bring the money back.
//   Smuggling: buy packs from a dealer where they are cheap today and sell them in another city.
//   Race:      through the three cities against the clock.
// Everything starts on a ring on the ground: stand on it and it says what it offers, stay four seconds and it is done, step off and on for the next offer.
// F2 shows the places on the map.
//
// Nothing works in a mission, in a film or inside a building; a mission calls off what runs, and the boxes and the stake come back. Nothing is written into
// the memory of the game or into a save: what the player owns is in the menu's keep file, so an older save keeps the labs. The money is money of the game.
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
  return { epic: true, ReadI32: (a, protect, image) => mem.ReadI32(image ? to(a) : a, protect, image) };
}
const SCRIPT_SPACE = 0x51beae0, MISSION_FLAG = 0x521c91c;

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
const library = () => functions("modlab_gta_menu.addon64", ["modlab_order", "modlab_tell", "modlab_load", "modlab_save", "modlab_mark", "modlab_menu_open"]);

const CHANNEL = 29;                                         // of the menu; the state is a bit for every part that is on
const PARTS = ["labs", "heists", "smuggling", "race"], CITIES = ["Los Santos", "San Fierro", "Las Venturas"];
const ORDER = { stop: 5, show: 10, bring: 100 };            // 1 to 4 switch a part, 10 + n shows place n on the map, 100 + n brings supplies to lab n (the phone)
const MARK = { plans: 4, shown: 7, job: 8 };                // 0-3 the labs: minus the price, or boxes + 100 x supplies
const KEEP = { off: 0, labs: 1, heists: 21, owed: 30, best: 31 };      // slots of the keep file: five for every lab, three for every city

const flat = (p, q) => Math.hypot(p.x - q[0], p.y - q[1]);
const dollars = (n) => "$" + String(n).replace(/\B(?=(\d{3})+$)/g, ",");
const today = () => Math.floor(Date.now() / 1000 / (24 * 60));         // a day of the game is 24 minutes
function luckOf(day, i) {                                   // 0 to 1, the same for the whole day
  let h = Math.imul(day + 1, 0x9e3779b1) ^ Math.imul(i + 7, 0x85ebca6b);
  h ^= h >>> 15; h = Math.imul(h, 0x2c1b3c6d); h ^= h >>> 13;
  return (h >>> 0) / 4294967296;
}

// ------------------------------------------------------------------ what every part uses
const RING = 0.7, RING_SEEN = 40, AWAY = 2.5, HOLD = 4, SIGN_NEAR = 350, NEWS_EVERY = 6;      // metres, seconds

// io: { nat, say, note, load, save, day, chance }
function makeKit(io) {
  const { nat, say } = io, floors = new Map(), news = [], signs = new Map();
  let told = -NEWS_EVERY;
  const me = () => nat("GET_PLAYER_CHAR", 0);
  const kit = {
    ...io, me, job: null,                                   // job: the part that has something running; one at a time
    car: () => (nat("IS_CHAR_IN_ANY_CAR", me()) ? nat("STORE_CAR_CHAR_IS_IN_NO_SAVE", me()) : 0),
    money: () => nat("STORE_SCORE", 0), pay: (n) => nat("ADD_SCORE", 0, n), stars: () => nat("STORE_WANTED_LEVEL", 0),
    wanted(n) { if (kit.stars() < n) nat("ALTER_WANTED_LEVEL_NO_DROP", 0, n); },
    // the ground as the game has it there now; null when it is not loaded, or not where we expect it
    ground(q) { const g = nat("GET_GROUND_Z_FOR_3D_COORD", q[0], q[1], q[2] + 2.5); return g === 0 || Math.abs(g - q[2]) > 3 ? null : g; },
    floor(q) { if (!floors.has(q)) { const g = kit.ground(q); if (g === null) return null; floors.set(q, g); } return floors.get(q); },
    sphere: (q, z, size) => nat("DRAW_SPHERE", q[0], q[1], z - 0.1, size),
    unblip(b) { if (b > 0 && nat("DOES_BLIP_EXIST", b)) nat("REMOVE_BLIP", b); },
    blip: (q) => nat("ADD_BLIP_FOR_COORD", q[0], q[1], q[2]),
    // models are asked for, used and let go; ready(list) is true once they are all there
    models() {
      const asked = [];
      return {
        ready(list) { for (const m of list) if (!asked.includes(m)) { asked.push(m); nat("REQUEST_MODEL", m); } return list.every((m) => nat("HAS_MODEL_LOADED", m)); },
        free() { for (const m of asked.splice(0)) nat("MARK_MODEL_AS_NO_LONGER_NEEDED", m); },
      };
    },
    later: (s) => news.push(s), quiet: () => { news.length = 0; },
    tellNews(t) { if (t < told) told = -NEWS_EVERY; if (news.length && t - told >= NEWS_EVERY) { told = t; say(news.shift()); } },
    // a sign on the map only near the place, so a save made elsewhere gets none
    sign(key, q, icon) {
      const old = signs.get(key), want = q ? q.join() + icon : "";
      if ((old ? old.want : "") === want) return;
      if (old) { kit.unblip(old.blip); signs.delete(key); }
      if (q) signs.set(key, { want, blip: nat("ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD", q[0], q[1], q[2], icon) });
    },
    hide() { for (const s of signs.values()) kit.unblip(s.blip); signs.clear(); },
  };
  return kit;
}

// The rings of a part. offers(n) gives what ring n has now: [{ text, go }]; without go it is only told.
function makeRing(kit, places, offers) {
  let on = -1, since = 0, turn = 0, done = false;
  const offer = () => { const list = offers(on); return list[turn % (list.length || 1)]; };
  return {
    reset() { done = true; },                               // after a film or a job he has to step off first
    step(p, t) {                                            // answers how long the script may sleep
      let near = false;
      for (const q of places) {
        if (flat(p, q) > RING_SEEN || Math.abs(p.z - q[2]) > 15) continue;
        const z = kit.floor(q);
        if (z !== null) { near = true; kit.sphere(q, z, RING); }
      }
      if (on >= 0) {
        if (flat(p, places[on]) > AWAY) { if (!done) turn++; on = -1; done = false; }
        else if (!done && t - since >= HOLD) { const o = offer(); done = true; if (o && o.go) { turn = 0; o.go(); } }
        return near ? 0 : 250;
      }
      const n = near && !kit.car() ? places.findIndex((q) => flat(p, q) < 1 && kit.floor(q) !== null && Math.abs(p.z - kit.floor(q)) < 3) : -1;
      if (n >= 0) { on = n; since = t; const o = offer(); done = !o || !o.go; if (o) kit.say(o.text); }
      return near ? 0 : 250;
    },
  };
}
// What a ring says when nothing can start there now, else null.
const blocked = (kit) => (kit.stars() > 0 ? [{ text: "Lose the police first" }] : kit.job ? [{ text: "First finish what you are doing. You can call it off in F2, under Money" }] : null);

// ------------------------------------------------------------------ labs
// ring: where he stands; yard: where the van stands or has to come, with its heading; fetch: vans with supplies; drops: buyers
const LABS = [
  { name: "Los Santos", city: 0, price: 2500, supplies: 2000, box: 500, guards: 1000, gang: [102, 103, 104], ring: [2489.9, -1957.6, 12.5], yard: [2482.8, -1953.5, 12.5, 180],
    fetch: [[2456.2, -2521.7, 12.8, 270], [2164.7, -2306.1, 12.5, 0], [2120.5, -2075.8, 12.5, 135]],
    drops: [[2390.8, -1510.2, 23.3], [2229.6, -1342, 23.1], [2114.1, -1783.1, 12.5], [2791.4, -1451.9, 19.3], [2008.3, -1275.2, 22.8], [1661.7, -1883.8, 12.7], [2808.7, -1952.5, 11.9]] },
  { name: "San Fierro", city: 1, price: 15000, supplies: 4000, box: 900, guards: 3000, gang: [173, 174, 175], ring: [-1814, 109, 14], yard: [-1824.5, 107.1, 14, 18],
    fetch: [[-1979.1, 483.3, 28, 359], [-2766.6, -293.5, 6, 102], [-2138.8, 1220.3, 46.3, 91]],
    drops: [[-2723.1, 988.8, 53.4], [-2433.3, 1036.4, 49.3], [-2405.4, 985.1, 44.3], [-2730.4, 69.6, 3.3], [-2660.6, -290.1, 6.4], [-2158.5, -214.4, 34.3], [-1985.3, 951.9, 44.4]] },
  { name: "Las Venturas", city: 2, price: 40000, supplies: 7000, box: 1500, guards: 6000, gang: [124, 125, 126], ring: [1081, 2300.4, 9.8], yard: [1077.4, 2293.1, 9.6, 90],
    fetch: [[1042.9, 1214.3, 9.8, 181], [2867.5, 2599.9, 9.6, 0], [1318.5, 2682.8, 9.8, 270]],
    drops: [[1023.6, 1953.1, 9.6], [1635.1, 2108.5, 10.3], [2078, 775.8, 9.9], [2254, 2064, 9.8], [2442.9, 1286.5, 9.8], [2555.8, 1047.8, 9.6], [2586.5, 1705.9, 9.8], [2816, 1980.1, 10.6]] },
  { name: "Leafy Hollow", farm: true, city: 0, cook: 96, price: 150000, supplies: 15000, box: 4000, guards: 15000, gang: [102, 103, 104], ring: [-1058.8, -1228, 127.6], yard: [-1068.9, -1222.3, 128.2, 269],
    fetch: [[-572.5, -487.9, 24.5, 0], [-576.4, -1078.9, 22.6, 145], [-414.4, -443, 17.4, 206]],
    drops: [[1050.6, -1358, 12.6], [741.9, -1336.2, 12.6], [339.3, -1342.9, 13.6], [1661.7, -1883.8, 12.7], [1132.3, -1675.8, 12.9], [216.7, -1431.3, 12.3], [2114.1, -1783.1, 12.5]] },
];
const FULL = 20, COOK = 48, LEAST = 5, SHIFTS = 3;          // boxes a lab can hold, seconds for one, fewest worth a ride, attacks that hired guards beat off
const VAN = 413, SALE = 31, OWNED = 51;                     // Pony; the green house and the truck on the map
const MAKE_AT = 110, STOP_AT = 7, STILL = 1.5, HAND = 2, LOST_AT = 250, LOST_IN = 60, TIP_FETCH = 0.4, TIP_SELL = 0.35, FAR_PAYS = 1.4;
const QUIET = [35 * 60, 25 * 60], NEAR = 1800, TIME = 300, SEEN = 35, GUN = 22, MEN = 5;      // seconds between attacks (at least, at most this much more), metres, seconds to get there
const kindOf = (l) => (l.farm ? "weed farm" : "drug lab"), house = (l) => (l.farm ? "farm" : "lab"), cookOf = (l) => l.cook || COOK;
const boxIn = (l, city, day) => Math.round((l.box * (0.85 + 0.35 * luckOf(day, 50 + city)) * (city === l.city ? 1 : FAR_PAYS)) / 10) * 10;      // what a box of l pays in a city today

function makeLabs(kit) {
  const { nat, say, note, chance } = kit, cap = (n) => Math.max(0, Math.min(FULL, n | 0));
  const books = LABS.map((l, i) => {                        // boxes that were in a van when the game stopped are back in the lab
    const get = (n) => kit.load(KEEP.labs + 5 * i + n);
    return { own: get(0) === 1 ? 1 : 0, sup: cap(get(1)), goods: cap(cap(get(2)) + cap(get(3))), men: Math.max(0, Math.min(SHIFTS, get(4) | 0)), cook: 0 };
  });
  let job = null, attack = null, quiet = 0, rest = QUIET[0] + chance() * QUIET[1];
  const keep = (i) => { const b = books[i]; [b.own, b.sup, b.goods, job && job.sell && job.i === i ? job.boxes : 0, b.men].forEach((v, n) => kit.save(KEEP.labs + 5 * i + n, v)); };
  books.forEach((b, i) => { if (b.own) keep(i); });

  function cook(dt) {
    books.forEach((b, i) => {
      const l = LABS[i];
      if (!b.own || !b.sup || b.goods >= FULL) return;
      b.cook += dt; if (b.cook < cookOf(l)) return;
      b.cook -= cookOf(l); b.sup--; b.goods++; keep(i);
      if (b.goods >= FULL) kit.later("The " + house(l) + " in " + l.name + " is full: " + b.goods + " boxes, worth " + dollars(b.goods * l.box));
      else if (!b.sup) kit.later("The " + house(l) + " in " + l.name + " is out of supplies. " + b.goods + " boxes are ready");
    });
  }

  // ---- a ride: fetching supplies or selling
  function unblip() { if (job) { kit.unblip(job.blip); job.blip = 0; job.aim = ""; } }
  function aim(what, make) { if (job.aim === what) return; unblip(); job.blip = make(); job.aim = what; }
  function finish() {                                       // the van stays in the world as an ordinary car
    unblip(); job.models.free(); if (job.van && nat("DOES_VEHICLE_EXIST", job.van)) nat("MARK_CAR_AS_NO_LONGER_NEEDED", job.van);
    const i = job.i; job = null; kit.job = null; keep(i);
  }
  function lose(why, text) { note((job.sell ? "sale" : "supply run") + " lost: " + why); finish(); kit.later(text); }
  function back(why) {                                      // not his fault: the boxes go back
    const { sell, i, boxes } = job; note((sell ? "sale" : "supply run") + " stopped: " + why);
    if (sell) books[i].goods = cap(books[i].goods + boxes);
    finish(); kit.later(sell ? "Delivery called off. The boxes are back in the " + house(LABS[i]) : "Supply run called off");
  }
  function begin(i, sell, city) {
    const l = LABS[i], b = books[i], pick = (list) => list[Math.min(list.length - 1, Math.floor(chance() * list.length))];
    job = { i, sell, box: boxIn(l, city, kit.day()), models: kit.models(), van: 0, blip: 0, aim: "", spot: sell ? l.yard : pick(l.fetch), drops: [], boxes: 0, had: false, tipped: false, warned: false, still: 0, far: 0, made: 0 };
    kit.job = "labs";
    if (sell) {
      const left = (city === l.city ? l : LABS[city]).drops.slice();
      while (job.drops.length < 3) { const q = pick(left); left.splice(left.indexOf(q), 1); job.drops.push(q); }
      job.boxes = b.goods; b.goods = 0; keep(i);
      say(job.boxes + " boxes are in the van outside. Three buyers are waiting" + (city === l.city ? "" : " in " + CITIES[city]) + ". Keep the van in one piece");
    } else say("There is a van full of supplies in town, marked on the map. Take it and bring it here");
    note((sell ? "sale of " + job.boxes + " boxes" : "supply run") + " from " + l.name);
  }
  function make(p) {                                        // the van appears when he is near and the ground is there
    const q = job.spot;
    if (flat(p, q) > MAKE_AT || !job.models.ready([VAN])) return;
    const z = kit.ground(q); if (z === null) return;
    nat("CLEAR_AREA", q[0], q[1], z, 4, false);
    job.van = nat("CREATE_CAR", VAN, q[0], q[1], z); nat("SET_CAR_HEADING", job.van, q[3]); job.models.free();
  }
  function tip(risk, text) { if (job.tipped || kit.stars() >= 2 || chance() >= risk) return; job.tipped = true; kit.wanted(2); note("tip to the police"); say(text); }

  function ride(p, dt) {
    const l = LABS[job.i], b = books[job.i];
    if (!job.van) { aim("spot", () => kit.blip(job.spot)); make(p); return 100; }
    if (!nat("DOES_VEHICLE_EXIST", job.van) || nat("IS_CAR_DEAD", job.van)) { lose("van wrecked", job.sell ? "The van is wrecked and " + job.boxes + " boxes are gone" : "The van with the supplies is wrecked"); return 250; }
    const c = nat("GET_CAR_COORDINATES", job.van);
    if (kit.car() !== job.van) {
      aim("van", () => nat("ADD_BLIP_FOR_CAR", job.van)); job.still = 0;
      job.far = job.had && Math.hypot(c.x - p.x, c.y - p.y) > LOST_AT ? job.far + dt : 0;
      if (job.far > LOST_IN) lose("left behind", job.sell ? "You left the van and somebody took the boxes" : "You left the van with the supplies");
      return 100;
    }
    job.far = 0;
    if (!job.had) { job.had = true; if (!job.sell) tip(TIP_FETCH, "The owner of the van called the police"); }
    const q = job.sell ? job.drops[0] : l.yard, d = flat(c, q);
    aim("to " + q, () => kit.blip(q));
    if (d > 60) { job.still = 0; return 100; }
    const z = kit.ground(q) ?? q[2]; kit.sphere(q, z, 2.5);
    if (d > STOP_AT || Math.abs(c.z - z) > 4 || nat("GET_CAR_SPEED", job.van) > STILL) { job.still = 0; return 0; }
    if (kit.stars() > 0) { if (!job.warned) { job.warned = true; say("Lose the police first"); } job.still = 0; return 0; }
    job.warned = false; job.still += dt; if (job.still < HAND) return 0;
    job.still = 0;
    if (!job.sell) { b.sup = FULL; note("supplies in " + l.name); finish(); say("Supplies are in. The " + house(l) + " needs " + Math.round((FULL * cookOf(l)) / 60) + " minutes for " + FULL + " boxes"); return 250; }
    const n = Math.ceil(job.boxes / job.drops.length), pay = n * job.box;
    job.boxes -= n; job.drops.shift(); job.made += pay; keep(job.i); kit.pay(pay); note("sold " + n + " boxes for " + pay);
    if (!job.drops.length) { const made = job.made; finish(); say("All sold. You made " + dollars(made)); return 250; }
    say("Sold " + n + " boxes for " + dollars(pay) + ". " + (job.drops.length === 1 ? "One buyer" : "Two buyers") + " to go"); tip(TIP_SELL, "Sold, but one of the neighbours called the police");
    return 0;
  }

  // ---- a gang at the door
  function calm() {
    if (!attack) return;
    const a = attack; attack = null; quiet = 0; rest = QUIET[0] + chance() * QUIET[1];
    kit.unblip(a.blip); a.models.free(); for (const c of a.men) if (nat("DOES_CHAR_EXIST", c)) nat("MARK_CHAR_AS_NO_LONGER_NEEDED", c);
  }
  function raid(why) {
    const i = attack.i, b = books[i], n = Math.ceil(b.goods / 2); b.goods -= n; keep(i); note("attack lost: " + why); calm();
    kit.later("The attackers took " + n + " boxes from the " + house(LABS[i]) + " in " + LABS[i].name);
  }
  function threat(p, dt) {                                  // counts the quiet time and lets them come
    if (kit.job || kit.stars() > 0) return;
    const i = books.findIndex((b, n) => b.own && b.goods >= LEAST && flat(p, LABS[n].ring) < NEAR); if (i < 0) return;
    quiet += dt; if (quiet < rest) return;
    const b = books[i], l = LABS[i], place = house(l) + " in " + l.name;
    if (b.men) { b.men--; keep(i); quiet = 0; rest = QUIET[0] + chance() * QUIET[1]; note("guards beat off an attack in " + l.name); say("Your guards beat off an attack on the " + place + (b.men ? "" : ". They want new money before the next one")); return; }
    attack = { i, left: TIME, men: [], models: kit.models(), blip: 0, made: false, woke: false };
    note("attack on " + l.name); say("They are attacking your " + place + "! You have " + TIME / 60 + " minutes to get there");
  }
  function defend(p, dt) {
    const a = attack, l = LABS[a.i], y = l.yard;
    if (!a.blip) a.blip = kit.blip(y);
    if (!a.made) {
      a.left -= dt; if (a.left <= 0) return raid("too late");
      if (flat(p, y) > MAKE_AT || !a.models.ready([...l.gang, nat("GET_WEAPONTYPE_MODEL", GUN)])) return;
      const z0 = kit.ground(y); if (z0 === null) return;
      for (let k = 0; k < MEN * 2 && a.men.length < MEN; k++) {
        const w = k * 2.4, r = 2 + (k % 3) * 1.5, q = [y[0] + r * Math.cos(w), y[1] + r * Math.sin(w), z0], z = kit.ground(q);
        if (z === null || Math.abs(z - z0) > 1) continue;
        const c = nat("CREATE_CHAR", 24, l.gang[k % l.gang.length], q[0], q[1], z); a.men.push(c); nat("GIVE_WEAPON_TO_CHAR", c, GUN, 9999); nat("SET_CHAR_ACCURACY", c, 18);
      }
      a.models.free(); if (!a.men.length) { note("no room for the attackers"); return calm(); }
      a.made = true; return;
    }
    const left = a.men.filter((c) => nat("DOES_CHAR_EXIST", c) && !nat("IS_CHAR_DEAD", c));
    if (!left.length) { note("attack beaten off"); calm(); return say("They are gone. The " + house(l) + " is safe"); }
    if (!a.woke && (left.length < a.men.length || flat(p, y) < SEEN)) { a.woke = true; for (const c of left) { nat("SET_CHAR_RELATIONSHIP", c, 4, 0); nat("TASK_KILL_CHAR_ON_FOOT", c, kit.me()); } }
    if (flat(p, y) > LOST_AT) { a.left -= dt; if (a.left <= 0) raid("walked away"); }
  }

  // ---- the ring at the lab
  const paid = (price) => { if (kit.money() < price) { say("Not enough money. You need " + dollars(price)); return false; } kit.pay(-price); return true; };
  function bring(i) {
    const l = LABS[i], b = books[i]; if (!l || !b.own || b.sup >= FULL || (job && job.i === i) || (attack && attack.i === i) || !paid(l.supplies)) return;
    b.sup = FULL; keep(i); note("supplies bought in " + l.name); say("Supplies are in. The " + house(l) + " is running");
  }
  function offers(i) {
    const l = LABS[i], b = books[i], out = [], h = house(l), at = b.goods + " boxes ready, supplies for " + b.sup + " more. ";
    if (attack) return [{ text: "Get rid of the attackers first" }];
    if (job && job.i === i) return [{ text: at + (job.sell ? "Finish the delivery first" : "Bring the van with supplies to the yard") }];
    const no = blocked(kit); if (no) return no;
    if (!b.own) return [{ text: "A " + kindOf(l) + " in " + l.name + " for " + dollars(l.price) + ", first supplies included. A full " + h + " sells for about " + dollars(FULL * l.box) + ". Stay here to buy", go: () => {
      if (!paid(l.price)) return;
      Object.assign(b, { own: 1, sup: FULL, goods: 0, cook: 0 }); keep(i); note("bought " + l.name); say("The " + h + " is yours and it is running. Come back in a while to sell the boxes");
    } }];
    if (b.goods >= LEAST) {
      const day = kit.day(), far = [0, 1, 2].filter((c) => c !== l.city).sort((x, y) => boxIn(l, y, day) - boxIn(l, x, day))[0];
      out.push({ text: at + "Stay here to load the van and sell in " + CITIES[l.city] + " for " + dollars(b.goods * boxIn(l, l.city, day)) + " today", go: () => begin(i, true, l.city) });
      out.push({ text: at + "Stay here to drive them to " + CITIES[far] + ", buyers there pay " + dollars(b.goods * boxIn(l, far, day)) + " today", go: () => begin(i, true, far) });
    }
    if (b.sup < FULL) {
      out.push({ text: at + "Stay here to go and steal supplies, step off and on for more", go: () => begin(i, false, l.city) });
      out.push({ text: at + "Stay here to have supplies brought for " + dollars(l.supplies), go: () => bring(i) });
    }
    if (!b.men) out.push({ text: "Stay here to hire guards for " + dollars(l.guards) + ". They beat off the next " + SHIFTS + " attacks", go: () => { if (paid(l.guards)) { b.men = SHIFTS; keep(i); note("guards for " + l.name); say("The guards are at the " + h); } } });
    return out.length ? out : [{ text: at + "The " + h + " is running" }];
  }
  const ring = makeRing(kit, LABS.map((l) => l.ring), offers);
  return {
    books, bring, job: () => job, attack: () => attack, places: LABS.map((l) => l.ring),
    marks: () => books.map((b, i) => (b.own ? b.goods + 100 * b.sup : -LABS[i].price)),
    always: cook,                                           // the labs go on in missions and buildings too
    pause: () => { unblip(); if (attack) { kit.unblip(attack.blip); attack.blip = 0; } ring.reset(); },
    step(p, t, dt) {
      if (attack) defend(p, dt); else threat(p, dt);
      const i = LABS.findIndex((l) => flat(p, l.ring) < SIGN_NEAR); kit.sign("labs", i < 0 ? null : LABS[i].ring, i >= 0 && books[i].own ? OWNED : SALE);
      const a = ring.step(p, t); return job ? Math.min(a, ride(p, dt)) : a;
    },
    down() { if (attack) { if (attack.made) raid("died or arrested"); else calm(); } if (job) lose("died or arrested", job.sell ? "The boxes are gone" : "The supplies are gone"); },
    stop(why) { calm(); if (job) back(why); ring.reset(); },          // a mission, a jump, switched off, called off in the menu
  };
}

// ------------------------------------------------------------------ heists
const PLANS = [
  { ring: [2263.4, -1937.5, 12.5], shop: [2177, -2308, 12.5], small: { where: "the docks", spots: [[2496.1, -2375.5, 12.6, 225]] },
    big: { where: "the airport", spots: [[1398.2, -2349.8, 12.7, 180], [1398.2, -2332.6, 12.7, 180], [1408, -2341, 12.7, 180]] } },
  { ring: [-2190.6, 643.1, 48.4], shop: [-1757.5, 4.9, 8], small: { where: "the docks", spots: [[-1558.3, 131.3, 2.5, 134]] },
    big: { where: "the car park of the airport", spots: [[-1424.5, -12.9, 5, 91], [-1424.3, 14.9, 5, 89], [-1457.3, 11.9, 5, 88]] } },
  { ring: [2335, 2161.4, 9.8], shop: [2606, 2689.8, 9.8], small: { where: "the freight depot", spots: [[1394.9, 1117, 9.8, 359]] },
    big: { where: "the airport", spots: [[1659.5, 1292.5, 9.8, 267], [1675.5, 1292.2, 9.8, 267], [1691.5, 1292.1, 9.8, 267]] } },
];
const JOBS = { small: { stake: 10000, loot: 50000, guards: 3, stars: 3, bombs: 4, rest: 24 * 60, gun: 22, aim: 22 }, big: { stake: 100000, loot: 500000, guards: 8, stars: 5, bombs: 8, rest: 72 * 60, gun: 29, aim: 35 } };
const TRUCK = 428, GUARD = 71, SATCHEL = 39, BUTTON = 40, BOMB_MODELS = [363, 364], PLANNER = 51;
const SEE = 120, WAKE = 28, COOL = 5, GRAB = 4, REACH = 5, GONE = 400, GONE_IN = 90;      // metres, seconds

function makeHeists(kit) {
  const { nat, say, note } = kit;
  const done = PLANS.map((_, i) => { const get = (n) => Math.max(0, kit.load(KEEP.heists + 3 * i + n)); return { small: get(0), big: get(1), rest: get(2) }; });
  let job = null, kept = 0, owed = Math.max(0, kit.load(KEEP.owed));
  const keep = (i) => [done[i].small, done[i].big, Math.ceil(done[i].rest)].forEach((v, n) => kit.save(KEEP.heists + 3 * i + n, v));
  const owe = (n) => { owed = n; kit.save(KEEP.owed, n); };

  function unblip() { if (!job) return; job.blips.forEach(kit.unblip); job.blips = []; job.aim = ""; }
  function point(list) { const m = list.join(";"); if (job.aim === m) return; unblip(); job.aim = m; job.blips = list.map(kit.blip); }
  function finish() {                                       // what he can still see stays, as ordinary things of the world
    unblip(); const j = job; job = null; kit.job = null; j.models.free();
    for (const k of j.trucks) if (nat("DOES_VEHICLE_EXIST", k.car)) {
      if (!nat("IS_CAR_DEAD", k.car)) { nat("FREEZE_CAR_POSITION", k.car, false); nat("SET_CAR_PROOFS", k.car, false, false, false, false, false); }
      nat("MARK_CAR_AS_NO_LONGER_NEEDED", k.car);
    }
    for (const g of j.guards) if (nat("DOES_CHAR_EXIST", g)) nat("MARK_CHAR_AS_NO_LONGER_NEEDED", g);
  }
  function lose(why, text) { note("job failed: " + why); finish(); kit.later(text); }
  function back(why) {                                      // until a truck is open the stake comes back, once he is free: a story mission may set his money
    if (job.trucks.some((k) => k.open)) return lose(why, "The job is off. A truck was open already, so the stake is gone");
    const s = JOBS[job.kind].stake; note("job called off: " + why); finish(); owe(owed + s); kit.later("The job is called off. The stake of " + dollars(s) + " comes back");
  }
  function begin(i, kind) {
    const k = JOBS[kind]; if (kit.money() < k.stake) return say("Not enough money. This job costs " + dollars(k.stake) + " up front");
    kit.pay(-k.stake); kit.job = "heists";
    job = { i, kind, step: "shop", trucks: [], guards: [], models: kit.models(), blips: [], aim: "", hold: 0, far: 0, bag: 0, empty: 0, woke: false, warned: false };
    note(kind + " job in " + CITIES[i]); say("You are in. First pick up the special explosives, they are marked on the map");
  }

  function stand(p, q, z, size, reach, sec, dt) {           // true once he stood there long enough
    kit.sphere(q, z, size);
    if (kit.car() || flat(p, q) > reach || Math.abs(p.z - z) > 4) { job.hold = 0; return false; }
    job.hold += dt; if (job.hold < sec) return false;
    job.hold = 0; return true;
  }
  function build(p) {                                       // trucks and guards, all at once, when the ground is there
    const plan = PLANS[job.i][job.kind].spots, k = JOBS[job.kind];
    if (plan.every((q) => flat(p, q) > SEE) || !job.models.ready([TRUCK, GUARD, nat("GET_WEAPONTYPE_MODEL", k.gun)])) return;
    const zs = plan.map(kit.ground); if (zs.includes(null)) return;
    job.trucks = plan.map((q, n) => {
      nat("CLEAR_AREA", q[0], q[1], zs[n], 5, false);
      const car = nat("CREATE_CAR", TRUCK, q[0], q[1], zs[n]);
      nat("SET_CAR_HEADING", car, q[3]); nat("LOCK_CAR_DOORS", car, 2); nat("FREEZE_CAR_POSITION", car, true); nat("SET_CAR_PROOFS", car, true, true, false, true, true);      // only an explosion opens it
      return { car, at: [q[0], q[1], zs[n]], open: false, taken: false, cool: 0 };
    });
    for (let n = 0; n < k.guards; n++) {
      const t = job.trucks[n % job.trucks.length].at, a = n * 2.4 + 0.6, q = [t[0] + 4.5 * Math.cos(a), t[1] + 4.5 * Math.sin(a), t[2]], z = kit.ground(q);
      if (z === null || Math.abs(z - t[2]) > 1.2) continue;
      const g = nat("CREATE_CHAR", 24, GUARD, q[0], q[1], z); job.guards.push(g);
      nat("SET_CHAR_HEADING", g, ((a * 180) / Math.PI + 270) % 360); nat("GIVE_WEAPON_TO_CHAR", g, k.gun, 9999); nat("SET_CHAR_ACCURACY", g, k.aim);
    }
    job.models.free(); job.step = "blow"; note("trucks " + job.trucks.length + ", guards " + job.guards.length);
  }
  function wake(p) {                                        // the guards see him, or one of them has been hit
    if (job.woke) return;
    const alive = job.guards.filter((g) => nat("DOES_CHAR_EXIST", g) && !nat("IS_CHAR_DEAD", g));
    const near = alive.some((g) => { const c = nat("GET_CHAR_COORDINATES", g); return flat(p, [c.x, c.y]) < WAKE; });
    if (!near && alive.length === job.guards.length && !job.trucks.some((k) => k.open)) return;
    job.woke = true; if (!alive.length) return;
    for (const g of alive) { nat("SET_CHAR_RELATIONSHIP", g, 4, 0); nat("TASK_KILL_CHAR_ON_FOOT", g, kit.me()); }
    say("The guards have seen you");
  }
  // At a place he has to walk to. Answers how long the script may sleep, or -1 once he stood there.
  function visit(p, q, dt) {
    point([q]); if (flat(p, q) > 60) return 100;
    const z = kit.floor(q); if (z === null) return 100;
    return stand(p, q, z, RING, 1.2, 1.5, dt) ? -1 : 0;
  }
  function blow(p, dt) {
    const k = JOBS[job.kind];
    wake(p);
    for (const t of job.trucks) if (!t.open && (!nat("DOES_VEHICLE_EXIST", t.car) || nat("IS_CAR_DEAD", t.car))) { t.open = true; kit.wanted(k.stars); note("truck open"); say("It is open. Wait for the flames to die down and take the money"); }
    const rest = job.trucks.filter((t) => !t.taken); point(rest.map((t) => t.at));
    job.far = rest.every((t) => flat(p, t.at) > GONE) && job.trucks.some((t) => t.open) ? job.far + dt : 0;
    if (job.far > GONE_IN) { if (job.bag) job.step = "home"; else lose("left the money", "You left the money behind. The stake is gone"); return 250; }
    let on = null;
    for (const t of rest) if (t.open) { t.cool += dt; if (t.cool > COOL && flat(p, t.at) < 40 && (!on || flat(p, t.at) < flat(p, on.at))) on = t; }
    if (on && stand(p, on.at, on.at[2], 2, REACH, GRAB, dt)) {
      on.taken = true; job.bag += k.loot / job.trucks.length;
      const n = rest.length - 1; say(n ? n + (n === 1 ? " truck" : " trucks") + " to go" : "You have all of it. Lose the police and bring it to the planner");
      if (!n) { job.step = "home"; return 100; }
    }
    if (job.trucks.some((t) => !t.open)) {                  // out of charges: new ones at the same place
      job.empty = nat("GET_AMMO_IN_CHAR_WEAPON", kit.me(), SATCHEL) > 0 ? 0 : job.empty + dt;
      if (job.empty > 20) { job.empty = 0; job.step = "shop"; say("Out of explosives. Get new ones"); }
    }
    return on ? 0 : 100;
  }
  function go(p, dt) {
    const plan = PLANS[job.i], k = JOBS[job.kind];
    if (job.step === "shop") { const a = visit(p, plan.shop, dt); if (a >= 0) return a; job.step = "arm"; }
    if (job.step === "arm") {
      if (!job.models.ready(BOMB_MODELS)) return 50;
      nat("GIVE_WEAPON_TO_CHAR", kit.me(), SATCHEL, k.bombs); nat("GIVE_WEAPON_TO_CHAR", kit.me(), BUTTON, 1); job.models.free(); job.step = job.trucks.length ? "blow" : "drive";
      say("Satchel charges. Throw them at the trucks at " + plan[job.kind].where + " and use the detonator. Nothing else opens them"); return 100;
    }
    if (job.step === "drive") { point(plan[job.kind].spots); build(p); return 100; }
    if (job.step === "blow") return blow(p, dt);
    if (kit.stars() > 0) { point([plan.ring]); if (flat(p, plan.ring) < 8 && !job.warned) { job.warned = true; say("Lose the police first"); } return 100; }
    job.warned = false; const a = visit(p, plan.ring, dt); if (a >= 0) return a;
    const paid = Math.round(job.bag), b = done[job.i], i = job.i, kind = job.kind, first = kind === "small" && !b.small;
    finish(); kit.pay(paid); b.rest = k.rest; if (paid >= k.loot) b[kind]++; keep(i); ring.reset(); note(kind + " job done, paid " + paid);
    say("That is " + dollars(paid) + " for you. " + (first && b.small ? "Next time I have something bigger" : "Lie low for a while")); return 250;
  }

  function offers(i) {
    const b = done[i], no = blocked(kit); if (no) return no;
    if (b.rest > 0) return [{ text: "Too hot right now. Come back in " + Math.ceil(b.rest / 60) + " minutes" }];
    const offer = (kind, what) => ({ text: what + " at " + PLANS[i][kind].where + ". " + dollars(JOBS[kind].stake) + " up front for special explosives, " + dollars(JOBS[kind].loot) + " if it works. Get caught and the stake is gone. Stay here to start", go: () => begin(i, kind) });
    const small = offer("small", "An armoured truck"); return b.small ? [offer("big", "Three armoured trucks"), small] : [small];
  }
  const ring = makeRing(kit, PLANS.map((l) => l.ring), offers);
  return {
    done, job: () => job, owed: () => owed, places: PLANS.map((l) => l.ring),
    marks: () => done.map((b) => Math.ceil(b.rest / 60) + (b.small ? 1000 : 0)),
    always(dt) {                                            // the planner waits in missions and buildings too
      kept += dt; const write = kept > 30; if (write) kept = 0;
      done.forEach((b, i) => { if (b.rest > 0) { b.rest = Math.max(0, b.rest - dt); if (write || !b.rest) keep(i); } });
    },
    pause: () => { unblip(); ring.reset(); },
    settle() { if (owed) { const n = owed; owe(0); kit.pay(n); note("stake back: " + n); } },
    step(p, t, dt) {
      if (job) { kit.sign("heists", null); ring.reset(); return go(p, dt); }
      const q = PLANS.find((l) => flat(p, l.ring) < SIGN_NEAR); kit.sign("heists", q ? q.ring : null, PLANNER);
      return ring.step(p, t);
    },
    down() { if (job) lose("died or arrested", "The job failed. The stake is gone"); },
    stop(why) { if (job) back(why); ring.reset(); },
  };
}

// ------------------------------------------------------------------ smuggling
const DEALERS = [{ at: [2485, -1667, 12.4], goods: "weed", base: 200 }, { at: [-2622.6, 1322.1, 6.1], goods: "coke", base: 1000 }, { at: [2553.5, 2052, 9.8], goods: "pills", base: 500 }];
const DEALER = 51, TIP = 0.35, JUMP = 500, MOST = 30, FEW = 5;
const cityAt = (p) => (p.x < -1000 ? 1 : p.y > 600 ? 2 : 0);
// price of the goods of city g in city c: at home 70 to 90 % of the base, elsewhere 115 to 190 %
const priceIn = (g, c, day) => Math.round((DEALERS[g].base * (g === c ? 0.7 + 0.2 * luckOf(day, 20 + g) : 1.15 + 0.75 * luckOf(day, 30 + 3 * g + c))) / 10) * 10;

function makeSmuggling(kit) {
  const { say, note } = kit;
  let load = null;                                          // { packs: [weed, coke, pills], tipped, seen: where he was last }
  const count = () => (load ? load.packs.reduce((a, b) => a + b, 0) : 0);
  const worth = (c, day) => (load ? load.packs.reduce((a, n, g) => a + (g === c ? 0 : n * priceIn(g, c, day)), 0) : 0);
  function lose(why, text) { if (!load) return; load = null; note("packs lost: " + why); kit.later(text); }
  function buy(c, n, price) {
    const room = MOST - count(), k = Math.min(n, room, Math.floor(kit.money() / price)); if (k < 1) return say("Not enough money");
    kit.pay(-k * price); load = load || { packs: [0, 0, 0], tipped: false, seen: null }; load.packs[c] += k; note("bought " + k + " packs in " + CITIES[c] + " for " + k * price);
    say("You have " + load.packs[c] + " packs of " + DEALERS[c].goods + ". Take them to another city, over the road");
  }
  function sell(c) {
    const n = worth(c, kit.day()); if (!n) return;
    kit.pay(n); load.packs = load.packs.map((k, g) => (g === c ? k : 0)); load.tipped = false; if (!count()) load = null;
    note("sold in " + CITIES[c] + " for " + n); say("Sold for " + dollars(n));
  }
  function offers(c) {
    if (kit.stars() > 0) return [{ text: "Dealer. Lose the police first" }];
    const day = kit.day(), out = [], price = priceIn(c, c, day), others = [0, 1, 2].filter((n) => n !== c).map((n) => CITIES[n] + " pays " + dollars(priceIn(c, n, day))).join(", ");
    if (worth(c, day)) out.push({ text: "Dealer. " + dollars(worth(c, day)) + " for your packs. Stay here to sell", go: () => sell(c) });
    if (count() < MOST) for (const n of [FEW, MOST]) out.push({ text: "Dealer. A pack of " + DEALERS[c].goods + " is " + dollars(price) + " today. " + others + ". Stay here to buy " + (n === FEW ? n + " packs, step off and on for more" : "as many as you can carry"), go: () => buy(c, n, price) });
    return out.length ? out : [{ text: "Dealer. You cannot carry more. Sell it in another city" }];
  }
  const places = DEALERS.map((d) => d.at), ring = makeRing(kit, places, offers);
  return {
    load: () => load, places, pause: () => ring.reset(),
    step(p, t) {
      if (load) {                                           // a border by road can cost stars, a jump to another city costs the packs
        const was = load.seen; load.seen = { x: p.x, y: p.y };
        if (was && cityAt(was) !== cityAt(p)) {
          if (Math.hypot(p.x - was.x, p.y - was.y) > JUMP) lose("travelled without the road", "The guards found your packs and kept them");
          else if (!load.tipped && kit.stars() < 2 && kit.chance() < TIP) { load.tipped = true; kit.wanted(2); note("tip to the police"); say("Somebody told the police about your packs"); }
        }
      }
      const q = places.find((r) => flat(p, r) < SIGN_NEAR); kit.sign("smuggling", q || null, DEALER);
      return ring.step(p, t);
    },
    mission() { if (load) load.seen = null; ring.reset(); },          // a mission may bring him anywhere
    down: () => lose("died or arrested", "You lost the packs"), stop: () => ring.reset(),
  };
}

// ------------------------------------------------------------------ race
const START = [377.3, -1716.8, 6.4], POINTS = [[-149.8, -1403.1, 1.6], [-299.3, -872.8, 45.8], [-559.1, -391.5, 19.6], [-1144.9, -566.4, 29.3], [-1639.6, -783.5, 43.8], [-1799, -256.4, 18.1], [-2006.5, 218, 26.5],
  [-1635.1, 566.4, 38.5], [-1183.8, 1040.4, 40.3], [-864.9, 781.3, 19], [-262.5, 551.3, 15], [352.8, 757.8, 5.1], [979.1, 739.8, 9.6], [1622.6, 834.1, 5.6], [2066.4, 1045.3, 9.6], [2066.4, 1498.4, 9.6]];
const FLAG = 53, WIDE = 4, POINT_REACH = 14, HIGH = 9, POINT_SEEN = 150, OUT_FOR = 25, STAND = 2, PRIZE = 1000, RECORD = 5000;      // metres, seconds, dollars
const clock = (s) => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0") + "." + Math.floor((s * 10) % 10);

function makeRace(kit) {
  const { nat, say, note } = kit;
  let race = null, stood = null, offered = false, left = true;         // race: { n, since, blip, out }
  const wipe = () => { if (race) { kit.unblip(race.blip); race.blip = 0; } };
  const best = () => { const n = kit.load(KEEP.best); return n > 60000 && n < 36e5 ? n : 0; };
  const drives = () => { const v = kit.car(); return v > 0 && nat("GET_DRIVER_OF_CAR", v) === kit.me() ? v : 0; };
  function end(why, text) { wipe(); race = null; kit.job = null; note("race ended: " + why); if (text) kit.later(text); }
  function finish(t) {
    const ms = Math.round((t - race.since) * 1000), was = best(), record = !was || ms < was, prize = record ? RECORD : PRIZE;
    end("finished in " + clock(ms / 1000)); kit.pay(prize); if (record) kit.save(KEEP.best, ms);
    say("Finish: " + clock(ms / 1000) + ", " + dollars(prize) + ". " + (record ? "That is your best time" : "Best time: " + clock(was / 1000)));
  }
  function running(p, t) {
    if (!drives()) {
      if (race.out === null) { race.out = t; say("Get back in a car within " + OUT_FOR + " seconds"); } else if (t - race.out > OUT_FOR) end("out of the car", "The race is over");
      return;
    }
    race.out = null; const q = POINTS[race.n], d = flat(p, q);
    if (!race.blip) race.blip = kit.blip(q);
    if (d < POINT_SEEN) nat("DRAW_SPHERE", ...q, WIDE);
    if (d > POINT_REACH || Math.abs(p.z - q[2]) > HIGH) return;
    if (++race.n === POINTS.length) return finish(t);
    wipe(); say(race.n + " of " + POINTS.length + ", " + clock(t - race.since));
  }
  function waiting(p, t) {
    const d = flat(p, START), z = d < POINT_SEEN && Math.abs(p.z - START[2]) < 15 ? kit.floor(START) : null;
    if (d > WIDE + 4) { left = true; offered = false; }
    if (z === null) { stood = null; return 250; }
    nat("DRAW_SPHERE", START[0], START[1], z, WIDE);
    const v = left && d < WIDE + 1 ? drives() : 0; if (!v || !nat("IS_CAR_STOPPED", v)) { stood = null; return 0; }
    const no = blocked(kit); if (no) { if (!offered) say("Race. " + no[0].text); offered = true; return 0; }
    if (stood === null) { stood = t; const b = best(); if (!offered) say("Race through San Fierro to Las Venturas. Stay here to start" + (b ? ". Best time: " + clock(b / 1000) : "")); offered = true; return 0; }
    if (t - stood < STAND) return 0;
    race = { n: 0, since: t, blip: 0, out: null }; stood = null; left = offered = false; kit.job = "race"; note("race started"); say("Go! Follow the points on the map"); return 0;
  }
  return {
    race: () => race, places: [START], pause: () => { wipe(); stood = null; },
    step(p, t) { kit.sign("race", !race && flat(p, START) < SIGN_NEAR ? START : null, FLAG); if (race) { running(p, t); return 0; } return waiting(p, t); },
    down() { if (race) end("died or arrested", "The race is over"); }, stop(why) { stood = null; if (race) end(why, "The race is over"); },
  };
}

// ------------------------------------------------------------------ all of it
const LONG = 500, SHOWN = 25;                               // a jump in metres; so near a shown place its mark goes
function makeBusiness(io, on = [true, true, true, true]) {
  let kit, parts, before, shown = -1, mark = 0, isDown = false, places;
  function fresh() {                                        // also after another save: what we had there belongs to the game he left
    kit = makeKit(io); parts = [makeLabs(kit), makeHeists(kit), makeSmuggling(kit), makeRace(kit)]; places = parts.flatMap((q) => q.places); before = null; mark = 0;
  }
  fresh();
  const live = () => parts.filter((_, i) => on[i]);
  const unmark = () => { kit.unblip(mark); mark = 0; };
  const partOf = (n) => parts.findIndex((q, i) => n < parts.slice(0, i + 1).reduce((a, r) => a + r.places.length, 0));
  function pause() { live().forEach((q) => q.pause()); kit.hide(); unmark(); }
  return {
    parts: () => parts, kit: () => kit, on, fresh() { fresh(); shown = -1; },
    order(o) {
      if (o >= 1 && o <= 4) {
        const i = o - 1; on[i] = !on[i]; kit.save(KEEP.off, on.reduce((a, v, n) => a + (v ? 0 : 1 << n), 0)); kit.note(PARTS[i] + (on[i] ? " on" : " off"));
        if (!on[i]) { parts[i].stop("switched off"); kit.sign(PARTS[i], null); if (shown >= 0 && partOf(shown) === i) { shown = -1; unmark(); } }
      } else if (o === ORDER.stop && kit.job) parts[PARTS.indexOf(kit.job)].stop("called off");
      else if (o >= ORDER.bring) { if (on[0]) parts[0].bring(o - ORDER.bring); }
      else if (o >= ORDER.show && o < ORDER.show + places.length) { unmark(); shown = shown === o - ORDER.show || !on[partOf(o - ORDER.show)] ? -1 : o - ORDER.show; }
    },
    state: () => on.reduce((a, v, n) => a + (v ? 1 << n : 0), 0),
    marks: () => [...parts[0].marks(), ...parts[1].marks(), shown + 1, kit.job ? PARTS.indexOf(kit.job) + 1 : 0],
    // g: playing, mission, free (outside, in control), p. Answers how long the script may sleep
    step(t, dt, g) {
      for (const q of live()) if (q.always) q.always(dt);
      if (!g.playing) { if (!isDown) live().forEach((q) => q.down()); isDown = true; before = null; pause(); return 250; }
      isDown = false;
      if (g.mission) { live().forEach((q) => (q.mission || q.stop)("a mission")); before = null; pause(); return 250; }
      if (!g.free) { pause(); return 250; }
      const p = g.p; if (before && kit.job && Math.hypot(p.x - before.x, p.y - before.y) > LONG) parts[PARTS.indexOf(kit.job)].stop("travelled"); before = { x: p.x, y: p.y };
      kit.tellNews(t); parts[1].settle();
      if (shown >= 0 && flat(p, places[shown]) < SHOWN) { shown = -1; unmark(); }
      if (shown >= 0 && !mark) mark = kit.blip(places[shown]);
      return live().reduce((a, q) => Math.min(a, q.step(p, t, dt)), 250);
    },
    // everything of ours out of the world
    clear() { parts.forEach((q) => { q.stop("an error"); q.pause(); }); kit.hide(); unmark(); },
  };
}

function main() {
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab business: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  const menu = library();
  if (!menu) return note("no menu found, nothing done");
  const [order, tell, load, save, mark] = menu, off = load(CHANNEL, KEEP.off);
  const all = makeBusiness({ nat: native, note, say: (s) => showTextBox(s), load: (n) => load(CHANNEL, n), save: (n, v) => { if (!save(CHANNEL, n, v)) note("not kept: " + n); }, day: today, chance: Math.random }, PARTS.map((_, i) => !(off & (1 << i))));
  let last = null, sleep = 250, errors = 0, told = 0;
  order(CHANNEL);
  note("ready, " + (PARTS.filter((_, i) => all.on[i]).join(", ") || "all off"));
  while (true) {
    wait(sleep);
    try {
      const t = native("GET_GAME_TIMER") / 1000;
      if (last !== null && t < last) { all.fresh(); last = null; note("another save"); }
      const dt = last === null ? 0 : Math.min(5, t - last); last = t;
      const g = { playing: !!native("IS_PLAYER_PLAYING", 0), mission: world.inMission(), free: false, p: null };
      if (g.playing && !g.mission && native("IS_PLAYER_CONTROL_ON", 0) && !native("GET_FADING_STATUS") && native("GET_AREA_VISIBLE") === 0) { g.free = true; g.p = native("GET_CHAR_COORDINATES", native("GET_PLAYER_CHAR", 0)); }
      const o = order(CHANNEL); if (o) all.order(o);
      sleep = all.step(t, dt, g);
      if (o || Math.abs(Date.now() - told) > 250) { told = Date.now(); tell(CHANNEL, all.state()); all.marks().forEach((v, i) => mark(CHANNEL, i, v)); }
      errors = Math.max(0, errors - 0.01);
    } catch (e) {
      note("error: " + e); sleep = 1000;
      try { all.clear(); } catch (x) { note("not everything removed: " + x); }
      if (++errors > 5) { tell(CHANNEL, 0); return note("stopped"); }
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) {
  globalThis.MODLAB = { placed, makeWorld, makeBusiness, main, LABS, PLANS, JOBS, DEALERS, START, POINTS, FULL, COOK, MARK, ORDER, KEEP, CHANNEL, RECORD, PRIZE, priceIn, boxIn };
} else main();
