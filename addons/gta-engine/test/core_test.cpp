// Tests of engine_core.h on Linux: core_test <pack.mle>
#include "../tyres.h"
#include <cassert>
#include <cstdio>
#include <fstream>
#include <iterator>
using namespace mle;

static Pack pack;
static std::vector<float> buf;

static float run(Synth &s, const Input &in, float seconds)     // returns the RMS level
{
    double e = 0; size_t n = 0;
    for (int i = 0; i < (int)(seconds * 100); ++i) {
        buf.assign(960, 0);
        s.render(in, buf.data(), 480);
        for (float v : buf) { assert(std::isfinite(v) && std::fabs(v) <= .9f); e += v * v; ++n; }
    }
    return (float)std::sqrt(e / n);
}

// Two takes that sound very different (order 3 and order 30) over the same revs, as one layer on and one off throttle.
static std::vector<uint8_t> two_takes()
{
    std::vector<uint8_t> o;
    auto put = [&](const void *d, size_t n) { o.insert(o.end(), (const uint8_t *)d, (const uint8_t *)d + n); };
    auto u32 = [&](uint32_t v) { put(&v, 4); };
    float set[24] = {900, 7000, 2500, .16f, 60, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0};
    put("MLES", 4); u32(1); u32(24); put(set, sizeof set); u32(2);
    std::vector<int16_t> x;
    std::vector<uint32_t> g;
    for (int order : {3, 30})
        for (int i = 0; i < 80; ++i) {
            float rpm = 3000 + 40.f * i;
            uint32_t n = (uint32_t)std::lround(120.f * RATE / rpm), r;
            std::memcpy(&r, &rpm, 4);
            g.insert(g.end(), {(uint32_t)x.size(), n, r});
            for (uint32_t k = 0; k < n; ++k) x.push_back((int16_t)(9000 * std::sin(2 * PI * order * k / n)));
        }
    for (uint32_t load : {0u, 1u}) {
        float gain = .5f;
        u32(1); u32(load); u32(RATE); u32((uint32_t)x.size()); u32((uint32_t)g.size() / 3); put(&gain, 4);
        put(g.data(), g.size() * 4); put(x.data(), x.size() * 2);
    }
    return o;
}

// Tyres: loud while braking hard or sliding, silent otherwise.
static void test_tyres()
{
    std::vector<int16_t> x(Tyres::SAMPLE_RATE * 3);
    for (size_t i = 0; i < x.size(); ++i) x[i] = (int16_t)(8000 * std::sin(2 * PI * 900 * i / Tyres::SAMPLE_RATE));
    Tyres t(x.data(), (int)x.size());
    Input in;
    in.in_car = true;
    auto drive = [&](float seconds, float acc, float slide) {       // RMS level while the speed changes by acc m/s2
        double e = 0; size_t n = 0;
        for (int i = 0; i < (int)(seconds * 100); ++i) {
            if (i % 2 == 0) in.speed = std::max(0.f, in.speed + acc * .02f);        // 50 frames a second
            buf.assign(960, 0);
            t.render(in, slide, buf.data(), 480);
            for (float v : buf) { assert(std::isfinite(v) && std::fabs(v) < 1); e += v * v; ++n; }
        }
        return (float)std::sqrt(e / n);
    };
    in.speed = 40;
    assert(drive(1, 0, 0) == 0 && drive(2, -5, 0) == 0 && drive(1, 4, .5f) == 0);
    in.speed = 40; drive(.5f, 0, 0);
    float hard = drive(1.2f, -19, 0);
    assert(hard > .01f && drive(2, 0, 0) < hard && drive(1, 0, 0) == 0);        // stops with the braking
    in.speed = 20; drive(1, 0, 0);
    float little = drive(1, 0, 3), much = drive(1, 0, 8);
    assert(little > .0005f && much > 2 * little);
    in.air = true; drive(2, 0, 8); assert(drive(.5f, 0, 8) == 0); in.air = false;
    in.speed = 30; drive(2, 0, 0); in.speed = 3; drive(.1f, 0, 0);
    assert(t.amount() < .5f);                                                    // a crash is not braking
    in.in_car = false; drive(1.5f, 0, 0); in.speed = 0; in.in_car = true; drive(.2f, 0, 0);
    assert(t.amount() == 0);
    Tyres none(nullptr, 0);
    buf.assign(960, 0); in.speed = 20;
    for (int i = 0; i < 100; ++i) none.render(in, 9, buf.data(), 480);          // no recording: only the scrub
    puts("OK   tyres: braking, sliding, air, crash, silence");
}

// The recorded pops of a sports car: one at every change up at full throttle, a crackle after really lifting off, none after a
// short tap, and nothing of that in an ordinary car.
void test_pops(const char *file)
{
    std::ifstream f(file, std::ios::binary);
    std::vector<uint8_t> raw((std::istreambuf_iterator<char>(f)), {});
    assert(raw.size() == (size_t)PopBank::COUNT * PopBank::LEN * 2);
    static std::vector<int16_t> x(raw.size() / 2);
    std::memcpy(x.data(), raw.data(), raw.size());
    pop_bank.x = x.data();
    Voicing how{pack.cfg};
    how.cfg.pops = .8f;
    assert(sane(how));
    for (auto wrong : {+[](Voicing &v) { v.pitch = 3; }, +[](Voicing &v) { v.dark = 100; }, +[](Voicing &v) { v.cfg.redline = 100; }, +[](Voicing &v) { v.low = NAN; }}) {
        Voicing v = how;
        wrong(v);
        assert(!sane(v));
    }
    for (bool sports : {true, false}) {
        how.bangs = sports;
        Synth s(pack, how);
        Input in;
        in.in_car = true; in.throttle = 1;
        run(s, in, 1);
        int changes = 0;
        for (float t = 0; in.speed < how.cfg.wheel_top * .6f; t += .01f) {
            int gear = s.drive.gear;
            in.speed += .06f; run(s, in, .01f);
            changes += s.drive.gear > gear;
        }
        const int shifted = s.flames();
        assert(changes >= 1 && (sports ? shifted >= changes : shifted == 0));
        run(s, in, 1.2f);
        in.throttle = 0;                                        // lifts off at speed: the gear stays, the exhaust crackles
        const int gear = s.drive.gear;
        run(s, in, .8f);
        assert(sports ? s.drive.gear == gear : s.flames() == 0);
        run(s, in, 4);
        const int after = s.flames();
        for (int i = 0; i < 20; ++i) { in.throttle = i & 1; run(s, in, .15f); }      // taps on the key
        assert(s.flames() - after <= 1);
    }
    pop_bank.x = nullptr;
    puts("OK   pops: at gear changes, after lifting off, not after taps, only for sports cars");
}

int main(int argc, char **argv)
{
    std::ifstream f(argv[1], std::ios::binary);
    std::vector<uint8_t> b((std::istreambuf_iterator<char>(f)), {});
    std::string err;
    test_tyres();
    assert(read_pack(b, pack, err));
    // damaged files are refused, never read past their end
    Pack bad;
    for (size_t n : {0u, 3u, 11u, 60u, 110u, 130u, (unsigned)b.size() / 2, (unsigned)b.size() - 1})
        assert(!read_pack(std::vector<uint8_t>(b.begin(), b.begin() + n), bad, err));
    Rng r;
    for (int i = 0; i < 400; ++i) {
        auto c = b;
        for (int k = 0; k < 3; ++k) c[r.next() % 400] = (uint8_t)r.next();
        read_pack(c, bad, err);
    }
    const Config &c = pack.cfg;
    Synth s(pack);
    Input in;
    assert(run(s, in, .2f) < 1e-6f);                            // nobody in the car: silence
    in.in_car = true;
    run(s, in, 3);
    assert(std::fabs(s.drive.rpm - c.idle_rpm) < c.idle_rpm * .06f);
    float idle = run(s, in, 1);
    assert(idle > .01f);
    // full throttle through all gears: the revs rise to the limit in each gear and never pass it
    in.throttle = 1;
    int gears = 1; float top[11] = {};
    for (int i = 0; i < std::max(1500, (int)(c.wheel_top * 30)); ++i) {
        in.speed = std::min(c.wheel_top * .95f, in.speed + .04f);
        int g = s.drive.gear;
        run(s, in, .01f);
        if (s.drive.gear != g) { assert(s.drive.gear == g + 1); ++gears; }
        top[s.drive.gear] = std::max(top[s.drive.gear], s.drive.rpm);
        assert(s.drive.rpm < c.redline * 1.03f);
    }
    assert(gears == c.gears);
    for (int g = 1; g < c.gears; ++g) assert(top[g] > c.redline * .9f);
    float full = run(s, in, 1);
    in.throttle = 0;
    run(s, in, 1.5f);
    float lift = run(s, in, 1);
    assert(full > lift && full > idle);
    // braking to a stop ends in first gear at idle, then reversing works
    in.brake = 1;
    while (in.speed > 0) { in.speed = std::max(0.f, in.speed - .1f); run(s, in, .01f); }
    in.brake = 0;
    run(s, in, 1);
    assert(s.drive.gear == 1 && s.drive.rpm < c.idle_rpm * 1.1f);
    in.brake = 1;
    run(s, in, .3f);
    for (int i = 0; i < 200; ++i) { in.speed = std::min(6.f, in.speed + .03f); run(s, in, .01f); }
    assert(s.drive.reverse && s.drive.load > .9f && s.drive.rpm > c.idle_rpm * 1.5f);
    // jump: the revs run away; far away and inside: softer
    in.brake = 0; in.throttle = 1; in.speed = 0; run(s, in, .3f); in.speed = 8; run(s, in, 1);
    float before = s.drive.rpm;
    in.air = true; run(s, in, .6f);
    assert(s.drive.rpm > std::min(before * 1.1f, c.redline * .85f));      // a diesel has little room above
    in.air = false;
    float near_ = run(s, in, 1); in.distance = 60; run(s, in, .3f);
    assert(run(s, in, 1) < near_ * .3f);
    in.distance = 6;
    // throttle unknown, or a button the game does not report: worked out from the speed
    for (float t : {-1.f, 0.f}) {
        Synth u(pack);
        Input q;
        q.in_car = true; q.throttle = t;
        run(u, q, 2);
        float pull = 0;
        for (int i = 0; i < 400; ++i) { q.speed += .05f; run(u, q, .01f); pull += u.drive.load > .9f || u.drive.shifting; }
        assert(pull > 280 && u.drive.gear >= 2);
        while (q.speed < c.wheel_top * .83f) { q.speed += .02f; run(u, q, .01f); }
        run(u, q, 3);                       // at top speed the car no longer accelerates, but the throttle is still open
        assert(u.drive.load > .9f);
        for (int i = 0; i < 100; ++i) { q.speed -= .02f; run(u, q, .01f); }
        assert(u.drive.load < .1f);
    }
    // a game that reports its own engine speed
    const float own = std::min(4000.f, c.redline * .9f);
    in.rpm = own; in.gear = 3; run(s, in, .5f);
    assert(std::fabs(s.drive.rpm - own) < own * .03f && s.drive.gear == 3);
    // a slow climb stays in one take instead of hopping between them with every cycle
    Pack two;
    assert(read_pack(two_takes(), two, err) && two.layers[0].takes == 2);
    Synth w(two);
    Input q;
    q.in_car = true; q.throttle = 1; q.rpm = 3500; q.gear = 1;
    run(w, q, 1);
    int hops = 0, was = -1;
    for (int i = 0; i < 800; ++i) {
        q.rpm += 2;
        run(w, q, .01f);
        int cross = 0;
        for (size_t k = 2; k < buf.size(); k += 2) cross += (buf[k] > 0) != (buf[k - 2] > 0);
        int high = cross > 8;
        hops += was >= 0 && high != was; was = high;
    }
    assert(hops <= 2);
    in = Input{};
    run(s, in, 6);
    assert(run(s, in, .2f) < 1e-4f && s.silent());
    if (argc > 2) test_pops(argv[2]);
    puts("OK   engine core: pack checks, gears, idle, reverse, air, distance, own engine speed, takes, silence");
}
