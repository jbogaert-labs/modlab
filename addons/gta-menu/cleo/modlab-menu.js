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
  CAR_FLIP: 25, CAR_EXPLODE: 26, CAR_DELETE: 27, CAR_NITRO: 28, CAR_DOORS: 29, CLEAR_SPAWNED: 30, STAMINA: 31,
  FAST_RELOAD: 32, POLICE_IGNORE: 33, ALL_IGNORE: 34, MAX_HEALTH: 35, SUICIDE: 36, STATS: 37, NO_WEAPONS: 38,
  FREEZE_TIME: 39, CLEAR_CARS: 40, FIRES: 41, RESPRAYS: 42,
};
const SPAWN_CAP = 30;       // meer gespawnde auto's: de oudste verdwijnt (niet die waarin je zit)
const NITRO_MODEL = 1010;   // SA: nitro x10
// SA-statistieken (StatId uit de Sanny Builder-bibliotheek): 0-81 zijn kommagetallen, vanaf 120 gehele getallen
const STAT_FAT = 21, STAT_STAMINA = 22, STAT_MUSCLE = 23, STAT_LUNG = 225;
const STAT_DRIVING = [160, 223, 229, 230];          // auto, vliegen, motor, fiets
const STAT_WEAPONS = [69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79];
const STAT = {
  TICK: 0, HOST: 1, X: 2, Y: 3, Z: 4, HEADING: 5, IN_CAR: 6, HEALTH: 7, WANTED: 8, RESULT: 9, ERROR: 10,
  VERSION: 11, SAT: 12, SPEED: 13, MODEL: 14, CAR_HEALTH: 15, THROTTLE: 16, BRAKE: 17,
};
const BTN_CROSS = 16, BTN_SQUARE = 14;   // in een auto: gas geven en remmen/achteruit
const ERR = { OK: 0, UNSUPPORTED: 1, FAILED: 2, NO_CAR: 3, MODEL: 4, DEAD: 5 };
// BUILD_PLAYER_MODEL werkt alles af wat de game nog aan het laden is, buiten de game-thread; dan crasht de engine
// (AssembleReferenceTokenStream). Daarom pas als de lader van de SanAndreas.exe waarin dit gemeten is stilstaat: LOADER
// wijst naar de lader, KIND is het einde van zijn vtable-adres, COUNTERS zijn 0 als er niets laadt.
const SA_EXE = [                                // zelfde versie, twee bouwen: de tweede is die van de Epic Games Store
  { STAMP: 0x66fc70b2, CODE: [0xb1190d, 0x04cd1237], LOADER: 0x56b0a08, KIND: 0x53f0 },
  { STAMP: 0x66fc8849, CODE: [0xb11efd, 0x04cd0d17], LOADER: 0x56b0a50, KIND: 0x5568 },
];
const SA_LOADER = { SIZE: 0x5ca4400, COUNTERS: [0x2b0, 0x2b4] };
const BODY_QUIET = 10, BODY_LATEST = 240;   // rondes van 50 ms: zo lang niets laden, of na 12 s het eerste vrije moment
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

  // Zonder LOAD_ALL_MODELS_NOW: dat laadt in de DE de blueprint van een wapen of voertuig buiten de game-thread en dan
  // crasht de engine (AssembleReferenceTokenStream ... non-game thread). De game laadt het model zelf, dat duurt even.
  function loadModel(id) {
    native("REQUEST_MODEL", id);
    for (let i = 0; i < 120; i++) {
      if (native("HAS_MODEL_LOADED", id)) return true;
      wait(50);
    }
    return false;
  }

  const run = {};
  const spawned = [];       // auto's die het menu gespawnd heeft (om op te ruimen)
  let frozen = null;        // tijd stilzetten: {h, m}
  let body = null;          // het lichaam moet nog opgebouwd worden: {rounds, quiet}
  function deleteCar(v) {
    try { native("DELETE_CAR", v); } catch (e) { /* al weg */ }
  }
  // De speler in auto v zetten. Rechtstreeks van de ene auto in de andere laat de camera op de oude auto staan: de game
  // kiest pas een nieuw doel als de speler even te voet is. Daarom eerst uitstappen en een paar beelden wachten.
  function enterCar(c, v) {
    const old = car(c);
    if (old) {
      if (host !== 1) native("SET_CAR_FORWARD_SPEED", old, 0);   // anders rijdt hij in op de nieuwe auto
      const p = native("GET_CHAR_COORDINATES", c);
      native("WARP_CHAR_FROM_CAR_TO_COORD", c, p.x, p.y, p.z + 3);
      wait(100);
    }
    native("WARP_CHAR_INTO_CAR", c, v);
    if (old) native("RESTORE_CAMERA_JUMPCUT");   // meteen achter de nieuwe auto
  }
  run[CMD.SPAWN] = (a) => {
    if (!loadModel(a[0])) return ERR.MODEL;
    const c = char();         // plek pas na het laden: dat kan even duren en intussen rijdt de speler door
    const p = native("GET_CHAR_COORDINATES", c);
    const h = native("GET_CHAR_HEADING", c);
    const r = (h * Math.PI) / 180;
    const v = native("CREATE_CAR", a[0], p.x - Math.sin(r) * 6, p.y + Math.cos(r) * 6, p.z + 1);
    native("SET_CAR_HEADING", v, h);
    if (a[1]) enterCar(c, v);
    native("MARK_MODEL_AS_NO_LONGER_NEEDED", a[0]);
    spawned.push(v);
    const mine = car(c);
    while (spawned.length > SPAWN_CAP) {
      const i = spawned.findIndex((x) => x !== mine);
      if (i < 0) break;
      deleteCar(spawned.splice(i, 1)[0]);
    }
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
  // ---------------------------------------------------------------- uitbreidingen
  const only = (cond, f) => (cond ? f : () => ERR.UNSUPPORTED);
  run[CMD.CAR_FLIP] = () => {
    const v = car(char());
    if (!v) return ERR.NO_CAR;
    const p = native("GET_CAR_COORDINATES", v);
    const h = native("GET_CAR_HEADING", v);
    native("SET_CAR_COORDINATES", v, p.x, p.y, p.z + 1);   // zet hem rechtop op zijn wielen
    native("SET_CAR_HEADING", v, h);
    return ERR.OK;
  };
  run[CMD.CAR_EXPLODE] = () => { const v = car(char()); if (!v) return ERR.NO_CAR; native("EXPLODE_CAR", v); return ERR.OK; };
  run[CMD.CAR_DELETE] = () => {
    const c = char();
    const v = car(c);
    if (!v) return ERR.NO_CAR;
    const p = native("GET_CHAR_COORDINATES", c);
    native("WARP_CHAR_FROM_CAR_TO_COORD", c, p.x + 3, p.y, p.z + 1);
    deleteCar(v);
    const i = spawned.indexOf(v);
    if (i >= 0) spawned.splice(i, 1);
    return ERR.OK;
  };
  run[CMD.CAR_NITRO] = only(host === 3, () => {
    const v = car(char());
    if (!v) return ERR.NO_CAR;
    if (!loadModel(NITRO_MODEL)) return ERR.MODEL;
    native("ADD_VEHICLE_MOD", v, NITRO_MODEL);
    native("MARK_MODEL_AS_NO_LONGER_NEEDED", NITRO_MODEL);
    return ERR.OK;
  });
  run[CMD.CAR_DOORS] = only(host !== 1, () => {
    const v = car(char());
    if (!v) return ERR.NO_CAR;
    if (host === 3) for (let d = 0; d <= 5; d++) native("OPEN_CAR_DOOR", v, d);
    else native("POP_CAR_BOOT", v);
    return ERR.OK;
  });
  run[CMD.CLEAR_SPAWNED] = () => {
    const mine = car(char());
    for (const v of spawned.splice(0)) {
      if (v === mine) spawned.push(v);
      else deleteCar(v);
    }
    return ERR.OK;
  };
  run[CMD.STAMINA] = (a) => { native("SET_PLAYER_NEVER_GETS_TIRED", P, !!a[0]); return ERR.OK; };
  run[CMD.FAST_RELOAD] = (a) => { native("SET_PLAYER_FAST_RELOAD", P, !!a[0]); return ERR.OK; };
  run[CMD.POLICE_IGNORE] = (a) => { native("SET_POLICE_IGNORE_PLAYER", P, !!a[0]); return ERR.OK; };
  run[CMD.ALL_IGNORE] = (a) => { native("SET_EVERYONE_IGNORE_PLAYER", P, !!a[0]); return ERR.OK; };
  run[CMD.MAX_HEALTH] = only(host !== 1, () => {
    native("INCREASE_PLAYER_MAX_HEALTH", P, 100);
    native("SET_CHAR_HEALTH", char(), 250);
    return ERR.OK;
  });
  run[CMD.SUICIDE] = () => { native("SET_CHAR_HEALTH", char(), 0); return ERR.OK; };
  run[CMD.STATS] = only(host === 3, (a) => {
    const setF = (id, v) => native("SET_FLOAT_STAT", id, v);
    const setI = (id, v) => native("SET_INT_STAT", id, v);
    if (a[0] === 1) { setF(STAT_MUSCLE, 1000); setF(STAT_FAT, 0); }
    else if (a[0] === 2) { setF(STAT_STAMINA, 1000); setI(STAT_LUNG, 1000); }
    else if (a[0] === 3) STAT_DRIVING.forEach((id) => setI(id, 1000));
    else if (a[0] === 4) STAT_WEAPONS.forEach((id) => setF(id, 1000));
    else if (a[0] === 5) { setF(STAT_MUSCLE, 0); setF(STAT_FAT, 200); setF(STAT_STAMINA, 0); }
    else return ERR.UNSUPPORTED;
    if (a[0] === 1 || a[0] === 5) body = { rounds: 0, quiet: 0 };   // lichaam bijwerken zodra het veilig is: buildBody()
    return ERR.OK;
  });
  run[CMD.NO_WEAPONS] = only(host !== 1, () => { native("REMOVE_ALL_CHAR_WEAPONS", char()); return ERR.OK; });
  run[CMD.FREEZE_TIME] = (a) => {
    if (a[0]) {
      const t = native("GET_TIME_OF_DAY") || {};
      frozen = { h: t.hours | 0, m: t.minutes | 0 };
    } else frozen = null;
    return ERR.OK;
  };
  run[CMD.CLEAR_CARS] = () => {
    const c = char();
    const p = native("GET_CHAR_COORDINATES", c);
    native("CLEAR_AREA_OF_CARS", p.x - 60, p.y - 60, p.z - 30, p.x + 60, p.y + 60, p.z + 30);
    return ERR.OK;
  };
  run[CMD.FIRES] = () => {
    native("REMOVE_ALL_SCRIPT_FIRES");
    if (host === 3) {
      const p = native("GET_CHAR_COORDINATES", char());
      native("EXTINGUISH_FIRE_AT_POINT", p.x, p.y, p.z, 60);
    }
    return ERR.OK;
  };
  run[CMD.RESPRAYS] = (a) => { native("SET_FREE_RESPRAYS", !!a[0]); return ERR.OK; };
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
  const SAT_SAFE_Z = 30;     // hoger dan het water in elke game (Vice City ~6 m)
  function groundZ(x, y) {
    let z = native("GET_GROUND_Z_FOR_3D_COORD", x, y, 1000);
    if (!(z > -50 && z < 2000)) z = 0;   // niets gevonden (nog niet geladen): zeeniveau
    return Math.max(0, z);
  }
  function holdPlayer() {
    if (sat && sat.hold) native("SET_CHAR_COORDINATES", char(), sat.hold.x, sat.hold.y, sat.hold.z);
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
    // speler dood of gearresteerd (wasted/busted): stoppen, anders zet de opname hem steeds opnieuw neer
    if (!native("IS_PLAYER_PLAYING", P)) return ERR.DEAD;
    if (!sat) run[CMD.SAT_BEGIN]([0]);
    const x = a[0] / 100, y = a[1] / 100, above = a[2] / 100;
    const c = char();
    if (has.collision) native("REQUEST_COLLISION", x, y);
    native("SET_CHAR_COORDINATES", c, x, y, 100);
    // geen LOAD_SCENE: dat dwong de DE om alles in één keer te laden en liet de engine crashen; de add-on wacht na
    // dit vak zelf tot de omgeving (en de scherpe texturen) geladen is
    wait(250);
    const gz = groundZ(x, y);
    // de speler (onzichtbaar, vastgezet) hoog genoeg boven de grond en boven het water: boven zee geeft de grond de
    // zeebodem, en in Vice City ligt het water hoger dan 0 m: op 2 m verdronk hij (wasted). holdPlayer() zet hem elke
    // ronde terug op die plek: III kan hem niet vastzetten, en zolang de grond niet geladen is zakt hij er anders door.
    sat.hold = { x, y, z: Math.max(gz + 2, SAT_SAFE_Z) };
    holdPlayer();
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
    // eerst terug op zijn plek en laten landen, dan pas weer kwetsbaar
    if (sat) {
      sat.hold = null;
      native("SET_CHAR_COORDINATES", c, sat.x, sat.y, sat.z);
      wait(500);
    }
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
    native("SET_PLAYER_CONTROL", P, true);
    sat = null;
    return ERR.OK;
  };

  // Laadt de game nu niets? Onbekende game-versie of lader: nee. Het lichaam verandert dan niet meteen, de waarden wel.
  function loaderIdle() {
    const at = (a) => Memory.ReadI32(a, false, true);          // vanaf het begin van de exe
    const pe = at(0x3c);
    const exe = SA_EXE.find((e) => e.STAMP === at(pe + 8));
    if (!exe || at(pe + 0x50) !== SA_LOADER.SIZE || at(exe.CODE[0]) !== exe.CODE[1]) return false;   // zelfde stempel, maar een andere bouw: daar staat de lader elders
    const loader = (at(exe.LOADER) >>> 0) + at(exe.LOADER + 4) * 2 ** 32;
    if (loader < 0x10000) return false;
    return (Memory.ReadI32(loader, false, false) & 0xffff) === exe.KIND &&
           SA_LOADER.COUNTERS.every((n) => Memory.ReadI32(loader + n, false, false) === 0);
  }
  function buildBody() {
    if (!body) return;
    body.rounds++;
    if (!loaderIdle()) { body.quiet = 0; return; }
    body.quiet++;
    if ((body.quiet < BODY_QUIET && body.rounds < BODY_LATEST) || !native("IS_PLAYER_PLAYING", P)) return;
    body = null;
    if (native("GET_CHAR_MODEL", char()) === 0) native("BUILD_PLAYER_MODEL", P);   // alleen CJ heeft een lichaam om op te bouwen
  }

  function execute(cmd, args) {
    if (body) body.quiet = 0;          // een opdracht kan wachten of iets laden: opnieuw tellen
    const f = run[cmd];
    if (!f) return ERR.UNSUPPORTED;
    try {
      return f(args);
    } catch (e) {
      log("ModLab menu: opdracht " + cmd + " mislukt: " + e);
      return ERR.FAILED;
    }
  }

  // Knop 0-255; Vice City kent GET_PAD_STATE niet, daar alleen ingedrukt (255) of niet (0).
  function pad(btn) {
    if (host === 2) return native("IS_BUTTON_PRESSED", 0, btn) ? 255 : 0;
    return native("GET_PAD_STATE", 0, btn) | 0;
  }

  function report(addon, tick) {
    addon.status(STAT.TICK, tick);
    if (frozen && tick % 20 === 0) {    // tijd stil: elke seconde terugzetten
      try { native("SET_TIME_OF_DAY", frozen.h, frozen.m); } catch (e) { frozen = null; }
    }
    try { buildBody(); } catch (e) { body = null; log("ModLab menu: lichaam niet bijgewerkt: " + e); }
    try {
      const c = char();
      if (native("IS_PLAYER_PLAYING", P)) holdPlayer();
      const p = native("GET_CHAR_COORDINATES", c);
      addon.status(STAT.X, Math.round(p.x * 100));
      addon.status(STAT.Y, Math.round(p.y * 100));
      addon.status(STAT.Z, Math.round(p.z * 100));
      addon.status(STAT.HEADING, Math.round(native("GET_CHAR_HEADING", c) * 100));
      const v = car(c);
      addon.status(STAT.IN_CAR, v ? 1 : 0);
      // telemetrie voor de geluidsopname (audiomods): snelheid, model, schade, gas en rem
      addon.status(STAT.SPEED, v ? Math.round(native("GET_CAR_SPEED", v) * 100) : 0);
      addon.status(STAT.MODEL, v ? native("GET_CAR_MODEL", v) : 0);
      addon.status(STAT.CAR_HEALTH, v ? native("GET_CAR_HEALTH", v) : 0);
      addon.status(STAT.THROTTLE, v ? pad(BTN_CROSS) : 0);
      addon.status(STAT.BRAKE, v ? pad(BTN_SQUARE) : 0);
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
