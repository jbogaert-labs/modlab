// Tests cvars.h and game.h without a game. With SanAndreas.exe, ViceCity.exe or LibertyCity.exe as arguments: also find everything
// in those files (read only).
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <vector>
#include "../game.h"
using namespace mll;
static int bad = 0;
#define CHECK(c, what) do { if (!(c)) { ++bad; printf("FAIL %s\n", what); } } while (0)

static void test_find() {
    alignas(8) static uint8_t im[0x400];
    const char *name = "r.SSGI.Enable";
    for (size_t i = 0; i < strlen(name); ++i) im[0x202 + 2 * i] = name[i];
    const auto rel = [](uint8_t *insn, uint8_t *to) { const int32_t r = (int32_t)(to - insn - 7); memcpy(insn + 3, &r, 4); };
    uint8_t *use = im + 0x10, *reg = im + 0x40, *as = reg + 0x25, *mov = as + 10;
    for (uint8_t *p : {use, reg}) { memcpy(p, "\x48\x8D\x15", 3); rel(p, im + 0x202); }     // a normal use comes first
    memcpy(as, "\xFF\x52\x58\x48\x8D\x0D", 6);
    memcpy(mov, "\x48\x89\x05", 3);
    rel(mov, im + 0x300);
    const Image x{im, im, sizeof im, 0x1C0};
    CHECK(find_cvar(x, name, false) == (int32_t **)(im + 0x300), "registration is followed");
    CHECK(!find_cvar(x, name, true), "an int is not a float");
    CHECK(!find_cvar(x, "SSGI.Enable", false), "the end of a name is not a name");
    CHECK(!find_cvar(x, "r.SSGI", false), "the start of a name is not a name");
}

static void test_modes() {
    static int32_t game[CVARS][2] = {{0, 0}, {3, 3}, {0, 0}, {3, 3}, {bits(-1), bits(-1)}, {2048, 2048}};
    static int32_t *at[CVARS];
    for (int i = 0; i < CVARS; ++i) { at[i] = game[i]; g_cvars[i].holder = &at[i]; }
    apply(FULL);
    CHECK(game[SSGI][1] == 1 && game[SSGI_QUALITY][1] == 4 && game[SSR_QUALITY][0] == 4 && game[SSR_ROUGH][1] == bits(0.8f), "full");
    apply(LIGHT);
    CHECK(game[SSGI][1] == 1 && game[SSGI_HALF][1] == 1 && game[SSR_QUALITY][1] == 3 && game[SSR_ROUGH][0] == bits(-1), "light gives reflections back");
    apply(LITE);
    CHECK(game[SSGI][1] == 0 && game[SSR_QUALITY][1] == 3 && CONTACT[LITE] > 0 && CONTRAST[LITE].sky < 1, "lite costs no indirect light");
    int m = GAME;
    for (int i = 0; i < MODES; ++i) m = NEXT[m];
    CHECK(m == GAME && NEXT[GAME] == LITE, "F8 goes past every mode");
    apply(FULL);
    game[SSR_QUALITY][0] = game[SSR_QUALITY][1] = 1;        // the player changes the graphics options
    apply(FULL);
    CHECK(game[SSR_QUALITY][1] == 4, "still ours");
    apply(GAME);
    CHECK(game[SSGI][0] == 0 && game[SSGI_QUALITY][0] == 3 && game[SSGI_HALF][1] == 0 && game[SSR_QUALITY][1] == 1, "the game has its own values back");
}

static void test_light() {
    CHECK(day_of(12) == 1 && day_of(0) == 0 && day_of(23) == 0 && day_of(6.5f) == 0.5f, "day");
    CHECK(contrast_of(GAME, 1, 12).sun == 1 && contrast_of(GAME, 1, 12).sky == 1 && contrast_of(FULL, 0, 12).sky == 1, "off is the game");
    CHECK(contrast_of(FULL, 1.5f, 12).sky > 0 && contrast_of(LIGHT, 1, 0).sun == 1, "never negative, the moon stays");
    Scaled v;
    CHECK(v.next(10, 0.5f) == 5 && v.next(5, 0.5f) == 5 && v.next(5, 1) == 10, "scaled once, and back");
    CHECK(v.next(8, 0.5f) == 4, "a new value of the game counts");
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
        memcpy(&im.at(u32(s + 12) + n) - n, &d.at(u32(s + 20) + n - 1) - (n - 1), n);
        if (!memcmp(&d[s], ".text", 6)) { x.text = &im[u32(s + 12)]; x.text_size = u32(s + 8); }
    }
    for (const CVar &c : g_cvars) {
        int32_t **h = find_cvar(x, c.name, c.is_float);
        CHECK(h, c.name);
        if (h) printf("%-20s %llx\n", c.name, (unsigned long long)((uint8_t *)h - im.data()));
    }
    const Game g = find_game(x);
    CHECK(g.name && g.contact, "time of day and contact shadows");
    const auto inside = [&](const void *p) { return p > x.text + x.text_size && p < im.data() + x.size; };      // data, not code
    CHECK(inside(g.engine) && inside(g.hours) && inside(g.minutes) && g.hours != g.minutes, "clock");
    if (g.name)
        printf("%s: engine %llx, hours %llx, minutes %llx\n", g.name, (unsigned long long)((uint8_t *)g.engine - im.data()),
               (unsigned long long)(g.hours - im.data()), (unsigned long long)(g.minutes - im.data()));
}

int main(int argc, char **argv) {
    test_find();
    test_modes();
    test_light();
    for (int i = 1; i < argc; ++i) test_exe(argv[i]);
    printf(bad ? "%d failed\n" : "all good\n", bad);
    return bad != 0;
}
