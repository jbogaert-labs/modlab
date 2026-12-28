// The CLEO script with a fake game: node test/shelter_test.js
const assert = require("assert"), fs = require("fs"), path = require("path"), vm = require("vm");
const src = fs.readFileSync(path.join(__dirname, "../cleo/modlab-gta-shelter.js"), "utf8");
let cam, at, area = 0, roofs = [], walls = [], asked = 0, sent, boom = false;
// roofs: [x0,x1,y0,y1,z]; walls: [y] across the road
const game = {
  GET_ACTIVE_CAMERA_COORDINATES: () => cam, GET_ACTIVE_CAMERA_POINT_AT: () => at, GET_AREA_VISIBLE: () => area,
  IS_LINE_OF_SIGHT_CLEAR: (x, y, z, X, Y, Z, ...f) => { ++asked; assert.deepStrictEqual(f, [true, false, false, true, false]); assert([x, y, z, X, Y, Z].every(Number.isFinite)); if (boom) throw new Error("x");
    if (Z - z > 50) return !roofs.some((r) => x >= r[0] && x <= r[1] && y >= r[2] && y <= r[3] && r[4] > z && r[4] < Z);
    if (roofs.some((r) => (r[4] - z) * (r[4] - Z) < 0 && [(r[4] - z) / (Z - z)].some((k) => { const a = x + (X - x) * k, b = y + (Y - y) * k; return a >= r[0] && a <= r[1] && b >= r[2] && b <= r[3]; }))) return false;
    return !walls.some((w) => (typeof w === 'number' ? (y - w) * (Y - w) < 0 : (x - w.x) * (X - w.x) < 0)); } };
const ctx = { MODLAB_TEST: true, native: (n, ...a) => game[n](...a), log() {}, console, Math }; ctx.globalThis = ctx; vm.runInNewContext(src, ctx);
const S = ctx.MODLAB_SHELTER, dll = { set: (...v) => { assert(v.every((n) => Number.isInteger(n) && n >= 0 && n <= 7000), v.join()); sent = v; } };
let now = 1e6, most = 0;
const put = (y, yaw = 0, pitch = 0) => { cam = { x: 0, y, z: 3 }; at = { x: Math.sin(yaw) * Math.cos(pitch), y: y + Math.cos(yaw) * Math.cos(pitch), z: 3 + Math.sin(pitch) }; };
const run = (ms) => { for (let t = 0; t < ms; t += 16) { asked = 0; S.frame(dll, now += 16); most = Math.max(most, asked); } return sent.join(); };
const start = () => { S.reset(); roofs = []; walls = []; put(0); };
const starts = (m, tol = 1) => assert(sent[0] === 1 && sent[1] === 1 && Math.abs(sent[2] / 100 - m) <= tol && !sent[4], m + " m expected: " + sent);
start(); assert.strictEqual(run(500), "0,1,0,0,0"); console.log("OK   open sky");
start(); roofs = [[-99, 99, -6, 6, 9]]; run(500); starts(6); put(-4); run(400); starts(10); put(4); run(400); starts(2); console.log("OK   short bridge: rain starts at its edge, also after walking");
start(); roofs = [[-99, 99, -6, 6, 9]]; put(0, Math.PI); run(1000); starts(6); put(0, Math.PI / 2); run(1500); assert(sent[1] === 1 && sent[2] > 500, sent.join()); console.log("OK   turned around, and along the bridge:", sent[2] / 100, "m");
start(); roofs = [[-99, 99, -6, 6, 9]]; walls = [9]; run(600); starts(6); console.log("OK   building across the road, 3 m past the bridge: still rain before it");
start(); roofs = [[-99, 99, 7, 13, 9]]; assert.strictEqual(run(500), "0,1,0,0,0"); console.log("OK   bridge ahead, standing outside: rain as always");
start(); roofs = [[-99, 99, -200, 200, 9.1]]; run(900); assert(sent[0] === 1 && !sent[4]); run(5000); assert.strictEqual(sent.join(), "1,0,0,1000,1"); console.log("OK   tunnel: rain gone and road dry");
put(175); run(1500); starts(25, 2); put(201); run(1600); assert.strictEqual(sent.join(), "0,1,0,0,0"); console.log("OK   towards the end of the tunnel the rain is outside, then all is wet again");
start(); roofs = [[-4, 4, -200, 200, 9.1]]; walls = [{ x: -4 }, { x: 4 }]; run(6000); assert.strictEqual(sent.join(), "1,0,0,1000,1"); console.log("OK   tunnel with nothing above its sides: the walls count");
start(); roofs = [[-99, 99, -.4, .4, 6]]; assert.strictEqual(run(500), "0,1,0,0,0"); console.log("OK   lamp or sign right above is no roof");
start(); roofs = [[-99, 99, -6, 6, 200]]; assert.strictEqual(run(500), "0,1,0,0,0"); console.log("OK   something 200 m up is no roof");
start(); roofs = [[-99, 99, -6, 6, 9]]; run(300); put(0, 0, Math.PI / 2); run(200); put(0, 0, -Math.PI / 2); run(300); assert(sent[0] === 1); console.log("OK   looking straight up or down");
start(); roofs = [[-99, 99, -200, 200, 9.1]]; run(4000); area = 3; assert.strictEqual(run(16), "0,1,0,0,0"); area = 0; console.log("OK   interior: the game decides");
sent = null; cam = null; assert.strictEqual(run(16), "0,1,0,0,0"); put(0); console.log("OK   no camera");
start(); sent = null; boom = true; assert.throws(() => S.frame(dll, now)); assert(sent === null); boom = false; console.log("OK   command fails: nothing is sent, so the game has its own rain after 0.3 s");
start(); roofs = [[-99, 99, 40, 52, 9]]; let late = 0, dry = 0; for (let y = 0; y < 90; y += 25 * .016) { put(y); S.frame(dll, now += 16); if (y > 41.8 && y < 50.6) sent[0] ? dry++ : late++; } console.log("OK   90 km/h under a 12 m bridge: dry", dry, "frames, too late", late); assert(late <= 2 && dry > 18);
assert(most <= 8, "looks: " + most); console.log("OK   most looks in one frame:", most);
