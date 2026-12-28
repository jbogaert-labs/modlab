// Test of sky_classic.h with a made-up program in memory: classic_test
#include "../sky_classic.h"
#include <cstdio>
#include <cstdlib>
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); exit(1); } } while (0)

static bool poke(uint8_t *at, const uint8_t *b, size_t n) { std::memcpy(at, b, n); return true; }

int main()
{
    std::vector<uint8_t> m(0x5000);
    auto put = [&](size_t at, auto v) { std::memcpy(&m[at], &v, sizeof v); };
    put(0x3c, (uint32_t)0x80); put(0x86, (uint16_t)2); put(0x94, (uint16_t)0xf0);
    size_t sec = 0x80 + 24 + 0xf0;
    put(sec + 8, (uint32_t)0x2000); put(sec + 12, (uint32_t)0x1000); put(sec + 36, (uint32_t)0x60000020);
    put(sec + 48, (uint32_t)0x1000); put(sec + 52, (uint32_t)0x4000); put(sec + 76, (uint32_t)0xC0000040);
    const size_t when = 0x4100, time = 0x4104, length = 0x4108, rain = 0x410c, camera = 0x4110, player = 0x4114, area = 0x4118;
    auto code = [&](size_t at, std::vector<uint8_t> b) { std::memcpy(&m[at], b.data(), b.size()); };
    auto rel = [&](size_t f, int at, int next, size_t to) { put(f + at, (int32_t)(to - (f + next))); };
    const size_t T = 0x1203, R = 0x1301, D = 0x1405, A = 0x1507, V = 0x1602, C = 0x1701;
    code(T, {0x8B, 5, 0, 0, 0, 0, 0x85, 0xC0, 0x74, 9, 0x39, 5, 0, 0, 0, 0, 0x76, 9, 0x8B, 5, 0, 0, 0, 0});
    rel(T, 2, 6, when); rel(T, 12, 16, time); rel(T, 20, 24, length);
    code(R, {0xF3, 0x0F, 0x10, 0x0D, 0, 0, 0, 0, 0xF3, 0x0F, 0x11, 0x87, 0xA4, 0x26, 0, 0}); rel(R, 4, 8, rain);
    code(D, {0xF6, 5, 0, 0, 0, 0, 8, 0x74, 0x0D, 0xF6, 5, 0, 0, 0, 0, 8, 0x0F, 0x85, 0, 0, 0, 0, 0x48, 0x8B, 5, 0, 0, 0, 0, 0xC7, 5});
    rel(D, 2, 7, camera); rel(D, 11, 16, player);
    code(V, {0xF3, 0x0F, 0x59, 1, 2, 3, 4, 5, 0x89, 0x0D, 1, 2, 3, 4, 0x48, 0x8B, 9, 0xC7, 5, 1, 2, 3, 4, 4, 0, 0, 0, 0x66, 0xC7, 5, 1, 2, 3, 4, 0, 1, 0xF3, 0x0F, 0x2C, 0xC1});
    code(C, {0xF3, 0x0F, 0x10, 0x15, 0, 0, 0, 0, 0xF3, 0x44, 0x0F, 0x2C, 0xC9, 0x41, 0x0F, 0xB6, 0xD1, 0xE8, 0, 0, 0, 0, 0x88, 5});
    const auto bare = m;
    code(A, {0x80, 0x3D, 0, 0, 0, 0, 0, 0x0F, 0x85, 0, 0, 0, 0, 0x8B, 5, 0, 0, 0, 0, 0x85, 0xC0, 0x74, 9, 0x83, 0xF8, 0x0D}); rel(A, 15, 19, area);
    const auto good = m;

    sky::Classic s;
    CHECK(!s.found() && s.rain() == 0 && s.thunder(true) == -1 && !s.indoors() && !s.silence(true, poke));
    CHECK(s.find(m.data()) && s.found() && s.can_silence_rain());
    put(rain, .66f); CHECK(s.rain() == .66f);
    put(camera, 8u); CHECK(s.rain() == .66f);           // only the camera is in the tunnel
    put(player, 9u); CHECK(s.rain() == 0);
    put(player, 1u); put(rain, NAN); CHECK(s.rain() == 0);
    CHECK(!s.indoors()); put(area, 2); CHECK(s.indoors()); put(area, 13); CHECK(!s.indoors());

    // Without taking over: reported when the game plays it.
    auto now = [&] { uint32_t v; std::memcpy(&v, &m[when], 4); return v; };
    put(time, 1000u); put(when, 2000u); put(length, 10u);
    CHECK(s.thunder(false) == -1 && now() == 2000); put(when, 0u); CHECK(s.thunder(false) == .5f && s.thunder(false) == -1);
    // Taking over: the game no longer sees it, and it sounds at its time. Two at once both sound.
    put(when, 2000u); CHECK(s.thunder(true) == -1 && now() == 0);
    put(when, 1500u); put(length, 40u); CHECK(s.thunder(true) == -1 && now() == 0);
    put(time, 1500u); CHECK(s.thunder(true) == -1);     // just like the game: later than, not at
    put(time, 1501u); CHECK(s.thunder(true) == 1.f && s.thunder(true) == -1);
    put(time, 2500u); CHECK(s.thunder(true) == .5f && s.thunder(true) == -1);
    put(when, 90000u); CHECK(s.thunder(true) == -1); put(time, 5u); CHECK(s.thunder(true) == -1); put(time, 95000u); CHECK(s.thunder(true) == -1);   // other saved game

    const std::vector<uint8_t> zero = {0x31, 0xC0, 0x66, 0x90}, car = {0x45, 0x31, 0xC9, 0x66, 0x90};
    CHECK(s.silence(true, poke) && !s.silence(true, poke) && !std::memcmp(&m[V + 0x24], zero.data(), 4) && !std::memcmp(&m[C + 8], car.data(), 5));
    CHECK(s.silence(false, poke) && !std::memcmp(&m[0x1000], &good[0x1000], 0x2000));       // every byte of the code is back
    m[V + 0x24] = 0xE9; CHECK(!s.silence(true, poke) && m[V + 0x24] == 0xE9);               // changed by another mod

    sky::Classic a, b, c, d;
    m = good; m[T + 6] ^= 1; CHECK(!a.find(m.data()) && !a.found());
    m = good; std::memcpy(&m[0x2500], &good[R], 16); CHECK(!b.find(m.data()));              // found twice
    m = good; m[V + 0x27] = 0xD1; CHECK(c.find(m.data()) && !c.can_silence_rain() && !c.silence(true, poke));
    m = bare; put(area, 2); CHECK(d.find(m.data()) && !d.indoors());                        // GTA III has no such place
    puts("OK   GTA III and Vice City: rain, dry zones, thunder taken over, own rain silent and back, other versions refused");
}
