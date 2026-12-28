// ModLab GTA handling: heavier, less toy-like cars (San Andreas DE).
//
// The own driving model for the player's car is on from the start, F2 > Handling switches it: tyres that slip, weight that moves, gears.
// It lives in modlab_gta_handling.dll; this script switches it, and the DLL stops when the script no longer calls.
//
// The same menu changes the game's own model, for traffic too: as installed, light, heavy, simulation. A setting changes
// how much the tyres grip and slide, how much a car resists turning, the damping, the brakes, and how fast the steering
// builds up on a keyboard. Top speed, acceleration and gears stay as they are. Traffic and police use the same table.
//
// Loading a saved game starts all scripts again while the game's memory keeps our numbers. The DLL stays loaded and
// remembers what was there first, so a script that starts again goes on where the last one stopped.
//
// The numbers live in the game's memory, in the table that was filled from handling.cfg. Nothing is written unless the
// game version and the table are as expected. Game files stay untouched: removing this script brings everything back on
// the next start.
const IMAGE_SIZE = 0x5ca4400;
const ROW = 0xe0, ROWS = 162;            // cars, vans, lorries; bikes, boats and aircraft come after
const MASS = 0x04, TURN_MASS = 0x0c, GRIP = 0x28, BRAKE = 0x94, LOCK = 0xa0, SLIDE = 0xa4, BALANCE = 0xa8, SPRING = 0xac,
  DAMPING = 0xb0, MODEL_FLAGS = 0xcc;
const FIELDS = [TURN_MASS, GRIP, BRAKE, LOCK, SLIDE, BALANCE, SPRING, DAMPING];
const NO_CAR = 0x0f000000;                                  // model flags: bike, helicopter, plane, boat
const SENTINEL = 5;                                         // its grip shows which handling.cfg is installed

// Keyboard steering per 1/50 s: position -= (position * rate + key * rate / 128) * time. Both numbers are constants that
// other code shares, so the two instructions are pointed at other constants of the game instead.
const TO_KEY = -0x7000;                                     // rate / 128 lies 0x7000 lower

// The places in SanAndreas.exe, by its time stamp: two builds of the same version, the second one from the Epic Games Store.
const BUILDS = {
  0x66fc70b2: { TABLE: 0x5649794, STEER: [[0x138b1ea, 0x4bc84b4], [0x138b1fc, 0x4bc7e90]], RATES: { 0.14: 0x41b0fec, 0.1: 0x41b0798, 0.08: 0x41b027c },
    PLAYERS: 0x53eb720, FOCUS: 0x522bcf6, CAR_VTABLE: 0x4322b78 },
  0x66fc8849: { TABLE: 0x56497c4, STEER: [[0x138ab1a, 0x4bc84dc], [0x138ab2c, 0x4bc7eb8]], RATES: { 0.14: 0x41b100c, 0.1: 0x41b07b8, 0.08: 0x41b029c },
    PLAYERS: 0x53eb740, FOCUS: 0x521f79a, CAR_VTABLE: 0x4322b70 },
};
const PLAYER_SIZE = 0x1c0;
const PED_FLAGS = 0x634, IN_CAR = 0x100, PED_CAR = 0x7c8, CAR_HANDLING = 0x5b0, CAR_TURN_MASS = 0xc8;

const MODES = [
  { name: "AS INSTALLED" },
  { name: "LIGHT", rate: 0.14, grip: 0.9, slide: 0.03, balance: -0.01, brake: 0.85, turn: 1.1, damping: 1.2, spring: 1, lock: 1 },
  { name: "HEAVY", rate: 0.1, grip: 0.8, slide: 0.06, balance: -0.02, brake: 0.75, turn: 1.25, damping: 1.4, spring: 0.9, lock: 0.95 },
  { name: "SIMULATION", rate: 0.08, grip: 0.68, slide: 0.1, balance: -0.03, brake: 0.6, turn: 1.4, damping: 1.5, spring: 0.85, lock: 0.9 },
];
const START = 2;

// The numbers of one car in a setting. `installed` = what ModLab's level "Sport" already took off, so it does not count twice.
function tuned(row, mode, installed) {
  if (!mode.rate) return row;
  const out = {};
  out[TURN_MASS] = row[TURN_MASS] * mode.turn;
  out[GRIP] = (row[GRIP] / installed.grip) * mode.grip;
  out[BRAKE] = (row[BRAKE] / installed.brake) * mode.brake;
  out[LOCK] = row[LOCK] * mode.lock;
  out[SLIDE] = Math.max(row[SLIDE], Math.min(0.95, row[SLIDE] + mode.slide));
  out[BALANCE] = row[BALANCE] + mode.balance;
  out[SPRING] = row[SPRING] * mode.spring;
  out[DAMPING] = row[DAMPING] * mode.damping;
  return out;
}

// Places in the DLL's memory: the first numbers of every car, then the setting + 1 and whether the own model is off.
const KEPT_MODE = ROWS * FIELDS.length, KEPT_OFF = KEPT_MODE + 1;
const word = new Int32Array(1), real = new Float32Array(word.buffer);

// store(place, bits, 1) keeps a number, store(place, 0, 0) gives it back; without the DLL there is none.
function makeHandling(mem, store) {
  const f32 = Math.fround;
  const stamp = mem.ReadI32(mem.ReadI32(0x3c, false, true) + 8, false, true);
  const { TABLE, STEER, RATES, PLAYERS, FOCUS, CAR_VTABLE } = BUILDS[stamp] || Object.values(BUILDS)[0];    // known() refuses another build
  const int = (at) => mem.ReadI32(at, false, true), float = (at) => mem.ReadFloat(at, false, true);
  const pointer = (at, ib) => mem.ReadU32(at, false, ib) + mem.ReadU32(at + 4, false, ib) * 0x100000000;
  const target = (at) => at + 8 + int(at + 4);              // of mulss xmm, [rip + n]
  const steering = () => STEER.every(([at, to]) => mem.ReadU8(at, false, true) === 0xf3 && target(at) === to);
  let rows = {}, installed = { grip: 1, brake: 1 }, mode = 0, steer = 0;

  // The setting an earlier start of this script left in the game, 0 when there is none, -1 when the code is someone else's.
  function left() {
    if (steering()) return 0;
    return MODES.findIndex((m) => m.rate && STEER.every(([at], n) => mem.ReadU8(at, false, true) === 0xf3 && target(at) === RATES[m.rate] + n * TO_KEY));
  }
  const kept = () => (store ? store(KEPT_MODE, 0, 0) - 1 : -1);                // the last setting, -1 = nothing kept
  function known() {
    const pe = int(0x3c);
    if (!BUILDS[int(pe + 8)] || int(pe + 0x50) !== IMAGE_SIZE) return false;
    const m = left();
    return m === 0 || (m > 0 && kept() === m);
  }
  function loaded() {                                       // the loader writes each row's own number first
    for (const i of [0, SENTINEL, 42, 120, ROWS - 1]) if (int(TABLE + i * ROW) !== i || !(float(TABLE + i * ROW + MASS) > 0)) return false;
    return true;
  }
  const read = (i) => { const r = {}; for (const f of FIELDS) r[f] = float(TABLE + i * ROW + f); return r; };
  const usable = (i, r) => int(TABLE + i * ROW) === i && float(TABLE + i * ROW + MASS) >= 500 && !(int(TABLE + i * ROW + MODEL_FLAGS) & NO_CAR) &&
    r[GRIP] > 0.1 && r[GRIP] < 5 && r[SLIDE] > 0 && r[SLIDE] <= 2 && r[BALANCE] > 0.1 && r[BALANCE] < 0.9 && r[LOCK] > 1 && r[LOCK] < 90 && r[TURN_MASS] > 0;
  const equal = (a, b) => FIELDS.every((f) => f32(a[f]) === f32(b[f]));
  const remember = (i, r) => {
    rows[i] = { base: r, set: MODES.map((m) => tuned(r, m, installed)) };
    if (store) FIELDS.forEach((f, k) => { real[0] = r[f]; store(i * FIELDS.length + k, word[0], 1); });
  };
  const first = (i) => { const r = {}; FIELDS.forEach((f, k) => { word[0] = store(i * FIELDS.length + k, 0, 0); r[f] = real[0]; }); return r; };

  function begin() {
    const m = left(), again = m > 0;
    const grip = again ? first(SENTINEL)[GRIP] : float(TABLE + SENTINEL * ROW + GRIP);
    if (Math.abs(grip - 0.6) < 0.003) installed = { grip: 0.92, brake: 0.95 };
    rows = {}; steer = again ? MODES[m].rate : 0;
    for (let i = 0; i < ROWS; i++) {
      let r = read(i);
      if (again) { const old = first(i); if (equal(r, tuned(old, MODES[m], installed))) r = old; }       // ours, unless the game filled it again
      if (usable(i, r)) remember(i, r);
    }
    return Object.keys(rows).length;
  }
  const put = (i, r) => { for (const f of FIELDS) mem.WriteFloat(TABLE + i * ROW + f, r[f], false, true); };
  function setSteering(rate) {
    if (rate === steer) return;
    STEER.forEach(([at, original], n) => mem.WriteI32(at + 4, (rate ? RATES[rate] + n * TO_KEY : original) - at - 8, true, true));
    steer = rate;
  }
  function set(want) {
    for (const i in rows) put(i, rows[i].set[want]);
    setSteering(MODES[want].rate || 0);
    mode = want;
    if (store) store(KEPT_MODE, want + 1, 1);
  }
  // The game may fill the table again (new game): take those numbers as the new starting point.
  function keep() {
    if (!loaded()) return 0;
    let n = 0;
    for (const i of Object.keys(rows).map(Number)) {
      const now = read(i);
      if (equal(now, rows[i].set[mode])) continue;
      if (!usable(i, now)) continue;
      remember(i, now); put(i, rows[i].set[mode]); n++;
    }
    return n;
  }
  function driven() {                                       // the player's car and its row, or null
    const ped = pointer(PLAYERS + mem.ReadU8(FOCUS, false, true) * PLAYER_SIZE, true);
    if (!ped || !(mem.ReadU32(ped + PED_FLAGS, false, false) & IN_CAR)) return null;
    const car = pointer(ped + PED_CAR, false);
    if (!car) return null;
    const base = pointer(car, false) - CAR_VTABLE;          // only plain cars have this table of functions
    if (base <= 0 || base % 0x10000) return null;
    const at = pointer(car + CAR_HANDLING, false) - base - TABLE, i = at / ROW;
    return Number.isInteger(i) && rows[i] ? { car, i } : null;
  }
  // A car copies its turning resistance from the table when it is made, so the player's own car needs it separately.
  function ownCar() {
    const own = driven();
    if (!own) return false;
    const { car, i } = own;
    const now = mem.ReadFloat(car + CAR_TURN_MASS, false, false), to = f32(rows[i].set[mode][TURN_MASS]);
    if (now === to || !rows[i].set.some((r) => f32(r[TURN_MASS]) === now)) return false;
    mem.WriteFloat(car + CAR_TURN_MASS, to, false, false);
    return true;
  }
  // Grip, steering lock and spring of the player's car as if no setting was on, for the own model.
  function numbers() {
    const own = driven();
    if (!own) return [0, 0, 0];
    const row = rows[own.i].base;
    return [row[GRIP] / installed.grip, row[LOCK], row[SPRING]].map((v) => Math.round(v * 10000));
  }
  return { known, kept, loaded, begin, set, keep, ownCar, numbers, mode: () => mode, sport: () => installed.grip !== 1 };
}

function imported(name, path) {
  const lib = DynamicLibrary.Load(path);
  return Memory.Fn.X64I32((lib.getProcedure || lib.GetProcedure).bind(lib)(name));
}
function ownModel() {
  const name = "modlab_gta_handling.dll", dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\" + name, "CLEO\\" + name, name]) {
    try { return { drive: imported("modlab_drive", p), store: imported("modlab_keep", p) }; } catch (e) { /* the next path */ }
  }
  log("ModLab handling: " + name + " not found, no own driving model");
  return { drive: () => -1, store: null };
}

// The menus F2 and F4 (modlab_gta_menu.addon64): an order comes from there once, and it shows what this script tells. No menu: no orders.
function menuLink(channel) {
  const name = "modlab_gta_menu.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  let f = null;
  for (const p of [dir + "\\..\\" + name, name]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib);
      const found = ["modlab_order", "modlab_tell", "modlab_item", "modlab_menu_open"].map((n) => get(n));
      if (found.every((a) => a)) { f = found.map((a) => Memory.Fn.X64I32(a)); break; }       // an older menu does not have them
    } catch (e) { /* the next path */ }
  }
  if (!f) log("ModLab: no menu with orders found (channel " + channel + ")");
  const [order, put, item, open] = f || [() => 0, () => 0, () => 0, () => 0];
  order(channel);               // what was asked before this script started again no longer counts
  let told, at = 0;
  return {
    order: () => order(channel),
    open: () => open() !== 0,
    tell(state) {               // also the sign of life, so again twice a second
      const t = Date.now();
      if (state === told && t >= at && t - at < 500) return;
      put(channel, state); told = state; at = t;
    },
    list(names) {               // four letters at a time
      item(channel, -1, 0, 0);
      names.forEach((s, i) => {
        for (let p = 0; p < 12 && p * 4 < s.length; p++) {
          let v = 0;
          for (let k = 0; k < 4; k++) v |= (s.charCodeAt(p * 4 + k) & 255 || 0) << (8 * k);
          item(channel, i, p, v);
        }
      });
    },
  };
}

function main() {
  const { drive, store } = ownModel(), game = makeHandling(Memory, store);
  if (!game.known()) { log("ModLab handling: unknown game version or other code than expected, nothing changed"); return; }
  while (!game.loaded()) wait(500);
  const last = game.kept(), start = last < 0 ? START : last, cars = game.begin();
  if (cars < 100) { log("ModLab handling: only " + cars + " cars recognised, nothing changed"); return; }
  const menu = menuLink(1);
  game.set(start);
  log("ModLab handling: " + cars + " cars, " + (game.sport() ? "level Sport taken into account, " : "") + "setting " + MODES[start].name + (last < 0 ? "" : ", started again"));
  let ticks = 0, off = store ? store(KEPT_OFF, 0, 0) === 1 : false, own = drive(off ? 0 : 1, ...game.numbers()) === 1;
  let cannot = !own && !off;
  log("ModLab handling: own driving model " + (own ? "ON" : off ? "OFF" : "not possible"));
  while (true) {
    wait(50);
    const order = menu.order();        // 1: own model on or off, 10 and up: a setting of the game's model
    if (order === 1) {
      const answer = drive(own ? 0 : 1, ...game.numbers());
      own = answer === 1; cannot = answer < 0;
      if (store && answer >= 0) store(KEPT_OFF, own ? 0 : 1, 1);
      const state = answer < 0 ? "not possible" : own ? "ON" : "OFF";
      showTextBox("Own driving model: " + state);
      log("ModLab handling: own driving model " + state);
    } else if (MODES[order - 10]) {
      game.set(order - 10);
      showTextBox("Handling: " + MODES[game.mode()].name);
      log("ModLab handling: setting " + MODES[game.mode()].name);
    }
    menu.tell((cannot ? 2 : own ? 1 : 0) + 10 * game.mode());
    if (++ticks % 20 === 0) { const n = game.keep(); if (n) log("ModLab handling: " + n + " cars were read again by the game"); }
    game.ownCar();
    if (own) drive(1, ...game.numbers());                  // also shows the DLL that the script still runs
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { MODES, FIELDS, BUILDS, TO_KEY, ROW, makeHandling };
else main();
