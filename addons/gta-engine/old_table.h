// Vehicle sound table of GTA III and Vice City DE: finding it by its content and pointing a car at a silent sound.
// Plain C++ without Windows, so tests/test_gta_engine.py can check the logic on Linux.
//
// Layout found in the exe files (23 Dec 2026), the same as in the original games: one entry of seven 32-bit numbers per vehicle
// model, in .rdata: engine sound (+0; idling and driving slowly, and all sound of other drivers), engine bank (+4; the car of the
// player), horn (+8), horn pitch (+12), siren or alarm (+16), its pitch (+20), kind of doors (+24). The table is found by the horns
// and pitches of the first two cars. Both games come with an engine that no car uses and that holds silence (GTA III: 293 and
// bank 9, Vice City: 284 and bank 19), so no file is needed.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace old_table {

constexpr size_t STRIDE = 28;

struct Game { const char *name; int first, entries, sound0, bank0, alarm0, alarm1; };
constexpr Game GAMES[] = {{"GTA III", 90, 70, 286, 2, 26, 9935}, {"Vice City", 130, 110, 278, 13, 0, 9900}};

struct Found { const unsigned char *table = nullptr; const Game *game = nullptr; };

inline int32_t i32(const unsigned char *p) { int32_t v; std::memcpy(&v, p, 4); return v; }

// Searches [a, a+n). Returns all matches (normally exactly one).
inline std::vector<Found> find(const unsigned char *a, size_t n)
{
    std::vector<Found> out;
    for (size_t i = 0; i + STRIDE * 2 <= n; i += 4) {
        if (i32(a + i + 12) != 26513) continue;
        for (auto &g : GAMES) {
            const int want[13] = {g.sound0, g.bank0, 0, 26513, g.alarm0, 9935, -1, g.sound0 == 286 ? 285 : 279, g.sound0 == 286 ? 1 : 14, 4, 11487, g.alarm0, g.alarm1};
            bool ok = i + STRIDE * g.entries <= n;
            for (int k = 0; k < 13 && ok; ++k) ok = want[k] < 0 || i32(a + i + 4 * k) == want[k];
            if (ok) out.push_back({a + i, &g});
        }
    }
    return out;
}

struct Slot { int model = 0, sound = 0, bank = 0, orig_sound = 0, orig_bank = 0; };

// Lines "model sound bank now_sound now_bank"; '#' starts a comment. Wrong lines and models of another game are skipped.
inline std::vector<Slot> parse(const std::string &text, const Game &g)
{
    std::vector<Slot> out;
    size_t pos = 0;
    while (pos < text.size()) {
        size_t e = text.find('\n', pos);
        std::string line = text.substr(pos, e == std::string::npos ? std::string::npos : e - pos);
        pos = e == std::string::npos ? text.size() : e + 1;
        Slot s;
        if (line.empty() || line[0] == '#' ||
            std::sscanf(line.c_str(), "%d %d %d %d %d", &s.model, &s.sound, &s.bank, &s.orig_sound, &s.orig_bank) != 5) continue;
        if (s.model < g.first || s.model >= g.first + g.entries) continue;
        if (s.sound < 1 || s.sound > 32767 || s.bank < 0 || s.bank > 255) continue;
        out.push_back(s);
    }
    return out;
}

// Silences a car or gives it its sound back. False when the table holds something else: then nothing changes.
// write(ptr, value) writes the low 16 bits; the high ones are always 0 here.
template <class Write>
bool apply(const Found &t, const Slot &s, bool silent, Write write)
{
    unsigned char *e = const_cast<unsigned char *>(t.table) + (size_t)(s.model - t.game->first) * STRIDE;
    int sound = i32(e), bank = i32(e + 4), to_sound = silent ? s.sound : s.orig_sound, to_bank = silent ? s.bank : s.orig_bank;
    if (sound == to_sound && bank == to_bank) return true;
    if (sound != (silent ? s.orig_sound : s.sound) || bank != (silent ? s.orig_bank : s.bank)) return false;
    write(e, (int16_t)to_sound);
    write(e + 4, (int16_t)to_bank);
    return true;
}

}  // namespace old_table
