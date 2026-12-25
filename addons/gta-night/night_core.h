// Nights with more glow and with visible beams of light, for the GTA Trilogy - The Definitive
// Edition (Unreal Engine 4.26). The three games share this part of the engine and of the time of day; only the clock is elsewhere.
//
// Beams: the engine can light the fog itself ("volumetric fog"), so that headlights and street lamps draw a beam in the air. The
// game has it switched off in its fog component; everything needed to switch it on is a number of that component.
// Glow: the engine draws its bloom in six sizes. The game only sets the total; the wide ones get more weight here.
// Both only at night: by day the fog keeps the look of the game (or of the ModLab weather).
// No Windows in this file, so test/core_test.cpp can run it on a made-up game.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <string>

namespace mln {

struct Image { const uint8_t *base, *text; size_t size, text_size; };

inline const uint8_t *find_unique(const Image &x, const char *pattern) {
    int p[96], n = 0;
    for (const char *s = pattern; *s && n < 96; s += s[2] ? 3 : 2) p[n++] = *s == '?' ? -1 : (int)strtol(std::string(s, 2).c_str(), nullptr, 16);
    const uint8_t *found = nullptr;
    if (x.text_size < (size_t)n) return nullptr;
    for (const uint8_t *c = x.text, *end = c + x.text_size - n + 1; c < end; ++c) {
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
inline const uint8_t *target(const uint8_t *insn) { int32_t r; memcpy(&r, insn + 3, 4); return insn + 7 + r; }

// A console variable that lives in a variable of the engine: lea rdx, name; lea r8, variable; ... call register.
inline int32_t *find_ref(const Image &x, const char *name) {
    uint16_t wide[64] = {};
    const size_t n = strlen(name);
    if (n > 62) return nullptr;
    for (size_t i = 0; i < n; ++i) wide[i + 1] = (uint8_t)name[i];      // starts with a zero, so not the end of another name
    const size_t len = (n + 2) * 2;
    const uint8_t *str = nullptr;
    for (size_t o = 0; o + len <= x.size && !str; o += 2)
        if (x.base[o + 2] == (uint8_t)name[0] && !memcmp(x.base + o, wide, len)) str = x.base + o + 2;
    if (!str) return nullptr;
    int32_t *found = nullptr;
    for (const uint8_t *c = x.text + 0x30, *end = x.text + x.text_size - 0x40; c < end; ++c) {
        c = (const uint8_t *)memchr(c, 0x48, end - c);
        if (!c) break;
        if (c[1] != 0x8D || c[2] != 0x15 || target(c) != str) continue;
        for (int d = 1; d < 0x30 && !found; ++d)
            for (const uint8_t *k : {c + d, c - d})
                if (!found && k[0] == 0x4C && k[1] == 0x8D && k[2] == 0x05) {
                    const uint8_t *v = target(k);
                    if (v > x.base && v + 4 <= x.base + x.size) found = (int32_t *)v;
                }
        if (found) return found;
    }
    return nullptr;
}

struct Found {
    const uint8_t *update, *mark_dirty, *hours, *minutes;
    int32_t *grid_pixels, *grid_depth;
};

// The clock, read by the code that mixes the colours of the hours, as in the ModLab weather. That code differs per game. In San
// Andreas the first bytes of the function are left out, which the ModLab weather replaces.
inline bool find_clock(const Image &x, Found &r) {
    struct Load { int at; const char *op; };        // a movzx of a byte: 3 bytes and an address, or 4 with a prefix
    static const struct { const char *pattern; Load hours, minutes; } GAMES[] = {
        {"F6 05 ?? ?? ?? ?? 0F 44 0F 29 64 24 50 48 89 58 10 48 89 70 18 48 89 78 F8 4C 89 78 E8", {0x5C9, "\x0F\xB6\x35"}, {0x54, "\x0F\xB6\x05"}},
        {"0F B6 05 ?? ?? ?? ?? F3 0F 10 3D ?? ?? ?? ?? F3 44 0F 10 3D ?? ?? ?? ?? 0F 28 EF 0F B6 3D ?? ?? ?? ?? F3 41 0F 5C EF",
         {0x1B, "\x0F\xB6\x3D"}, {0x2F, "\x0F\xB6\x05"}},
        {"0F B6 35 ?? ?? ?? ?? 44 0F 28 CF 48 8B 3D ?? ?? ?? ?? 44 0F 28 C7 44 0F B6 1D ?? ?? ?? ?? F3 44 0F 10 15",
         {0x16, "\x44\x0F\xB6\x1D"}, {0, "\x0F\xB6\x35"}},
    };
    for (const auto &g : GAMES) {
        const uint8_t *w = find_unique(x, g.pattern);
        if (!w || w + std::max(g.hours.at, g.minutes.at) + 8 > x.text + x.text_size) continue;
        const auto load = [&](const Load &l) -> const uint8_t * {
            const size_t n = strlen(l.op);
            return memcmp(w + l.at, l.op, n) ? nullptr : target(w + l.at + n - 3);
        };
        r.hours = load(g.hours);
        r.minutes = load(g.minutes);
        return r.hours && r.minutes;
    }
    return false;
}

// nullptr = everything found, otherwise what is missing
inline const char *find(const Image &x, Found &r) {
    // The part of the time of day that runs in every frame; the first 16 bytes are left out.
    const uint8_t *u = find_unique(x, "B9 44 28 00 00 00 48 8B F9 0F 29 70 E8 0F 29 78 D8 44 0F 29 40 C8 44 0F 28 C1 44 0F 29 48 B8");
    if (!u) return "time of day";
    r.update = u - 0x10;
    r.mark_dirty = find_unique(x, "40 53 48 83 EC 20 48 8B D9 0F B6 89 88 00 00 00 0F B6 C1 24 03 3C 03 0F 85");
    if (!r.mark_dirty) return "mark dirty";
    if (!find_clock(x, r)) return "clock";
    r.grid_pixels = find_ref(x, "r.VolumetricFog.GridPixelSize");
    r.grid_depth = find_ref(x, "r.VolumetricFog.GridSizeZ");
    if (!r.grid_pixels || !r.grid_depth || r.grid_pixels == r.grid_depth) return "fog grid";
    return nullptr;
}

enum Mode { GAME, GLOW, LITE, BEAMS, MODES };      // from the lightest to the heaviest; the numbers are in modlab-night.ini
inline bool has_beams(int mode) { return mode == LITE || mode == BEAMS; }

// 1 at night, 0 by day, with an hour and a half in between
inline float night_of(float hours) {
    const auto ramp = [](float v) { return v < 0 ? 0.0f : v > 1 ? 1.0f : v; };
    return ramp(std::fmax((hours - 19.5f) / 1.5f, (7 - hours) / 1.5f));
}

// ---- glow ---------------------------------------------------------------------------------------------------------------

constexpr size_t TOD_VOLUMES[2] = {0x5F8, 0x2730};
constexpr size_t TINTS = 0x4A0, TINT_SIZE = 0x10;
struct Flag { size_t at; uint8_t bit; };
constexpr Flag TINT_FLAGS[6] = {{0x266, 0x10}, {0x266, 0x80}, {0x267, 0x01}, {0x267, 0x04}, {0x267, 0x10}, {0x267, 0x40}};
// How much more each size gets, from narrow to as wide as the screen. The last one is a veil over everything, so it gets little.
inline const float WIDER[6] = {0, 0.1f, 0.6f, 1.0f, 0.9f, 0.2f};

inline bool sane_tint(const float *t) {
    for (int i = 0; i < 3; ++i) if (!(t[i] >= 0 && t[i] < 8)) return false;
    return true;
}

struct Glow {
    uint8_t *volume = nullptr;
    float theirs[6][3] = {};
    bool flags[6] = {}, held = false, bad = false;

    void frame(uint8_t *now, float k) {     // k: 0 = of the game
        if (now != volume) { volume = now; held = bad = false; }        // the old one is gone, or keeps what it has until it goes
        if (!volume || bad || (k <= 0 && !held)) return;
        const auto tint = [&](int i) { return (float *)(volume + TINTS + i * TINT_SIZE); };
        if (!held) {
            for (int i = 0; i < 6; ++i) if (!sane_tint(tint(i))) { bad = true; return; }
            for (int i = 0; i < 6; ++i) {
                memcpy(theirs[i], tint(i), sizeof theirs[i]);
                flags[i] = volume[TINT_FLAGS[i].at] & TINT_FLAGS[i].bit;
            }
            held = true;
        }
        for (int i = 0; i < 6; ++i) {
            const float f = k > 0 ? 1 + WIDER[i] * k : 1;
            for (int c = 0; c < 3; ++c) tint(i)[c] = theirs[i][c] * f;
            uint8_t &b = volume[TINT_FLAGS[i].at];
            if (k > 0 || flags[i]) b |= TINT_FLAGS[i].bit; else b &= ~TINT_FLAGS[i].bit;
        }
        if (k <= 0) held = false;
    }
};

// The game can use one volume for both places. Changed twice it would get twice the glow, and not all of it would go back.
inline void glow_frame(Glow (&g)[2], uint8_t *first, uint8_t *second, float k) {
    g[0].frame(first, k);
    g[1].frame(second == first ? nullptr : second, k);
}

// ---- beams --------------------------------------------------------------------------------------------------------------

constexpr size_t TOD_FOG = 0x27B8, FOG_COMPONENT = 0x2A8, FOG_DENSITY = 0x1F8, FOG_ON = 0x268, FOG_FORWARD = 0x26C, FOG_THICKNESS = 0x284, FOG_REACH = 0x288;
constexpr float FORWARD = 0.4f, REACH = 8000;       // light goes on forward more than sideways; up to 80 m from the camera
constexpr float CLEAR_AIR = 0.004f;                 // part of the light that a metre of night air takes away, at strength 1

// The engine gets from density to what a metre of fog takes away with x0.001 per cm and a half: density * 0.05. In clear weather that
// is nearly nothing, so nothing would show. In real fog the fog of the game is enough.
inline float thickness(float density, float strength) {
    const float have = density * 0.05f, want = CLEAR_AIR * strength;
    if (!(have > 0)) return 1;
    return std::fmin(std::fmax(want / have, 1.0f), 40.0f);
}

struct Beams {
    uint8_t *fog = nullptr;
    float forward = 0, reach = 0, thick = 1, ours = 1;
    bool was_on = false, held = false, bad = false;
    bool undone = false;
    unsigned written = 0, undones = 0;      // how often the game put its own thickness back over ours

    static float &at(uint8_t *f, size_t o) { return *(float *)(f + o); }

    // Before the game's own update: it compares with its own numbers, so those have to be there.
    void before(uint8_t *now) {
        if (now != fog) { fog = now; held = bad = false; }
        undone = held && at(fog, FOG_THICKNESS) != ours;
        undones += undone;
        if (held && !undone) at(fog, FOG_THICKNESS) = thick;
    }
    // After it. True: the renderer has to be told.
    bool after(uint8_t *now, bool on, float strength, float night) {
        if (now != fog) { fog = now; held = bad = false; }
        if (!fog || bad || (!on && !held)) return false;
        const float before_us = ours;
        if (!held) {
            forward = at(fog, FOG_FORWARD); reach = at(fog, FOG_REACH); thick = at(fog, FOG_THICKNESS);
            const float d = at(fog, FOG_DENSITY);
            if (!(forward > -1 && forward < 1 && reach >= 0 && reach < 1e6f && thick >= 0 && thick < 1e3f && d >= 0 && d < 100)) { bad = true; return false; }
            was_on = fog[FOG_ON] & 1;
        } else thick = at(fog, FOG_THICKNESS);
        const bool first = !held;
        held = on;
        if (!on) {
            at(fog, FOG_FORWARD) = forward; at(fog, FOG_REACH) = reach;
            if (!was_on) fog[FOG_ON] &= ~1;
            return true;
        }
        const bool gone = !(fog[FOG_ON] & 1);
        fog[FOG_ON] |= 1;
        at(fog, FOG_FORWARD) = FORWARD; at(fog, FOG_REACH) = REACH;
        ours = thick * (1 + (thickness(at(fog, FOG_DENSITY), strength) - 1) * night);
        at(fog, FOG_THICKNESS) = ours;
        ++written;
        return first || gone || std::fabs(ours - before_us) > 0.002f * before_us || undone;
    }
};

// The fineness of the beams: blocks of so many pixels wide, and so many layers deep. The lite mode does an eighth of the work of
// the highest setting of the game.
struct Grid {
    int32_t *at[2] = {}, theirs[2] = {};
    bool held = false;
    void frame(bool lite) {
        constexpr int32_t LITE_GRID[2] = {16, 64};
        if (!at[0] || (!lite && !held)) return;
        for (int i = 0; i < 2; ++i) {
            if (lite && (!held || *at[i] != LITE_GRID[i])) theirs[i] = *at[i];      // the graphics options may write a new one
            // never finer than the game has it
            if (lite) *at[i] = i ? (theirs[i] < LITE_GRID[i] ? theirs[i] : LITE_GRID[i]) : (theirs[i] > LITE_GRID[i] ? theirs[i] : LITE_GRID[i]);
            else *at[i] = theirs[i];
        }
        held = lite;
    }
};

}  // namespace mln
