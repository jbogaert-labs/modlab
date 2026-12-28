// Checks dlss_core.h on a made-up game in memory: which number is written when, what makes it stop, and that it is put back.
// With the path of SanAndreas.exe it also checks the code of the game.
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <map>
#include <vector>

#include "../dlss_core.h"

using namespace mld;

#define CHECK(x) do { if (!(x)) { printf("line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

// Memory in pieces; an address outside of them is gone.
struct Game {
    std::map<uint64_t, std::vector<uint8_t>> parts;
    int writes = 0;
    bool read_only = false;
    uint8_t *find(uint64_t at, size_t n) {
        auto i = parts.upper_bound(at);
        if (i == parts.begin()) return nullptr;
        --i;
        return at + n <= i->first + i->second.size() ? &i->second[at - i->first] : nullptr;
    }
    bool read(uint64_t at, void *to, size_t n) { const uint8_t *p = find(at, n); if (p) memcpy(to, p, n); return p; }
    bool write(uint64_t at, const void *from, size_t n) {
        uint8_t *p = read_only ? nullptr : find(at, n);
        if (p) { memcpy(p, from, n); ++writes; }
        return p;
    }
    template <class T> void set(uint64_t at, T v) { uint8_t *p = find(at, sizeof v); CHECK(p); memcpy(p, &v, sizeof v); }
    float get(uint64_t at) { float v; CHECK(read(at, &v, 4)); return v; }
};

constexpr uint64_t BASE = 0x7FF600000000, HEAP = 0x20000000, VARS = 0x30000000;
constexpr uint64_t PLACE = HEAP + 0x78;

void table(Game &g, uint64_t at, float quality) {
    g.parts[at].resize(TABLE_MODES * MODE_SIZE);
    const float all[TABLE_MODES] = {0.5f, 0.58f, quality, 1 / 3.0f, 0.77f};
    for (int i = 0; i < TABLE_MODES; ++i) {
        g.set<uint8_t>(at + i * MODE_SIZE + IS_SUPPORTED, i < 4);
        g.set(at + i * MODE_SIZE + OPTIMAL, all[i]);
        g.set(at + i * MODE_SIZE + OPTIMAL + 4, 0.5f);
        g.set(at + i * MODE_SIZE + OPTIMAL + 8, 1.0f);
    }
    g.set(BASE + TABLE, at);
    g.set(BASE + TABLE + 8, TABLE_MODES);
}

Game game(float quality = 0.667f) {
    Game g;
    g.parts[BASE + CVAR_ENABLE].resize(0x200);
    g.parts[VARS].resize(0x100);
    g.set(BASE + CVAR_ENABLE, VARS);
    g.set(BASE + CVAR_MODE, VARS + 0x10);
    g.set(BASE + CVAR_AUTO, VARS + 0x20);
    g.set(VARS, 1);
    g.set(VARS + 0x10, 1);
    table(g, HEAP, quality);
    return g;
}
Size size() { Size s; s.base = BASE; return s; }

int main(int argc, char **argv) {
    {   // the three modes and back; the rest of the table stays
        Game g = game();
        Size s = size();
        const auto before = g.parts[HEAP];
        CHECK(s.step(g, QUALITY) == ACTIVE && g.writes == 0 && s.now() == 0.667f);
        CHECK(s.step(g, HIGH) == ACTIVE && g.get(PLACE) == 0.8f);
        CHECK(s.step(g, DLAA) == ACTIVE && g.get(PLACE) == 1.0f && s.now() == 1.0f);
        for (int i = 0; i < 100; ++i) s.step(g, DLAA);
        CHECK(g.writes == 2);
        auto now = g.parts[HEAP];
        memcpy(&now[0x78], &before[0x78], 4);
        CHECK(now == before);
        CHECK(s.step(g, QUALITY) == ACTIVE && g.parts[HEAP] == before);
    }
    {   // off, another mode in the menu, automatic: the number of the game, and ours again after that
        Game g = game();
        Size s = size();
        for (const auto &[at, off, on, state] : {std::tuple{VARS, 0, 1, OFF}, {VARS + 0x10, 0, 1, OTHER_MODE}, {VARS + 0x10, -1, 1, OTHER_MODE}, {VARS + 0x20, 1, 0, OTHER_MODE}}) {
            CHECK(s.step(g, DLAA) == ACTIVE && g.get(PLACE) == 1.0f);
            g.set(at, off);
            CHECK(s.step(g, DLAA) == state && g.get(PLACE) == 0.667f);
            g.set(at, on);
        }
        CHECK(s.step(g, DLAA) == ACTIVE && g.get(PLACE) == 1.0f);
        CHECK(s.restore(g) && g.get(PLACE) == 0.667f && s.restore(g));
    }
    for (const float v : {0.0f, 0.59f, 0.73f, 1.0f, -0.667f, std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity()}) {
        Game g = game(v);
        Size s = size();
        CHECK(s.step(g, DLAA) == REFUSED && g.writes == 0);
        g.set(PLACE, 0.667f);
        CHECK(s.step(g, DLAA) == REFUSED && g.writes == 0);     // final
    }
    {   // the table is not there yet, has another size, or a pointer leads nowhere
        Game g = game();
        Size s = size();
        g.set<uint64_t>(BASE + TABLE, 0);
        CHECK(s.step(g, DLAA) == WAITING);
        g.set<uint64_t>(BASE + TABLE, 0x1234);
        CHECK(s.step(g, DLAA) == WAITING);
        g.set(BASE + TABLE, HEAP);
        g.set(BASE + TABLE + 8, 6);
        CHECK(s.step(g, DLAA) == WAITING);
        g.set(BASE + TABLE + 8, 5);
        g.set<uint64_t>(BASE + CVAR_MODE, 0);
        CHECK(s.step(g, DLAA) == WAITING && g.writes == 0);
        g.set(BASE + CVAR_MODE, VARS + 0x10);
        g.set<uint8_t>(HEAP + QUALITY_ROW + IS_SUPPORTED, 0);
        CHECK(s.step(g, DLAA) == OFF && g.writes == 0);
        g.set<uint8_t>(HEAP + QUALITY_ROW + IS_SUPPORTED, 1);
        CHECK(s.step(g, DLAA) == ACTIVE && g.get(PLACE) == 1.0f);
        Game none;
        Size t = size();
        CHECK(t.step(none, DLAA) == WAITING && !code_fits(none, BASE));
    }
    {   // the plugin makes its table again somewhere else
        Game g = game();
        Size s = size();
        s.step(g, DLAA);
        g.parts.erase(HEAP);
        CHECK(s.step(g, DLAA) == REFUSED || s.state == WAITING);
        Size n = size();
        table(g, HEAP + 0x10000, 0.6666f);
        CHECK(n.step(g, DLAA) == ACTIVE && g.get(PLACE + 0x10000) == 1.0f && n.original == 0.6666f);
        table(g, HEAP + 0x20000, 0.665f);
        CHECK(n.step(g, DLAA) == ACTIVE && g.get(PLACE + 0x20000) == 1.0f && n.original == 0.665f);
        CHECK(n.restore(g) && g.get(PLACE + 0x20000) == 0.665f);
    }
    {   // somebody else writes there: stop and leave it
        Game g = game();
        Size s = size();
        s.step(g, DLAA);
        g.set(PLACE, 0.7f);
        CHECK(s.step(g, DLAA) == REFUSED && g.get(PLACE) == 0.7f && s.restore(g) && g.get(PLACE) == 0.7f);
        Game h = game();
        Size t = size();
        t.step(h, DLAA);
        h.set(PLACE, 0.7f);
        CHECK(!t.restore(h) && h.get(PLACE) == 0.7f);
    }
    {   // no permission to write
        Game g = game();
        Size s = size();
        g.read_only = true;
        CHECK(s.step(g, DLAA) == REFUSED && g.get(PLACE) == 0.667f && !s.held);
    }
    CHECK(rendered(3840, 0.667f) == 2564 && rendered(2160, 1) == 2160 && rendered(3840, 1) == 3840 && rendered(3840, 0.8f) == 3072 && rendered(2160, 0.8f) == 1728);

    Game code;
    code.parts[BASE + 0xDCF000].resize(0x2000);
    for (const Code &c : CODE) code.write(BASE + c.at, c.bytes, c.size);
    CHECK(code_fits(code, BASE) && shift_of(code, BASE) == 0);
    Game epic;
    epic.parts[BASE + 0xDCF000].resize(0x3000);
    CHECK(shift_of(epic, BASE) == -1);
    for (const Code &c : CODE_EPIC) epic.write(BASE + c.at, c.bytes, c.size);
    CHECK(shift_of(epic, BASE) == EPIC);
    for (const Code &c : CODE) {
        Game other = code;
        *other.find(BASE + c.at + c.size - 1, 1) ^= 1;
        CHECK(!code_fits(other, BASE));
    }
    if (argc > 1) {
        FILE *f = fopen(argv[1], "rb");
        CHECK(f);
        for (const Code &c : CODE) {        // .text starts at 0x1000 in memory; its place in the file is in the header
            uint8_t head[0x1000], b[20];
            CHECK(!fseek(f, 0, SEEK_SET) && fread(head, 1, sizeof head, f) == sizeof head);
            uint32_t pe, at, raw;
            memcpy(&pe, head + 0x3C, 4);
            uint16_t opt;
            memcpy(&opt, head + pe + 20, 2);
            memcpy(&at, head + pe + 24 + opt + 12, 4);
            memcpy(&raw, head + pe + 24 + opt + 20, 4);
            CHECK(!fseek(f, c.at - at + raw, SEEK_SET) && fread(b, 1, c.size, f) == c.size && !memcmp(b, c.bytes, c.size));
        }
        fclose(f);
        puts("code of the game: ok");
    }
    puts("ok");
}
