// Tests film.h without a game. With a SanAndreas.exe as argument: also find everything in that file (read only).
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <vector>
#include "../film.h"
#include "../find.h"
using namespace mlf;
static int bad = 0;
#define CHECK(c, what) do { if (!(c)) { ++bad; printf("FAIL %s\n", what); } } while (0)

struct Memory {
    template <class T> bool peek(const void *at, T &v) { memcpy(&v, at, sizeof v); return true; }
    template <class T> void poke(void *at, T v) { memcpy(at, &v, sizeof v); }
} mem;

// The curve of Unreal 4.26 (FilmToneMap) for one colour.
static float curve(const Look &l, float c) {
    const float toe = 1 - l.toe, shoulder = 1.04f - l.shoulder, x = 0.18f / toe - 1;
    const float low = std::log10(0.18f) - 0.5f * std::log((1 + x) / (1 - x)) * (toe / l.slope), straight = (1 - l.toe) / l.slope - low, high = l.shoulder / l.slope - straight;
    const float g = std::log10(c), line = l.slope * (g + straight);
    const float a = g < low ? 2 * toe / (1 + std::exp(-2 * l.slope / toe * (g - low))) : line;
    const float b = g > high ? 1.04f - 2 * shoulder / (1 + std::exp(2 * l.slope / shoulder * (g - high))) : line;
    float t = std::clamp((g - low) / (high - low), 0.0f, 1.0f);
    if (high < low) t = 1 - t;
    t = (3 - 2 * t) * t * t;
    return a + (b - a) * t;
}

static void test_look(bool night) {
    const float *t = &THEIRS.slope;
    Look before = look_at(0, 1, night);
    for (int i = 0; i <= 24 * 60; ++i) {
        const float hour = i / 60.0f;
        const Look off = look_at(hour, 0, night), l = look_at(hour, 1.5f, night), n = look_at(hour, 1, night);
        for (int k = 0; k < LOOK_FLOATS; ++k) {
            CHECK((&off.slope)[k] == t[k], "strength 0 is the game");
            CHECK(std::fabs((&n.slope)[k] - (&before.slope)[k]) <= 0.01f * std::fabs(t[k]), "no visible step from minute to minute");
        }
        before = n;
        CHECK(l.exposure > 0.5f && l.temp > 4000 && l.temp < 15000 && l.shadows[0] > 0, "sound numbers, also at full strength");
        float last = -1;
        for (float c = 0.0005f; i % 30 == 0 && c < 50; c *= 1.2f) {
            const float y = curve(l, c);
            CHECK(y >= last && y >= 0 && y <= 1.05f, "more light is never darker");
            last = y;
        }
    }
    CHECK(look_at(24, 1, night).temp == look_at(0, 1, night).temp && look_at(-1, 1, night).temp == look_at(23, 1, night).temp, "midnight");
    CHECK((look_at(0, 1, night).temp == THEIRS.temp) == !night && look_at(12, 1, night).temp == DAY.temp, "the night is that of the game, or ours");
}

static void test_other_games() {
    Look own = THEIRS;
    const Look same = look_for(own, DAY);
    for (int i = 0; i < LOOK_FLOATS; ++i) CHECK(std::fabs((&same.slope)[i] - (&DAY.slope)[i]) <= 1e-3f, "San Andreas gets the look itself");
    own.temp = 6500, own.toe = 0.55f, own.saturation = 1;
    const Look l = look_for(own, THEIRS), d = look_for(own, DAY);
    CHECK(l.temp == own.temp && l.toe == own.toe && l.saturation == own.saturation, "no look is the picture of that game");
    CHECK(std::fabs(d.temp - own.temp - (DAY.temp - THEIRS.temp)) < 0.1f && d.toe > own.toe, "the look comes on top of the values of that game");
    own.temp = 0, own.slope = 9;
    CHECK(look_for(own, DAY).temp == 4000 && look_for(own, DAY).slope == 1.2f, "within limits");
}

static float at(const uint8_t *s, int o) { float v; memcpy(&v, s + o, 4); return v; }

static void test_hold() {
    alignas(16) uint8_t s[0x600] = {}, copy[sizeof s];
    const float gain = 2, temp = 8750, one = 1;
    memcpy(s + 0x6C, &gain, 4);
    memcpy(s + 0x24, &temp, 4);
    for (int o : {0xB0, 0xB4, 0xB8, 0x150, 0x154, 0x158}) memcpy(s + o, &one, 4);
    s[0] = 0x3D;
    memcpy(copy, s, sizeof s);
    const Look l = look_at(12, 1, true);
    for (int i = 0; i < 3; ++i) hold_look(mem, s, l);
    CHECK(at(s, 0x6C) == 2 * l.exposure, "exposure is multiplied once");
    CHECK(at(s, 0x184) == l.slope && at(s, 0x24) == l.temp && at(s, 0x158) == l.highlights[2] && at(s, 0x400) == l.vignette, "all in place");
    CHECK((s[4] & 0x80) && (s[5] & 3) == 3 && (s[1] & 4) && (s[2] & 0x10) && (s[0xC] & 4), "they count");
    release_look(mem, s);
    CHECK(!memcmp(s, copy, sizeof s), "off gives everything back, bits too");
    hold_look(mem, s, l);
    const float other = 3;
    memcpy(s + 0x6C, &other, 4);
    hold_look(mem, s, l);
    CHECK(at(s, 0x6C) == 3 * l.exposure, "a new value of the game counts");
    release_look(mem, s);
    CHECK(at(s, 0x6C) == 3, "and comes back");
    g_blur[0].hold(mem, s, 1.5f);
    CHECK(at(s, 0x48C) == 1.5f && (s[0x17] & 1), "blur on");
    g_blur[0].release(mem, s);
    CHECK(at(s, 0x48C) == 0 && !(s[0x17] & 1), "blur off");
}

static void test_blur() {
    CHECK(blur_at(0, BLUR) == 0 && blur_at(50, BLUR) < 0.1f, "near stays sharp");
    CHECK(std::fabs(blur_at(600, BLUR) - BLUR.radius / 2) < 1e-4f && blur_at(1e5f, BLUR) <= BLUR.radius, "far is soft, never more");
}

static void test_exe(const char *path) {
    std::ifstream f(path, std::ios::binary);
    const std::vector<uint8_t> d((std::istreambuf_iterator<char>(f)), {});
    const auto u32 = [&](size_t o) { uint32_t v; memcpy(&v, &d.at(o + 3) - 3, 4); return v; };
    const size_t nt = u32(0x3C), sections = d.at(nt + 6), first = nt + 24 + (d.at(nt + 20) | d.at(nt + 21) << 8);
    std::vector<uint8_t> im(u32(nt + 24 + 56) + 0x100);
    mll::Image x{im.data(), nullptr, im.size() - 0x100, 0};
    for (size_t i = 0; i < sections; ++i) {
        const size_t s = first + 40 * i, n = std::min(u32(s + 16), u32(s + 8));
        memcpy(&im.at(u32(s + 12) + n) - n, &d.at(u32(s + 20) + n - 1) - (n - 1), n);
        if (!memcmp(&d[s], ".text", 6)) { x.text = &im[u32(s + 12)]; x.text_size = u32(s + 8); }
    }
    Found g{};
    const char *missing = find_game(x, g);
    CHECK(!missing, missing ? missing : "");
    CHECK(mll::find_cvar(x, "r.DepthOfFieldQuality", false), "r.DepthOfFieldQuality");
    if (!missing) printf("%s: volume %llx, type %llx, hours %llx, minutes %llx\n", g.game, (long long)((uint8_t *)g.volume - im.data()), (long long)(g.type - im.data()),
                         (long long)(g.hours - im.data()), (long long)(g.minutes - im.data()));
    if (missing) return;
    // Both kinds must be the ones that put themselves in the pointer when play starts (entry 102 of their table: BeginPlay).
    uint64_t base;
    memcpy(&base, &d.at(nt + 24 + 24), 8);
    for (const uint8_t *type : {g.type, g.world_type}) {
        uint64_t at;
        memcpy(&at, type + 102 * 8, 8);
        const uint8_t *code = &im.at(at - base);
        bool stores = false;
        for (int i = 0; i < 40; ++i) {
            int32_t r;
            memcpy(&r, code + i + 3, 4);
            stores = stores || (!memcmp(code + i, "\x48\x89\x0D", 3) && code + i + 7 + r == (const uint8_t *)g.volume);
        }
        CHECK(stores, "this kind of volume sets the pointer");
    }
}

int main(int argc, char **argv) {
    test_look(true);
    test_look(false);
    test_other_games();
    test_hold();
    test_blur();
    if (argc > 1) test_exe(argv[1]);
    printf(bad ? "%d failed\n" : "all good\n", bad);
    return bad != 0;
}
