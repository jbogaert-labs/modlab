// ModLab GTA build mode: walls, floors, stairs and roofs on one square grid, made of wooden fence panels that San Andreas already has.
//
// F2 switches it on and off. The keys only work while it is on, on foot and with no menu open.
// Every edit is one shape from a fixed list: a wall has 3 x 3 squares, a floor, a stair and a roof have 2 x 2. Other choices are refused.
// Pieces have hit points. The game itself takes health from the panels (bullets, blows, cars, explosions, from anybody); this script reads it
// and adds it up per piece. A piece that no longer rests on the ground, straight or through others, falls apart too.
// Everything is removed and the models are released in a mission, a building, a fade, after a death, a switch of character or another save:
// the game writes objects of a script into a save.
// A build key takes a piece in the hand, the left mouse button places it, the right one or another weapon puts it away. While a piece is in the hand or
// is being edited the character does not shoot (a command of the game) and does not hit (two bytes in the program, put back right after). While the mode is
// on, the digits 1 to 3 do not choose a weapon in the game itself (also two bytes, put back when the mode goes off). The mouse wheel
// chooses another piece while one is in the hand; the game does not change the weapon then (a command of the game). With the weapon back it does again.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x51beae0, 0x5c000, 0x51beae0], [0x521c91c, 4, 0x521af80], [0x572b578, 24, 0x572b5a0],
  [0x1159972, 4, 0x1159252], [0x11f31d3, 4, 0x11f2ab3], [0x5709d54, 4, 0x5709d94]];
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
const OBJECT_POOL = 0x572b588, TABLE = 0x572b578, TABLE_READS = 260, LOW = 80;     // objects; the collision table, as in the city traffic
// East or north of 3050 the game leaves a loose object out of its lists ("Add out of range"), so it is not drawn and nothing touches it.
// Those lists repeat every 800 m. So a panel is made a number of times 800 m back and then gets its real place (as for the loose weapons, seen in the game).
const THING = { size: 0x248, kind: 0x7f48, kindEpic: 0x7f40, place: 8, matrix: 0x18, drawn: 0x20, model: 0x3a, inMatrix: 0x30 }, EDGE = 3000, REPEAT = 800;
const inside = (v) => (v < EDGE ? v : v - REPEAT * Math.ceil((v - EDGE + 0.01) / REPEAT));
const BLOWS = 0x1159972, BLOWS_FREE = 0x850f, BLOWS_HELD = 0xe990;                 // "no blow if the player has no control" -> "no blow"; same length, same target
const DIGITS = 0x11f31d3, DIGITS_FREE = 0x840f, DIGITS_HELD = 0xe990;               // "skip the keys for weapon slot 1, 2 and 3 if they are not allowed now" -> "skip them"; the same trick
const WHEEL = 0x5709d54;                                    // notches of the mouse wheel in this picture, up is above 0; the game itself reads "wheel up" and "wheel down" from it
const CHANNEL = 13;                                         // of the F2 menu: order 1 on or off, 2 remove everything, 3 standard keys, 1001 to 1008 choose a key; its list has the names of the keys; state: 1 = on, plus 10 for every piece

// ---------------------------------------------------------------------------------------------------------- settings
const C = 4.6, T = C / 3, Q = C / 2;                        // metres: a cell of the grid, a square of a wall, a square of a floor
const HP = { wall: 400, floor: 400, stair: 400, roof: 300 };          // a pistol bullet is about 25
const MOST = { pieces: 60, parts: 160, levels: 8, spare: 0.25, spareLeast: 60 };   // spare: part of the object table of the game that stays free
const REACH = 16, FAR = 200, LOOK_UP = 30, LOOK_DOWN = -45, FALLS = 3, CHECKS = 40, SPLINTERS = 1.5;
const KEYS = { wall: 0x31, floor: 0x32, stair: 0x33, roof: 0x34, place: 0x42, turn: 0x52, edit: 0x58, remove: 0x2e };   // 1 2 3 4 B R X Delete; the player can change them

// Panels: model number, half sizes (long, thick, high) and where their middle lies, from the collision of the game.
const PLANK = { model: 1446, half: [2.336, 0.0825, 0.8095], mid: [0.017, 0.0145, 0.0025] };     // DYN_F_R_WOOD_4, a wooden fence
const PALLET = { model: 1448, half: [0.595, 0.535, 0.07], mid: [0, 0, 0] };                      // DYN_CRATE_1, a pallet lying flat
const MODELS = [PLANK, PALLET];

// ---------------------------------------------------------------------------------------------------------- shapes
const add = (a, b, f = 1) => a.map((v, i) => v + f * b[i]), mul = (a, f) => a.map((v) => v * f);
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const UP = [0, 0, 1], WAYS = [[0, 1, 0], [-1, 0, 0], [0, -1, 0], [1, 0, 0]], HALF = Math.SQRT1_2;    // north, west, south, east, like a heading
const rightOf = (f) => [f[1], -f[0], 0], along = (axis) => (axis ? [0, 1, 0] : [1, 0, 0]);
// A panel with its middle at c, its long side along x and its high side along z (both of length 1, square to each other).
const panel = (kind, c, x, z) => ({ kind, c, x, z });
// The game turns first around y, then x, then z. Degrees.
function angles(p) {
  const y = cross(p.z, p.x), d = 180 / Math.PI, s = Math.max(-1, Math.min(1, y[2]));
  if (Math.abs(s) > 0.9999) return [90 * Math.sign(s), 0, Math.atan2(p.x[1], p.x[0]) * d];
  return [Math.asin(s) * d, Math.atan2(-p.x[2], p.z[2]) * d, Math.atan2(-y[0], y[1]) * d];
}
const originOf = (p) => { const y = cross(p.z, p.x), m = p.kind.mid; return add(add(add(p.c, p.x, -m[0]), y, -m[1]), p.z, -m[2]); };

const FLUSH = PLANK.half[2], ROWS3 = [FLUSH, C / 2, C - FLUSH];       // middles of three panels next to each other over a whole cell
const has = (mask, i) => ((mask >> i) & 1) === 1, bits = (list) => list.reduce((m, i) => m | (1 << i), 0);

// Wall: square row * 3 + column, row 0 below, column 0 at the low side of the axis. What stays is made of whole rows and whole columns, and for a
// corner that is cut away of one slanting panel. mask = the squares that are gone.
const CUTS = [[0, 1, 3], [2, 1, 5], [6, 3, 7], [8, 7, 5]].map((q) => ({ mask: bits(q), low: q[0] < 3, left: q[0] % 3 === 0 }));
function wallPlan(mask) {
  const rows = [0, 1, 2].filter((r) => ![0, 1, 2].some((c) => has(mask, r * 3 + c))), cols = [0, 1, 2].filter((c) => ![0, 1, 2].some((r) => has(mask, r * 3 + c)));
  if (!mask) return { rows, cols: [] };
  const cut = CUTS.find((q) => q.mask === mask);
  if (cut) return { rows, cols, cut };
  if (!rows.length && !cols.length) return null;
  for (let i = 0; i < 9; i++) if (!has(mask, i) && !rows.includes(Math.floor(i / 3)) && !cols.includes(i % 3)) return null;
  if (!cols.length && rows.some((r, i) => r !== i)) return null;                        // it has to stand on something
  if (!rows.length && cols.length === 2 && cols[1] - cols[0] === 2) return null;        // two loose posts
  return { rows, cols };
}
function wallParts(axis, mask) {
  const plan = wallPlan(mask), u = along(axis), n = cross(UP, u), out = [];
  const at = (side, high, off) => add(add(mul(u, side - C / 2), UP, high), n, off);
  for (const r of plan.rows) out.push(panel(PLANK, at(C / 2, ROWS3[r], r === 1 ? 0.012 : 0), u, UP));
  for (const c of plan.cols) out.push(panel(PLANK, at(ROWS3[c], C / 2, c === 1 ? 0.036 : 0.024), UP, mul(u, -1)));
  if (plan.cut) {
    const up = plan.cut.low === plan.cut.left ? -1 : 1, x = add(mul(u, HALF), UP, HALF * up);
    const z = add(mul(u, -HALF * up), UP, HALF), away = plan.cut.low ? 0.16 : -0.16;       // a little away from the cut, or a hole stays behind it
    out.push(panel(PLANK, add(at(C / 2, C / 2, -0.012), z, away), x, z));
  }
  return out;
}
// Floor: square y * 2 + x.
const HALVES = [{ gone: 0b0011, axis: 0, side: 1 }, { gone: 0b1100, axis: 0, side: -1 }, { gone: 0b0101, axis: 1, side: 1 }, { gone: 0b1010, axis: 1, side: -1 }];
const count = (m) => { let n = 0; for (; m; m &= m - 1) n++; return n; };
const floorOk = (mask) => mask === 0 || count(mask) === 1 || count(mask) === 3 || HALVES.some((h) => h.gone === mask);
function floorHalf(h, off) {
  const x = along(h.axis), y = along(1 - h.axis);
  return [C / 2 - FLUSH, FLUSH].map((d, i) => panel(PLANK, add(mul(y, h.side * d), UP, off + i * 0.012), x, y));
}
function floorParts(mask) {
  if (!mask) return ROWS3.map((d, i) => panel(PLANK, [0, d - C / 2, i === 1 ? -0.012 : 0], along(0), along(1)));
  const half = HALVES.find((h) => h.gone === mask);
  if (half) return floorHalf(half, 0);
  const one = [0, 1, 2, 3].find((i) => has(count(mask) === 1 ? mask : ~mask, i)), sx = one & 1 ? 1 : -1, sy = one & 2 ? 1 : -1;
  if (count(mask) === 1) return [...floorHalf(HALVES.find((h) => h.axis === 0 && h.side === -sy), 0), ...floorHalf(HALVES.find((h) => h.axis === 1 && h.side === -sx), -0.024)];
  const [a, b] = PALLET.half, far = 3 * Q / 4;                // the "small triangle": three pallets in steps, San Andreas has no triangle
  return [[Q - a, Q - b], [far - Q / 2, Q - b], [Q - a, far - Q / 2]].map(([x, y], i) => panel(PALLET, [sx * x, sy * y, i * 0.012], [1, 0, 0], UP));
}
// Stair and roof: square far * 2 + right, seen in the direction it was placed (a stair goes up to the far side, the ridge of a roof lies across).
const SLOPE = C * Math.SQRT2;
function stairParts(way, mask) {
  const f = WAYS[way], r = rightOf(f), s = add(mul(f, HALF), UP, HALF), n = cross(s, r), from = mul(f, -C / 2);
  if (!mask) return [0, 1, 2, 3].map((i) => panel(PLANK, add(from, s, ((i + 0.5) * SLOPE) / 4), r, s));
  const side = mask === 0b0101 ? 1 : -1, out = [];
  for (const [i, d] of [C / 2 - FLUSH, FLUSH].entries()) for (const [k, l] of [PLANK.half[0], SLOPE - PLANK.half[0]].entries()) {
    out.push(panel(PLANK, add(add(add(from, s, l), r, side * d), n, 0.012 * (i * 2 + k)), s, mul(r, -1)));
  }
  return out;
}
function roofParts(way, mask) {
  const out = [], f = WAYS[way];
  for (const far of [0, 1]) {
    if (has(mask, far * 2)) continue;
    const g = mul(f, far ? -1 : 1), s = add(mul(g, HALF), UP, HALF);
    for (const i of [0, 1]) out.push(panel(PLANK, add(mul(g, -C / 2), s, ((i + 0.5) * SLOPE) / 4), rightOf(g), s));
  }
  return out;
}
const KINDS = {
  wall: { squares: 9, ok: (m) => wallPlan(m) !== null, parts: (p, m) => wallParts(p.axis, m) },
  floor: { squares: 4, ok: floorOk, parts: (p, m) => floorParts(m) },
  stair: { squares: 4, ok: (m) => [0, 0b0101, 0b1010].includes(m), parts: (p, m) => stairParts(p.way, m) },
  roof: { squares: 4, ok: (m) => [0, 0b0011, 0b1100].includes(m), parts: (p, m) => roofParts(p.way, m) },
};

// ---------------------------------------------------------------------------------------------------------- grid
// A place: kind, cell x and y, level, and axis (wall) or way (stair, roof). A wall lies on the low side of its cell: axis 0 along x, 1 along y.
const middle = (p, base) => [(p.x + (p.kind === "wall" && p.axis ? 0 : 0.5)) * C, (p.y + (p.kind === "wall" && !p.axis ? 0 : 0.5)) * C, base + p.level * C];
const slot = (p) => [p.kind === "wall" ? "w" + p.axis : p.kind === "floor" ? "f" : "v", p.x, p.y, p.level].join();
// The sides of cells that it touches; pieces with one in common hold each other.
function edges(p) {
  const { x, y, level: l } = p, e = (a, i, j, k) => a + "," + i + "," + j + "," + k;      // a: 0 along x, 1 along y, 2 upright
  if (p.kind === "wall") return p.axis ? [e(1, x, y, l), e(1, x, y, l + 1), e(2, x, y, l), e(2, x, y + 1, l)] : [e(0, x, y, l), e(0, x, y, l + 1), e(2, x, y, l), e(2, x + 1, y, l)];
  const side = (way, k) => [e(0, x, y + 1, k), e(1, x, y, k), e(0, x, y, k), e(1, x + 1, y, k)][way];
  if (p.kind === "stair") return [side((p.way + 2) % 4, l), side(p.way, l + 1)];
  return [0, 1, 2, 3].map((w) => side(w, l));
}
// Where a line from `from` in direction `dir` meets a piece: { d, square } or null.
function meet(p, base, from, dir) {
  const o = middle(p, base), planes = [], f = WAYS[p.way || 0], r = rightOf(f);
  if (p.kind === "wall") planes.push([o, cross(UP, along(p.axis)), along(p.axis), UP, 0, C]);
  else if (p.kind === "floor") planes.push([o, UP, [1, 0, 0], [0, 1, 0], -C / 2, C / 2]);
  else if (p.kind === "stair") { const s = add(f, UP); planes.push([add(o, f, -C / 2), cross(s, r), r, s, 0, C]); }
  else for (const far of [0, 1]) { const g = mul(f, far ? -1 : 1), s = add(g, UP); planes.push([add(o, g, -C / 2), cross(s, r), r, s, 0, C / 2, far]); }
  let best = null;
  for (const [at, n, u, v, low, high, far] of planes) {
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], down = dot(dir, n);
    if (Math.abs(down) < 1e-6) continue;
    const d = dot(add(at, from, -1), n) / down, h = add(add(from, dir, d), at, -1), a = dot(h, u) + C / 2, b = dot(h, v) / dot(v, v);
    if (d < 0 || a < 0 || a >= C || b < low || b >= high || (best && best.d <= d)) continue;
    const square = p.kind === "wall" ? Math.floor(b / T) * 3 + Math.floor(a / T) : (far !== undefined ? far : Math.floor((b - low) / Q)) * 2 + Math.floor(a / Q);
    best = { d, square };
  }
  return best;
}
// The middle of a square, for the marks while editing.
function spot(p, base, i) {
  const o = middle(p, base), f = WAYS[p.way || 0], r = rightOf(f);
  if (p.kind === "wall") return add(add(o, along(p.axis), ((i % 3) - 1) * T), UP, (Math.floor(i / 3) + 0.5) * T);
  if (p.kind === "floor") return add(o, [((i & 1) - 0.5) * Q, ((i >> 1) - 0.5) * Q, 0.15]);
  const far = (i >> 1) - 0.5;
  return add(add(add(o, r, ((i & 1) - 0.5) * Q), f, far * Q), UP, p.kind === "roof" ? C / 4 : C / 2 + far * Q);
}
// The four corners of where a piece will come.
function corners(p, base) {
  const o = middle(p, base), f = WAYS[p.way || 0], r = rightOf(f), out = [];
  for (const a of [-C / 2, C / 2]) for (const b of [0, 1]) {
    if (p.kind === "wall") out.push(add(add(o, along(p.axis), a), UP, b * C));
    else out.push(add(add(add(o, r, a), f, (b - 0.5) * C), UP, p.kind === "stair" ? b * C : 0.1));
  }
  return out;
}

// ---------------------------------------------------------------------------------------------------------- the game
function makeWorld(mem) {
  const known = () => {
    const pe = mem.ReadI32(0x3c, false, true), code = (at) => mem.ReadI32(at, false, true) & 0xffff;
    return [TIME_STAMP, EPIC_STAMP].includes(mem.ReadI32(pe + 8, false, true)) && mem.ReadI32(pe + 0x50, false, true) === IMAGE_SIZE &&
      [BLOWS_FREE, BLOWS_HELD].includes(code(BLOWS)) && [DIGITS_FREE, DIGITS_HELD].includes(code(DIGITS));     // another build of the same version has other code here
  };
  const inMission = () => {
    const offset = mem.ReadI32(MISSION_FLAG, false, true);
    return offset > 0 && offset < MISSION_FLAG - SCRIPT_SPACE && mem.ReadI32(SCRIPT_SPACE + offset, false, true) === 1;
  };
  const pointer = (at, image) => {
    const lo = mem.ReadI32(at, false, image) >>> 0, hi = mem.ReadI32(at + 4, false, image);
    return hi > 0 && hi < 0x7fff ? hi * 0x100000000 + lo : 0;
  };
  function room() {                                         // objects that we may still make
    const p = pointer(OBJECT_POOL, true), flags = p && pointer(p + 8, false), size = p ? mem.ReadI32(p + 16, false, false) : 0;
    if (!flags || size < 100 || size > 20000) return 0;
    let free = 0;
    for (let i = 0; i < size; i++) if (mem.ReadU8(flags + i, false, false) >= 0x80) free++;
    return free - Math.max(MOST.spareLeast, Math.ceil(size * MOST.spare));
  }
  let tally = null, free = null;
  function tableRoom() {                                    // free places at the last full count, null = not known; a part per call
    const p = pointer(TABLE, true), flags = p && pointer(p + 8, false), size = p ? mem.ReadI32(p + 16, false, false) : 0;
    if (!flags || size < 1000 || size > 65536) { tally = null; return (free = null); }
    if (!tally || tally.flags !== flags || tally.size !== size) { tally = { flags, size, at: 0, free: 0 }; free = null; }
    for (let n = 0; n < TABLE_READS && tally.at + 3 < size; n++, tally.at += 4) {
      const v = mem.ReadI32(flags + tally.at, false, false);
      tally.free += ((v >>> 7) & 1) + ((v >>> 15) & 1) + ((v >>> 23) & 1) + (v >>> 31);
    }
    if (tally.at + 3 >= size) { free = tally.free; tally.at = 0; tally.free = 0; }
    return free;
  }
  const real = new Float32Array(1), whole = new Int32Array(real.buffer);
  const wheel = () => { whole[0] = mem.ReadI32(WHEEL, false, true); const v = real[0]; return Math.abs(v) < 100 ? v : 0; };
  // An object of ours in the memory of the game; 0 when the number does not belong to it.
  const number = (a) => { whole[0] = mem.ReadI32(a, false, false); return real[0]; }, put = (a, v) => { real[0] = v; mem.WriteI32(a, whole[0], false, false); };
  function thing(id, model) {
    const p = pointer(OBJECT_POOL, true), list = p && pointer(p, false), flags = p && pointer(p + 8, false), i = id >> 8;
    if (!list || !flags || i < 0 || i >= mem.ReadI32(p + 16, false, false) || mem.ReadU8(flags + i, false, false) !== (id & 0xff)) return 0;
    const at = list + i * THING.size;
    return mem.ReadU16(at + THING.model, false, false) === model && mem.ReadU16(at, false, false) === (mem.epic ? THING.kindEpic : THING.kind) ? at : 0;
  }
  const drawn = (id, model) => { const at = thing(id, model); return at !== 0 && pointer(at + THING.drawn, false) !== 0; };
  function move(id, model, from, to) {                      // only while it is not drawn yet and really is where it was made
    const at = thing(id, model);
    if (!at || pointer(at + THING.drawn, false) !== 0) return false;
    const m = pointer(at + THING.matrix, false), p = m ? m + THING.inMatrix : at + THING.place;
    if (!(Math.abs(number(p) - from[0]) < 0.5 && Math.abs(number(p + 4) - from[1]) < 0.5)) return false;
    put(p, to[0]); put(p + 4, to[1]);
    return true;
  }
  // Two bytes of the program, only touched if there is what we know.
  function swap(at, want, other) {
    const now = mem.ReadI32(at, false, true) & 0xffff;
    if (now === other) mem.WriteU16(at, want, true, true);
    return now === other || now === want;
  }
  const blows = (free) => (free ? swap(BLOWS, BLOWS_FREE, BLOWS_HELD) : swap(BLOWS, BLOWS_HELD, BLOWS_FREE));                 // may the player hit with fists, a bat or a knife?
  const digits = (free) => (free ? swap(DIGITS, DIGITS_FREE, DIGITS_HELD) : swap(DIGITS, DIGITS_HELD, DIGITS_FREE));       // may 1, 2 and 3 choose a weapon?
  return { known, inMission, room, tableRoom, blows, digits, move, drawn, wheel };
}

// ---------------------------------------------------------------------------------------------------------- building
// nat = native(), world = above, say = text for the player, note = line in the log, key = name of the key of an action
function makeBuilder(nat, world, say, note, key) {
  let on = false, hand = false, weapon = 0, own = 0, mine = [], back = null, sampled = 0, pressedAt = -10, locked = false, grip = false, paint = null, wiped = 0, trail = null, rolled = 0, rolledAt = 0, leak = 0, was = { left: true, right: true }, again = 0, calm = false, seen = 0, kind = "wall", turn = 0, pieces = [], falling = [], broken = [], edit = null, asked = false, who = -1, check = 0, looked = 0, last = 0, nextId = 1, groups = 1, watched = null;
  const STEPS = 12;
  const FAR_OFF = "the objects of the game are not as measured";
  const me = () => nat("GET_PLAYER_CHAR", 0), partCount = () => pieces.reduce((n, p) => n + p.parts.length, 0) + broken.length;
  const list = (v) => (Array.isArray(v) ? v : [v.x, v.y, v.z]);

  // ---- models
  function ask() { if (!asked) { for (const m of MODELS) nat("REQUEST_MODEL", m.model); asked = true; } }
  const loaded = () => asked && MODELS.every((m) => nat("HAS_MODEL_LOADED", m.model));
  function release() { if (asked) { for (const m of MODELS) nat("MARK_MODEL_AS_NO_LONGER_NEEDED", m.model); asked = false; } }

  // ---- objects. A number can belong to something else after another save was loaded, so look before deleting.
  function ours(o) {
    if (!nat("DOES_OBJECT_EXIST", o.id) || nat("GET_OBJECT_MODEL", o.id) !== o.model) return false;
    const c = list(nat("GET_OBJECT_COORDINATES", o.id));
    return Math.hypot(c[0] - o.at[0], c[1] - o.at[1], c[2] - o.at[2]) < 1;
  }
  const wipe = (o) => { if (ours(o)) nat("DELETE_OBJECT", o.id); };
  function make(p, base, mask) {
    const made = [], o = middle(p, base);
    try {
      for (const q of KINDS[p.kind].parts(p, mask)) {
        const at = add(o, originOf(q)), turned = angles(q), from = [inside(at[0]), inside(at[1]), at[2]], id = nat("CREATE_OBJECT_NO_OFFSET", q.kind.model, ...from);
        if (!(id > 0)) throw new Error("the game made no object");
        const part = { id, model: q.kind.model, at: from, health: 0 };
        made.push(part);
        nat("SET_OBJECT_ROTATION", id, ...turned);
        nat("FREEZE_OBJECT_POSITION", id, true);
        part.health = nat("GET_OBJECT_HEALTH", id);
        if (from[0] !== at[0] || from[1] !== at[1]) {       // last, because turning takes it out of the lists again
          if (!world.move(id, part.model, from, at)) throw new Error(FAR_OFF);
          part.at = at;
        }
      }
    } catch (e) { made.forEach(wipe); throw e; }
    watched = { made, until: last + 2, what: p.kind };
    return made;
  }

  // ---- what holds what
  const inGroup = (g) => pieces.filter((p) => p.group === g);
  function loose() {                                        // pieces with no way to the ground
    const by = new Map(), held = new Set(pieces.filter((p) => p.grounded)), todo = [...held];
    for (const p of pieces) for (const e of p.edges) { const k = p.group + ":" + e; if (!by.has(k)) by.set(k, []); by.get(k).push(p); }
    while (todo.length) { const p = todo.pop(); for (const e of p.edges) for (const q of by.get(p.group + ":" + e)) if (!held.has(q)) { held.add(q); todo.push(q); } }
    return pieces.filter((p) => !held.has(p));
  }
  function onGround(p, base, group) {
    if (pieces.some((q) => q.group === group && q.x === p.x && q.y === p.y && q.level < p.level)) return false;      // that may be our own floor
    const [x, y, z] = middle(p, base), g = nat("GET_GROUND_Z_FOR_3D_COORD", x, y, z + 2);
    return g !== 0 && Math.abs(g - z) <= 2;
  }
  function drop(p, t, quiet) {                              // quiet: without splinters
    pieces = pieces.filter((q) => q !== p); falling = falling.filter((q) => q !== p);
    if (edit && edit.piece === p) edit = null;
    for (const o of p.parts) {
      if (!ours(o)) continue;
      if (quiet) { nat("DELETE_OBJECT", o.id); continue; }
      nat("SET_OBJECT_COLLISION", o.id, false);
      if (!nat("HAS_OBJECT_BEEN_DAMAGED", o.id)) nat("BREAK_OBJECT", o.id, 1);
      broken.push({ ...o, until: t + SPLINTERS });
    }
    for (const q of loose()) if (!falling.includes(q)) falling.push(q);
  }
  function clear() {
    const all = [...pieces.flatMap((p) => p.parts), ...broken];
    pieces = []; falling = []; broken = []; edit = null; watched = null; check = 0; looked = 0;
    let wrong = null;
    for (const o of all) try { wipe(o); } catch (e) { wrong = e; }
    if (wrong) throw wrong;
  }

  // ---- where the player looks
  function view() {
    const p = list(nat("GET_CHAR_COORDINATES", me())), from = list(nat("GET_ACTIVE_CAMERA_COORDINATES")), to = list(nat("GET_ACTIVE_CAMERA_POINT_AT")), d = add(to, from, -1), l = Math.hypot(...d);
    if (!(l > 0.001)) return null;
    const dir = mul(d, 1 / l), h = (Math.atan2(-dir[0], dir[1]) * 180) / Math.PI;
    return { p, from, dir, way: ((Math.round(h / 90) % 4) + 4) % 4, pitch: (Math.asin(Math.max(-1, Math.min(1, dir[2]))) * 180) / Math.PI };
  }
  function aimed(v) {
    let best = null;
    for (const piece of pieces) {
      const o = middle(piece, piece.base);
      if (Math.hypot(o[0] - v.p[0], o[1] - v.p[1], o[2] - v.p[2]) > REACH + C) continue;
      const hit = meet(piece, piece.base, v.from, v.dir);
      if (hit && (!best || hit.d < best.d)) best = { piece, ...hit };
    }
    return best && best.d <= REACH ? best : null;
  }
  // The place for the chosen kind: near what already stands it follows that, elsewhere it starts at the feet of the player.
  function target(v) {
    const x = Math.floor(v.p[0] / C), y = Math.floor(v.p[1] / C), feet = v.p[2] - 1;
    let near = null, least = Infinity;
    for (const p of pieces) {
      const o = middle(p, p.base), d = Math.hypot(o[0] - v.p[0], o[1] - v.p[1], (o[2] - feet) / 2);
      if (Math.abs(p.x - x) <= 1 && Math.abs(p.y - y) <= 1 && d < least) { least = d; near = p; }
    }
    let base, group = near ? near.group : 0;
    if (near) base = near.base;
    else { const g = nat("GET_GROUND_Z_FOR_3D_COORD", v.p[0], v.p[1], v.p[2]); base = g !== 0 && Math.abs(g - feet) < 1.5 ? g : feet; }
    const f = WAYS[v.way], front = { x: x + f[0], y: y + f[1] }, own = { x, y }, up = v.pitch > LOOK_UP, down = v.pitch < LOOK_DOWN;
    let level = Math.floor((feet - base + 0.5) / C);
    const climbing = pieces.some((p) => p.group === group && p.kind === "stair" && p.x === x && p.y === y && p.level === level && p.way === v.way);
    let p;
    if (kind === "wall") p = { ...[{ x, y: y + 1, axis: 0 }, { x, y, axis: 1 }, { x, y, axis: 0 }, { x: x + 1, y, axis: 1 }][v.way], level: level + (up ? 1 : 0) };
    else if (kind === "floor") p = up ? { ...own, level: level + 1 } : down ? { ...own, level } : { ...front, level: level + (climbing ? 1 : 0) };
    else if (kind === "stair") p = { ...front, level: level + (climbing ? 1 : 0), way: (v.way + turn) % 4 };
    else p = { ...own, level: level + 1, way: (v.way + turn) % 4 };
    p.kind = kind;
    return { p, base, group };
  }
  function refused({ p, base, group }) {
    if (!loaded()) return "Loading the panels";
    if (world.tableRoom() === null) return "Wait a moment";
    if (world.tableRoom() < LOW) return "The game has no room left here";
    if (pieces.length >= MOST.pieces || partCount() + KINDS[p.kind].parts(p, 0).length > MOST.parts) return "That is the most you can build";
    if (p.level >= MOST.levels || p.level < -MOST.levels) return "Too high or too low";
    if (inGroup(group).some((q) => slot(q) === slot(p))) return "There is one already. Look another way, or up";
    const mine = edges(p);
    if (!onGround(p, base, group) && !inGroup(group).some((q) => !falling.includes(q) && q.edges.some((e) => mine.includes(e)))) return "Nothing to rest on";
    const c = corners(p, base), lo = [0, 1, 2].map((i) => Math.min(...c.map((q) => q[i])) - 0.1), hi = [0, 1, 2].map((i) => Math.max(...c.map((q) => q[i])) + 0.1);
    if (nat("IS_AREA_OCCUPIED", ...lo, ...hi, false, true, false, false, false)) return "A car is in the way";
    return null;
  }

  // ---- shooting and hitting: not with a piece in the hand or while editing
  function lock(want) {
    if (want === locked) return;
    locked = want;
    try { world.blows(!want); } finally { try { nat("SET_PLAYER_FIRE_BUTTON", 0, !want); } finally { nat("SET_PLAYER_CYCLE_WEAPON_BUTTON", 0, !want); } }
  }
  // The game keeps "may not shoot" and "may not change weapon" in a save. So once after every start and every load, outside missions, the player may shoot again.
  function rest(t) {
    if (t < seen - 1) calm = false;
    seen = t;
    if (!calm && !on && !locked && !forbidden()) { calm = true; world.digits(true); world.blows(true); nat("SET_PLAYER_FIRE_BUTTON", 0, true); nat("SET_PLAYER_CYCLE_WEAPON_BUTTON", 0, true); }
  }
  const armed = () => nat("GET_CURRENT_CHAR_WEAPON", me());
  // The digits also change the weapon in the game itself (1 fists, 2 pistol, 3 machine pistol). That is off in build mode; if it could not be, a change just after a key of ours is not a wish of
  // the player: building goes on, and the weapon from before comes back at the end. A change at another moment is one: that stops building.
  function sample(t) {                                      // the weapon of the player, from before a key of ours
    if (hand || edit || back || t < pressedAt + leak || (mine.length && t < sampled + 0.3)) return;
    sampled = t; mine = [mine.length ? mine[1] : armed(), armed()];
  }
  function start() { if (!hand && !edit) { own = back ? back.weapon : mine.length ? mine[0] : armed(); back = null; } weapon = armed(); }
  function restore(t) {
    if (!back) return;
    if (armed() !== back.weapon && nat("HAS_CHAR_GOT_WEAPON", me(), back.weapon)) nat("SET_CURRENT_CHAR_WEAPON", me(), back.weapon);
    if (t > pressedAt + leak) { mine = [back.weapon, back.weapon]; back = null; }
  }
  function finish() { back = { weapon: own }; restore(last); }
  function take(k) {
    start(); kind = k; hand = true;
    say("Chosen: " + ACTIONS[k] + ". Left mouse: place, right mouse: weapon back");
  }
  function away() { hand = false; edit = null; grip = false; paint = null; }

  // ---- what the keys do
  function tryMake(p, base, mask) {                         // better nothing than a piece that nobody sees
    try { return make(p, base, mask); } catch (e) { if (e.message !== FAR_OFF) throw e; note("not placed: " + FAR_OFF); say("Building does not work in this city"); return null; }
  }
  function place(v) {
    const t = target(v), why = refused(t);
    if (why) { note("not placed: " + why); return say(why); }
    if (world.room() < KINDS[t.p.kind].parts(t.p, 0).length) return say("The game has no room left here");
    const grounded = onGround(t.p, t.base, t.group);
    const parts = tryMake(t.p, t.base, 0);
    if (!parts) return;
    pieces.push({ ...t.p, id: nextId++, base: t.base, group: t.group || ++groups, grounded, edges: edges(t.p), mask: 0, hp: HP[t.p.kind], parts });
    note(t.p.kind + " placed, " + pieces.length + " pieces, at " + parts[0].at.map(Math.round).join(" "));
  }
  function editKey(v) {
    if (!edit) {
      const a = aimed(v);
      if (!a || falling.includes(a.piece)) return say("Look at one of your pieces");
      if (!loaded()) return say("Loading the panels");
      start();
      edit = { piece: a.piece, mask: a.piece.mask };
      return say("Hold the left mouse, wipe over the squares and let go. " + key("turn") + " and " + key("edit") + ": whole again");
    }
    commit();
  }
  function commit() {                                       // the chosen squares become the shape
    const { piece, mask } = edit;
    if (!KINDS[piece.kind].ok(mask)) { note(piece.kind + " not edited: squares " + mask.toString(2)); return say("That shape does not exist. Choose other squares, " + key("turn") + ": whole again"); }
    if (mask !== piece.mask) {
      const need = KINDS[piece.kind].parts(piece, mask).length;
      if (partCount() + need > MOST.parts || world.room() < need) return say("The game has no room left here");
      const fresh = tryMake(piece, piece.base, mask), old = piece.parts;
      if (!fresh) return;
      piece.parts = fresh; piece.mask = mask;
      old.forEach(wipe);
    }
    note(piece.kind + " edited: squares " + mask.toString(2));
    edit = null; grip = false; paint = null;
    if (!hand) finish();
  }
  function press(act, v, t) {
    if (act === "edit") return editKey(v);
    if (edit && !KINDS[act] && act !== "remove") {
      if (act === "turn") { edit.mask = 0; say("Whole again"); }
      else if (act === "place") { const hit = meet(edit.piece, edit.piece.base, v.from, v.dir); if (hit) edit.mask ^= 1 << hit.square; }
      return;
    }
    edit = null;                                            // another key: stop editing, nothing changes
    if (KINDS[act]) take(act);
    else if (act === "turn") { turn = (turn + 1) % 4; say(kind === "stair" || kind === "roof" ? "Turned" : "Only stairs and a roof turn"); }
    else if (act === "place") { if (hand) place(v); else say("Choose a piece first: " + ["wall", "floor", "stair", "roof"].map(key).join(", ")); }
    else if (act === "remove") { const a = aimed(v); if (a) drop(a.piece, t, true); else say("Look at one of your pieces"); }
  }

  // The wheel: down is the next piece, up the one before. Small parts of a notch (Moonlight can send those) are added up.
  function roll(t, v) {
    if (!v) { if (t > rolledAt + 0.4) rolled = 0; return; }
    if (v * rolled < 0) rolled = 0;
    rolled += v; rolledAt = t;
    if (Math.abs(rolled) < 0.99) return;
    const list = Object.keys(KINDS), step = rolled > 0 ? -1 : 1;
    rolled = 0; pressedAt = t;
    take(list[(list.indexOf(kind) + step + list.length) % list.length]); note("wheel: " + kind);
  }
  // ---- the mouse. A press that began before we listened, such as the click in the menu, does not count.
  function click(v, t, mouse) {
    const fresh = mouse.left && !was.left;
    if (!mouse.left) {                                      // hold, wipe over squares, let go, done
      const n = grip && edit && paint !== null ? wiped : 0;
      grip = false; paint = null;
      if (n) return commit();                               // a shape that does not exist: the squares stay, for the next wipe
    }
    if (mouse.right && !was.right && (hand || edit)) { note("weapon back"); away(); finish(); return say("Weapon back. Build again with " + ["wall", "floor", "stair", "roof"].map(key).join(", ")); }
    if ((hand || edit) && armed() !== weapon) {
      if (t < pressedAt + 1) { weapon = armed(); note("the game changed the weapon after a key, building goes on"); }
      else { note("another weapon"); return away(); }
    }
    if (fresh && (hand || edit)) { grip = true; wiped = 0; note(edit ? "click on a square" : "click"); }
    if (!grip) return;
    if (edit) {                                             // the first square decides: away or back; the others follow while the button is down
      const a = fresh || !trail ? v : trail;                // a quick wipe can jump over a square between two pictures
      trail = v;
      for (let i = 1; i <= STEPS; i++) {
        const mix = (p, q) => p.map((c, k) => c + ((q[k] - c) * i) / STEPS), hit = meet(edit.piece, edit.piece.base, mix(a.from, v.from), mix(a.dir, v.dir));
        if (!hit) continue;
        if (paint === null) paint = !has(edit.mask, hit.square);
        const next = paint ? edit.mask | (1 << hit.square) : edit.mask & ~(1 << hit.square);
        if (next !== edit.mask) { edit.mask = next; wiped++; }
      }
    } else if (fresh) { place(v); again = t + 0.25; }
    else if (hand && t >= again && !refused(target(v))) { place(v); again = t + 0.15; }       // keep the button down: go on building
  }

  // ---- every round
  function marks(v) {                                       // small lights, every picture again
    const light = (c, size, r, g, b) => nat("DRAW_CORONA", c[0], c[1], c[2], size, 0, 0, r, g, b);
    if (edit) {
      const hit = meet(edit.piece, edit.piece.base, v.from, v.dir);
      for (let i = 0; i < KINDS[edit.piece.kind].squares; i++) {
        const c = spot(edit.piece, edit.piece.base, i), gone = has(edit.mask, i);
        light(c, hit && hit.square === i ? 0.6 : 0.25, gone ? 255 : 60, gone ? 60 : 160, gone ? 40 : 255);
      }
      return;
    }
    if (!hand) return;
    const t = target(v), why = refused(t);
    for (const c of corners(t.p, t.base)) light(c, 0.3, why ? 255 : 60, why ? 60 : 255, 60);
  }
  function seenYet(t) {                                      // for the log: does the game draw the last piece?
    if (!watched) return;
    const { made, until, what } = watched, n = made.filter((o) => world.drawn(o.id, o.model)).length;
    if (n === made.length || t > until || t < until - 3) { note(what + ": " + n + " of " + made.length + " panels drawn"); watched = null; }
  }
  function damage(t) {
    if (t < looked + 0.05) return;                          // not at every picture
    looked = t;
    const all = pieces.flatMap((p) => p.parts.map((o) => [p, o]));
    for (let n = Math.min(CHECKS, all.length); n > 0; n--) {
      const [p, o] = all[check++ % all.length];
      if (!pieces.includes(p) || falling.includes(p)) continue;
      if (!nat("DOES_OBJECT_EXIST", o.id) || nat("HAS_OBJECT_BEEN_DAMAGED", o.id)) { note(p.kind + " broken by the game"); drop(p, t); continue; }
      const h = nat("GET_OBJECT_HEALTH", o.id);
      if (h < o.health) { p.hp -= o.health - h; note(p.kind + " hit for " + (o.health - h) + ", " + Math.max(0, p.hp) + " left"); }
      o.health = h;
      if (p.hp <= 0) drop(p, t);
    }
    if (all.length) check %= all.length;
  }
  // Why nothing of ours may be there now, or null.
  function forbidden() {
    if (!nat("IS_PLAYER_PLAYING", 0)) return "not playing";
    if (world.inMission()) return "a mission";
    if (nat("GET_AREA_VISIBLE") !== 0) return "a building";
    if (nat("GET_FADING_STATUS")) return "a fade";
    return null;
  }
  function off() { on = false; away(); try { world.digits(true); } finally { try { lock(false); } finally { release(); } } }
  // t = seconds of game time; keys = names of the keys that went down; mouse = which buttons are down; answers if it is on
  function tick(t, keys, quiet, mouse) {
    let why = forbidden();
    if (!why) { const m = nat("GET_CHAR_MODEL", me()); if (who >= 0 && m !== who) why = "another character"; who = m; }
    if (t < last - 1) why = why || "another save";
    last = t;
    if (why) {
      if (on || pieces.length || broken.length) { note("everything removed: " + why); try { clear(); } finally { off(); } }
      return false;
    }
    if (pieces.length) {
      const p = list(nat("GET_CHAR_COORDINATES", me()));
      for (const g of new Set(pieces.map((q) => q.group))) {
        if (inGroup(g).every((q) => { const o = middle(q, q.base); return Math.hypot(o[0] - p[0], o[1] - p[1]) > FAR; })) { note("left behind, removed"); for (const q of inGroup(g)) drop(q, t, true); }
      }
    }
    damage(t);
    for (const p of falling.slice(0, FALLS)) drop(p, t);
    for (const o of broken.filter((q) => t >= q.until)) wipe(o);
    broken = broken.filter((q) => t < q.until);
    seenYet(t);
    if (!on) return false;
    world.tableRoom();
    for (const k of keys) note("key " + key(k) + ": " + k);
    const stop = quiet ? "Close the menu first" : nat("IS_CHAR_IN_ANY_CAR", me()) ? "Building only works on foot" : !nat("IS_PLAYER_CONTROL_ON", 0) ? "You cannot build now" : null;
    if (stop) { if (quiet) { edit = null; grip = false; paint = null; } else away(); was = { left: true, right: true }; if (!mouse.left) lock(hand); if (keys.length) { note("key not used: " + stop); if (!quiet) say(stop); } return true; }
    const v = view();
    if (!v) return true;
    if (edit) { const o = middle(edit.piece, edit.piece.base); if (Math.hypot(o[0] - v.p[0], o[1] - v.p[1], o[2] - v.p[2]) > REACH + C) edit = null; }
    if (keys.length) pressedAt = t;
    sample(t);
    for (const k of keys) press(k, v, t);
    if (hand && !edit) roll(t, mouse.wheel || 0); else rolled = 0;
    click(v, t, mouse);
    was = { left: mouse.left, right: mouse.right };
    if (hand || edit) lock(true); else if (!mouse.left) lock(false);      // a button that is still down would shoot at once
    if (!hand && !edit) restore(t);
    marks(v);
    return true;
  }
  function toggle() {
    if (on) { const busy = hand || edit; off(); if (busy && !forbidden()) { finish(); back = null; } return say("Build mode off"); }
    const why = forbidden();
    if (why) return say("Not now: " + why);
    ask(); on = true; mine = []; back = null; pressedAt = -10; was = { left: true, right: true };
    leak = world.digits(false) ? 0 : 1;                    // seconds in which the game may still answer a digit with another weapon
    if (leak) note("the digits still choose a weapon too");
    take("wall");                                           // as in Fortnite: at once a piece in the hand, so the first click builds
    say("Build mode on. " + ["wall", "floor", "stair", "roof"].map((a) => key(a) + " " + ACTIONS[a]).join(", ") + " (or F5 to F8, or the wheel). Left mouse: place, right mouse: weapon back, " + key("edit") + ": edit, " + key("remove") + ": remove");
  }
  const state = () => ({ on, hand, locked, kind, turn, pieces, parts: partCount(), edit, falling, broken, asked });
  return { tick, rest, toggle, clear, off, state, target: () => target(view()), refused: (q) => refused(q) };
}

// ---------------------------------------------------------------------------------------------------------- keys
// Every action can get another key or mouse button while playing: the menu asks for it, the next key that goes down becomes the new one.
const ACTIONS = { wall: "wall", floor: "floor", stair: "stairs", roof: "roof", place: "place", turn: "turn", edit: "edit", remove: "remove" }, ORDER = Object.keys(ACTIONS);
const range = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i), ESC = 0x1b, WAIT = 10;      // seconds to press something
const NAMED = { 1: "Left mouse", 2: "Right mouse", 4: "Middle mouse", 5: "Mouse 4", 6: "Mouse 5", 0x08: "Backspace", 0x09: "Tab", 0x0c: "Num 5 (no NumLock)", 0x0d: "Enter", 0x13: "Pause", 0x14: "Caps Lock", 0x1b: "Esc", 0x20: "Space",
  0x21: "Page Up", 0x22: "Page Down", 0x23: "End", 0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down", 0x2c: "Print Screen", 0x2d: "Insert", 0x2e: "Delete", 0x5b: "Left Windows", 0x5c: "Right Windows", 0x5d: "Menu key",
  0x6a: "Num *", 0x6b: "Num +", 0x6c: "Num Enter", 0x6d: "Num -", 0x6e: "Num .", 0x6f: "Num /", 0x90: "Num Lock", 0x91: "Scroll Lock", 0xa0: "Left Shift", 0xa1: "Right Shift", 0xa2: "Left Ctrl", 0xa3: "Right Ctrl", 0xa4: "Left Alt", 0xa5: "Right Alt",
  0xa6: "Browser Back", 0xa7: "Browser Forward", 0xa8: "Browser Refresh", 0xa9: "Browser Stop", 0xaa: "Browser Search", 0xab: "Browser Favorites", 0xac: "Browser Home", 0xad: "Mute", 0xae: "Volume Down", 0xaf: "Volume Up",
  0xb0: "Next Track", 0xb1: "Previous Track", 0xb2: "Stop Music", 0xb3: "Play or Pause", 0xb4: "Mail key", 0xb5: "Media key", 0xb6: "App key 1", 0xb7: "App key 2" };
for (const c of [...range(0x30, 0x39), ...range(0x41, 0x5a)]) NAMED[c] = String.fromCharCode(c);
for (const c of range(0x60, 0x69)) NAMED[c] = "Num " + (c - 0x60);
for (const c of range(0x70, 0x87)) NAMED[c] = "F" + (c - 0x6f);
const LOOSE = [...range(0xba, 0xc0), ...range(0xdb, 0xdf), 0xe2];      // these print something else on every keyboard
const SECOND = { wall: 0x74, floor: 0x75, stair: 0x76, roof: 0x77 }, ROWS = [...range(0x30, 0x39), ...range(0x60, 0x69), ...LOOSE, 0xe5, 0xe7, 0xff];
const CODES = [...Object.keys(NAMED).map(Number), ...LOOSE];
// Never: left and right mouse, Esc, F1 to F4 (menus), Home (ReShade), H, J, K, V (other mods of ModLab), Print Screen and the Windows keys.
// The arrows, Enter and Backspace belong to the menu: one press too many there was taken as the new key (edit became Right).
const NEVER = [1, 2, ESC, 0x25, 0x26, 0x27, 0x28, 0x0d, 0x08, ...range(0x70, 0x73), 0x24, 0x48, 0x4a, 0x4b, 0x56, 0x2c, 0x5b, 0x5c];
// The game most likely uses these on foot. Its real settings are not readable here, so this only gives a warning. Z and Q: walking on AZERTY.
const GAMES = [..."WASDZQECFGTYNMP"].map((c) => c.charCodeAt(0)).concat(0x20, 0x09, 0x14, 0xa0, 0xa1, 0xa2, 0xa3, 0xa4, 0xa5);

// down(code) = is it pressed; letter(code) = what a loose key prints, 0 = unknown; keep = where the menu stores numbers; say = text for the player
// scan(n) = the code that the n-th key of the row above the letters gives on this keyboard
function makeKeys(down, letter, keep, say, note, scan) {
  const keys = { ...KEYS }, was = {};
  // Walking goes on while a key is being chosen: the four keys at the place of W A S D (Z Q S D on AZERTY) and Space are passed over.
  const walking = () => [scan(0x10), scan(0x1d), scan(0x1e), scan(0x1f), 0x20].filter((c) => c);
  let want = null;                                          // { action, until, held: what was already down }
  const name = (code) => { if (NAMED[code]) return NAMED[code]; const c = letter(code) & 0xffff; return c > 32 && c < 126 ? String.fromCharCode(c) : "Key " + code; };
  const names = () => ORDER.map((a) => name(keys[a]));
  const forget = () => { for (const a of ORDER) delete was[a]; };       // what is down now does not count until it was up again
  // A digit also works on the number pad and by its place on the keyboard, and the four pieces always on F5 to F8 as well.
  function codes(a) {
    const c = keys[a], more = SECOND[a] ? [SECOND[a]] : [], used = Object.values(keys);
    if (c >= 0x30 && c <= 0x39) more.push(0x60 + c - 0x30, scan(c === 0x30 ? 10 : c - 0x30));
    return [c, ...more.filter((x) => x && !used.includes(x))];
  }
  // For the log: which other keys of the rows with digits and signs arrive here at all.
  const odd = {}; let left = 30;
  function strange() {
    const ours = ORDER.flatMap(codes);
    for (const c of ROWS) { const d = down(c); if (d && odd[c] === false && left > 0 && !ours.includes(c)) { left--; note("other key: " + name(c) + " (" + c + ")"); } odd[c] = d; }
  }
  function save() { try { return ORDER.every((a, i) => keep.save(i, keys[a])); } catch (e) { note("keys not saved: " + e); return false; } }
  function load() {
    let found;
    try { found = ORDER.map((a, i) => keep.load(i)); } catch (e) { return note("keys not read: " + e); }
    if (found.every((c) => c === 0)) return;                // nothing saved yet
    if (!found.every((c) => CODES.includes(c) && !NEVER.includes(c)) || new Set(found).size !== found.length) return note("saved keys not usable: " + found.join());
    ORDER.forEach((a, i) => { keys[a] = found[i]; });
    note("keys: " + ORDER.map((a) => a + " " + name(keys[a])).join(", "));
  }
  const saved = () => (save() ? "" : ". Not saved, only until you stop the game");
  // Names of the actions whose key went down since the last call. A key that was already down when it starts does not count.
  const pressed = () => ORDER.filter((a) => { const d = codes(a).some(down), hit = d && was[a] === false; was[a] = d; return hit; });
  function reset() { want = null; Object.assign(keys, KEYS); forget(); note("standard keys"); say("Standard build keys" + saved()); }
  function choose(i, t) { if (ORDER[i]) { want = { action: ORDER[i], until: t + WAIT, held: null, again: 0 }; note("choose a key for " + ORDER[i]); } }
  function stop(text) { note("choosing: " + text); want = null; forget(); say(text); }
  const ask = (t) => { want.again = t + 2.5; say("Press a key or mouse button for: " + ACTIONS[want.action] + ". Esc: stop. Not the mouse wheel"); };
  // Every round while a key is being chosen. Answers if the keys changed.
  function listen(t, menuOpen) {
    if (menuOpen) { if (want.held) stop("Nothing changed"); else want.until = t + WAIT; return false; }
    if (want.until - t > WAIT + 1) want.until = t + WAIT;     // another save: the clock of the game went back
    const now = CODES.filter(down), { action } = want;
    if (!want.held) { want.held = now; want.until = t + WAIT; ask(t); return false; }
    const hit = now.find((c) => !want.held.includes(c));
    want.held = now;
    if (hit === undefined || walking().includes(hit)) { if (t >= want.until) stop("Nothing changed, no key arrived"); else if (t >= want.again) ask(t); return false; }
    if (hit === ESC) { stop("Nothing changed"); return false; }
    want.until = t + WAIT;
    if (NEVER.includes(hit)) { note("key refused: " + name(hit)); want.again = t + 2.5; say(name(hit) + " is not possible, it is used by the game or a menu. Press another one"); return false; }
    const other = ORDER.find((a) => a !== action && keys[a] === hit);
    if (other) keys[other] = keys[action];
    keys[action] = hit;
    stop(ACTIONS[action] + ": " + name(hit) + (other ? ". It was: " + ACTIONS[other] + ", that is now " + name(keys[other]) : GAMES.includes(hit) ? ". Careful, the game may use this key too" : "") + saved());
    note("keys: " + ORDER.map((a) => a + " " + name(keys[a])).join(", "));
    return true;
  }
  load();
  return { pressed, strange, names, reset, choose, listen, forget, busy: () => want !== null, name: (a) => name(keys[a]) };
}
function keyboard() {
  const lib = DynamicLibrary.Load("user32.dll"), get = (n) => Memory.Fn.X64I32((lib.getProcedure || lib.GetProcedure).call(lib, n)), state = get("GetAsyncKeyState"), map = get("MapVirtualKeyW");
  return { down: (c) => (state(c) & 0x8000) !== 0, letter: (c) => map(c, 2), scan: (n) => map(n + 1, 1) & 0xff };
}
// Scripts may not write files here (fs=0 in cleo.ini). A menu with modlab_load and modlab_save keeps the numbers; without them they last until the game stops.
function menuKeep(channel) {
  const file = "modlab_gta_menu.addon64", dir = typeof __dirname !== "undefined" ? __dirname : "";
  for (const p of [dir + "\\..\\" + file, file]) {
    try {
      const lib = DynamicLibrary.Load(p), get = (lib.getProcedure || lib.GetProcedure).bind(lib), a = get("modlab_load"), b = get("modlab_save");
      if (a && b) { const load = Memory.Fn.X64I32(a), save = Memory.Fn.X64I32(b); return { load: (i) => load(channel, i), save: (i, v) => save(channel, i, v) === 1 }; }
    } catch (e) { /* the next path */ }
  }
  return { load: () => 0, save: () => false };
}

// The F2 menu (modlab_gta_menu.addon64): an order comes from there once, and it shows what this script tells. No menu: no orders.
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
  const world = makeWorld(placed(Memory)), note = (s) => log("ModLab build: " + s);
  if (!world.known()) return note("unknown game version, nothing done");
  world.blows(true); world.digits(true);                    // if an earlier run of this script was cut off
  const menu = menuLink(CHANNEL), say = (s) => showTextBox(s), board = keyboard();
  const keys = makeKeys(board.down, board.letter, menuKeep(CHANNEL), say, note, board.scan), build = makeBuilder(native, world, say, note, keys.name);
  menu.list(keys.names());
  note("ready, the F2 menu switches it on");
  while (true) {
    wait(build.state().on || keys.busy() ? 0 : 50);
    try {
      build.rest(native("GET_GAME_TIMER") / 1000);
      const order = menu.order(), t = native("GET_GAME_TIMER") / 1000, s = build.state(), open = menu.open();
      if (order === 1) build.toggle();
      else if (order === 2) { build.clear(); say("Everything removed"); }
      else if (order === 3) { keys.reset(); menu.list(keys.names()); }
      else if (order > 1000) keys.choose(order - 1001, t);
      const busy = keys.busy();
      if (busy && keys.listen(t, open)) menu.list(keys.names());
      if (s.on || s.pieces.length || s.broken.length) build.tick(t, s.on ? keys.pressed() : [], open || busy, { left: board.down(1), right: board.down(2), wheel: world.wheel() });
      if (s.on && !open && !busy) keys.strange();
      const n = build.state();
      menu.tell((n.on ? 1 : 0) + 10 * n.pieces.length);
    } catch (e) {
      note("stopped: " + e);
      try { build.clear(); } catch (x) { note("not everything removed: " + x); }
      try { build.off(); } catch (x) { note("models not released: " + x); }
      return;
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makeBuilder, KINDS, MODELS, PLANK, PALLET, C, T, Q, HP, MOST, KEYS, makeKeys, ORDER, CHANNEL, LOW, FAR, angles, originOf, middle, edges, meet, spot, corners, wallPlan, floorOk, WAYS };
else main();
