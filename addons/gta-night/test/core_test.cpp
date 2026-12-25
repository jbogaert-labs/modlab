// Tests night_core.h without a game. With LibertyCity.exe, ViceCity.exe or SanAndreas.exe as arguments: also find everything in those files (read only).
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <vector>
#include "../night_core.h"
using namespace mln;
static int bad = 0;
#define CHECK(c, what) do { if (!(c)) { ++bad; printf("FAIL %s\n", what); } } while (0)

static void test_ref() {
    alignas(8) static uint8_t im[0x400];
    const char *name = "r.VolumetricFog.GridSizeZ";
    for (size_t i = 0; i < strlen(name); ++i) im[0x202 + 2 * i] = name[i];
    const auto lea = [](uint8_t *insn, const char *op, uint8_t *to) { const int32_t r = (int32_t)(to - insn - 7); memcpy(insn, op, 3); memcpy(insn + 3, &r, 4); };
    lea(im + 0x60, "\x4C\x8D\x05", im + 0x300);
    lea(im + 0x67, "\x48\x8D\x15", im + 0x202);
    const Image x{im, im, sizeof im, 0x1C0};
    CHECK(find_ref(x, name) == (int32_t *)(im + 0x300), "the variable of a name");
    CHECK(!find_ref(x, "r.VolumetricFog.GridSize") && !find_ref(x, "GridSizeZ"), "only a whole name");
}

static void test_clock() {
    // the clock of each game: the bytes around it, and where the hour and the minute are read
    static const struct { const char *code; size_t hours, hour_op, minutes; } GAMES[] = {
        {"F6 05 00 00 00 00 0F 44 0F 29 64 24 50 48 89 58 10 48 89 70 18 48 89 78 F8 4C 89 78 E8", 0x5C9, 3, 0x54},
        {"0F B6 05 00 00 00 00 F3 0F 10 3D 00 00 00 00 F3 44 0F 10 3D 00 00 00 00 0F 28 EF 0F B6 3D 00 00 00 00 F3 41 0F 5C EF", 0x1B, 3, 0x2F},
        {"0F B6 35 00 00 00 00 44 0F 28 CF 48 8B 3D 00 00 00 00 44 0F 28 C7 44 0F B6 1D 00 00 00 00 F3 44 0F 10 15", 0x16, 4, 0},
    };
    for (int game = 0; game < 3; ++game) {
        const auto &g = GAMES[game];
        std::vector<uint8_t> im(0x1000, 0xCC);
        uint8_t *w = &im[0x100];
        int n = 0;
        for (const char *s = g.code; *s; s += s[2] ? 3 : 2) w[n++] = (uint8_t)strtol(std::string(s, 2).c_str(), nullptr, 16);
        if (game == 0) memcpy(w + g.hours, "\x0F\xB6\x35", 3);
        if (game < 2) memcpy(w + g.minutes, "\x0F\xB6\x05", 3);
        const auto point = [&](size_t at, size_t op, uint8_t *to) { const int32_t r = (int32_t)(to - (w + at + op + 4)); memcpy(w + at + op, &r, 4); };
        point(g.hours, g.hour_op, &im[0xF00]);
        point(g.minutes, 3, &im[0xF01]);
        const Image x{im.data(), im.data(), im.size(), 0xE00};
        Found r{};
        CHECK(find_clock(x, r) && r.hours == &im[0xF00] && r.minutes == &im[0xF01], "the clock of each game");
        w[g.minutes] ^= 1;
        CHECK(!find_clock(x, r), "other code: no clock");
    }
}

static void test_night() {
    CHECK(night_of(0) == 1 && night_of(23.9f) == 1 && night_of(12) == 0 && night_of(8) == 0 && night_of(19) == 0, "night");
    CHECK(std::fabs(night_of(20.25f) - 0.5f) < 1e-5f && night_of(5) == 1, "dusk and dawn");
}

static void test_glow() {
    alignas(16) static uint8_t v[0x600], w[0x600];
    const float normal[6] = {0.3465f, 0.138f, 0.1176f, 0.066f, 0.066f, 0.061f};
    for (uint8_t *p : {v, w}) for (int i = 0; i < 6; ++i) for (int c = 0; c < 4; ++c) ((float *)(p + TINTS + i * TINT_SIZE))[c] = normal[i];
    v[0x266] = 0x09; v[0x267] = 0x04;       // others' flags, and one the game has set
    const std::vector<uint8_t> was(v, v + sizeof v);
    Glow g;
    g.frame(v, 0);
    CHECK(std::equal(was.begin(), was.end(), v), "by day nothing is touched");
    for (int i = 0; i < 3; ++i) g.frame(v, 1);
    CHECK(((float *)(v + TINTS + 3 * TINT_SIZE))[0] == normal[3] * 2, "stronger once, not every frame again");
    CHECK(v[0x266] == 0x99 && v[0x267] == 0x55, "our flags on, the others as they were");
    g.frame(v, 0);
    CHECK(std::equal(was.begin(), was.end(), v), "everything back");
    g.frame(v, 1); g.frame(w, 1); g.frame(w, 0); g.frame(nullptr, 1);
    CHECK(((float *)(w + TINTS))[0] == normal[0], "another volume");
    ((float *)(w + TINTS))[1] = NAN;
    const std::vector<uint8_t> odd(w, w + sizeof w);
    g.frame(w, 1);
    CHECK(std::equal(odd.begin(), odd.end(), w), "unknown numbers stay alone");
}

static void test_one_volume() {
    alignas(16) static uint8_t v[0x600], w[0x600];
    for (uint8_t *p : {v, w}) for (int i = 0; i < 6; ++i) for (int c = 0; c < 4; ++c) ((float *)(p + TINTS + i * TINT_SIZE))[c] = 0.066f;
    const std::vector<uint8_t> was(v, v + sizeof v);
    const auto wide = [](uint8_t *p) { return ((float *)(p + TINTS + 3 * TINT_SIZE))[0]; };
    Glow g[2];
    for (int round = 0; round < 4; ++round) {
        for (int i = 0; i < 3; ++i) glow_frame(g, v, v, 1);
        CHECK(wide(v) == 0.066f * 2, "one volume in both places: glow once");
        glow_frame(g, v, v, 0);
        CHECK(std::equal(was.begin(), was.end(), v), "and all of it goes back, every round");
    }
    for (float hour = 0; hour < 72; hour += 0.1f) {         // three days, with another mode every seven minutes of the game
        const int mode = (int)(hour * 10) % MODES;
        glow_frame(g, v, v, mode == GAME ? 0 : night_of(std::fmod(hour, 24.0f)));
        if (mode == GAME || night_of(std::fmod(hour, 24.0f)) <= 0) CHECK(std::equal(was.begin(), was.end(), v), "by day and in the mode of the game: exactly the game");
    }
    glow_frame(g, v, v, 0);
    glow_frame(g, v, w, 1);
    CHECK(wide(v) == 0.066f * 2 && wide(w) == 0.066f * 2, "two volumes: both");
    glow_frame(g, v, w, 0);
    CHECK(std::equal(was.begin(), was.end(), v) && std::equal(was.begin(), was.end(), w), "both back");
}

static void test_beams() {
    alignas(16) static uint8_t f[0x300];
    const auto at = [](size_t o) -> float & { return Beams::at(f, o); };
    at(FOG_DENSITY) = 0.02f; at(FOG_FORWARD) = 0.2f; at(FOG_THICKNESS) = 1; at(FOG_REACH) = 6000; f[FOG_ON] = 0x02;
    const std::vector<uint8_t> was(f, f + sizeof f);
    Beams b;
    const auto frame = [&](bool on) { b.before(f); return b.after(f, on, 1, 1); };
    CHECK(!frame(false) && std::equal(was.begin(), was.end(), f), "off: nothing is touched");
    CHECK(frame(true) && f[FOG_ON] == 0x03 && at(FOG_REACH) == REACH && std::fabs(at(FOG_THICKNESS) - 4) < 1e-3f, "on");
    CHECK(!frame(true) && !frame(true) && std::fabs(at(FOG_THICKNESS) - 4) < 1e-3f, "no news, and not thicker every frame");
    b.before(f);
    CHECK(at(FOG_THICKNESS) == 1, "the game finds its own number");
    f[FOG_ON] &= ~1;
    CHECK(b.after(f, true, 1, 1) && (f[FOG_ON] & 1), "switched off by the game: on again");
    at(FOG_THICKNESS) = 1;      // another part of the game writes after us
    CHECK(frame(true) && b.undones == 1 && at(FOG_THICKNESS) > 3, "undone is seen");
    CHECK(frame(false) && std::equal(was.begin(), was.end(), f), "everything back");
    at(FOG_REACH) = NAN;
    CHECK(!frame(true) && !(f[FOG_ON] & 1), "unknown numbers stay alone");
    CHECK(!b.after(nullptr, true, 1, 1), "no fog");
    for (float d : {0.0f, 0.001f, 0.02f, 1.0f, 50.0f}) for (float s : {0.1f, 1.0f, 1.5f}) CHECK(thickness(d, s) >= 1 && thickness(d, s) <= 40, "thickness within bounds");
    CHECK(thickness(1, 1) == 1, "real fog is thick enough");
}

static void test_grid() {
    int32_t px = 8, z = 128;
    Grid g;
    g.at[0] = &px; g.at[1] = &z;
    g.frame(false);
    CHECK(px == 8 && z == 128, "off");
    g.frame(true); g.frame(true);
    CHECK(px == 16 && z == 64, "lite");
    px = 24;                    // the player lowers the graphics options
    g.frame(true);
    CHECK(px == 24 && z == 64, "never finer than the game");
    g.frame(false);
    CHECK(px == 24 && z == 128, "back");
}
static void test_exe(const char *path) {
    std::ifstream f(path, std::ios::binary);
    const std::vector<uint8_t> d((std::istreambuf_iterator<char>(f)), {});
    const auto u32 = [&](size_t o) { uint32_t v; memcpy(&v, &d.at(o + 3) - 3, 4); return v; };
    const size_t nt = u32(0x3C), sections = d.at(nt + 6), first = nt + 24 + (d.at(nt + 20) | d.at(nt + 21) << 8);
    std::vector<uint8_t> im(u32(nt + 24 + 56) + 0x100);
    Image x{im.data(), nullptr, im.size() - 0x100, 0};
    for (size_t i = 0; i < sections; ++i) {
        const size_t s = first + 40 * i, n = std::min(u32(s + 16), u32(s + 8));
        if (n) memcpy(&im.at(u32(s + 12) + n) - n, &d.at(u32(s + 20) + n - 1) - (n - 1), n);
        if (!memcmp(&d[s], ".text", 6)) { x.text = &im[u32(s + 12)]; x.text_size = u32(s + 8); }
    }
    Found r;
    const char *missing = x.text ? find(x, r) : ".text";
    CHECK(!missing, missing ? missing : "");
    const auto rva = [&](const void *p) { return (size_t)((const uint8_t *)p - im.data()); };
    if (!missing) printf("update %zx, mark dirty %zx, hours %zx, minutes %zx, grid %zx and %zx\n", rva(r.update), rva(r.mark_dirty), rva(r.hours), rva(r.minutes), rva(r.grid_pixels), rva(r.grid_depth));
}

int main(int argc, char **argv) {
    test_ref();
    test_clock();
    test_night();
    test_glow();
    test_one_volume();
    test_beams();
    test_grid();
    for (int i = 1; i < argc; ++i) { printf("%s\n", argv[i]); test_exe(argv[i]); }
    printf(bad ? "%d failed\n" : "all good\n", bad);
    return bad != 0;
}
