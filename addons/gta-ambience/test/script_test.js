// Test of the CLEO script with a fake game: node test/script_test.js
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-ambience.js"), "utf8");
const logs = [], values = {}, asked = {};
let cam = { x: 0, y: 0, z: 10 }, area = 0;
const game = {
  GET_PLAYER_CHAR: () => 7, IS_PLAYER_PLAYING: () => true, IS_CHAR_IN_ANY_CAR: () => true, STORE_CAR_CHAR_IS_IN_NO_SAVE: () => 9, GET_CAR_SPEED: () => 12.345,
  GET_ACTIVE_CAMERA_COORDINATES: () => cam, GET_ACTIVE_CAMERA_POINT_AT: () => ({ x: cam.x, y: cam.y + 1, z: cam.z }),
  GET_TIME_OF_DAY: () => ({ hours: 14, minutes: 30 }), GET_AREA_VISIBLE: () => area,
  // Sea east of x = 40, water under the land everywhere else; a city north of y = 0.
  GET_WATER_HEIGHT_AT_COORDS: () => 0, GET_GROUND_Z_FOR_3D_COORD: (x) => (x > 40 ? -5 : 8), GET_CITY_FROM_COORDS: (x, y) => (y > 1 ? 1 : 0),
};
const native = (n, ...a) => { asked[n] = (asked[n] || 0) + 1; if (!game[n]) throw new Error("unknown command"); return game[n](...a); };
function fresh(HOST) {
  const ctx = { MODLAB_TEST: true, ...(HOST ? { HOST } : {}), native, log: (s) => logs.push(s), console, Math };
  ctx.globalThis = ctx;
  vm.runInNewContext(src, ctx);
  return ctx.MODLAB_AMBIENCE;
}
let commits = 0;
const dll = { set: (k, v) => { assert(Number.isInteger(v)); values[k] = v; }, commit: () => ++commits };
let { KEY, frame, points } = fresh();
frame(dll);
assert(values[KEY.HOUR] === 1450 && values[KEY.SPEED] === 1235 && values[KEY.IN_CAR] === 1 && values[KEY.INDOORS] === 0 && values[KEY.Z] === 1000);
assert(values[KEY.WATER] > 150 && values[KEY.WATER] < 500, "part of the points lies at sea: " + values[KEY.WATER]);
assert(values[KEY.WATER_DISTANCE] === 500 && values[KEY.WATER_PAN] > 500, "sea on the right: " + values[KEY.WATER_PAN]);
assert(values[KEY.CITY] === 500 || values[KEY.CITY] === 375, "half in the city: " + values[KEY.CITY]);
asked.GET_GROUND_Z_FOR_3D_COORD = 0;
frame(dll);
assert(asked.GET_GROUND_Z_FOR_3D_COORD === 1, "one point per frame");
cam = { x: -500, y: 0, z: 10 };
for (let i = 0; i < points.length; i++) frame(dll);
assert(values[KEY.WATER] === 0 && values[KEY.WATER_DISTANCE] === 10000 && values[KEY.WATER_PAN] === 0, "inland");
area = 3; asked.GET_WATER_HEIGHT_AT_COORDS = 0; frame(dll);
assert(values[KEY.INDOORS] === 1 && asked.GET_WATER_HEIGHT_AT_COORDS === 0, "nothing is looked up from a room elsewhere on the map");
area = 0;
// commands that do not exist are reported once, the rest keeps working
delete game.GET_WATER_HEIGHT_AT_COORDS; delete game.GET_CITY_FROM_COORDS;
frame(dll); frame(dll);
for (let i = 0; i < points.length; i++) frame(dll);
assert(logs.length === 2 && values[KEY.WATER] === 0 && values[KEY.CITY] === 0, logs.join());
const n = commits;
game.GET_ACTIVE_CAMERA_COORDINATES = () => null; frame(dll);
assert(commits === n, "no frame without a camera");
assert(/VERSION = 2,? ?/.test(src) && fs.readFileSync(path.join(__dirname, "../modlab_gta_ambience.cpp"), "utf8").includes("VERSION = 2"));
// The keys are the same in the DLL.
const cpp = fs.readFileSync(path.join(__dirname, "../modlab_gta_ambience.cpp"), "utf8");
const names = /enum Key \{([^}]*)\}/.exec(cpp)[1].split(",").map((s) => s.trim()).filter((s) => s !== "KEYS");
assert.deepStrictEqual(names, Object.keys(KEY));
assert(names.every((k, i) => KEY[k] === i));
// GTA III and Vice City: no camera, but the hour and the car, and nothing is asked that does not exist there.
const before = logs.length;
for (const host of ["gta3_unreal", "vc_unreal"]) {
  const at = commits, old = fresh(host);
  Object.keys(values).forEach((k) => delete values[k]);
  old.frame(dll);
  assert(commits === at + 1 && values[KEY.HOUR] === 1450 && values[KEY.IN_CAR] === 1 && values[KEY.SPEED] === 1235 && !(KEY.X in values), host);
}
assert(logs.length === before);
{ const at = commits; fresh("sa_unreal").frame(dll); assert(commits === at, "San Andreas needs its camera"); }
console.log("OK   script: place, hour, water and its side, city, indoors, missing commands, other games");
