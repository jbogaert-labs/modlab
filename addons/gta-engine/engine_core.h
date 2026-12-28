// ModLab engine synth: the sound of a car engine built live from recordings, without the sound engine of the game.
//
// Plain C++17 that knows nothing of Windows or of one game, so the same code runs in the DLL for San Andreas
// (modlab_gta_engine.cpp), in the offline renderer (test/render.cpp) and later in an add-on for another game. A game only
// has to fill `Input` and silence its own engine sound.
//
//   Pack        recordings cut into engine cycles (two revolutions), each with its engine speed: engine and exhaust,
//               on throttle, off throttle and idle. Written by plugins/gta_engine_pack.py.
//   Drivetrain  turns road speed, throttle and brake into engine speed, gear and load. San Andreas has no engine speed.
//   Synth       plays the cycles that fit the engine speed, one after the other and in phase for all layers, mixes them by
//               load and adds pops when lifting off and changing gear.
//
// Everything here runs on one thread (the audio thread); `Input` is copied in by the caller before each block.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace mle {
constexpr int RATE = 48000;
constexpr float PI = 3.14159265f;
enum Part { ENGINE = 0, EXHAUST = 1, INTAKE = 2, PARTS = 3 };
enum Load { ACCEL = 0, DECEL = 1, IDLE = 2, LOADS = 3 };

inline float db(float v) { return std::pow(10.f, v / 20.f); }
inline float clamp01(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
inline float mixf(float a, float b, float t) { return a + (b - a) * t; }
inline float ramp(float x, float a, float b) { return clamp01((x - a) / (b - a)); }

struct Rng {                    // xorshift32: small, repeatable in tests
    uint32_t s = 0x9e3779b9;
    uint32_t next() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s; }
    float uni() { return (next() >> 8) / 16777216.f; }
    float bi() { return uni() * 2 - 1; }
};

// ------------------------------------------------------------------------------------------------- recordings
struct Grain { uint32_t pos, len; float rpm, gain; int take; };     // take: the uninterrupted piece of recording it is from

struct Layer {
    int part = 0, load = 0;
    float gain = 1;
    std::vector<int16_t> x;
    std::vector<Grain> g;       // sorted by engine speed
    int takes = 1;
    float lo() const { return g.front().rpm; }
    float hi() const { return g.back().rpm; }
    float at(double p) const    // 4-point Hermite
    {
        int64_t i = (int64_t)p;
        if (i < 1 || i + 2 >= (int64_t)x.size()) return 0;
        float t = (float)(p - i), a = x[i - 1], b = x[i], c = x[i + 1], d = x[i + 2];
        float m = .5f * (c - a), n = .5f * (d - b), e = b - c;
        return (((2 * e + m + n) * t - (3 * e + 2 * m + n)) * t * t + m * t + b) / 32768.f;
    }
};

struct Config {                 // the car; ModLab writes these next to the recordings
    float idle_rpm = 720, redline = 6200, launch_rpm = 2300;
    float shift_s = .16f, wheel_top = 50;            // m/s at the redline of the last gear
    int gears = 5;
    std::array<float, 10> ratio{.24f, .40f, .58f, .79f, 1.f, 1.f, 1.f, 1.f, 1.f, 1.f};     // top speed per gear / wheel_top
    float engine_db = -8, exhaust_db = 0, intake_db = -6, decel_db = -6, idle_db = -6, volume_db = 0, pops = .8f;
    float top_speed = 0;                            // m/s the car reaches in the game (0: 83% of wheel_top)
};

struct Pack {
    Config cfg;
    std::vector<Layer> layers;
};

// File: "MLES" u32 version(1), u32 n floats + the floats of Config in order, u32 layers, then per layer u32 part, load,
// rate, samples, grains, f32 gain, grains x {u32 pos, u32 len, f32 rpm}, samples x i16. Little endian, checked fully.
inline bool read_pack(const std::vector<uint8_t> &b, Pack &out, std::string &err)
{
    size_t p = 0;
    auto fail = [&](const char *m) { err = m; return false; };
    auto get = [&](void *d, size_t n) { if (n > b.size() - p) return false; std::memcpy(d, b.data() + p, n); p += n; return true; };
    auto u32 = [&](uint32_t &v) { return get(&v, 4); };
    uint32_t magic = 0, ver = 0, n = 0;
    if (!u32(magic) || magic != 0x53454c4d || !u32(ver) || ver != 1) return fail("not an engine sound pack of version 1");
    if (!u32(n) || n != 24) return fail("unknown settings block");
    float f[24];
    if (!get(f, sizeof f)) return fail("file too short");
    for (float v : f) if (!std::isfinite(v)) return fail("invalid setting");
    Config c;
    c.idle_rpm = f[0]; c.redline = f[1]; c.launch_rpm = f[2]; c.shift_s = f[3]; c.wheel_top = f[4]; c.gears = (int)f[5];
    for (int i = 0; i < 10; ++i) c.ratio[i] = f[6 + i];
    c.engine_db = f[16]; c.exhaust_db = f[17]; c.intake_db = f[18]; c.decel_db = f[19]; c.idle_db = f[20]; c.volume_db = f[21];
    c.pops = f[22]; c.top_speed = f[23];
    if (c.idle_rpm < 300 || c.redline < c.idle_rpm * 2 || c.redline > 20000 || c.launch_rpm < c.idle_rpm || c.launch_rpm > c.redline ||
        c.shift_s < 0 || c.shift_s > 1 || c.wheel_top < 5 || c.wheel_top > 200 || c.gears < 1 || c.gears > 10)
        return fail("setting out of range");
    for (int i = 0; i < c.gears; ++i)
        if (c.ratio[i] < .02f || c.ratio[i] > 2 || (i && c.ratio[i] <= c.ratio[i - 1])) return fail("gear ratios out of order");
    for (float v : {c.engine_db, c.exhaust_db, c.intake_db, c.decel_db, c.idle_db, c.volume_db})
        if (v < -60 || v > 24) return fail("level out of range");
    if (c.top_speed < 0 || c.top_speed > 200 || c.pops < 0 || c.pops > 2) return fail("setting out of range");
    if (!u32(n) || n < 1 || n > 32) return fail("wrong number of layers");
    std::vector<Layer> ls(n);
    bool has[LOADS] = {};
    for (auto &l : ls) {
        uint32_t part, load, rate, ns, ng;
        if (!u32(part) || !u32(load) || !u32(rate) || !u32(ns) || !u32(ng) || !get(&l.gain, 4)) return fail("file too short");
        if (part >= PARTS || load >= LOADS || rate != RATE || ng < 3 || ng > 20000 || ns > 48000u * 120 || !(l.gain >= 0 && l.gain < 100))
            return fail("invalid layer");
        l.part = (int)part; l.load = (int)load;
        if ((size_t)ng * 12 + (size_t)ns * 2 > b.size() - p) return fail("file too short");
        l.g.resize(ng);
        for (auto &g : l.g) {
            get(&g.pos, 4); get(&g.len, 4); get(&g.rpm, 4);
            if (g.len < 64 || g.len > 48000 || g.pos > ns || g.len > ns - g.pos || !(g.rpm > 100 && g.rpm < 25000)) return fail("invalid cycle");
        }
        l.x.resize(ns);
        get(l.x.data(), (size_t)ns * 2);
        // A layer can hold several takes, one after the other: a new one starts at a gap or a jump in engine speed.
        l.takes = 0;
        for (uint32_t i = 0; i < ng; ++i) {
            if (i) {
                const Grain &a = l.g[i - 1], &c = l.g[i];
                int64_t gap = (int64_t)c.pos - (int64_t)a.pos - a.len;
                if (std::llabs(gap) > (int64_t)a.len * 5 / 2 || std::fabs(std::log(c.rpm / a.rpm)) > .2f) ++l.takes;
            }
            l.g[i].take = l.takes;
        }
        ++l.takes;
        // Cycles of one recording differ in level. Take out most of the jumps between neighbours, keep the trend over the revs.
        std::stable_sort(l.g.begin(), l.g.end(), [](const Grain &a, const Grain &c) { return a.rpm < c.rpm; });
        std::vector<float> e(ng), w(ng);
        for (uint32_t i = 0; i < ng; ++i) {
            double s = 0;
            for (uint32_t k = 0; k < l.g[i].len; ++k) { double v = l.x[l.g[i].pos + k]; s += v * v; }
            e[i] = .5f * (float)std::log(s / l.g[i].len + 1);
        }
        for (int i = 0; i < (int)ng; ++i) {
            int from = i, to = i;                   // five neighbours on each side, from the same take
            for (int k = i - 1, left = 5; left && k >= 0; --k) if (l.g[k].take == l.g[i].take) { from = k; --left; }
            for (int k = i + 1, left = 5; left && k < (int)ng; ++k) if (l.g[k].take == l.g[i].take) { to = k; --left; }
            float s = 0; int m = 0;
            for (int k = from; k <= to; ++k) if (l.g[k].take == l.g[i].take) { s += e[k]; ++m; }
            l.g[i].gain = std::exp(std::max(-.5f, std::min(.5f, .8f * (s / m - e[i]))));
        }
        has[load] = true;
    }
    if (!has[ACCEL] || !has[DECEL]) return fail("on- and off-throttle recordings are needed");
    out.cfg = c; out.layers = std::move(ls);
    return true;
}

// What makes one car out of a shared recording: its own engine and gearbox, and how the recording is coloured.
struct Voicing {
    Config cfg;
    float pitch = 1;            // the recording sounds this much higher or lower than it was, at the same engine speed
    float dark = 0;             // Hz: softens everything above (0: off)
    float deep = 0;             // dB more or less below 160 Hz
    float low = 0;              // dB louder at idle, fading to nothing at 70% of the way to the redline
    bool bangs = false;         // a sports car: real pops from the exhaust
};
inline bool sane(const Voicing &v)
{
    const Config &c = v.cfg;
    if (!(c.idle_rpm >= 300 && c.redline >= c.idle_rpm * 2 && c.redline <= 20000 && c.launch_rpm >= c.idle_rpm && c.launch_rpm <= c.redline)) return false;
    if (!(c.shift_s >= 0 && c.shift_s <= 1 && c.wheel_top >= 3 && c.wheel_top <= 200 && c.gears >= 1 && c.gears <= 10)) return false;
    for (int i = 0; i < c.gears; ++i) if (!(c.ratio[i] >= .02f && c.ratio[i] <= 2) || (i && c.ratio[i] <= c.ratio[i - 1])) return false;
    for (float d : {c.engine_db, c.exhaust_db, c.intake_db, c.decel_db, c.idle_db, c.volume_db, v.deep, v.low}) if (!(d >= -60 && d <= 24)) return false;
    return c.pops >= 0 && c.pops <= 2 && c.top_speed >= 0 && c.top_speed <= 200 && v.pitch >= .5f && v.pitch <= 2 && (v.dark == 0 || (v.dark >= 300 && v.dark <= 20000));
}

// ------------------------------------------------------------------------------------------------- driving
struct Input {
    bool in_car = false, interior = false, air = false;
    float speed = 0;            // m/s
    float throttle = 0, brake = 0;  // 0..1; throttle -1: the game does not tell, work both out from the speed
    float rpm = 0;              // engine speed, for games that report it (0: work it out from the road speed)
    int gear = 0;
    float health = 1000;
    float distance = 6, pan = 0;    // camera to car (m); -1 left .. 1 right
    float volume = 1;
    float doppler = 1;          // pitch heard from a passing car; above 1 while it comes closer
};

struct Drivetrain {
    float rpm = 0, load = 0, v = 0, clutch = 0, since = 9, still = 0, acc = 0, guess = 0, pulls = 0;
    int gear = 1;
    bool reverse = false, on = false, shifting = false, blind = false;
    float shift_left = 0;
    bool shifted_up = false;    // set for one step: the synth adds a bang

    float wheel_rpm(const Config &c, int g) const { return v / (c.wheel_top * c.ratio[g - 1]) * c.redline; }

    void step(const Config &c, const Input &in, float dt)
    {
        shifted_up = false;
        since += dt;
        if (!in.in_car) {
            on = false; load = 0;
            rpm = std::max(0.f, rpm - 1500 * dt);
            return;
        }
        if (!on) { on = true; gear = 1; reverse = false; shifting = false; rpm = std::max(rpm, 250.f); v = v_acc = std::fabs(in.speed); acc = guess = 0; since = 0; starting = .55f; }
        float target_v = std::fabs(in.speed);
        v += (target_v - v) * (1 - std::exp(-dt / .035f));      // frames arrive 30-60 times a second
        float before = v_acc;
        v_acc += (target_v - v_acc) * (1 - std::exp(-dt / .05f));
        acc += ((v_acc - before) / dt - acc) * (1 - std::exp(-dt / .10f));
        float throttle = in.throttle, brake = in.brake;
        // Pulling hard takes throttle, holding a speed takes a little, losing speed takes none.
        // The faster the car, the less it still accelerates at full throttle.
        float fast = ramp(v, 8, 30);
        // Near its top speed the car stops accelerating, but keeping that speed still takes full throttle.
        float top_v = c.top_speed > 0 ? c.top_speed : c.wheel_top * .83f;
        float keep = mixf(.3f, 1.f, ramp(v, top_v * .6f, top_v * .93f));
        float pull = ramp(acc, mixf(.4f, .05f, fast), mixf(1.4f, .5f, fast));
        float aim_t = std::max(pull, v > 3 ? keep * ramp(acc, mixf(-.7f, -1.5f, fast), mixf(-.3f, -.7f, fast)) : 0.f);
        guess += (aim_t - guess) * (1 - std::exp(-dt / (aim_t < guess && acc > mixf(-.3f, -.7f, fast) ? .35f : .08f)));
        pulls = pull > .9f && guess > .9f && throttle < .05f && brake < .05f ? pulls + dt : 0;
        if (pulls > .4f) blind = true;      // no throttle seen, yet the car keeps pulling: a button that the game does not report
        if (throttle >= .05f || brake >= .05f) blind = false;
        if (throttle < 0 || blind) {
            throttle = guess < .05f ? 0 : guess;
            brake = 0;
        }
        still = v < .6f ? still + dt : 0;
        if (still > .15f && brake > .3f && throttle < .1f) reverse = true;
        if (reverse && throttle > .1f) reverse = false;
        float want = clamp01(reverse ? brake : throttle);
        if (!reverse && brake > .3f && v > .6f) want = 0;
        // Lifting off: a sports car stays in its gear for a moment, so the revs fall while the exhaust crackles.
        if (want < .35f && asked >= .35f) held = hold_s;
        else if (want >= .35f) held = 0;
        held = std::max(0.f, held - dt);
        asked = want;

        if (starting > 0) {         // the starter catches, the revs flare and settle
            starting -= dt;
            float aim = starting > .3f ? c.idle_rpm * 2.1f : c.idle_rpm * 1.2f;
            rpm += (aim - rpm) * (1 - std::exp(-dt / .09f));
            load += ((starting > .3f ? .7f : 0.f) - load) * (1 - std::exp(-dt / .05f));
            return;
        }
        if (in.rpm > 0) {           // the game knows its own engine: follow it, and only notice the gear changes
            if (in.gear > gear && gear > 0) { shifted_up = want > .75f; shifting = true; shift_left = c.shift_s; up_shift = true; }
            if (in.gear > 0) gear = in.gear;
            if (shifting && (shift_left -= dt) <= 0) shifting = false;
            rpm += (std::max(c.idle_rpm * .8f, std::min(in.rpm, c.redline * 1.05f)) - rpm) * (1 - std::exp(-dt / .012f));
            load += (want - load) * (1 - std::exp(-dt / .03f));
            return;
        }
        int top = reverse ? 1 : c.gears;
        if (reverse) gear = 1;
        if (shifting) {
            shift_left -= dt;
            if (shift_left <= 0) shifting = false;
        } else if (!reverse) {
            float r = wheel_rpm(c, gear);
            float up = mixf(c.redline * .40f, c.redline * .97f, want * want);
            float down = mixf(c.redline * .20f, c.redline * .34f, want);
            bool can = since > .45f;
            if (gear < top && r > up && held <= 0 && (can || r > c.redline * .99f)) change(c, gear + 1, want);
            else if (gear > 1 && can) {
                int g = gear;
                while (g > 1 && (wheel_rpm(c, g) < down || (want > .85f && wheel_rpm(c, g - 1) < c.redline * .72f)) &&
                       wheel_rpm(c, g - 1) < c.redline * .92f) --g;
                if (g != gear) change(c, g, want);
            }
        }
        float wheel = wheel_rpm(c, gear);
        float slip = c.idle_rpm + (c.launch_rpm - c.idle_rpm) * want;       // torque converter or clutch at low speed
        float blend = ramp(wheel, slip * .75f, slip * 1.35f);
        float aim = std::max(c.idle_rpm, mixf(slip, wheel, blend));
        if (in.air && want > .2f) aim = mixf(aim, c.redline, .8f);           // no load on the wheels: the revs run away
        aim = std::min(aim, c.redline * 1.01f);
        float tau = in.air ? .25f : shifting ? .075f : blend < 1 ? .13f : .03f;
        if (since < .5f && !shifting) tau = std::max(tau, .05f);
        rpm += (aim - rpm) * (1 - std::exp(-dt / tau));
        float l = shifting ? (up_shift ? 0.f : .55f) : want;
        load += (l - load) * (1 - std::exp(-dt / (l > load ? .035f : .06f)));
    }

private:
    float starting = 0, v_acc = 0, held = 0;
public:
    float hold_s = 0, asked = 0;    // seconds in gear after lifting off; the throttle that counts, 0..1
private:
    bool up_shift = false;
    void change(const Config &c, int g, float want)
    {
        up_shift = g > gear;
        shifted_up = up_shift && want > .75f;
        gear = g; since = 0; shifting = true; shift_left = c.shift_s;
    }
};

// ------------------------------------------------------------------------------------------------- sound
struct Biquad {
    float b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0, z1 = 0, z2 = 0;
    void set(int kind, float f, float q)        // 0 low-pass, 1 band-pass, 2 high-pass
    {
        float w = 2 * PI * f / RATE, s = std::sin(w), c = std::cos(w), al = s / (2 * q), a0 = 1 + al;
        if (kind == 0) { b0 = b2 = (1 - c) / 2; b1 = 1 - c; }
        else if (kind == 1) { b0 = al; b1 = 0; b2 = -al; }
        else { b0 = b2 = (1 + c) / 2; b1 = -(1 + c); }
        b0 /= a0; b1 /= a0; b2 /= a0; a1 = -2 * c / a0; a2 = (1 - al) / a0;
    }
    float run(float x) { float y = b0 * x + z1; z1 = b1 * x - a1 * y + z2; z2 = b2 * x - a2 * y; return y; }
};

// Recorded pops of a real exhaust: COUNT pieces of LEN samples at 48 kHz, level LEVEL, from short and thin to full.
// Only for cars with Voicing::bangs (the sports cars). The others, and everything without the recording (null), keep the soft made pops.
struct PopBank {
    static constexpr int COUNT = 32, LEN = 5760;
    static constexpr float LEVEL = 26000;
    const int16_t *x = nullptr;
};
inline PopBank pop_bank;                        // set once, before the sound starts

class Synth {
public:
    explicit Synth(const Pack &p) : Synth(p, Voicing{p.cfg}) {}
    Synth(const Pack &p, const Voicing &v) : pack(p), how(v), voice(p.layers.size())
    {
        if (how.dark > 0) soft.set(0, how.dark, .6f);
        if (v.bangs && pop_bank.x) drive.hold_s = 1.1f;
        belly_k = 1 - std::exp(-2 * PI * 160 / RATE); belly_g = db(how.deep) - 1;
        hp.set(2, 28, .7f);
        cabin[0].set(0, 900, .6f); cabin[1].set(0, 1800, .7f);
        for (int i = 0; i < 2; ++i) popf[i].set(1, i ? 1400.f : 420.f, .8f);
    }
    Drivetrain drive;

    // Adds nothing, writes `frames` stereo frames.
    void render(const Input &in, float *out, int frames)
    {
        const int BLOCK = 32;
        for (int at = 0; at < frames; at += BLOCK) block(in, out + at * 2, std::min(BLOCK, frames - at));
    }
    float peak() const { return peak_; }
    bool silent() const { return level < 1e-4f && !drive.on; }
    int flames() const { return flames_; }      // counts the pops that are hard enough for a flame

private:
    struct Voice { int cur = -1, prev = -1, seen[3] = {-1, -1, -1}; };
    struct Pop { float t = -1, amp = 0, dec = 0, f = 0; int rec = -1; float rate = 1; int wait = 0; };
    const Pack &pack;
    const Voicing how;
    std::vector<Voice> voice;
    std::array<Pop, 12> pops;
    Rng rng;
    double phase = 0;
    float wander = 0, wander_to = 0, level = 0, inside = 0, amp = 0, pan = 0, last_load = 0, high_load = 0, burst = 0, burst_wait = 0;
    float gain_now[PARTS][LOADS] = {}, missing = 1, peak_ = 0, limit = 1;
    Biquad hp, cabin[2], popf[2], soft;
    float belly = 0, belly_k = 0, belly_g = 0;
    std::array<float, 2048> echo{};
    int ei = 0;

    void pick(const Layer &l, Voice &v, float rpm)
    {
        // Follow the recording where it can (that is how the car really sounds while revving), else take another cycle that
        // fits, but none of the last three: a short pattern that repeats is heard as a beat.
        // Two takes never sound quite the same, so hopping between them is heard as a rattle when the revs climb slowly.
        // Stay in one take for as long as it reaches the engine speed.
        const auto &g = l.g;
        int n = (int)g.size();
        int c = (int)(std::lower_bound(g.begin(), g.end(), rpm, [](const Grain &a, float r) { return a.rpm < r; }) - g.begin());
        c = std::max(0, std::min(n - 1, c));
        if (c > 0 && rpm - g[c - 1].rpm < g[c].rpm - rpm) --c;
        v.prev = v.cur;
        int best = c;
        if (v.cur >= 0) {
            float score = 1e9f;
            int reach = l.takes > 1 ? std::min(n, 5 * std::min(l.takes, 8)) : 5;
            for (int i = std::max(0, c - reach); i <= std::min(n - 1, c + reach); ++i) {
                float off = std::fabs(std::log(g[i].rpm / rpm));
                if (l.takes > 1 && g[i].take != g[v.cur].take) off += .03f;
                float s = std::max(0.f, off - .012f) * 60 + rng.uni() * .8f;
                for (int k : v.seen) if (k == i) s += 1.5f;
                if (g[i].pos == g[v.cur].pos + g[v.cur].len) s -= .7f;
                if (s < score) { score = s; best = i; }
            }
        }
        v.cur = best;
        v.seen[2] = v.seen[1]; v.seen[1] = v.seen[0]; v.seen[0] = best;
    }

    void pop(float a)
    {
        for (auto &p : pops)
            if (p.t < 0) { p = {0, a, .004f + .010f * rng.uni(), 70 + 90 * rng.uni()}; return; }
    }

    // A recorded pop. hard 0..1: a hard one takes the full recordings and plays them lower. Never one of the last eight.
    void bang(float a, float hard)
    {
        int n = 0;
        for (int tries = 0; tries < 24; ++tries) {
            n = std::max(0, std::min(PopBank::COUNT - 1, (int)(PopBank::COUNT * (hard * .55f + .45f * rng.uni()))));
            bool used = false;
            for (int u : last_pops) used = used || u == n;
            if (!used) break;
        }
        last_pops[last_pop++ & 7] = n;
        for (auto &p : pops)
            if (p.t < 0) {
                p = {0, a * db(rng.bi() * 1.5f), 0, 0, n, (1.22f - .34f * hard) * (1 + .09f * rng.bi()), LATER};
                if (hard > .6f) ++flames_;
                return;
            }
    }
    // Sports cars: one or two bangs at every change up at full throttle, and a crackle that dies out after really lifting off.
    // Really: after a good second of full throttle at high revs, and with the throttle closed for a moment. A short tap on the key in a
    // bend, or lifting off again right after a pop, gives nothing: the exhaust has no unburnt fuel to spare then.
    void crackle(const Config &c, float rpm, float dt)
    {
        const float k = .55f + .45f * std::min(1.f, c.pops), revs = rpm / c.redline;
        if (second > 0 && (second -= dt) <= 0) bang(k * (.35f + .25f * rng.uni()), .45f);
        if (drive.asked > .7f && revs > .5f) fuel = std::min(1.f, fuel + dt); else if (drive.asked > .35f) fuel = std::max(0.f, fuel - dt * .5f);
        calm = std::max(0.f, calm - dt);
        if (drive.shifted_up) {
            bang(k * (.8f + .3f * rng.uni()), .75f + .25f * rng.uni());
            if (rng.uni() < .4f) second = .05f + .06f * rng.uni();
            calm = .8f;
        }
        const bool lifted = drive.asked < .35f && last_asked >= .35f;
        last_asked = drive.asked;
        if (lifted) {
            const float high = ramp(revs, .62f, .82f);       // the higher the revs, the harder
            if (fuel > .7f && high > 0 && calm <= 0) {
                burst_all = burst = (.55f + .95f * c.pops) * (.6f + .8f * rng.uni()) * (.35f + .65f * high);
                burst_wait = .10f + .05f * rng.uni();
                force = high; opening = true; calm = 1;
            }
            fuel = 0;
        }
        if (burst <= 0) return;
        burst -= dt; burst_wait -= dt;
        if (drive.asked > .5f || rpm < c.idle_rpm * 2) { burst = 0; return; }
        if (burst_wait > 0) return;
        const float left = clamp01(burst / burst_all), hard = force * (opening ? .75f + .25f * rng.uni() : rng.uni() * rng.uni() * (.4f + .6f * left));
        bang(k * (opening ? .3f + .6f * hard : (.14f + .55f * hard) * (.45f + .55f * left)), hard);
        opening = false;
        // pops come in little groups with a breath in between, and get rarer
        burst_wait = rng.uni() < .66f ? .026f + .05f * rng.uni() : .09f + .15f * rng.uni() * (1.4f - left);
    }

    void block(const Input &in, float *out, int n)
    {
        const Config &c = how.cfg;
        float dt = (float)n / RATE;
        drive.step(c, in, dt);
        float rpm = drive.rpm, load = drive.load;

        // idle is never perfectly steady
        if (rng.uni() < dt * 5) wander_to = rng.bi();
        wander += (wander_to - wander) * (1 - std::exp(-dt / .25f));
        float idle_w = 1 - ramp(rpm, c.idle_rpm * 1.25f, c.idle_rpm * 1.95f);
        rpm *= 1 + wander * mixf(.004f, .014f, idle_w);

        // pops: unburnt fuel after full throttle
        if (load > .7f && rpm > c.redline * .5f) high_load = std::min(1.f, high_load + dt * 3); else high_load = std::max(0.f, high_load - dt * 1.2f);
        if (how.bangs && pop_bank.x) crackle(c, rpm, dt);
        else if (c.pops > 0) {
            if (drive.shifted_up) { pop(c.pops * (.75f + .35f * rng.uni())); burst_wait = .03f; burst = std::max(burst, .05f); }
            if (load < .35f && last_load >= .35f && high_load > .35f && !drive.shifting) { burst = .45f + .7f * rng.uni(); burst_wait = .05f; }
            if (burst > 0) {
                burst -= dt; burst_wait -= dt;
                if (load > .5f && !drive.shifting) burst = 0;
                if (burst_wait <= 0 && rpm > c.idle_rpm * 2) {
                    pop(c.pops * (.2f + .55f * rng.uni() * rng.uni() + .1f));
                    burst_wait = .025f + .15f * rng.uni() * rng.uni();
                }
            }
        }
        last_load = load;

        // mix of the layers
        float want[PARTS][LOADS];
        const float part_db[PARTS] = {c.engine_db, c.exhaust_db, c.intake_db};
        const float lift = how.low * (1 - ramp(rpm, c.idle_rpm, c.idle_rpm + .7f * (c.redline - c.idle_rpm)));
        const float revs = db(-5 + 6 * ramp(rpm, c.idle_rpm, c.redline) + lift);  // louder as it revs higher
        for (int p = 0; p < PARTS; ++p) {
            float g = db(part_db[p]), run = std::sqrt(1 - idle_w);
            want[p][ACCEL] = g * run * std::sin(load * PI / 2) * revs;
            want[p][DECEL] = g * run * std::cos(load * PI / 2) * db(c.decel_db) * revs;
            want[p][IDLE] = g * std::sqrt(idle_w) * db(c.idle_db + 4 * load + lift);
        }
        float to = drive.on ? 1.f : ramp(drive.rpm, c.idle_rpm * .35f, c.idle_rpm);
        float dist = 6.f / (6.f + std::max(0.f, in.distance - 6.f));
        float vol = db(c.volume_db) * std::max(0.f, std::min(2.f, in.volume)) * dist;
        float k = 1 - std::exp(-1.f / (RATE * .006f)), slow = 1 - std::exp(-1.f / (RATE * .03f));
        double inc = std::max(rpm, 60.f) / 120.0 / RATE * std::max(.7f, std::min(1.4f, in.doppler));
        // air takes the high tones of a car far away
        const bool far_ = in.distance > 15;
        const float air = far_ ? 1 - std::exp(-2 * PI * std::max(1200.f, 14000.f * 15 / in.distance) / RATE) : 1;
        const double xf = std::min(.25, .0035 * rpm / 120.0);

        for (int s = 0; s < n; ++s) {
            if (phase >= 1 || voice.empty() || voice[0].cur < 0) {
                phase = phase >= 1 ? phase - 1 : phase;
                for (size_t i = 0; i < voice.size(); ++i) pick(pack.layers[i], voice[i], rpm / how.pitch);
                missing = in.health < 400 && rng.uni() < .25f * ramp(400 - in.health, 0, 300) ? .25f : 1.f;     // damaged: misfires
            }
            level += (to - level) * slow; amp += (vol - amp) * slow; pan += (in.pan - pan) * slow;
            inside += ((in.interior ? 1.f : 0.f) - inside) * slow;
            float y = 0;
            for (int p = 0; p < PARTS; ++p) for (int q = 0; q < LOADS; ++q) gain_now[p][q] += (want[p][q] - gain_now[p][q]) * k;
            for (size_t i = 0; i < voice.size(); ++i) {
                const Layer &l = pack.layers[i];
                float g = gain_now[l.part][l.load] * l.gain;
                if (g < 1e-4f) continue;
                const Voice &v = voice[i];
                const Grain &a = l.g[v.cur];
                float x = l.at(a.pos + phase * a.len) * a.gain;
                if (phase < xf && v.prev >= 0) {        // the last cycle runs on under the start of the new one
                    const Grain &b = l.g[v.prev];
                    float t = (float)(phase / xf);
                    x = x * t + l.at(b.pos + (1 + phase) * b.len) * b.gain * (1 - t);
                }
                y += x * g;
            }
            y *= missing;
            if (how.dark > 0) y = soft.run(y);
            if (belly_g != 0) { belly += (y - belly) * belly_k; y += belly * belly_g; }
            phase += inc;

            float px = 0, real = 0;
            for (auto &p : pops) {
                if (p.t < 0) continue;
                if (p.wait > 0) { --p.wait; continue; }
                if (p.rec >= 0) {
                    int i = (int)p.t;
                    if (i + 1 >= PopBank::LEN) { p.t = -1; continue; }
                    const int16_t *x = pop_bank.x + p.rec * PopBank::LEN;
                    real += mixf(x[i], x[i + 1], p.t - i) / PopBank::LEVEL * p.amp;
                    p.t += p.rate;
                    continue;
                }
                float e = std::exp(-p.t / p.dec), body = std::exp(-p.t / .022f);
                px += p.amp * (rng.bi() * e * 1.6f + std::sin(2 * PI * p.f * p.t) * body * .8f);
                p.t += 1.f / RATE;
                if (p.t > .15f) p.t = -1;
            }
            if (px != 0 || pop_tail > 1e-5f) {
                float w = popf[0].run(px) * 1.4f + popf[1].run(px) + px * .12f;
                pop_tail = pop_tail * .999f + std::fabs(w) * .001f;
                y += w * .45f;
            }
            y += real * POP_LEVEL;
            y = hp.run(y);
            if (inside > .001f) y = mixf(y, cabin[1].run(cabin[0].run(y)) * .8f, inside); else { cabin[0].run(y); cabin[1].run(y); }
            haze = far_ ? haze + (y - haze) * air : y;
            y = haze;
            y *= level * amp;
            // two short reflections (road and body) give the mono recordings some width
            echo[ei] = y;
            float l1 = echo[(ei - 337) & 2047], r1 = echo[(ei - 523) & 2047];
            ei = (ei + 1) & 2047;
            float L = (y + .22f * l1) * std::min(1.f, 1 - .7f * pan), R = (y + .22f * r1) * std::min(1.f, 1 + .7f * pan);
            // limiter: fast down, slow up
            float m = std::max(std::fabs(L), std::fabs(R)), need = m > .89f ? .89f / m : 1.f;
            limit = need < limit ? need : limit + (1 - limit) * (1.f / (RATE * .12f));
            out[s * 2] = L * limit; out[s * 2 + 1] = R * limit;
            peak_ = std::max(peak_, m * limit);
        }
    }
    float pop_tail = 0, haze = 0;
    static constexpr float POP_LEVEL = 1.15f;
    int last_pops[8] = {-1, -1, -1, -1, -1, -1, -1, -1}, flames_ = 0;
    unsigned last_pop = 0;
    static constexpr int LATER = RATE / 20;     // a pop sounds one frame of the game after it is counted: the flame needs that long to show
    float second = 0, burst_all = 1, last_asked = 0, calm = 0, fuel = 0, force = 0;
    bool opening = false;
};
}  // namespace mle
