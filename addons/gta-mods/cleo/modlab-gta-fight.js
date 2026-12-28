// ModLab GTA fighting styles: with bare fists, K goes to the next fighting style; F2 > Fighting style chooses one. San Andreas DE only.
//
// Uses the moves the game already has. The game itself only uses a learned style while aiming at somebody, so while a style is
// chosen two bytes in the code for the buttons of the player make the normal punch use it too. Nobody else runs that code.
// The style is part of a save. So the own style of CJ is kept in three unused bits next to it, and put back inside buildings
// (that is where the save disks are) and whenever nothing is chosen. A save made with a style on repairs itself here.
// Before removing this script, save inside a building: an autosave outside may hold the chosen style.
const TIME_STAMP = 0x66fc70b2, IMAGE_SIZE = 0x5ca4400;      // SanAndreas.exe this was measured in
// The Epic Games Store has another build of the same version, with the same code and data at other places: [from, how far, there].
const EPIC_STAMP = 0x66fc8849, EPIC = [[0x53eb720, 8, 0x53eb740], [0x136005c, 1, 0x135f98c], [0x136068d, 1, 0x135ffbd], [0x531b458, 0x40, 0x531b428]];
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
const PLAYER = 0x53eb720, STYLE = 0xa2d, MOVES = 0xa2e;     // pointer to the player; two bytes in him
const TASKS = 0x5e8, ATTACK = 0x30, FIGHT_KIND = 0xd950, FIGHT_KIND_EPIC = 0xd648, ANIM = 0x28, COMBO = 0x38, MOVE = 0x39;   // his attack task; end of its vtable address when that is a fist fight; in it: is a move playing, of which style, which one
const PATCHES = [[0x136005c, 0x94, 0x96], [0x136068d, 0x0b, 0x0c]];            // place, normal, "use the style"
// The knees of kickboxing: the third move may follow after 26/30 s instead of 1.6 s, and then does 20 damage instead of a deadly 200.
// Place, normal, ours; the time as the bits of a float.
const TIMES = [[0x531b458, 0x3fccccce, 0x3f5ddddf]];
const KNEE_DAMAGE = [0x531b48f, 200, 20];
const BLOCKS = ["FIGHT_B", "FIGHT_C", "FIGHT_D", "FIGHT_E"];
const KEY_K = 0x4b, ALL_MOVES = 15, ATTACKING = [4, 16];
const STANDARD = 4, BOXING = 5, KUNG_FU = 6, KNEES = 7, KICKS = 15, ELBOWS = 16;
const KNOWN = [STANDARD, BOXING, KUNG_FU, KNEES, KICKS, ELBOWS], BITS = [0x10, 0x20, 0x80];

// A combo is three moves, and the game looks up the style again for every move: [BOXING, KNEES, KUNG_FU] is the first move of
// boxing, the second of kickboxing and the third of kung fu. KICKS has no third move:
// after its second one the next click starts a new combo, in the style that stands third. More combos: they take turns.
const all = (style) => [style, style, style];
const STYLES = [
  { name: "Own style" },
  { name: "Boxing", use: [all(BOXING)] },
  { name: "Kickboxing", use: [[BOXING, BOXING, KUNG_FU], [KNEES, BOXING, BOXING]] },
  { name: "Karate", use: [all(KUNG_FU)] },
  { name: "Taekwondo", use: [[KNEES, KUNG_FU, KUNG_FU], all(KUNG_FU)] },
  { name: "MMA", use: [[BOXING, KNEES, KNEES], [KNEES, BOXING, KUNG_FU]] },
];

function makeWorld(mem) {
  const byte = (a, rel) => mem.ReadU8(a, false, rel), put = (a, v, rel) => mem.WriteU8(a, v, rel, rel);
  const pointer = (a, rel) => (mem.ReadI32(a, false, rel) >>> 0) + mem.ReadI32(a + 4, false, rel) * 2 ** 32;
  function known() {
    const pe = mem.ReadI32(0x3c, false, true);
    return [TIME_STAMP, EPIC_STAMP].includes(mem.ReadI32(pe + 8, false, true)) && mem.ReadI32(pe + 0x50, false, true) === IMAGE_SIZE
      && PATCHES.every(([a, off, on]) => [off, on].includes(byte(a, true)));
  }
  function patch(on) {
    for (const p of PATCHES) { const v = p[on ? 2 : 1]; if (byte(p[0], true) !== v) put(p[0], v, true); }
    const [from, to] = on ? [1, 2] : [2, 1];                // other numbers than these are not ours
    for (const t of TIMES) if (mem.ReadI32(t[0], false, true) === t[from]) mem.WriteI32(t[0], t[to], false, true);
    if (byte(KNEE_DAMAGE[0], true) === KNEE_DAMAGE[from]) mem.WriteU8(KNEE_DAMAGE[0], KNEE_DAMAGE[to], false, true);
  }
  const player = () => { const p = pointer(PLAYER, true); return p > 0x10000 ? p : 0; };
  const read = (p) => ({ style: byte(p + STYLE, false), moves: byte(p + MOVES, false) });
  function write(p, to) {
    const is = read(p);
    if (is.style !== to.style) put(p + STYLE, to.style, false);
    if (is.moves !== to.moves) put(p + MOVES, to.moves, false);
  }
  function move(p) {            // 0, 1 or 2 in a combo, otherwise -1 (nothing, blocking, on the ground, while running)
    const tasks = pointer(p + TASKS, false), t = tasks > 0x10000 ? pointer(tasks + ATTACK, false) : 0;
    if (t < 0x10000 || (mem.ReadI32(t, false, false) & 0xffff) !== (mem.epic ? FIGHT_KIND_EPIC : FIGHT_KIND) || !pointer(t + ANIM, false)) return -1;
    const combo = byte(t + COMBO, false), n = byte(t + MOVE, false);
    return combo >= ATTACKING[0] && combo <= ATTACKING[1] && n < 3 ? n : -1;
  }
  return { known, patch, player, read, write, move };
}

// The own style in three bits: 0 is "nothing kept", so a save without this script reads as it is.
const keep = (style) => { const n = KNOWN.indexOf(style) + 1; return BITS.reduce((m, b, i) => (n >> i & 1 ? m | b : m), 0); };
const kept = (moves) => KNOWN[BITS.reduce((n, b, i) => (moves & b ? n | 1 << i : n), 0) - 1];

function makeFight(nat, world, say, note) {
  const chosen = {};                                        // by model number, this session only
  let was = -1, turn = 0, moves = ALL_MOVES, seen = 0, hinted = false, block = 0, held = 0;
  const me = () => nat("GET_PLAYER_CHAR", 0), model = () => nat("GET_CHAR_MODEL", me()), styleOf = (m) => STYLES[chosen[m] || 0];

  function fists() {
    const c = me();
    return nat("GET_CURRENT_CHAR_WEAPON", c) <= 1 && !nat("IS_CHAR_IN_ANY_CAR", c);         // 1: brass knuckles
  }
  // The moves have to be in memory before the first punch, or that one is the ordinary punch. Ask for each block once, also when
  // it is there already: that keeps it there. After that one a frame, in case the game let it go.
  function ready() {
    block = (block + 1) % BLOCKS.length;
    if (held < BLOCKS.length) held++; else if (nat("HAS_ANIMATION_LOADED", BLOCKS[block])) return;
    nat("REQUEST_ANIMATION", BLOCKS[block]);
  }
  function forget() { if (held) for (const b of BLOCKS) nat("REMOVE_ANIMATION", b); held = 0; }

  function check() {            // every frame; true while a style is on
    const p = nat("IS_PLAYER_PLAYING", 0) ? world.player() : 0;
    if (!p) { world.patch(false); held = 0; return false; }      // dead or another save: the game let the blocks go
    const who = model(), is = world.read(p), mine = kept(is.moves);
    if (!mine) moves = is.moves;
    const own = { style: mine || is.style, moves: mine ? moves & ALL_MOVES : is.moves };
    // A gym teaches a style: that is the new own style, and it is what he wants to see now.
    if (seen && own.style !== seen && [BOXING, KUNG_FU, KNEES].includes(own.style)) { chosen[who] = 0; note("learned style " + own.style); }
    seen = own.style;
    const { use } = styleOf(who);
    if (!use || !fists() || nat("GET_AREA_VISIBLE") !== 0 || !KNOWN.includes(own.style)) {
      world.patch(false);
      world.write(p, own);
      was = -1;
      if (!use) forget();
      return false;
    }
    // Set the style for the move that comes next. After the last move, or when he stops halfway, it is the turn of the next combo.
    const n = world.move(p);
    if (was >= 0 && (n < 0 || n < was)) turn++;
    was = n;
    const style = n === 2 ? use[(turn + 1) % use.length][0] : use[turn % use.length][n + 1];
    world.write(p, { style, moves: ALL_MOVES | keep(own.style) });
    ready();
    world.patch(true);
    return true;
  }
  function next(to) {           // to: the number of a style, from the menu
    if (!nat("IS_PLAYER_PLAYING", 0) || !fists()) { if (to !== undefined) say("Put your weapon away first"); return; }   // K does nothing with a weapon in the hand
    if (nat("GET_AREA_VISIBLE") !== 0) { say("Inside buildings you fight in the style you learned"); return; }
    const who = model();
    chosen[who] = to !== undefined ? to : ((chosen[who] || 0) + 1) % STYLES.length;
    turn = 0;
    say("Fighting style: " + styleOf(who).name);
    note(styleOf(who).name);
  }
  function hint() {
    if (hinted || nat("GET_AREA_VISIBLE") !== 0 || !nat("IS_PLAYER_CONTROL_ON", 0) || !nat("IS_PLAYER_TARGETTING_ANYTHING", 0) || !fists()) return;
    hinted = true;
    say("Press K to choose a fighting style");
  }
  function off() {              // everything as the game made it
    world.patch(false);
    const p = world.player(), mine = p && kept(world.read(p).moves);
    if (mine) world.write(p, { style: mine, moves: moves & ALL_MOVES });
  }
  const state = () => (nat("IS_PLAYER_PLAYING", 0) ? chosen[model()] || 0 : 0);
  return { check, next, hint, off, state };
}

function pressedKey() {
  const lib = DynamicLibrary.Load("user32.dll");
  const f = Memory.Fn.X64I32((lib.getProcedure || lib.GetProcedure).call(lib, "GetAsyncKeyState"));
  return (key) => (f(key) & 0x8000) !== 0;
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
  const world = makeWorld(placed(Memory));
  if (!world.known()) { log("ModLab fight: unknown game version, nothing done"); return; }
  const note = (s) => log("ModLab fight: " + s);
  const fight = makeFight(native, world, (s) => showTextBox(s), note), pressed = pressedKey(), menu = menuLink(4);
  let was = true;
  menu.list(STYLES.map((s) => s.name));
  note("ready");
  while (true) {
    wait(0);
    try {
      const down = pressed(KEY_K), hit = down && !was;
      was = down;
      const order = menu.order();         // 1 and up: that style
      if (STYLES[order - 1]) fight.next(order - 1); else if (hit && !menu.open()) fight.next();
      menu.tell(fight.state());
      fight.check();
      fight.hint();
    } catch (e) {
      note("stopped: " + e);
      try { fight.off(); } catch (x) { note("not undone: " + x); }
      return;
    }
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) globalThis.MODLAB = { placed, makeWorld, makeFight, keep, kept, STYLES };
else main();
