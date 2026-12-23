// Tests wet_core.h without a game. With a SanAndreas.exe as argument: also find the function in that file (read only).
#include <cstdio>
#include <fstream>
#include <iterator>
#include <vector>
#include "../wet_core.h"
using namespace mlr;
static int bad = 0;
#define CHECK(c, what) do { if (!(c)) { ++bad; printf("FAIL %s\n", what); } } while (0)

// The bytes of the function that find() looks at, at the places where the game has them.
static void put_function(uint8_t *u, uint8_t *wetness, uint8_t *scalar) {
    const auto rel = [](uint8_t *at, uint8_t *next, uint8_t *to) { const int32_t r = (int32_t)(to - next); memcpy(at, &r, 4); };
    memcpy(u, "\x40\x53\x48\x83\xEC\x30\xF3\x0F\x10\x05", 10);
    rel(u + 10, u + 14, wetness);
    memcpy(u + 14, "\x48\x8B\xD9\x0F\x2E\x81\x18\x28\x00\x00", 10);
    memcpy(u + 0xD4, "\x48\x8B\x83\xC0\x27\x00\x00", 7);
    memcpy(u + 0xDE, "\x48\x8B\x88\x20\x02\x00\x00", 7);
    memcpy(u + 0xFB, "\xFF\x90\x38\x05\x00\x00", 6);
    memcpy(u + 0x13A, "\xC6\x44\x24\x28\x02\xC7\x44\x24\x2C\xFF\xFF\xFF\xFF\xE8", 14);
    rel(u + 0x148, u + 0x14C, scalar);
}

static void test_find() {
    std::vector<uint8_t> im(0x1000, 0xCC);
    uint8_t *b = im.data();
    const Image x{b, b, im.size(), 0xC00};
    Found f;
    CHECK(find(x, f), "nothing there");
    put_function(b + 0x100, b + 0xE00, b + 0x800);
    f = {};
    CHECK(!find(x, f) && f.update == b + 0x100 && (const uint8_t *)f.wetness == b + 0xE00 && f.set_scalar == b + 0x800, "found with its addresses");
    b[0x100 + 0xD7] ^= 1;
    f = {};
    CHECK(find(x, f), "another place of the actor is refused");
    b[0x100 + 0xD7] ^= 1;
    put_function(b + 0x500, b + 0xE00, b + 0x800);
    f = {};
    CHECK(find(x, f) && !f.update, "two of them are refused");
}

static void test_look() {
    Number n[COUNT] = {};
    const float game[COUNT] = {1, 0.00008f, 0.75f, 0.55f, 0.05f, 0.0005f, 1.1f, 0.15f, 0.25f, 6, 0};
    for (int i = 0; i < COUNT; ++i) n[i].value = game[i];
    CHECK(known(n), "the material of the game");
    n[Z_BIAS].value = 5;
    CHECK(!known(n), "another material");
    for (int i = 0; i < CHANGES; ++i) {
        const float t = game[INDEX[i]];
        CHECK(wanted(GAME, 1, i, t) == t && wanted(MIRROR, 0, i, t) == t && wanted(WET, NAN, i, t) == t, "off is exactly the game");
        for (int m = WET; m < MODES; ++m) for (float s : {0.1f, 1.0f, 1.5f, 9.0f}) CHECK(wanted(m, s, i, t) >= 0.01f && wanted(m, s, i, t) <= 1, "within bounds");
    }
    CHECK(wanted(WET, 1, 0, 0.15f) < 0.15f && wanted(MIRROR, 1, 0, 0.15f) < wanted(WET, 1, 0, 0.15f), "smoother per mode");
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
    if (!missing) printf("update %zx, wetness %zx, set scalar %zx\n", (size_t)(r.update - im.data()), (size_t)((const uint8_t *)r.wetness - im.data()), (size_t)(r.set_scalar - im.data()));
}

int main(int argc, char **argv) {
    test_find();
    test_look();
    if (argc > 1) test_exe(argv[1]);
    printf(bad ? "%d failed\n" : "all good\n", bad);
    return bad != 0;
}
