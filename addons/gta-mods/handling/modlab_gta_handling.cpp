// ModLab driving model for GTA San Andreas DE: works out the player's car itself (drive_core.h).
//
// Loaded by CLEO/modlab-gta-handling[mem][dll].js, which calls it 20 times a second:
//   modlab_drive(on, grip, lock, spring)   1 = the own model is on, 0 = off, -1 = not possible (other version of the game).
//                                          lock and spring: 1/10000 of what the car has without a setting of the script
//   modlab_keep(place, bits, set)          2048 numbers that outlive the script
//   modlab_drive_live(v, n)                1 while the model drives. v: engine speed (1/10000 of the maximum), gear (-1 = reverse),
//                                          load (1/1000), slip angle (1/1000 rad), slip of the wheels that pull (1/100, 100 = most grip)
// The sliders of ModLab's page are in modlab-gta-handling.ini next to this DLL, -5 to 5, read when the game starts.
//
// A real steering wheel: modlab-wheel.ini next to this DLL names the PC that may steer (from = 127.0.0.1 for this one). The program
// ModLab Wheel on that PC sends the wheel and the pedals, and gets back what the tyres do (addons/gta-wheel). Without the file no socket is opened.
//
// Two places of the game are changed in memory while it is on, and put back when it goes off:
//   - the pointer to the car's suspension routine: works out springs, tyres, engine and steering here
//   - three calls of the routine for a pair of wheels: gets the results instead of adding forces of its own
// Anything that is not a car of the list, not driven by the player or not as expected goes to the game's own routines.
#ifdef _WIN32
#include <winsock2.h>
#endif
#include <windows.h>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <string>
#include "drive_core.h"
#include "cars.h"
#include "../../gta-wheel/link.h"

namespace {
constexpr uint32_t IMAGE = 0x5ca4400;
// Two builds of the same version, by the time stamp of the exe: the second one is from the Epic Games Store.
struct Places { uint32_t stamp, suspension, slot, pair, calls[3], speed_at, steering, pad, step, focus, players, grip, grip_road, surface, wheel_kind, wet; };
constexpr Places BUILDS[] = {
    {0x66fc70b2, 0x1392c20, 0x4322df0, 0x13937a0, {0x1382b09, 0x1382b75, 0x1382bce}, 0x115dc30, 0x1156e00, 0x53e8810, 0x523a2d8, 0x522bcf6, 0x53eb720,
     0x53ea610, 0x53ea640, 0x53ea6a1, 0x53ea974, 0x5300ff4},
    {0x66fc8849, 0x1392550, 0x4322de8, 0x13930d0, {0x1382439, 0x13824a5, 0x13824fe}, 0x115d510, 0x11566e0, 0x53e8830, 0x523a2dc, 0x521f79a, 0x53eb740,
     0x53ea630, 0x53ea660, 0x53ea6c1, 0x53ea994, 0x5301004}};
Places g_at = BUILDS[0];
constexpr float PACE = 50;              // the game counts in steps of 1/50 s

uint8_t *g_game = nullptr;
std::atomic<bool> g_on{false};
void *g_jump = nullptr;                 // near the game, leads its calls to us
ULONGLONG g_called = 0;                 // the script calls 20 times a second; silence for 3 s = script gone
float g_lock = 0, g_spring = 0;
int32_t g_keep[2048];
int g_strange = 0;

physics::Model g_model;
uint8_t *g_car = nullptr, *g_handling = nullptr; int g_id = 0;       // whose state is in g_model
bool g_active = false;                  // this picture is ours: the wheel pairs take our results
ULONGLONG g_last = 0;
std::atomic<int> g_live[5];
std::atomic<ULONGLONG> g_seen{0};
int g_knob[physics::KNOBS];             // -5 to 5
std::wstring g_dir;                     // where this DLL is
wheel::Link g_link; wheel::Driver g_driver;
bool g_put = false; float g_put_gas = 0, g_put_brake = 0;       // the pedals of the wheel, as left in the car
physics::V g_left; float g_lean = 0;    // speed and lean at the end of the last picture: what changed since was a crash or a bump
const char *const KNOB_NAME[physics::KNOBS] = {"grip", "steering", "brakes", "springs", "drift", "power"};

template <class T> T &at(uint8_t *p, size_t o) { return *(T *)(p + o); }
physics::V vec(uint8_t *p) { return {at<float>(p, 0), at<float>(p, 4), at<float>(p, 8)}; }
bool good(physics::V v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }

float ground_grip(uint8_t *car, int i, uint8_t *point)
{
    const uint32_t kind = at<uint32_t>(g_game, g_at.wheel_kind) & 7, row = point[0x23] * 12u;
    const uint32_t group = at<uint32_t>(g_game, g_at.surface + 3 + row) & 7, flags = at<uint32_t>(car, 0x5c0);
    const float road = at<float>(g_game, g_at.grip_road + kind * 4);
    float g = road > 0 ? at<float>(g_game, g_at.grip + (kind + group * 6) * 4) / road : 1;
    g *= 1 + (int8_t)g_game[g_at.surface + row] * .006f * at<float>(g_game, g_at.wet);
    if (group > 2) g *= flags & 0x200000 ? 1.4f : flags & 0x100000 ? 1.15f : 1;
    if (car[0x8ad + i] == 1) g *= .55f;         // flat tyre
    return std::isfinite(g) ? physics::clamp(g, .15f, 1.5f) : 1;
}

// The first call: reads the sliders and keeps this DLL loaded, because the game calls it from now on and the script may start again.
void begin()
{
    static bool done = false;
    if (done) return;
    done = true;
    wchar_t path[MAX_PATH * 2] = {0};
    HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&begin, &self);
    std::wstring p(path, GetModuleFileNameW(self, path, MAX_PATH * 2));
    g_dir = p.substr(0, p.find_last_of(L'\\') + 1);
    FILE *f = _wfopen((g_dir + L"modlab-gta-handling.ini").c_str(), L"rb");
    if (!f) return;
    char line[128], name[32]; int v;
    while (fgets(line, sizeof line, f))
        if (sscanf(line, " %31[a-z] = %d", name, &v) == 2)
            for (int i = 0; i < physics::KNOBS; ++i)
                if (!strcmp(name, KNOB_NAME[i])) g_knob[i] = std::max(-physics::KNOB_MOST, std::min(physics::KNOB_MOST, v));
    fclose(f);
}

double seconds()
{
    LARGE_INTEGER t, f; QueryPerformanceCounter(&t); QueryPerformanceFrequency(&f);
    return (double)t.QuadPart / (double)f.QuadPart;
}
void open_wheel()
{
    if (g_link.is_open()) return;
    FILE *f = _wfopen((g_dir + L"modlab-wheel.ini").c_str(), L"rb");
    if (!f) return;
    char line[128], from[64] = "";
    while (fgets(line, sizeof line, f)) if (sscanf(line, " from = %63[0-9.]", from) == 1) break;
    fclose(f);
    if (from[0]) g_link.open(from, wheel::PORT);
}
void close_wheel() { g_link.close(); g_driver = wheel::Driver(); g_put = false; }

// No wheel while the game itself does not listen to the player: films, scripts that take over, getting out, arrested, car held by a script.
// The first marks are those that the game's own steering and pedals look at.
bool may_steer(uint8_t *car, uint8_t *ped)
{
    uint8_t *pad = g_game + g_at.pad;
    if (at<uint16_t>(pad, 0x30) || pad[0x14c] || pad[0x16f]) return false;
    const uint32_t doing = at<uint32_t>(ped, 0x5fc);
    return doing != 0x3a && doing != 0x3d && doing != 0x3f && !(car[0x672] & 8);
}
// The answer to the wheel: what its driver should feel.
void tell_wheel(const physics::Body &b, double clock, float jump, bool fresh)
{
    using namespace physics;
    const Model &m = g_model;
    const float speed = dot(b.vel, b.fwd), lean = (m.force[FL] - m.force[FR]) / (b.mass * G);
    if (g_link.alive(clock)) {
        wheel::Feel f{};
        f.flags = wheel::DRIVING | (m.force[FL] + m.force[FR] == 0 ? wheel::AIRBORNE : 0) | (g_driver.wheel ? 0 : wheel::KEYBOARD);
        f.torque = m.rim; f.speed = speed; f.rpm = m.rev;
        f.front_slip = std::max(m.used[FL], m.used[FR]); f.rear_slip = std::max(m.used[RL], m.used[RR]);
        f.rough = clamp((1 - m.road()) * 1.5f, 0, 1) * clamp(std::fabs(speed) / 15, 0, 1);
        f.hit = fresh ? 0 : clamp((jump - .8f) / 8, 0, 1);
        f.kick = fresh ? 0 : clamp((lean - g_lean) * 1.5f, -1, 1);
        g_link.send(f, clock);
    }
    g_left = b.vel; g_lean = lean;
}

// The whole picture for the player's car. False: the game does it.
bool drive(uint8_t *car)
{
    if (!g_on || GetTickCount64() - g_called > 3000) return false;
    uint8_t *ped = at<uint8_t *>(g_game, g_at.players + g_game[g_at.focus] * 0x1c0u);
    if (!ped || !(ped[0x635] & 1) || at<uint8_t *>(ped, 0x7c8) != car || at<uint8_t *>(car, 0x6a8) != ped) return false;
    if (car[0x6a] >> 3 || at<uint32_t>(car, 0x5c0) & 0x20020) return false;
    uint8_t *hand = at<uint8_t *>(car, 0x5b0), *mat = at<uint8_t *>(car, 0x18);
    if (!hand || !mat) return false;
    const int model = at<uint16_t>(car, 0x3a);
    const physics::Car *data = physics::find_car(model);
    if (!data) return false;
    const uint32_t how = at<uint32_t>(car, 0x78);
    // the game has already added its gravity and its drag to the speed: only then it can be taken out again
    if ((how & 0x162) != 2 || !(car[0x30] & 1)) return false;
    const float step = at<float>(g_game, g_at.step), dt = step / PACE, drag = at<float>(car, 0xd0);
    if (!(dt > 0) || dt > .2f || !(drag >= 0) || drag > .1f) return false;

    physics::Body b;
    b.mass = at<float>(car, 0xc4);
    if (!(b.mass > 100) || !(b.mass < 60000)) return false;
    b.com = vec(car + 0xdc); b.right = vec(mat); b.fwd = vec(mat + 0x10); b.up = vec(mat + 0x20);
    if (!good(b.com) || !good(b.right) || !good(b.fwd) || !(b.up.z > .35f) || std::fabs(len(b.fwd) - 1) > .1f) return false;       // on its side or roof
    b.vel = vec(car + 0x7c) * PACE; b.spin = vec(car + 0x88) * PACE;
    if (!good(b.vel) || !good(b.spin)) return false;
    {
        const float now = len(b.vel);
        float was = now;
        for (int i = 0; i < 4; ++i) was = now / std::pow(std::max(.3f, 1 - drag * was / PACE), step);
        if (now > .01f) b.vel = b.vel * (was / now);
        b.vel.z += .008f * PACE * step;
    }
    for (int i = 0; i < 4; ++i) { b.spring[i] = at<float>(car, 0xbe0 + i * 4); if (!(b.spring[i] > 0)) return false; }
    b.radius = physics::clamp(at<float>(car, 0xbf0) - b.spring[0], .2f, 1.2f);
    b.level = g_spring > 0 ? g_spring : at<float>(hand, 0xac);
    b.bias = at<float>(hand, 0xc0);

    using SpeedAt = float *(*)(void *, float *, const float *);
    physics::Touch t[4];
    for (int i = 0; i < 4; ++i) {
        uint8_t *point = car + 0xa2c + i * 0x44;
        const float ratio = at<float>(car, 0xb3c + i * 4);
        if (!(ratio < .9999f)) continue;
        t[i].on = true; t[i].ratio = std::max(0.f, ratio);
        t[i].at = vec(point) - vec(mat + 0x30);
        const physics::V n = vec(point + 0x10);
        t[i].normal = n.z > .35f ? unit(n) : b.up;
        if (!good(t[i].at) || !(len(t[i].at) < 12) || !good(t[i].normal)) return false;
        t[i].grip = ground_grip(car, i, point);
        if (void *under = at<void *>(car, 0xc50 + i * 8)) {        // stands on something that moves
            float out[3] = {}, from[3]; std::memcpy(from, car + 0xc70 + i * 12, 12);
            ((SpeedAt)(g_game + g_at.speed_at))(under, out, from);
            const physics::V v{out[0] * PACE, out[1] * PACE, out[2] * PACE};
            if (good(v) && len(v) < 150) t[i].ground = v;
        }
    }
    physics::Input in;
    in.steer = physics::clamp((float)((int16_t(*)(void *))(g_game + g_at.steering))(g_game + g_at.pad) / 128.f, -1, 1);
    in.gas = at<float>(car, 0x710); in.brake = at<float>(car, 0x714);
    if (!std::isfinite(in.gas) || !std::isfinite(in.brake)) return false;
    in.hand = car[0x670] & 0x20; in.engine = car[0x670] & 0x10; in.burnout = at<uint16_t>(car, 0xbd2) != 0;
    if ((car[0x5c2] & 8) && at<float>(car, 0xc0c) < 0) in.boost = 1.6f;        // nitro

    const ULONGLONG now = GetTickCount64();
    const bool fresh = g_car != car || g_handling != hand || g_id != model || now - g_last > 500;
    double clock = 0;
    if (g_link.is_open()) {
        clock = seconds();
        if (now - g_last > 500) { close_wheel(); open_wheel(); }       // after a menu or a film old packets are waiting: throw them all away
        g_link.poll(clock);
        // While the player gets out or is arrested the game leaves the pedals as they were: what the wheel put there must not stay.
        if (g_put && !fresh && in.gas == g_put_gas && in.brake == g_put_brake) at<float>(car, 0x710) = at<float>(car, 0x714) = in.gas = in.brake = 0;
        const wheel::Driver::Out o = g_driver.take(g_link.now, g_link.alive(clock) && may_steer(car, ped), in.steer, in.gas, in.brake, dot(b.vel, b.fwd));
        g_put = o.analog && (o.gas != in.gas || o.brake != in.brake);
        if (o.analog) {
            in.analog = true; in.steer = o.steer; in.gas = g_put_gas = o.gas; in.brake = g_put_brake = o.brake; in.hand |= o.handbrake;
            at<float>(car, 0x710) = o.gas; at<float>(car, 0x714) = o.brake;        // engine sound and brake lights
        }
    }

    physics::Car now_car = physics::tuned(*data, g_knob);
    const float lock = g_lock > 0 ? g_lock : at<float>(hand, 0xa0);         // degrees
    if (!(lock > 1) || !(lock < 90)) return false;
    now_car.lock = physics::clamp(lock * physics::PI / 180, .5f, .62f);
    if (fresh) {
        g_model.begin(now_car, dot(b.vel, b.fwd), b.radius);
        g_car = car; g_handling = hand; g_id = model;
    }
    g_model.car = now_car;
    g_last = now;
    const float jump = len(b.vel - g_left);
    if (!g_model.step(b, t, in, dt) || len(b.vel) > 300 || len(b.spin) > 60) {
        g_car = nullptr;
        if (++g_strange > 20) g_on = false;             // keeps going wrong: leave it to the game from now on
        return false;
    }
    if (!(how & 0x60)) { const physics::V v = b.vel * (1 / PACE); std::memcpy(car + 0x7c, &v, 12); }
    const physics::V s = b.spin * (1 / PACE);
    std::memcpy(car + 0x88, &s, 12);
    float slip = 0;
    for (int i = 0; i < 4; ++i) if (data->drive == '4' || physics::rear(i) == (data->drive == 'R')) slip = std::max(slip, g_model.used[i]);
    g_live[0] = (int)(g_model.rev * 10000); g_live[1] = g_model.gear; g_live[2] = (int)(g_model.load * 1000);
    g_live[3] = (int)(g_model.drift * 1000); g_live[4] = (int)(slip * 100); g_seen = now;
    if (g_link.is_open()) tell_wheel(b, clock, jump, fresh);
    return true;
}

void on_suspension(uint8_t *car)
{
    if (g_active && g_car == car) g_active = false;
    if (drive(car)) { g_active = true; return; }
    if (g_car == car) g_car = nullptr;
    ((void (*)(uint8_t *))(g_game + g_at.suspension))(car);
}

void on_pair(uint8_t *car, int a, int b, float steer, void *speed, void *place, float x, float y, float z, uint32_t front, float w)
{
    if (g_active && g_car == car && a >= 0 && a < 4 && b >= 0 && b < 4 && (at<float>(car, 0xb5c + a * 4) > 0 || at<float>(car, 0xb5c + b * 4) > 0)) {
        if (front & 255) at<float>(car, 0x708) = -g_model.steer;
        for (int i : {a, b}) { car[0xa4c + i * 0x44] = 0x3c; at<int>(car, 0xce4 + i * 4) = g_model.state[i]; }
        return;
    }
    using Pair = void (*)(uint8_t *, int, int, float, void *, void *, float, float, float, uint32_t, float);
    ((Pair)(g_game + g_at.pair))(car, a, b, steer, speed, place, x, y, z, front & 255, w);
}

bool poke(void *to, const void *from, size_t n)
{
    DWORD old;
    if (!VirtualProtect(to, n, PAGE_EXECUTE_READWRITE, &old)) return false;
    std::memcpy(to, from, n);
    VirtualProtect(to, n, old, &old);
    FlushInstructionCache(GetCurrentProcess(), to, n);
    return true;
}
uint8_t *target(uint32_t call) { return g_game[call] == 0xe8 ? g_game + call + 5 + at<int32_t>(g_game, call + 1) : nullptr; }
void aim(uint32_t call, uint8_t *to) { const int32_t d = (int32_t)(to - (g_game + call + 5)); poke(g_game + call + 1, &d, 4); }

bool attach()
{
    if (!g_game) {
        uint8_t *p = (uint8_t *)GetModuleHandleW(nullptr), *pe = p + at<int32_t>(p, 0x3c);
        if (at<uint32_t>(pe, 0) != 0x4550 || at<uint32_t>(pe, 0x50) != IMAGE) return false;
        for (const Places &b : BUILDS) if (at<uint32_t>(pe, 8) == b.stamp) { g_at = b; g_game = p; }
        if (!g_game) return false;
    }
    void *own = (void *)on_suspension;
    if (at<uint8_t *>(g_game, g_at.slot) != g_game + g_at.suspension) return false;       // someone else is here
    for (uint32_t c : g_at.calls) if (target(c) != g_game + g_at.pair) return false;
    if (!g_jump) {
        for (uint8_t *q = g_game - 0x10000; q > g_game - 0x70000000 && q < g_game; q -= 0x10000)
            if ((g_jump = VirtualAlloc(q, 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE))) break;        // within reach of a call
        if (!g_jump) return false;
        uint8_t code[14] = {0xff, 0x25, 0, 0, 0, 0};
        void *to = (void *)on_pair;
        std::memcpy(code + 6, &to, 8); std::memcpy(g_jump, code, 14);
        FlushInstructionCache(GetCurrentProcess(), g_jump, 14);
    }
    g_active = false; g_car = nullptr; g_strange = 0;
    if (!poke(g_game + g_at.slot, &own, 8)) return false;
    for (uint32_t c : g_at.calls) aim(c, (uint8_t *)g_jump);
    open_wheel();
    g_on = true;
    return true;
}
void detach()
{
    close_wheel();
    g_on = false; g_active = false; g_car = nullptr;
    if (!g_game) return;
    void *back = g_game + g_at.suspension;
    if (at<void *>(g_game, g_at.slot) == (void *)on_suspension) poke(g_game + g_at.slot, &back, 8);
    for (uint32_t c : g_at.calls) if (g_jump && target(c) == (uint8_t *)g_jump) aim(c, g_game + g_at.pair);
}
}  // namespace

extern "C" {
__declspec(dllexport) int modlab_drive(int on, int /*grip*/, int lock, int spring)
{
    begin();
    g_lock = lock / 10000.f; g_spring = spring / 10000.f; g_called = GetTickCount64();
    if (!on) { if (g_on || g_game) detach(); return 0; }
    if (g_strange > 20) return -1;
    return g_on || attach() ? 1 : -1;
}
__declspec(dllexport) int modlab_keep(int place, int bits, int set)
{
    begin();
    if (place < 0 || place >= 2048) return 0;
    if (set) g_keep[place] = bits;
    return g_keep[place];
}
__declspec(dllexport) int modlab_drive_live(int *v, int n)
{
    if (!v || n < 1 || !g_on || GetTickCount64() - g_seen > 200) return 0;
    for (int i = 0; i < n && i < 5; ++i) v[i] = g_live[i];
    return 1;
}
}
