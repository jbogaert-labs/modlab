// ModLab GTA-menu: brug tussen het F2-modmenu (ReShade-add-on modlab_gta_menu.addon64) en de game, voor CLEO Redux.
//
// ModLab installeert dit script als CLEO/modlab-menu[mem][dll].js in Gameface/Binaries/Win64 van GTA III, Vice City en
// San Andreas DE. De tokens [mem] en [dll] in de bestandsnaam geven het script de CLEO Redux-toestemming om een DLL te
// laden (de add-on, via de Dylib-plugin) en er functies van aan te roepen.
//
// Werking: de add-on toont het menu en zet gekozen opdrachten in een wachtrij. Dit script haalt die wachtrij elke
// 50 ms op (modlab_cmd_next / modlab_cmd_arg), voert de opdracht uit met de echte scriptcommando's van de game
// (native(...), namen uit de Sanny Builder-bibliotheek) en meldt de toestand terug (modlab_status): positie, heading,
// in een auto, gezondheid, wanted level, laatste resultaat. Alleen gehele getallen gaan heen en weer; coördinaten x100.
//
// Satellietkaart: SAT_BEGIN zet de game klaar (geen HUD/radar, speler onzichtbaar en vast, middag, zonnig, geen verkeer),
// SAT_CAM hangt de camera recht naar beneden boven (x, y) op een vaste hoogte boven de grond en meldt het volgnummer
// terug (STAT.SAT) zodra de omgeving geladen is; de add-on maakt dan de screenshot. SAT_END zet alles terug.
//
// Dezelfde codes staan in addons/gta-menu/modlab_gta_menu.cpp (enum Cmd en enum Stat). Test: addons/gta-menu/test.sh.

const BRIDGE_VERSION = 1;

const CMD = {
  SPAWN: 1, HEAL: 2, ARMOUR: 3, WANTED_CLEAR: 4, WANTED_ADD: 5, NEVER_WANTED: 6, MONEY: 7, GOD: 8,
  CAR_FIX: 9, CAR_GOD: 10, CAR_BOOST: 11, CAR_COLOR: 12, TIME: 13, WEATHER: 14, WEATHER_RELEASE: 15,
  TRAFFIC: 16, PEDS: 17, TIMESCALE: 18, TELEPORT: 19, UP: 20, WEAPON: 21, SAT_BEGIN: 22, SAT_CAM: 23, SAT_END: 24,
};
const STAT = {
  TICK: 0, HOST: 1, X: 2, Y: 3, Z: 4, HEADING: 5, IN_CAR: 6, HEALTH: 7, WANTED: 8, RESULT: 9, ERROR: 10,
  VERSION: 11, SAT: 12,
};
const ERR = { OK: 0, UNSUPPORTED: 1, FAILED: 2, NO_CAR: 3, MODEL: 4 };
const NO_Z = -100000000;   // teleport zonder hoogte: de grond zoeken

function hostCode(h) {
  h = String(h || "").toLowerCase();
  if (h.startsWith("gta3") || h.startsWith("re3")) return 1;
  if (h.startsWith("vc") || h.startsWith("revc")) return 2;
  if (h.startsWith("sa")) return 3;
  return 0;
}

// ------------------------------------------------------------------------------------------------ add-on laden
function loadAddon(dir) {
  const names = ["modlab_gta_menu.addon64"];
  const paths = [];
  if (dir) paths.push(dir + "\\..\\" + names[0], dir + "/../" + names[0]);
  paths.push(names[0]);
  for (const p of paths) {
    let lib = null;
    try { lib = DynamicLibrary.Load(p); } catch (e) { lib = null; }
    if (!lib) continue;
    const get = (lib.getProcedure || lib.GetProcedure).bind(lib);
    const f = {};
    for (const n of ["modlab_bridge_hello", "modlab_cmd_next", "modlab_cmd_arg", "modlab_status"]) {
      const a = get(n);
      if (!a) { f.missing = n; break; }
      f[n] = Memory.Fn.X64I32(a);
    }
    if (f.missing) { log("ModLab menu: functie ontbreekt in de add-on: " + f.missing); continue; }
    return {
      hello: () => f.modlab_bridge_hello(BRIDGE_VERSION),
      next: () => f.modlab_cmd_next(),
      arg: (i) => f.modlab_cmd_arg(i),
      status: (k, v) => f.modlab_status(k, v | 0),
    };
  }
  return null;
}

// ------------------------------------------------------------------------------------------------ uitvoeren
function makeGame(host) {
  const P = 0;  // speler 0
  const char = () => native("GET_PLAYER_CHAR", P);
  const inCar = (c) => !!native("IS_CHAR_IN_ANY_CAR", c);
  const car = (c) => (inCar(c) ? native("STORE_CAR_CHAR_IS_IN_NO_SAVE", c) : 0);

  function loadModel(id) {
    native("REQUEST_MODEL", id);
    for (let i = 0; i < 100; i++) {
      native("LOAD_ALL_MODELS_NOW");
      if (native("HAS_MODEL_LOADED", id)) return true;
      wait(20);
    }
    return false;
  }

  const run = {};
  run[CMD.SPAWN] = (a) => {
    const c = char();
    const p = native("GET_CHAR_COORDINATES", c);
    const h = native("GET_CHAR_HEADING", c);
    const r = (h * Math.PI) / 180;
    if (!loadModel(a[0])) return ERR.MODEL;
    const v = native("CREATE_CAR", a[0], p.x - Math.sin(r) * 6, p.y + Math.cos(r) * 6, p.z + 1);
    native("SET_CAR_HEADING", v, h);
    if (a[1]) native("WARP_CHAR_INTO_CAR", c, v);
    native("MARK_MODEL_AS_NO_LONGER_NEEDED", a[0]);
    native("MARK_CAR_AS_NO_LONGER_NEEDED", v);
    return ERR.OK;
  };
  run[CMD.HEAL] = () => { native("SET_CHAR_HEALTH", char(), 100); return ERR.OK; };
  run[CMD.ARMOUR] = () => { native("ADD_ARMOUR_TO_CHAR", char(), 100); return ERR.OK; };
  run[CMD.WANTED_CLEAR] = () => { native("CLEAR_WANTED_LEVEL", P); return ERR.OK; };
  run[CMD.WANTED_ADD] = () => {
    const w = native("STORE_WANTED_LEVEL", P);
    native("ALTER_WANTED_LEVEL", P, Math.min(6, w + 1));
    return ERR.OK;
  };
  run[CMD.NEVER_WANTED] = (a) => {
    if (a[0]) native("CLEAR_WANTED_LEVEL", P);
    native("SET_MAX_WANTED_LEVEL", a[0] ? 0 : 6);
    return ERR.OK;
  };
  run[CMD.MONEY] = (a) => { native("ADD_SCORE", P, a[0]); return ERR.OK; };
  run[CMD.GOD] = (a) => { const on = !!a[0]; native("SET_CHAR_PROOFS", char(), on, on, on, on, on); return ERR.OK; };
  run[CMD.CAR_FIX] = () => {
    const v = car(char());
    if (!v) return ERR.NO_CAR;
    if (host === 3) native("FIX_CAR", v);
    else native("SET_CAR_HEALTH", v, 1000);
    return ERR.OK;
  };
  run[CMD.CAR_GOD] = (a) => {
    const v = car(char());
    if (!v) return ERR.NO_CAR;
    const on = !!a[0];
    native("SET_CAR_PROOFS", v, on, on, on, on, on);
    return ERR.OK;
  };
  run[CMD.CAR_BOOST] = () => {
    if (host === 1) return ERR.UNSUPPORTED;   // GTA III DE kent SET_CAR_FORWARD_SPEED niet
    const v = car(char());
    if (!v) return ERR.NO_CAR;
    native("SET_CAR_FORWARD_SPEED", v, native("GET_CAR_SPEED", v) + 15);
    return ERR.OK;
  };
  run[CMD.CAR_COLOR] = (a) => {
    const v = car(char());
    if (!v) return ERR.NO_CAR;
    native("CHANGE_CAR_COLOUR", v, a[0], a[1]);
    return ERR.OK;
  };
  run[CMD.TIME] = (a) => { native("SET_TIME_OF_DAY", a[0], a[1]); return ERR.OK; };
  run[CMD.WEATHER] = (a) => { native("FORCE_WEATHER_NOW", a[0]); return ERR.OK; };
  run[CMD.WEATHER_RELEASE] = () => { native("RELEASE_WEATHER"); return ERR.OK; };
  run[CMD.TRAFFIC] = (a) => { native("SET_CAR_DENSITY_MULTIPLIER", a[0] / 100); return ERR.OK; };
  run[CMD.PEDS] = (a) => { native("SET_PED_DENSITY_MULTIPLIER", a[0] / 100); return ERR.OK; };
  run[CMD.TIMESCALE] = (a) => { native("SET_TIME_SCALE", a[0] / 100); return ERR.OK; };
  run[CMD.TELEPORT] = (a) => {
    const x = a[0] / 100, y = a[1] / 100;
    let z = a[2] / 100;
    if (a[2] === NO_Z) z = native("GET_GROUND_Z_FOR_3D_COORD", x, y, 1000) + 1;
    native("SET_CHAR_COORDINATES", char(), x, y, z);
    return ERR.OK;
  };
  run[CMD.UP] = (a) => {
    const c = char();
    const p = native("GET_CHAR_COORDINATES", c);
    native("SET_CHAR_COORDINATES", c, p.x, p.y, p.z + a[0]);
    return ERR.OK;
  };
  run[CMD.WEAPON] = (a) => {
    if (a[1] > 0 && !loadModel(a[1])) return ERR.MODEL;
    native("GIVE_WEAPON_TO_CHAR", char(), a[0], a[2] || 500);
    if (a[1] > 0) native("MARK_MODEL_AS_NO_LONGER_NEEDED", a[1]);
    return ERR.OK;
  };

  // ---------------------------------------------------------------- satellietkaart
  // Niet elke game kent elk commando (gta3_unreal heeft geen DISPLAY_HUD, FREEZE_CHAR_POSITION, REQUEST_COLLISION of
  // FOV-commando's; alleen SA kan de FOV vastzetten).
  const has = { hud: host === 3, freeze: host !== 1, collision: host !== 1, fov: host === 3 };
  let sat = null;
  function groundZ(x, y) {
    let z = native("GET_GROUND_Z_FOR_3D_COORD", x, y, 1000);
    if (!(z > -50 && z < 2000)) z = 0;   // niets gevonden (nog niet geladen): zeeniveau
    return Math.max(0, z);
  }
  run[CMD.SAT_BEGIN] = (a) => {
    const c = char();
    const p = native("GET_CHAR_COORDINATES", c);
    sat = { x: p.x, y: p.y, z: p.z, fov: a[0] > 0 ? a[0] : 0 };
    native("SET_PLAYER_CONTROL", P, false);
    native("SET_EVERYONE_IGNORE_PLAYER", P, true);
    native("DISPLAY_RADAR", false);
    if (has.hud) native("DISPLAY_HUD", false);
    native("SET_CHAR_PROOFS", c, true, true, true, true, true);
    native("SET_CHAR_VISIBLE", c, false);
    if (has.freeze) native("FREEZE_CHAR_POSITION", c, true);
    native("SET_TIME_OF_DAY", 12, 0);
    native("FORCE_WEATHER_NOW", 0);       // 0 = zonnig (SA: extra zonnig LA)
    native("SET_CAR_DENSITY_MULTIPLIER", 0);
    native("SET_PED_DENSITY_MULTIPLIER", 0);
    return ERR.OK;
  };
  run[CMD.SAT_CAM] = (a) => {
    if (!sat) run[CMD.SAT_BEGIN]([0]);
    const x = a[0] / 100, y = a[1] / 100, above = a[2] / 100;
    const c = char();
    if (has.collision) native("REQUEST_COLLISION", x, y);
    native("SET_CHAR_COORDINATES", c, x, y, 100);
    // geen LOAD_SCENE: dat dwong de DE om alles in één keer te laden en liet de engine crashen; de add-on wacht na
    // dit vak zelf tot de omgeving (en de scherpe texturen) geladen is
    wait(250);
    const gz = groundZ(x, y);
    native("SET_CHAR_COORDINATES", c, x, y, gz + 2);
    native("SET_TIME_OF_DAY", 12, 0);    // de klok loopt door
    native("SET_FIXED_CAMERA_POSITION", x, y, gz + above, 0, 0, 0);
    native("POINT_CAMERA_AT_POINT", x, y + 0.5, gz, 2);   // 2 = jump cut; 0,5 m noordelijker: noorden boven
    if (has.fov && sat.fov) {
      native("CAMERA_PERSIST_FOV", true);
      native("CAMERA_SET_LERP_FOV", sat.fov, sat.fov, 100, false);
    }
    wait(300);
    return ERR.OK;
  };
  run[CMD.SAT_END] = () => {
    const c = char();
    native("RESTORE_CAMERA_JUMPCUT");
    native("SET_CAMERA_BEHIND_PLAYER");
    if (has.fov) native("CAMERA_PERSIST_FOV", false);
    native("DISPLAY_RADAR", true);
    if (has.hud) native("DISPLAY_HUD", true);
    if (has.freeze) native("FREEZE_CHAR_POSITION", c, false);
    native("SET_CHAR_VISIBLE", c, true);
    native("SET_CHAR_PROOFS", c, false, false, false, false, false);
    native("SET_EVERYONE_IGNORE_PLAYER", P, false);
    native("RELEASE_WEATHER");
    native("SET_CAR_DENSITY_MULTIPLIER", 1);
    native("SET_PED_DENSITY_MULTIPLIER", 1);
    if (sat) native("SET_CHAR_COORDINATES", c, sat.x, sat.y, sat.z);
    native("SET_PLAYER_CONTROL", P, true);
    sat = null;
    return ERR.OK;
  };

  function execute(cmd, args) {
    const f = run[cmd];
    if (!f) return ERR.UNSUPPORTED;
    try {
      return f(args);
    } catch (e) {
      log("ModLab menu: opdracht " + cmd + " mislukt: " + e);
      return ERR.FAILED;
    }
  }

  function report(addon, tick) {
    addon.status(STAT.TICK, tick);
    try {
      const c = char();
      const p = native("GET_CHAR_COORDINATES", c);
      addon.status(STAT.X, Math.round(p.x * 100));
      addon.status(STAT.Y, Math.round(p.y * 100));
      addon.status(STAT.Z, Math.round(p.z * 100));
      addon.status(STAT.HEADING, Math.round(native("GET_CHAR_HEADING", c) * 100));
      addon.status(STAT.IN_CAR, inCar(c) ? 1 : 0);
      addon.status(STAT.HEALTH, native("GET_CHAR_HEALTH", c));
      addon.status(STAT.WANTED, native("STORE_WANTED_LEVEL", P));
    } catch (e) {
      // speler nog niet klaar (laadscherm): volgende keer opnieuw
    }
  }

  return { execute, report };
}

// Eén ronde: alle opdrachten in de wachtrij uitvoeren, dan de toestand melden.
function step(addon, game, tick) {
  for (let n = 0; n < 16; n++) {
    const cmd = addon.next();
    if (!cmd) break;
    const args = [addon.arg(0), addon.arg(1), addon.arg(2), addon.arg(3)];
    const res = game.execute(cmd, args);
    if (cmd === CMD.SAT_CAM) addon.status(STAT.SAT, args[3]);   // ook bij een fout: de add-on wacht hierop
    if (cmd >= CMD.SAT_BEGIN && cmd <= CMD.SAT_END && res === ERR.OK) continue;   // geen melding per vak
    addon.status(STAT.RESULT, cmd);
    addon.status(STAT.ERROR, res);
  }
  game.report(addon, tick);
}

function main() {
  const host = hostCode(typeof HOST !== "undefined" ? HOST : "");
  let addon = null;
  while (!addon) {
    addon = loadAddon(typeof __dirname !== "undefined" ? __dirname : "");
    if (!addon) {
      log("ModLab menu: modlab_gta_menu.addon64 niet gevonden (staat het modmenu in deze game?); opnieuw over 5 s");
      wait(5000);
    }
  }
  addon.hello();
  addon.status(STAT.HOST, host);
  addon.status(STAT.VERSION, BRIDGE_VERSION);
  log("ModLab menu: brug actief (host " + host + ")");
  const game = makeGame(host);
  let tick = 0;
  while (true) {
    wait(50);
    step(addon, game, ++tick);
  }
}

if (typeof globalThis !== "undefined" && globalThis.MODLAB_TEST) {
  globalThis.MODLAB = { CMD, STAT, ERR, NO_Z, hostCode, loadAddon, makeGame, step, BRIDGE_VERSION };
} else {
  main();
}
