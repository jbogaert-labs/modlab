// The driving model without a game: every car on a made-up road, and the DLL inside a made-up copy of the game's memory.
//   handling_test [folder for the settings file]
#include "../handling/modlab_gta_handling.cpp"
#include <cstdlib>
#include <functional>
#include <vector>
#include "../../gta-wheel/feedback.h"
using namespace physics;

uint8_t *g_image = nullptr;
ULONGLONG g_clock = 100000;
std::string g_folder = ".";

static int bad = 0;
#define OK(c, ...) do { const bool y_ = (c); if (!y_) ++bad; printf("%s ", y_ ? "OK  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); } while (0)
#define NEED(c, ...) do { if (!(c)) { ++bad; printf("FAIL car %d, %.0f fps: ", r.id, 1 / dt); printf(__VA_ARGS__); printf("\n"); } } while (0)

// What the game would tell about a car. Two made-up ones: a car and a lorry.
struct Spec { float mass, com_y, com_z, length, width, spring, radius, level, bias; };
static const Spec CAR{1500, 0, -.1f, 2.75f, 1.5f, .42f, .34f, 1.2f, .5f}, LORRY{7000, 0, 0, 4.6f, 1.95f, .45f, .52f, 1.4f, .5f};
static bool heavy(const Row &r) { return r.car.key < 1; }
static bool lorry(const Row &r) { return r.car.key < 1 && r.car.power < 40; }

struct World {              // gravity, one move per picture, and ground from a height function
    Model m; Body b; V pos; float dt = .05f; Spec s;
    std::function<float(float, float)> ground = [](float, float) { return 0.f; }, grip = [](float, float) { return 1.f; };
    int air = 0;
    World(const Row &r, float dt_, const int *knobs = nullptr) : dt(dt_), s(lorry(r) ? LORRY : CAR)
    {
        static const int none[KNOBS] = {};
        m.car = tuned(r.car, knobs ? knobs : none);
        b.mass = s.mass; b.com = {0, s.com_y, s.com_z};
        for (float &x : b.spring) x = s.spring;
        b.radius = s.radius; b.level = s.level; b.bias = s.bias;
        pos = {0, 0, s.radius + .32f};
    }
    void touch(Touch *t) const
    {
        for (int i = 0; i < 4; ++i) {
            const V top = pos + b.right * (right(i) ? s.width / 2 : -s.width / 2) + b.fwd * (rear(i) ? -s.length / 2 : s.length / 2) + b.up * (-.30f + s.spring * .75f);
            auto over = [&](float k) { const V q = top - b.up * k; return q.z - ground(q.x, q.y); };
            float lo = 0, hi = s.spring + s.radius;
            t[i] = Touch();
            if (over(hi) > 0) continue;
            for (int k = 0; k < 24; ++k) { const float c = (lo + hi) / 2; (over(c) > 0 ? lo : hi) = c; }
            const V q = top - b.up * lo;
            const float e = .1f;
            t[i].on = true; t[i].ratio = std::max(0.f, (lo - s.radius) / s.spring); t[i].at = q - pos; t[i].grip = grip(q.x, q.y);
            t[i].normal = unit({(ground(q.x - e, q.y) - ground(q.x + e, q.y)) / (2 * e), (ground(q.x, q.y - e) - ground(q.x, q.y + e)) / (2 * e), 1});
        }
    }
    void move()             // what the game does with the speeds
    {
        const V old = b.right * b.com.x + b.fwd * b.com.y + b.up * b.com.z;
        pos = pos + b.vel * dt;
        const float an = len(b.spin) * dt;
        if (an > 1e-7f) {
            const V k = unit(b.spin);
            auto turn = [&](V v) { return v * std::cos(an) + cross(k, v) * std::sin(an) + k * (dot(k, v) * (1 - std::cos(an))); };
            b.right = unit(turn(b.right)); b.fwd = turn(b.fwd); b.fwd = unit(b.fwd - b.right * dot(b.fwd, b.right)); b.up = cross(b.right, b.fwd);
        }
        pos = pos + old - (b.right * b.com.x + b.fwd * b.com.y + b.up * b.com.z);
    }
    bool step(const Input &in)
    {
        Touch t[4];
        touch(t);
        if (!t[0].on && !t[1].on && !t[2].on && !t[3].on) ++air;
        b.spin = b.spin * std::pow(.99f, dt * 50);
        if (!m.step(b, t, in, dt)) return false;
        move();
        return true;
    }
    void go(float t, const Input &in) { for (int i = 0; i < (int)std::lround(t / dt); ++i) step(in); }
    float kmh() const { return dot(b.vel, b.fwd) * 3.6f; }
    float yaw() const { return -dot(b.spin, b.up); }
    float slide() const { return std::fabs(m.drift) * 57.3f; }
    float g() const { return yaw() * dot(b.vel, b.fwd) / G; }
    void reach(float v) { go(2, {}); Input in; in.gas = 1; for (float t = 0; kmh() < v && t < 120; t += dt) step(in); }
};
static Input keys(float steer, float gas, float brake = 0, bool hand = false) { Input i; i.steer = steer; i.gas = gas; i.brake = brake; i.hand = hand; return i; }

static void behaviour(const Row &r, float dt)
{
    const float top = r.car.top * 3.6f, slow = std::min(80.f, top * .75f), quick = std::min(150.f, top * .85f);
    {
        World w(r, dt); w.go(4, {}); const V p = w.pos; w.go(5, {});
        NEED(len(w.pos - p) < .02f, "creeps on a flat road: %.3f m", len(w.pos - p));
        w.go(80, keys(0, 1)); NEED(w.kmh() > top * .82f && w.kmh() < top * 1.1f, "top speed %.0f instead of %.0f km/h", w.kmh(), top);
        float t = 0; for (; w.kmh() > 1 && t < 20; t += dt) w.step(keys(0, 0, 1));
        NEED(t < 14 && w.b.up.z > .97f && w.slide() < 10, "brakes for %.1f s", t);
        w.go(3, keys(0, -1)); NEED(w.kmh() < -5 && w.m.gear == -1, "reverse: %.0f km/h", w.kmh());
    }
    {
        World w(r, dt); w.ground = [](float x, float) { return .2f * x; };
        w.b.up = unit({-.2f, 0, 1}); w.b.right = unit({1, 0, .2f}); w.go(3, {}); const V p = w.pos; w.go(5, {});
        NEED(len(w.pos - p) < .1f, "slides off a slope: %.2f m", len(w.pos - p));
    }
    {
        World w(r, dt); w.reach(quick); w.go(.1f, keys(1, 1)); float most = 0;
        for (float t = 0; t < 2; t += dt) { w.step(keys(0, 1)); most = std::max(most, std::fabs(w.g())); }
        NEED(most < .6f && std::fabs(w.yaw()) < .03f, "a tap at %.0f km/h gives %.2f g", quick, most);
    }
    for (float v : {slow, quick}) for (float gas : {0.f, 1.f}) {
        World w(r, dt); w.reach(v); float most = 0, t = 0;
        for (; t < 1.5f; t += dt) { w.step(keys(1, gas)); most = std::max(most, w.slide()); }
        for (t = 0; t < 4; t += dt) { w.step(keys(0, gas)); most = std::max(most, w.slide()); if (std::fabs(w.yaw()) < .04f && w.slide() < 2) break; }
        NEED(most < 40 && t < 2.2f && w.b.up.z > .9f, "bend at %.0f km/h: %.0f degrees, straight after %.1f s", v, most, t);
    }
    {
        World w(r, dt); w.reach(slow * 1.2f); w.go(.8f, keys(1, .3f)); float most = 0;
        for (float t = 0; w.kmh() > 12 && t < 12; t += dt) { w.step(keys(1, 0, 1)); most = std::max(most, w.slide()); }
        NEED(most < 35, "brakes in a bend: %.0f degrees", most);
    }
    if (!heavy(r)) {
        World w(r, dt); w.reach(std::min(70.f, top * .7f)); w.go(.75f, keys(1, 0, 0, true)); const float hand = w.slide(); float most = 0, t = 0;
        for (; t < 1.6f; t += dt) { w.step(keys(1, 1)); most = std::max(most, w.slide()); }
        for (t = 0; t < 4; t += dt) { w.step(keys(0, .6f)); if (w.slide() < 3.5f && std::fabs(w.yaw()) < .1f) break; }
        NEED(hand > 9 && most < 68 && t < 3.2f, "handbrake %.0f degrees, drift %.0f, straight after %.1f s", hand, most, t);
    }
    {
        World w(r, dt); w.ground = [](float, float y) { return y < 150 ? 0 : y < 162 ? (y - 150) * .18f : 0; };
        w.go(1, {}); for (float t = 0; w.pos.y < 158 && t < 30; t += dt) w.step(keys(0, w.kmh() < 75));
        w.go(4, {}); NEED(w.b.up.z > .95f && std::fabs(w.b.vel.z) < .1f, "lands badly after a jump: %.2f", w.b.up.z);
    }
    {
        World w(r, dt); w.grip = [](float, float) { return .75f; }; w.reach(45); float most = 0;
        for (float t = 0; t < 2.5f; t += dt) { w.step(keys(1, 1)); most = std::max(most, w.slide()); }
        NEED(most < 50, "wet, full throttle: %.0f degrees", most);
    }
}

// All sliders at their ends: nothing tips over, and a bend at speed never ends in a spin.
static void ends(const Row &r, float dt)
{
    for (int bits = 0; bits < 1 << KNOBS; bits += 9) {
        int knobs[KNOBS]; for (int i = 0; i < KNOBS; ++i) knobs[i] = bits >> i & 1 ? KNOB_MOST : -KNOB_MOST;
        World w(r, dt, knobs); w.reach(std::min(120.f, r.car.top * 3.6f * .7f)); float up = 1, most = 0; bool fine = true;
        for (int k = 0; k < 3; ++k) for (float t = 0; t < .8f; t += dt) { fine &= w.step(keys(k & 1 ? -1 : 1, 1)); up = std::min(up, w.b.up.z); most = std::max(most, w.slide()); }
        NEED(fine && up > .88f && most < 75, "sliders %02x: %.0f degrees, upright %.2f", bits, most, up);
    }
}

// A real steering wheel: the car follows it both ways, the tyres pull it straight, and a wheel that is let go comes to rest in the middle.
static Input rimmed(float steer, float gas, float brake = 0) { Input i = keys(steer, gas, brake); i.analog = true; return i; }
static void steered(const Row &r, float dt)
{
    const float top = r.car.top * 3.6f;
    for (float v : {std::min(50.f, top * .5f), std::min(110.f, top * .8f)}) {
        float g[2], rim[2]; int k = 0;
        for (float s : {-.15f, .15f}) { World w(r, dt); w.reach(v); for (float t = 0; t < 1.2f; t += dt) w.step(rimmed(s, .3f)); g[k] = w.g(); rim[k++] = w.m.rim; }
        NEED(g[0] < -.03f && std::fabs(g[0] + g[1]) < .05f && rim[0] > .02f && rim[1] < -.02f, "wheel at %.0f km/h: %.2f and %.2f g, rim %.2f and %.2f", v, g[0], g[1], rim[0], rim[1]);
        World w(r, dt); w.reach(v); float most = 0, up = 1; bool fine = true;
        for (int i = 0; i < 4; ++i) for (float t = 0; t < .8f; t += dt) { fine &= w.step(rimmed(i & 1 ? -.35f : .35f, .5f)); most = std::max(most, w.slide()); up = std::min(up, w.b.up.z); }
        NEED(fine && up > .88f && most < 50, "swings the wheel at %.0f km/h: %.0f degrees, upright %.2f", v, most, up);
    }
}
static void let_go(int id, float kmh, float strength, float dt)
{
    const Row *row = nullptr; for (const Row &r : ROWS) if (r.id == id) row = &r;
    World w(*row, dt); w.reach(kmh);
    feedback::Set set; set.strength = strength; set.limit = std::min(.7f, strength); set.damper = 1.2f / strength;
    feedback::Rim rim; const float h = .004f, FULL = 450 / 57.3f, J = .012f, NM = 3.9f; float at = .12f, v = 0, left = 0, t = 0, next = 0; wheel::Feel f{};
    for (; t < 9; t += h) {
        if (t >= next) {
            next += dt; w.step(rimmed(at, clamp((kmh - w.kmh()) * .2f + .2f, 0, 1)));
            f.flags = wheel::DRIVING; f.torque = w.m.rim; f.speed = dot(w.b.vel, w.b.fwd); f.front_slip = std::max(w.m.used[FL], w.m.used[FR]); f.rear_slip = std::max(w.m.used[RL], w.m.used[RR]);
        }
        const float force = rim.next(set, f, 0, at, h);
        if (t < 1.5f) continue;                 // held until then
        v += h * (NM * force - .1f * clamp(v * 20, -1, 1)) / J; at += h * v / FULL;
        if (std::fabs(at) > 1) { at = clamp(at, -1, 1); v = 0; }
        if (t > 7) left = std::max(left, std::fabs(at));
    }
    OK(left < .03f, "car %d, %.0f km/h, %.0f fps, strength %.1f: wheel let go, at rest within %.0f degrees", id, kmh, 1 / dt, strength, left * 450);
}

// ---------------------------------------------------------------------- the DLL in the game
template <class T> static T &g(uint8_t *p, size_t o) { return *(T *)(p + o); }
static uint8_t car[0x2000], mat[0x100], hand[0x200], ped[0x1000];
static int theirs = 0, pairs = 0;
static float key = 0;
static V belt;
static void their_suspension(uint8_t *) { ++theirs; }
static void their_pair(uint8_t *, int, int, float, void *, void *, float, float, float, uint32_t, float) { ++pairs; }
static int16_t their_steering(void *) { return (int16_t)std::lround(key * 128); }
static float *their_speed(void *, float *o, const float *) { o[0] = belt.x / 50; o[1] = belt.y / 50; o[2] = belt.z / 50; return o; }
static void jump(uint32_t at, void *to) { uint8_t c[12] = {0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0}; memcpy(c + 2, &to, 8); memcpy(g_image + at, c, 12); }

static void make_game()
{
    g_image = (uint8_t *)mmap(nullptr, IMAGE, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    g<int>(g_image, 0x3c) = 0x100; g<uint32_t>(g_image, 0x100) = 0x4550; g<uint32_t>(g_image, 0x108) = g_at.stamp; g<uint32_t>(g_image, 0x150) = IMAGE;
    g<uint8_t *>(g_image, g_at.slot) = g_image + g_at.suspension;
    for (uint32_t c : g_at.calls) { g_image[c] = 0xe8; g<int32_t>(g_image, c + 1) = (int32_t)g_at.pair - (int32_t)(c + 5); }
    jump(g_at.suspension, (void *)their_suspension); jump(g_at.pair, (void *)their_pair); jump(g_at.steering, (void *)their_steering); jump(g_at.speed_at, (void *)their_speed);
}

struct Ride {               // the game around one car, in its own units
    World w; bool ours = false; int passed = 0;
    explicit Ride(int id, float dt = .05f) : w(row(id), dt)
    {
        memset(car, 0, sizeof car); memset(hand, 0, sizeof hand); memset(ped, 0, sizeof ped); belt = {};
        g<uint8_t *>(car, 0x18) = mat; g<uint8_t *>(car, 0x5b0) = hand; g<uint8_t *>(car, 0x6a8) = ped;
        car[0x30] = 1; g<uint16_t>(car, 0x3a) = id; g<uint32_t>(car, 0x78) = 2;
        g<float>(car, 0xc4) = w.s.mass; g<float>(car, 0xd0) = .001f; g<float>(car, 0xe0) = w.s.com_y; g<float>(car, 0xe4) = w.s.com_z;
        g<float>(hand, 0xac) = w.s.level; g<float>(hand, 0xc0) = w.s.bias; g<float>(hand, 0xa0) = 32;
        w.m.car.lock = clamp(32 * PI / 180, .5f, .62f);
        for (int i = 0; i < 4; ++i) { g<float>(car, 0xbe0 + i * 4) = w.s.spring; g<float>(car, 0xbf0 + i * 4) = w.s.spring + w.s.radius; }
        g<uint8_t *>(g_image, g_at.players) = ped; g_image[g_at.focus] = 0; g<uint8_t *>(ped, 0x7c8) = car; ped[0x635] = 1;
    }
    static const Row &row(int id) { for (const Row &r : ROWS) if (r.id == id) return r; abort(); }
    static void put(size_t o, V v, float k = 1) { v = v * k; memcpy(car + o, &v, 12); }
    void step(const Input &in, bool script = true)
    {
        Body &b = w.b; const float ts = w.dt * 50;
        g_clock += (ULONGLONG)std::lround(w.dt * 1000);
        if (script) modlab_drive(1, 0, 0, 0);
        g<float>(g_image, g_at.step) = ts;
        memcpy(mat, &b.right, 12); memcpy(mat + 16, &b.fwd, 12); memcpy(mat + 32, &b.up, 12); memcpy(mat + 48, &w.pos, 12);
        V v = b.vel * .02f; v.z -= .008f * ts; put(0x7c, v, std::pow(1 - g<float>(car, 0xd0) * len(v), ts));
        b.spin = b.spin * std::pow(.99f, ts); put(0x88, b.spin, .02f);
        Touch t[4]; w.touch(t);
        for (int i = 0; i < 4; ++i) {
            g<float>(car, 0xb3c + i * 4) = t[i].on ? t[i].ratio : 1; float &c = g<float>(car, 0xb5c + i * 4); c = t[i].on ? 4 : std::max(0.f, c - ts);
            put(0xa2c + i * 0x44, t[i].at + w.pos); put(0xa3c + i * 0x44, t[i].normal);
        }
        key = in.steer; g<float>(car, 0x710) = in.gas; g<float>(car, 0x714) = in.brake; car[0x670] = 0x10 | (in.hand ? 0x20 : 0);
        const int before = theirs, p = pairs; float z[4] = {};
        g<void (*)(uint8_t *)>(g_image, g_at.slot)(car);
        ours = theirs == before;
        for (int k = 0; k < 2; ++k)
            ((void (*)(uint8_t *, int, int, float, void *, void *, float, float, float, uint32_t, float))target(g_at.calls[k]))(car, k, k + 2, 0, z, z, 0, 0, 0, k == 0, 0);
        passed = pairs - p;
        memcpy(&v, car + 0x7c, 12); b.vel = v * 50; memcpy(&v, car + 0x88, 12); b.spin = v * 50;
        w.move();
    }
};

static void in_the_game()
{
    make_game();
    if (FILE *f = fopen((g_folder + "/modlab-gta-handling.ini").c_str(), "w")) { fputs("[handling]\ngrip=900\nsteering=x\n\xff\xfe junk\nbrakes = -3\nother=4\ndrift", f); fclose(f); }
    const std::vector<uint8_t> code(g_image + g_at.calls[0] - 16, g_image + g_at.calls[2] + 16);
    g<uint32_t>(g_image, 0x108) = 1; OK(modlab_drive(1, 0, 0, 0) == -1, "another version of the game: nothing changes"); g<uint32_t>(g_image, 0x108) = g_at.stamp;
    g_image[g_at.calls[1]] = 0x90; OK(modlab_drive(1, 0, 0, 0) == -1 && g<uint8_t *>(g_image, g_at.slot) == g_image + g_at.suspension, "someone else's code: nothing changes"); g_image[g_at.calls[1]] = 0xe8;
    OK(g_knob[physics::GRIP] == 5 && g_knob[STEER] == 0 && g_knob[BRAKES] == -3 && g_knob[DRIFT] == 0, "settings are read, junk is not");
    for (int &k : g_knob) k = 0;
    OK(modlab_drive(1, 0, 0, 0) == 1 && modlab_drive(1, 0, 0, 0) == 1, "on");
    int live[5] = {};
    for (int id : {411, 420, 403, 445}) for (float dt : {.05f, 1 / 60.f}) {
        Ride a(id, dt); World b = a.w; bool ours = true; float worst = 0;
        auto ride = [&](float t, Input in) { for (int i = 0; i < std::lround(t / dt); ++i) { a.step(in); b.step(in); ours &= a.ours && !a.passed; worst = std::max(worst, len(a.w.b.vel - b.b.vel)); } };
        ride(1, {}); ride(12, keys(0, 1)); ride(1, keys(1, .5f)); ride(1, keys(-1, .5f)); ride(2, keys(0, 0, 1)); ride(3, keys(0, .5f));
        const bool told = modlab_drive_live(live, 5) == 1 && live[0] > 500 && live[0] <= 11000;
        ride(4, keys(0, 0, 1));
        OK(ours && worst < 1.5f && told && a.w.b.up.z > .97f, "car %d at %.0f fps drives in the game as it does here (%.2f m/s apart)", id, 1 / dt, worst);
    }
    const Input half = keys(0, .5f);
    auto falls = [&](const char *what, auto change) { Ride r(411); r.w.go(1, half); for (int i = 0; i < 5; ++i) r.step(half); const bool was = r.ours; change(r); r.step(half); OK(was && !r.ours && r.passed == 2, "%s: the game drives", what); };
    falls("vehicle that is not in the list", [](Ride &) { g<uint16_t>(car, 0x3a) = 999; });
    falls("another driver", [](Ride &) { g<uint8_t *>(car, 0x6a8) = nullptr; });
    falls("player on foot", [](Ride &) { ped[0x635] = 0; });
    falls("on its side", [](Ride &r) { r.w.b.up = {1, 0, 0}; r.w.b.right = {0, 0, -1}; });
    falls("mass is not a number", [](Ride &) { g<float>(car, 0xc4) = NAN; });
    falls("speed is not a number", [](Ride &r) { r.w.b.vel.x = NAN; });
    falls("no springs", [](Ride &) { g<float>(car, 0xbe0) = 0; });
    falls("steering lock is nonsense", [](Ride &) { g<float>(hand, 0xa0) = 0; });
    falls("no handling", [](Ride &) { g<void *>(car, 0x5b0) = nullptr; });
    falls("held in place", [](Ride &) { g<uint32_t>(car, 0x78) = 2 | 0x20; });
    {
        Ride r(411); belt = {0, 3, 0}; for (int k = 0; k < 4; ++k) g<void *>(car, 0xc50 + k * 8) = ped;
        for (int i = 0; i < 200; ++i) r.step({});
        OK(std::fabs(r.w.b.vel.y - 3) < .3f, "a moving floor takes the car along: %.2f of 3 m/s", r.w.b.vel.y);
    }
    {
        float turned[2];
        for (int k : {0, 1}) { g_knob[physics::GRIP] = k ? -5 : 0; Ride r(411); for (int i = 0; i < 100; ++i) r.step(keys(0, r.w.kmh() < 80)); for (int i = 0; i < 30; ++i) r.step(keys(1, .5f)); turned[k] = r.w.g(); }
        g_knob[physics::GRIP] = 0; OK(turned[1] < turned[0] * .92f, "less grip on the slider: %.2f g becomes %.2f g", turned[0], turned[1]);
    }
    {
        Ride r(411); r.step(half); g_clock += 3200; r.step(half, false); const bool silent = !r.ours; r.step(half); OK(silent && r.ours, "script silent for 3 s: the game drives, until it is back");
        OK(modlab_keep(7, 1234, 1) == 1234 && modlab_keep(7, 0, 0) == 1234 && modlab_keep(5000, 1, 1) == 0, "numbers kept for the script");
        OK(modlab_drive(0, 0, 0, 0) == 0 && g<uint8_t *>(g_image, g_at.slot) == g_image + g_at.suspension && !memcmp(code.data(), g_image + g_at.calls[0] - 16, code.size()), "off: the memory of the game is as it was");
        r.step(half, false); OK(!r.ours && r.passed == 2 && !modlab_drive_live(live, 5), "off: the game drives");
        r.step(half); OK(r.ours, "on again");
    }
}

// The wheel in the game: a socket on this PC plays the program ModLab Wheel.
static void wheel_in_the_game()
{
    const std::string ini = g_folder + "/modlab-wheel.ini";
    const auto write = [&](const char *t) { if (FILE *f = fopen(ini.c_str(), "w")) { fputs(t, f); fclose(f); } modlab_drive(0, 0, 0, 0); modlab_drive(1, 0, 0, 0); };
    const auto ride = [] { Ride r(411); for (int i = 0; i < 120; ++i) r.step(keys(i > 60 && i < 90, .6f)); return r.w.b; };
    remove(ini.c_str()); modlab_drive(0, 0, 0, 0); modlab_drive(1, 0, 0, 0); OK(!g_link.is_open(), "wheel: without the file no socket"); const Body none = ride();
    write("from = \nfrom = 999.1.1.1\n"); OK(!g_link.is_open(), "wheel: a wrong address, no socket");
    write("[wheel]\r\nfrom = 127.0.0.1\r\n"); OK(g_link.is_open(), "wheel: socket open"); const Body idle = ride();
    OK(!memcmp(&none.vel, &idle.vel, sizeof none.vel) && !memcmp(&none.spin, &idle.spin, sizeof none.spin), "wheel: nobody steers, the car drives exactly as before");
    const int s = socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK, 0); sockaddr_in to{}; to.sin_family = AF_INET; to.sin_port = htons(wheel::PORT); inet_pton(AF_INET, "127.0.0.1", &to.sin_addr);
    if (connect(s, (sockaddr *)&to, sizeof to)) abort();
    uint32_t seq = 0; wheel::Feel feel{}; int answers = 0;
    Ride r(411);
    const auto drive = [&](float steer, float gas, float brake, Input in, uint32_t buttons = 0) {
        const wheel::Controls c{wheel::TO_GAME, ++seq, seq * 1000, steer, gas, brake, buttons}; if (send(s, &c, sizeof c, 0) < 0) abort();
        r.step(in); wheel::Feel f; while (recv(s, &f, sizeof f, 0) == (ssize_t)sizeof f) { feel = f; ++answers; }
    };
    for (int i = 0; i < 80; ++i) drive(0, .8f, 0, {});
    OK(r.w.kmh() > 40 && answers > 70 && feel.magic == wheel::TO_WHEEL && feel.echo_us == seq * 1000 && feel.flags == wheel::DRIVING, "wheel: drives with its own gas, %.0f km/h, %d answers", r.w.kmh(), answers);
    for (int i = 0; i < 25; ++i) drive(.25f, .4f, 0, {});
    OK(r.w.yaw() > .1f && feel.torque < -.05f && r.ours, "wheel to the right: turns right, the tyres pull back (%.2f)", feel.torque);
    for (int i = 0; i < 30; ++i) drive(-.25f, .4f, 0, {});
    OK(r.w.yaw() < -.1f && feel.torque > .05f, "wheel to the left: turns left");
    for (int i = 0; i < 5; ++i) drive(-.25f, 0, 0, keys(1, 0));
    OK(feel.flags & wheel::KEYBOARD, "a steering key takes over");
    for (int i = 0; i < 10; ++i) drive(-.25f, 0, 0, {}); OK(feel.flags & wheel::KEYBOARD, "the wheel that is still turned stays out of it");
    for (int i = 0; i < 160; ++i) drive(0, 0, 1, {}); const float stood = r.w.kmh(); for (int i = 0; i < 40; ++i) drive(0, 0, 1, {});
    OK(std::fabs(stood) < 1 && std::fabs(r.w.kmh()) < 1, "brakes to a stop and stands still, foot on the brake");
    for (int i = 0; i < 10; ++i) drive(0, 0, 0, {}); for (int i = 0; i < 40; ++i) drive(0, 0, .8f, {}); OK(r.w.kmh() < -4, "brake again: reverse, %.0f km/h", r.w.kmh());
    for (int i = 0; i < 100; ++i) drive(0, .8f, 0, {}); OK(r.w.kmh() > 20, "gas: forward again");
    g<uint16_t>(g_image + g_at.pad, 0x30) = 1; drive(.5f, 1, 0, {}); OK(g<float>(car, 0x710) == 0 && feel.flags & wheel::KEYBOARD, "a film: the wheel does nothing"); g<uint16_t>(g_image + g_at.pad, 0x30) = 0;
    for (int i = 0; i < 20; ++i) drive(0, .5f, 0, {}); for (int i = 0; i < 6; ++i) r.step({}); OK(!g_driver.wheel && g<float>(car, 0x710) == 0, "wheel gone: keyboard, no gas left behind");
    close(s); modlab_drive(0, 0, 0, 0); OK(!g_link.is_open(), "off: socket closed"); remove(ini.c_str());
}

int main(int argc, char **argv)
{
    if (argc > 1) g_folder = argv[1];
    if (argc > 2) g_at = BUILDS[1];          // the build of the Epic Games Store
    int n = 0; const int was = bad;
    for (const Row &r : ROWS) { behaviour(r, .05f); if (n++ % 4 == 0) behaviour(r, 1 / 60.f); if (n % 8 == 0) ends(r, .05f); }
    OK(bad == was, "%d cars: stand still, reach their speed, brake, turn, drift and jump without tipping over", n);
    for (const Row &r : ROWS) { steered(r, .05f); steered(r, 1 / 60.f); }
    OK(bad == was, "%d cars follow a steering wheel", n);
    for (float dt : {1 / 30.f, 1 / 60.f}) for (float k : {.2f, .5f, 1.f}) for (int id : {565, 401, 411}) let_go(id, 90, k, dt);
    in_the_game();
    wheel_in_the_game();
    printf(bad ? "%d FAILED\n" : "all passed\n", bad);
    return bad != 0;
}
