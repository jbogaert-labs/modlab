// Finds the time of day, the clock and the contact shadows in San Andreas, Vice City or GTA III - The Definitive Edition.
// Patterns: SkyGfxDE (San Andreas) and the ModLab weather (the other two). The engine and its objects have the same layout in all
// three games; only the code that reads the clock differs.
#pragma once
#include <cstdlib>
#include <initializer_list>
#include <string>

#include "cvars.h"

namespace mll {

struct Game {
    const char *name = nullptr;             // nullptr: not a version we know
    uint8_t *const *engine = nullptr;
    const uint8_t *hours = nullptr, *minutes = nullptr;
    bool contact = false;                   // the lights are laid out as this add-on expects
};

inline const uint8_t *find_unique(const Image &x, const char *pattern) {
    int p[64], n = 0;
    for (const char *s = pattern; *s && n < 64; s += s[2] ? 3 : 2) p[n++] = *s == '?' ? -1 : (int)strtol(std::string(s, 2).c_str(), nullptr, 16);
    const uint8_t *found = nullptr;
    for (const uint8_t *c = x.text, *end = c + x.text_size - n; c < end; ++c) {
        c = (const uint8_t *)memchr(c, p[0], end - c);
        if (!c) break;
        int k = 1;
        while (k < n && (p[k] < 0 || c[k] == p[k])) ++k;
        if (k < n) continue;
        if (found) return nullptr;
        found = c;
    }
    return found;
}

// The address an instruction points at, if the instruction starts with these bytes.
inline const uint8_t *target(const uint8_t *insn, std::initializer_list<uint8_t> op) {
    if (memcmp(insn, op.begin(), op.size())) return nullptr;
    int32_t r;
    memcpy(&r, insn + op.size(), 4);
    return insn + op.size() + 4 + r;
}

inline Game find_game(const Image &x) {
    Game g;
    const uint8_t *engine = nullptr, *tod = nullptr;    // tod: where the code takes the time of day out of the engine
    uint8_t reg = 0;
    // CTimeCycle::Update of each game. The start of CWeather::Update is left out, because the ModLab weather replaces it.
    if (const uint8_t *u = find_unique(x, "4C 8B DC 55 56 49 8D 6B A1 48 81 EC C8 00 00 00 45 0F 29 4B A8 48 8B 05 ?? ?? ?? ?? 48 33 C4 48 89 45 D7")) {
        const uint8_t *w = find_unique(x, "F6 05 ?? ?? ?? ?? 0F 44 0F 29 64 24 50 48 89 58 10 48 89 70 18 48 89 78 F8 4C 89 78 E8");
        if (!w) return g;
        g.name = "San Andreas";
        engine = target(u + 0xE2, {0x48, 0x8B, 0x0D});
        tod = u + 0x2F4; reg = 0xB9;
        g.minutes = target(w + 0x54, {0x0F, 0xB6, 0x05});
        g.hours = target(w + 0x5C9, {0x0F, 0xB6, 0x35});
    } else if ((u = find_unique(x, "0F B6 05 ?? ?? ?? ?? F3 0F 10 3D ?? ?? ?? ?? F3 44 0F 10 3D ?? ?? ?? ?? 0F 28 EF 0F B6 3D ?? ?? ?? ?? F3 41 0F 5C EF"))) {
        g.name = "Vice City";
        g.hours = target(u + 0x1B, {0x0F, 0xB6, 0x3D});
        g.minutes = target(u + 0x2F, {0x0F, 0xB6, 0x05});
        engine = target(u + 0x45, {0x48, 0x8B, 0x05});
        tod = u + 0x4F; reg = 0x98;
    } else if ((u = find_unique(x, "0F B6 35 ?? ?? ?? ?? 44 0F 28 CF 48 8B 3D ?? ?? ?? ?? 44 0F 28 C7 44 0F B6 1D ?? ?? ?? ?? F3 44 0F 10 15"))) {
        g.name = "GTA III";
        g.minutes = target(u, {0x0F, 0xB6, 0x35});
        engine = target(u + 0x0B, {0x48, 0x8B, 0x3D});
        g.hours = target(u + 0x16, {0x44, 0x0F, 0xB6, 0x1D});
        tod = u + 0x33; reg = 0x9F;
    } else return g;
    const uint8_t take[] = {0x48, 0x8B, reg, 0x88, 0x06, 0x00, 0x00};
    if (!engine || !g.hours || !g.minutes || memcmp(tod, take, sizeof take)) return Game();
    g.engine = (uint8_t *const *)engine;
    // the constructor of the renderer's copy of a light copies both numbers, and the scene keeps that copy in the light
    g.contact = find_unique(x, "8B 82 58 02 00 00 89 83 F0 00 00 00") && find_unique(x, "32 82 5C 02 00 00 8B D6 24 01 32 83 48 01 00 00") &&
                find_unique(x, "FF 90 B0 05 00 00 48 8B F0 48 85 C0 0F 84 ?? ?? ?? ?? 48 89 83 B8 02 00 00");
    return g;
}

}  // namespace mll
