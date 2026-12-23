// Test of sky.h with a made-up program in memory: sky_test
#include "../sky.h"
#include <cstdio>
#include <cstdlib>
#include <vector>
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); exit(1); } } while (0)

int main()
{
    std::vector<uint8_t> m(0x5000);
    auto put = [&](size_t at, auto v) { std::memcpy(&m[at], &v, sizeof v); };
    put(0x3c, (uint32_t)0x80); put(0x86, (uint16_t)2); put(0x94, (uint16_t)0xf0);
    size_t sec = 0x80 + 24 + 0xf0;
    put(sec + 8, (uint32_t)0x2000); put(sec + 12, (uint32_t)0x1000); put(sec + 36, (uint32_t)0x60000020);
    put(sec + 48, (uint32_t)0x1000); put(sec + 52, (uint32_t)0x4000); put(sec + 76, (uint32_t)0xC0000040);
    const size_t f = 0x1234, rain = 0x4100, length = 0x4200, when = 0x4300;
    const uint8_t code[] = {0xF6, 5, 1, 2, 3, 4, 0x0F, 0x44, 0x0F, 0x29, 0x64, 0x24, 0x50, 0x48, 0x89, 0x58, 0x10, 0x48, 0x89, 0x70, 0x18, 0x48, 0x89, 0x78, 0xF8, 0x4C, 0x89, 0x78, 0xE8};
    std::memcpy(&m[f + 10], code, sizeof code);
    m[f] = 0xE9;            // the jump of the weather add-on
    auto op = [&](size_t at, std::vector<uint8_t> b, size_t to) { std::memcpy(&m[f + at], b.data(), b.size()); put(f + at + b.size(), (int32_t)(to - (f + at + b.size() + 4))); };
    op(0x451, {0xF3, 0x44, 0x0F, 0x11, 0x0D}, rain); op(0x22C, {0x89, 5}, length); op(0x242, {0x89, 0x0D}, when);
    sky::Sky s;
    CHECK(s.rain() == 0 && s.thunder() == -1);          // nothing found yet
    CHECK(s.find(m.data()));
    put(rain, .75f); CHECK(s.rain() == .75f);
    put(rain, 7.f); CHECK(s.rain() == 1);
    put(rain, NAN); CHECK(s.rain() == 0);
    CHECK(s.thunder() == -1);
    put(length, 10u); put(when, 123456u); CHECK(s.thunder() == -1 && s.thunder() == -1);
    put(when, 0u); put(length, 0u); CHECK(s.thunder() == .5f && s.thunder() == -1);     // once
    auto good = m;
    sky::Sky a, b, c;
    m[f + 0x451] ^= 1; CHECK(!a.find(m.data()) && a.rain() == 0); m = good;             // other code
    op(0x22C, {0x89, 5}, 0x1800); CHECK(!b.find(m.data())); m = good;                   // points into the code
    std::memcpy(&m[0x2500], code, sizeof code); CHECK(!c.find(m.data()));               // found twice

    // The volume table of the game.
    m = good;
    const size_t g = 0x2800, slot = 0x4400;
    const uint8_t play[] = {0x48, 0x8B, 0xC4, 0x55, 0x41, 0x54, 0x48, 0x8D, 0xA8, 0x68, 0xFF, 0xFF, 0xFF, 0x48, 0x81, 0xEC, 0x88, 0x01, 0, 0};
    std::memcpy(&m[g], play, sizeof play);
    m[g + 0x131] = 0x48; m[g + 0x132] = 0x8B; m[g + 0x133] = 5; put(g + 0x134, (int32_t)(slot - (g + 0x138)));
    std::vector<int8_t> table(200, 1);
    table[141] = 4; table[143] = -12; table[144] = -19;
    const auto normal = table;
    sky::Quiet q, r;
    CHECK(!q.ready() && !q.set(true, true));
    CHECK(q.find(m.data()) && !q.ready() && !q.set(true, true));        // the game has not loaded it yet
    put(slot, table.data()); CHECK(q.ready());
    CHECK(!q.set(false, false) && table == normal);
    CHECK(q.set(true, false) && table[143] == -128 && table[141] == 4 && !q.set(true, false));
    CHECK(q.set(true, true) && table[141] == -128 && q.ready());
    CHECK(q.set(false, false) && table == normal);
    table[144] = 0; CHECK(!q.ready() && !q.set(true, true) && table[143] == -12);       // another table: left alone
    m[g + 0x131] ^= 1; CHECK(!r.find(m.data()) && !r.set(true, true));
    CHECK(!s.flash()); put(when, 5u); CHECK(s.flash());
    puts("OK   rain and thunder of the game silent and back, unknown table left alone");
    puts("OK   rain and lightning found in memory, another version of the game refused");
}
