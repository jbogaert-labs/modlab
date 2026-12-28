// Test van het CLEO Redux-brugscript (cleo/modlab-menu.js) zonder game: native(), DynamicLibrary en Memory zijn
// nagebootst. Controleert per opdracht welke scriptcommando's met welke argumenten worden aangeroepen, en dat de
// namen bestaan in de commandolijst van de game (test/commands.json, uit de Sanny Builder-bibliotheek).
//   node addons/gta-menu/test/bridge_test.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "..", "cleo", "modlab-menu.js"), "utf8");
const known = JSON.parse(fs.readFileSync(path.join(__dirname, "commands.json"), "utf8"));
let fails = 0;
function check(cond, name) {
  console.log((cond ? "OK   " : "FOUT ") + name);
  if (!cond) fails++;
}

function sandbox(state) {
  const calls = [];
  const ctx = {
    MODLAB_TEST: true, console, Math, String, JSON,
    log: (m) => state.logs.push(String(m)),
    wait: () => {},
    native: (name, ...args) => {
      calls.push([name, ...args]);
      if (!known[state.game].includes(name)) throw new Error("onbekend commando in " + state.game + ": " + name);
      switch (name) {
        case "GET_PLAYER_CHAR": return 7;
        case "GET_CHAR_COORDINATES": return { x: 10, y: 20, z: 5 };
        case "GET_CAR_COORDINATES": return { x: 11, y: 21, z: 6 };
        case "GET_CAR_HEADING": return 45;
        case "GET_TIME_OF_DAY": return { hours: 14, minutes: 30 };
        case "GET_CHAR_HEADING": return state.heading;
        case "IS_CHAR_IN_ANY_CAR": return state.inCar;
        case "STORE_CAR_CHAR_IS_IN_NO_SAVE": return 33;
        case "HAS_MODEL_LOADED": return state.loads-- <= 0;
        case "CREATE_CAR": return 44;
        case "STORE_WANTED_LEVEL": return 2;
        case "GET_CAR_SPEED": return 10;
        case "GET_CAR_MODEL": return 411;
        case "GET_CAR_HEALTH": return 950;
        case "GET_PAD_STATE": return 200;
        case "IS_BUTTON_PRESSED": return true;
        case "GET_GROUND_Z_FOR_3D_COORD": return 12;
        case "GET_CHAR_HEALTH": return 87;
        case "GET_CHAR_MODEL": return state.model || 0;
        case "IS_PLAYER_PLAYING": return !state.dead;
        default: return undefined;
      }
    },
  };
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  return { M: ctx.MODLAB, calls, ctx };
}

function fresh(game, extra) {
  const state = Object.assign({ game, heading: 90, inCar: false, loads: 2, logs: [] }, extra || {});
  return { state, ...sandbox(state) };
}

// ------------------------------------------------------------------ host
{
  const { M } = fresh("sa");
  check(M.hostCode("gta3_unreal") === 1 && M.hostCode("vc") === 2 && M.hostCode("SA_UNREAL") === 3 && M.hostCode("bully") === 0,
        "host herkend (gta3/vc/sa, ook _unreal)");
}

// ------------------------------------------------------------------ opdrachten
const hosts = { gta3: 1, vc: 2, sa: 3 };
for (const game of ["gta3", "vc", "sa"]) {
  const t = fresh(game);
  const g = t.M.makeGame(hosts[game]);
  const C = t.M.CMD, E = t.M.ERR;

  t.calls.length = 0;
  check(g.execute(C.SPAWN, [400, 1, 0, 0]) === E.OK, game + ": auto spawnen lukt");
  const create = t.calls.find((c) => c[0] === "CREATE_CAR");
  // heading 90 graden: 6 m voor de speler = x - 6, y + 0
  check(create && create[1] === 400 && Math.abs(create[2] - 4) < 1e-9 && Math.abs(create[3] - 20) < 1e-9 && create[4] === 6,
        game + ": auto 6 m voor de speler, iets boven de grond " + JSON.stringify(create));
  const names = t.calls.map((c) => c[0]);
  // de auto zelf blijft van het script (niet MARK_CAR_AS_NO_LONGER_NEEDED): anders kan de game het nummer hergebruiken en
  // zou 'opruimen' een andere auto weghalen; het menu houdt er hoogstens 30 bij
  check(names.indexOf("REQUEST_MODEL") < names.indexOf("CREATE_CAR") && names.includes("WARP_CHAR_INTO_CAR") &&
        !names.includes("MARK_CAR_AS_NO_LONGER_NEEDED") && names.includes("MARK_MODEL_AS_NO_LONGER_NEEDED"),
        game + ": model eerst geladen, instappen, daarna vrijgegeven");
  check(names.filter((n) => n === "HAS_MODEL_LOADED").length > 1 && !names.includes("LOAD_ALL_MODELS_NOW"),
        game + ": voertuig zonder LOAD_ALL_MODELS_NOW (laat de DE crashen), wel gewacht tot het geladen is");

  t.calls.length = 0;
  g.execute(C.SPAWN, [400, 0, 0, 0]);
  check(!t.calls.some((c) => c[0] === "WARP_CHAR_INTO_CAR"), game + ": zonder instappen geen warp");

  // al in een auto: eerst eruit en wachten, dan pas in de nieuwe; anders blijft de camera op de oude auto staan
  check(!names.includes("WARP_CHAR_FROM_CAR_TO_COORD"), game + ": te voet spawnen: niet eerst uitstappen");
  t.state.inCar = true;
  t.calls.length = 0;
  t.ctx.wait = (ms) => t.calls.push(["wait", ms]);
  check(g.execute(C.SPAWN, [400, 1, 0, 0]) === E.OK, game + ": spawnen vanuit een auto lukt");
  const order = t.calls.map((c) => c[0]);
  const out = order.indexOf("WARP_CHAR_FROM_CAR_TO_COORD"), into = order.indexOf("WARP_CHAR_INTO_CAR");
  check(out >= 0 && order[out + 1] === "wait" && t.calls[out + 1][1] >= 50 && into > out + 1 && t.calls[into][2] === 44 &&
        order.indexOf("RESTORE_CAMERA_JUMPCUT") > into,
        game + ": vanuit een auto: uitstappen, wachten, instappen, camera herstellen");
  t.calls.length = 0;
  g.execute(C.SPAWN, [400, 0, 0, 0]);
  check(!t.calls.some((c) => c[0].startsWith("WARP_CHAR")), game + ": in een auto zonder instappen: blijven zitten");
  t.state.inCar = false;
  t.ctx.wait = () => {};

  const t2 = fresh(game, { loads: 1000 });
  check(t2.M.makeGame(hosts[game]).execute(C.SPAWN, [400, 0, 0, 0]) === E.MODEL &&
        !t2.calls.some((c) => c[0] === "CREATE_CAR"), game + ": model laadt niet -> geen auto, foutcode MODEL");

  t.calls.length = 0;
  check(g.execute(C.CAR_FIX, []) === E.NO_CAR, game + ": repareren zonder auto -> NO_CAR");
  t.state.inCar = true;
  g.execute(C.CAR_FIX, []);
  check(t.calls.some((c) => c[0] === (game === "sa" ? "FIX_CAR" : "SET_CAR_HEALTH")), game + ": repareren met het juiste commando");
  const boost = g.execute(C.CAR_BOOST, []);
  check(game === "gta3" ? boost === E.UNSUPPORTED : t.calls.some((c) => c[0] === "SET_CAR_FORWARD_SPEED" && c[2] === 25),
        game + ": boost (GTA III: niet ondersteund)");
  t.state.inCar = false;

  t.calls.length = 0;
  g.execute(C.WANTED_ADD, []);
  check(t.calls.some((c) => c[0] === "ALTER_WANTED_LEVEL" && c[2] === 3), game + ": wanted +1");
  g.execute(C.NEVER_WANTED, [1]);
  check(t.calls.some((c) => c[0] === "SET_MAX_WANTED_LEVEL" && c[1] === 0), game + ": nooit wanted");
  g.execute(C.GOD, [1]);
  check(t.calls.some((c) => c[0] === "SET_CHAR_PROOFS" && c.slice(2).every((x) => x === true)), game + ": onkwetsbaar");
  g.execute(C.TRAFFIC, [0]);
  g.execute(C.TIMESCALE, [50]);
  check(t.calls.some((c) => c[0] === "SET_CAR_DENSITY_MULTIPLIER" && c[1] === 0) &&
        t.calls.some((c) => c[0] === "SET_TIME_SCALE" && c[1] === 0.5), game + ": verkeer en slow motion");

  t.calls.length = 0;
  g.execute(C.WEAPON, [24, 348, 500]);
  check(t.calls.some((c) => c[0] === "GIVE_WEAPON_TO_CHAR" && c[2] === 24) &&
        !t.calls.some((c) => c[0] === "LOAD_ALL_MODELS_NOW"),
        game + ": wapen zonder LOAD_ALL_MODELS_NOW (laat de DE crashen)");

  t.calls.length = 0;
  g.execute(C.TELEPORT, [12345, -6789, t.M.NO_Z, 0]);
  const tp = t.calls.find((c) => c[0] === "SET_CHAR_COORDINATES");
  check(tp && tp[2] === 123.45 && tp[3] === -67.89 && tp[4] === 13, game + ": teleport zoekt de grond " + JSON.stringify(tp));
  g.execute(C.UP, [5]);
  check(t.calls.some((c) => c[0] === "SET_CHAR_COORDINATES" && c[4] === 10), game + ": 5 m omhoog");

  t.calls.length = 0;
  g.execute(C.WEAPON, [24, 348, 300, 0]);
  const give = t.calls.find((c) => c[0] === "GIVE_WEAPON_TO_CHAR");
  check(give && give[2] === 24 && give[3] === 300 && t.calls[0][0] === "REQUEST_MODEL", game + ": wapen met model laden");
  check(g.execute(999, []) === E.UNSUPPORTED, game + ": onbekende opdracht -> UNSUPPORTED");
}

// ------------------------------------------------------------------ wachtrij en status via de add-on
{
  const t = fresh("vc");
  const queue = [[t.M.CMD.HEAL, 0, 0, 0, 0], [t.M.CMD.TIME, 21, 30, 0, 0]];
  let cur = null;
  const status = {};
  const addon = {
    next: () => { cur = queue.shift() || null; return cur ? cur[0] : 0; },
    arg: (i) => cur[1 + i],
    status: (k, v) => { status[k] = v; },
  };
  t.M.step(addon, t.M.makeGame(2), 5);
  check(t.calls.some((c) => c[0] === "SET_CHAR_HEALTH" && c[2] === 100) &&
        t.calls.some((c) => c[0] === "SET_TIME_OF_DAY" && c[1] === 21 && c[2] === 30), "wachtrij: beide opdrachten uitgevoerd");
  const S = t.M.STAT;
  check(status[S.RESULT] === t.M.CMD.TIME && status[S.ERROR] === 0 && status[S.TICK] === 5, "resultaat en tick gemeld");
  check(status[S.X] === 1000 && status[S.Y] === 2000 && status[S.Z] === 500 && status[S.HEADING] === 9000 &&
        status[S.HEALTH] === 87 && status[S.WANTED] === 2 && status[S.IN_CAR] === 0, "positie, heading, gezondheid, wanted gemeld (x100)");
}

// ------------------------------------------------------------------ uitbreidingen (alle drie de games)
for (const [game, host] of [["gta3", 1], ["vc", 2], ["sa", 3]]) {
  const t = fresh(game, { inCar: true });
  const g = t.M.makeGame(host);
  const C = t.M.CMD, E = t.M.ERR;
  const run = (cmd, ...a) => g.execute(cmd, [a[0] || 0, a[1] || 0, a[2] || 0, a[3] || 0]);
  // elk commando: geen onbekend scriptcommando voor deze game (de nep-native gooit dan) en OK of 'niet mogelijk'
  const all = ["CAR_FLIP", "CAR_EXPLODE", "CAR_DELETE", "CAR_NITRO", "CAR_DOORS", "CLEAR_SPAWNED", "STAMINA", "FAST_RELOAD",
               "POLICE_IGNORE", "ALL_IGNORE", "MAX_HEALTH", "SUICIDE", "NO_WEAPONS", "FREEZE_TIME", "CLEAR_CARS", "FIRES", "RESPRAYS"];
  const res = {};
  for (const n of all) res[n] = run(C[n], 1);
  check(Object.values(res).every((r) => r === E.OK || r === E.UNSUPPORTED) && !t.state.logs.some((l) => l.includes("onbekend")),
        game + ": alle nieuwe opdrachten bestaan in deze game of melden 'niet mogelijk' " + JSON.stringify(res));
  check(!t.calls.some((c) => c[0] === "LOAD_ALL_MODELS_NOW"), game + ": geen enkele opdracht laadt modellen gedwongen");
  check((res.CAR_NITRO === E.OK) === (game === "sa") && (res.MAX_HEALTH === E.OK) === (game !== "gta3"),
        game + ": nitro alleen SA, meer max. gezondheid niet in GTA III");
  for (const s of [1, 2, 3, 4, 5]) run(C.STATS, s);
  check((t.calls.some((c) => c[0] === "SET_FLOAT_STAT" && c[1] === 23 && c[2] === 1000) &&
         t.calls.some((c) => c[0] === "SET_INT_STAT" && c[1] === 160 && c[2] === 1000)) === (game === "sa"),
        game + ": statistieken alleen in SA");
  check(!t.calls.some((c) => c[0] === "BUILD_PLAYER_MODEL"), game + ": lichaam niet meteen opgebouwd");
}
{
  // spieren en vet: het lichaam pas opbouwen als de game even niets laadt (anders crasht de engine)
  const start = (extra) => {
    const t = fresh("sa", Object.assign({ loading: 0 }, extra));
    const L = 0x1f0f0000000;
    const mem = { 0x3c: 0x100, 0x108: t.state.stamp || 0x66fc70b2, 0x150: 0x5ca4400, 0xb1190d: t.state.code || 0x04cd1237, 0x56b0a08: -0x10000000, 0x56b0a0c: 0x1f0 };
    if (t.state.epic) { delete mem[0xb1190d]; mem[0xb11efd] = 0x04cd0d17; mem[0x56b0a50] = mem[0x56b0a08]; mem[0x56b0a54] = mem[0x56b0a0c]; delete mem[0x56b0a08]; }
    t.ctx.Memory = { ReadI32: (a, vp, ib) => {
      if (ib && a in mem) return mem[a];
      if (!ib && a === L) return t.state.kind || (t.state.epic ? 0x3a485568 : 0x3a4853f0);
      if (!ib && (a === L + 0x2b0 || a === L + 0x2b4)) return a === L + 0x2b0 ? t.state.loading : 0;
      throw new Error("onverwacht adres " + a.toString(16));
    } };
    const g = t.M.makeGame(3);
    let tick = 0;
    const rounds = (n) => { while (n--) g.report({ status: () => {} }, ++tick); };
    const built = () => t.calls.filter((c) => c[0] === "BUILD_PLAYER_MODEL").length;
    g.execute(t.M.CMD.STATS, [1, 0, 0, 0]);
    return { t, g, rounds, built };
  };
  {   // de bouw van de Epic Games Store: andere plaatsen
    const b = start({ stamp: 0x66fc8849, epic: true });
    b.rounds(60);
    check(b.built() === 1, "lichaam: ook in de bouw van Epic");
  }
  let b = start();
  b.rounds(9);
  const early = b.built();
  b.rounds(50);
  check(early === 0 && b.built() === 1, "lichaam: na een halve seconde zonder laden, en maar een keer");
  b = start({ loading: 3 });
  b.rounds(300);
  const busy = b.built();
  b.t.state.loading = 0;
  b.rounds(1);
  check(busy === 0 && b.built() === 1, "lichaam: nooit tijdens het laden; na 12 s op het eerste vrije moment");
  b = start();
  b.rounds(8); b.t.state.loading = 1; b.rounds(1); b.t.state.loading = 0; b.rounds(9);
  const again = b.built();
  b.rounds(1);
  check(again === 0 && b.built() === 1, "lichaam: laadt er tussendoor iets, dan begint het wachten opnieuw");
  b = start({ dead: true });
  b.rounds(300);
  const dead = b.built();
  b.t.state.dead = false;
  b.rounds(1);
  check(dead === 0 && b.built() === 1, "lichaam: niet terwijl de speler dood of gearresteerd is");
  b = start({ model: 248 });
  b.rounds(300);
  check(b.built() === 0, "lichaam: alleen voor CJ, niet voor een ander personage");
  for (const extra of [{ stamp: 1 }, { code: 0x04cd1037 }, { kind: 0x1234 }]) {
    b = start(extra);
    b.rounds(300);
    check(b.built() === 0, "lichaam: onbekende game-versie of lader -> nooit opbouwen " + JSON.stringify(extra));
  }
}
{
  // opruimen: tot 30 gespawnde auto's, de oudste gaat weg, de auto waarin je zit blijft
  const t = fresh("sa", { loads: 0 });
  let next = 100;
  const orig = t.ctx.native;
  t.ctx.native = (n, ...a) => (n === "CREATE_CAR" ? (orig(n, ...a), next++) : orig(n, ...a));
  const g = t.M.makeGame(3);
  for (let i = 0; i < 32; i++) g.execute(t.M.CMD.SPAWN, [400, 0, 0, 0]);
  const del = t.calls.filter((c) => c[0] === "DELETE_CAR").map((c) => c[1]);
  check(del.length === 2 && del[0] === 100 && del[1] === 101, "spawnen: boven 30 verdwijnt de oudste " + JSON.stringify(del));
  g.execute(t.M.CMD.CLEAR_SPAWNED, [0, 0, 0, 0]);
  check(t.calls.filter((c) => c[0] === "DELETE_CAR").length === 32, "opruimen: alle gespawnde auto's weg");
}

// ------------------------------------------------------------------ satellietkaart (alle drie de games)
for (const [game, host] of [["gta3", 1], ["vc", 2], ["sa", 3]]) {
  const t = fresh(game);
  const C = t.M.CMD;
  const queue = [[C.SAT_BEGIN, 30, 0, 0, 0], [C.SAT_CAM, 150000, -20000, 75000, 7], [C.SAT_END, 0, 0, 0, 0]];
  let cur = null;
  const status = {};
  const reported = [];
  const addon = {
    next: () => { cur = queue.shift() || null; return cur ? cur[0] : 0; },
    arg: (i) => cur[1 + i],
    status: (k, v) => { status[k] = v; reported.push(k); },
  };
  t.M.step(addon, t.M.makeGame(host), 1);   // gooit als een commando in deze game niet bestaat
  const cam = t.calls.find((c) => c[0] === "SET_FIXED_CAMERA_POSITION");
  const look = t.calls.find((c) => c[0] === "POINT_CAMERA_AT_POINT");
  check(cam && cam[1] === 1500 && cam[2] === -200 && cam[3] === 12 + 750, game + ": camera boven het vak, 750 m boven de grond");
  check(look && look[1] === 1500 && look[2] > -200 && look[2] < -199 && look[3] === 12 && look[4] === 2,
        game + ": recht naar beneden (noorden boven), jump cut");
  check(status[t.M.STAT.SAT] === 7 && !reported.includes(t.M.STAT.RESULT), game + ": volgnummer gemeld, geen melding per vak");
  check(t.calls.some((c) => c[0] === "DISPLAY_RADAR" && c[1] === false) && t.calls.some((c) => c[0] === "DISPLAY_RADAR" && c[1] === true) &&
        t.calls.some((c) => c[0] === "SET_PLAYER_CONTROL" && c[2] === true) &&
        t.calls.filter((c) => c[0] === "SET_CHAR_COORDINATES").pop()[2] === 10, game + ": radar/controle terug en speler terug op zijn plek");
  const put = t.calls.filter((c) => c[0] === "SET_CHAR_COORDINATES")[1];
  check(put && put[4] === 30, game + ": speler boven het water geparkeerd (niet verdrinken) " + JSON.stringify(put));
  {
    // tussen twee vakken: elke ronde terug op zijn plek (III kent geen vastzetten; zonder grond zou hij wegzakken)
    const g = t.M.makeGame(host), seen = t.calls.length;
    g.execute(C.SAT_CAM, [150000, -20000, 75000, 9]);
    const before = t.calls.length;
    g.report(addon, 3);
    g.report(addon, 4);
    const held = t.calls.slice(before).filter((c) => c[0] === "SET_CHAR_COORDINATES");
    check(held.length === 2 && held.every((c) => c[2] === 1500 && c[3] === -200 && c[4] === 30), game + ": speler blijft boven het vak hangen");
    g.execute(C.SAT_END, [0, 0, 0, 0]);
    const end = t.calls.slice(before);
    check(end.findLastIndex((c) => c[0] === "SET_CHAR_COORDINATES") < end.findLastIndex((c) => c[0] === "SET_CHAR_PROOFS"),
          game + ": pas na het terugzetten weer kwetsbaar");
    const after = t.calls.length;
    g.report(addon, 5);
    check(!t.calls.slice(after).some((c) => c[0] === "SET_CHAR_COORDINATES"), game + ": na de opname niet meer vastgehouden");
    t.calls.length = seen;
  }
  check(t.calls.some((c) => c[0] === "CAMERA_SET_LERP_FOV" && c[1] === 30) === (game === "sa") &&
        t.calls.some((c) => c[0] === "DISPLAY_HUD") === (game === "sa"), game + ": FOV en HUD alleen waar de game ze kent");
  // dood/gearresteerd: vak niet uitvoeren, fout DEAD melden
  t.calls.length = 0;
  t.state.dead = true;
  queue.push([C.SAT_CAM, 150000, -20000, 75000, 8]);
  t.M.step(addon, t.M.makeGame(host), 2);
  check(!t.calls.some((c) => c[0] === "SET_FIXED_CAMERA_POSITION") && status[t.M.STAT.ERROR] === t.M.ERR.DEAD &&
        status[t.M.STAT.RESULT] === C.SAT_CAM && status[t.M.STAT.SAT] === 8, game + ": speler dood -> geen vak, fout DEAD");
  t.state.dead = false;
}

// ------------------------------------------------------------------ add-on laden via Dylib
{
  const t = fresh("sa");
  const loaded = [];
  t.ctx.DynamicLibrary = {
    Load: (p) => { loaded.push(p); return p.includes("..") && p.includes("\\") ? { getProcedure: (n) => 0x1000 + n.length } : null; },
  };
  const fnCalls = [];
  t.ctx.Memory = { Fn: { X64I32: (addr) => (...a) => { fnCalls.push([addr, ...a]); return 3; } } };
  const addon = t.M.loadAddon("C:\\Games\\SA\\Gameface\\Binaries\\Win64\\CLEO");
  check(addon && loaded[0].endsWith("CLEO\\..\\modlab_gta_menu.addon64"), "add-on gevonden naast de CLEO-map");
  addon.hello();
  addon.status(2, 12.7);
  check(fnCalls[0][1] === t.M.BRIDGE_VERSION && fnCalls[1][1] === 2 && fnCalls[1][2] === 12, "functies van de add-on aangeroepen, status als geheel getal");
  t.ctx.DynamicLibrary = { Load: () => null };
  check(t.M.loadAddon("x") === null, "zonder add-on: null (het script probeert later opnieuw)");
}

// ------------------------------------------------------------------ telemetrie voor de geluidsopname
for (const [game, host] of [["gta3", 1], ["vc", 2], ["sa", 3]]) {
  for (const inCar of [true, false]) {
    const t = fresh(game, { inCar });
    const status = {};
    t.M.makeGame(host).report({ status: (k, v) => { status[k] = v; } }, 1);
    const S = t.M.STAT;
    if (inCar)
      check(status[S.IN_CAR] === 1 && status[S.SPEED] === 1000 && status[S.MODEL] === 411 && status[S.CAR_HEALTH] === 950 &&
            status[S.THROTTLE] === (game === "vc" ? 255 : 200) && status[S.BRAKE] === status[S.THROTTLE],
            game + ": in een auto snelheid, model, schade, gas en rem gemeld");
    else
      check(status[S.IN_CAR] === 0 && status[S.SPEED] === 0 && status[S.THROTTLE] === 0 && !t.calls.some((c) => c[0] === "GET_PAD_STATE"),
            game + ": te voet nullen, geen knoppen gelezen");
  }
}

console.log();
console.log(fails ? fails + " FOUT(EN)" : "ALLES OK");
process.exit(fails ? 1 : 0);
