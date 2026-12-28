// The script of the wall cracks with a fake game: node test/impact_test.js
const fs = require("fs"), assert = require("assert");
globalThis.MODLAB_TEST = 1; globalThis.log = () => {};
let now = 1000; Date.now = () => now;
let W, calls; const reset = () => { W = { IS_PLAYER_PLAYING: true, IS_PLAYER_CONTROL_ON: true, GET_FADING_STATUS: false, GET_AREA_VISIBLE: 0, GET_CUTSCENE_TIME: 0, GET_ACTIVE_CAMERA_COORDINATES: { x: 1, y: 2, z: 3 }, GET_ACTIVE_CAMERA_POINT_AT: { x: 1, y: 7, z: 3 }, CREATE_FX_SYSTEM: 5 }; calls = []; };
globalThis.native = (n, ...a) => { calls.push([n, ...a]); if (W[n] instanceof Error) throw W[n]; return W[n]; };
(0, eval)(fs.readFileSync(__dirname + "/../cleo/modlab-gta-impact.js", "utf8"));
const { frame, quiet, tidy, left } = globalThis.MODLAB_IMPACT;
reset(); assert(!quiet());
for (const [k, v] of [["IS_PLAYER_CONTROL_ON", false], ["IS_PLAYER_PLAYING", false], ["GET_FADING_STATUS", true], ["GET_AREA_VISIBLE", 3], ["GET_CUTSCENE_TIME", 40], ["GET_FADING_STATUS", new Error("x")]]) { reset(); W[k] = v; assert(quiet(), k); }
reset(); W.GET_CUTSCENE_TIME = 90; assert(quiet()); assert(!quiet()); W.GET_CUTSCENE_TIME = 0; quiet();
const dll = (q, part) => ({ seen: [], see(...a) { this.seen.push(a); return q > 0; }, next: () => q-- > 0, part: (i) => part[i] });
const run = (d) => { for (let i = 0; i < 5; i++) frame(d); };
const fx = (n) => calls.filter((c) => c[0] === n);
reset(); let d = dll(1, [100, 200, 300, 0, -1000, 0, 1, 1200, 1]); run(d);
assert.deepEqual(d.seen[0], [100, 200, 300, 0, 1000, 0]); assert.equal(fx("CREATE_FX_SYSTEM").length, 1); assert.equal(fx("CREATE_FX_SYSTEM")[0][1], "exhale"); assert.equal(fx("PLAY_FX_SYSTEM").length, 1);
assert.equal(left(), 1); tidy(); assert.equal(fx("STOP_FX_SYSTEM").length, 0); now += 450; tidy(); tidy(); assert.equal(fx("STOP_FX_SYSTEM").length, 1); assert.equal(fx("KILL_FX_SYSTEM_NOW").length, 0);
now += 2600; tidy(); assert.equal(fx("KILL_FX_SYSTEM_NOW").length, 1); assert.equal(left(), 0); assert.equal(fx("CREATE_FX_SYSTEM")[0][3], 1.75);
reset(); run(dll(1, [0, 0, 0, 0, 1000, 0, 2, 5000, 0])); assert.equal(fx("ADD_SPARKS")[0][7], 40); assert.equal(fx("CREATE_FX_SYSTEM").length, 0);
reset(); W.IS_PLAYER_CONTROL_ON = false; run(d = dll(3, [0, 0, 0, 0, 1000, 0, 1, 5000, 0])); run(d); assert.equal(fx("CREATE_FX_SYSTEM").length, 0); assert.equal(d.seen.at(-1)[5], 1);
reset(); W.GET_ACTIVE_CAMERA_COORDINATES = undefined; run(dll(0, []));
// never more than six at once, wood is finite too, a failed create leaves nothing, and nothing is ever played without being kept
reset(); let id = 10; Object.defineProperty(W, "CREATE_FX_SYSTEM", { get: () => id++ }); run(dll(9, [0, 0, 0, 0, 1000, 0, 3, 5000, 2])); run(dll(9, [0, 0, 0, 0, 1000, 0, 3, 5000, 2]));
assert.equal(fx("CREATE_FX_SYSTEM")[0][1], "explosion_crate"); assert(fx("CREATE_FX_SYSTEM").length > 6); assert.equal(left(), 6);
now += 4000; tidy(); assert.equal(left(), 0); assert.deepEqual(fx("KILL_FX_SYSTEM_NOW").map((c) => c[1]).sort(), fx("PLAY_FX_SYSTEM").map((c) => c[1]).sort());
for (const bad of [undefined, -1, 0]) { reset(); W.CREATE_FX_SYSTEM = bad; run(dll(1, [0, 0, 0, 0, 1000, 0, 1, 5000, 0])); assert.equal(fx("PLAY_FX_SYSTEM").length, 0); assert.equal(left(), 0); }
assert(!/PLAY_AND_KILL|collisionsmoke|prt_/.test(fs.readFileSync(__dirname + "/../cleo/modlab-gta-impact.js", "utf8")));
console.log("OK   cracks in walls: script");
