// Finds the wet layer of San Andreas DE in the loaded game, and decides which numbers it gets. No Windows in here, so it can be
// tested anywhere (test/core_test.cpp).
//
// The game has one big decal over the whole map (BP_WetRoads). While it rains, a function that runs once per frame of the game
// shows it and sends the wetness of the roads (0 to 1) to its material as "Amount". How wet that looks is up to the other
// numbers of the material, which the game never touches: those are the ones that the add-on changes.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

namespace mlr {

struct Image { const uint8_t *base, *text; size_t size, text_size; };
struct Found { const uint8_t *update = nullptr, *set_scalar = nullptr; const float *wetness = nullptr; };

inline const uint8_t *target(const uint8_t *insn, int opcode, int length) { int32_t r; memcpy(&r, insn + opcode, 4); return insn + length + r; }

// The function of the game, only if there is exactly one and everything that is used of it looks as expected.
inline const char *find(const Image &x, Found &f) {
    static const int16_t P[] = {0x40, 0x53, 0x48, 0x83, 0xEC, 0x30, 0xF3, 0x0F, 0x10, 0x05, -1, -1, -1, -1, 0x48, 0x8B, 0xD9, 0x0F, 0x2E, 0x81, 0x18, 0x28, 0x00, 0x00};
    constexpr size_t N = sizeof P / sizeof *P, WHOLE = 0x157;
    if (x.text_size < WHOLE) return "wet roads";
    for (const uint8_t *c = x.text, *end = c + x.text_size - WHOLE; c <= end; ++c) {
        c = (const uint8_t *)memchr(c, P[0], end - c + 1);
        if (!c) break;
        size_t k = 1;
        while (k < N && (P[k] < 0 || c[k] == P[k])) ++k;
        if (k < N) continue;
        if (f.update) { f.update = nullptr; return "wet roads (twice)"; }
        f.update = c;
    }
    const uint8_t *u = f.update;
    if (!u) return "wet roads";
    const auto is = [&](size_t at, const char *bytes, size_t n) { return !memcmp(u + at, bytes, n); };
    if (!is(0xD4, "\x48\x8B\x83\xC0\x27\x00\x00", 7) || !is(0xDE, "\x48\x8B\x88\x20\x02\x00\x00", 7) ||     // the actor and its decal
        !is(0xFB, "\xFF\x90\x38\x05\x00\x00", 6) || !is(0x13A, "\xC6\x44\x24\x28\x02\xC7\x44\x24\x2C\xFF\xFF\xFF\xFF\xE8", 14)) return "layout";
    f.wetness = (const float *)target(u + 6, 4, 8);
    f.set_scalar = target(u + 0x147, 1, 5);
    const auto within = [&](const void *p) { return (const uint8_t *)p >= x.base && (const uint8_t *)p + 4 <= x.base + x.size; };
    return within(f.wetness) && f.set_scalar >= x.text && f.set_scalar < x.text + x.text_size ? nullptr : "addresses";
}

// AGTATimeOfDay, the decal actor, its component and the materials
constexpr size_t TOD_ACTOR = 0x27C0, ACTOR_DECAL = 0x220, DECAL_MATERIAL = 0x1F8, MATERIAL_PARENT = 0xD0, MATERIAL_NUMBERS = 0xE0;

struct Number { uint8_t info[16]; float value; uint8_t id[16]; };       // info: name, kind, index
struct Numbers { uint64_t at; int32_t count, room; };
static_assert(sizeof(Number) == 36 && sizeof(Numbers) == 16, "as the engine has them");

// The material of the game has eleven numbers, always in this order. Three that say where the layer lies tell it from another one.
constexpr int COUNT = 11;
enum { DEPTH_SCALE = 1, METALLIC = 2, MIN_OPACITY = 3, NOISE_FILTER = 4, NOISE_SCALE = 5, ROUGHNESS = 7, SPECULAR = 8, Z_BIAS = 9 };
inline bool known(const Number (&n)[COUNT]) {
    const auto close = [&](int i, float v) { return std::fabs(n[i].value - v) <= std::fabs(v) * 0.001f; };
    return close(DEPTH_SCALE, 0.00008f) && close(NOISE_SCALE, 0.0005f) && close(Z_BIAS, 6);
}

enum Mode { GAME, WET, MIRROR, MODES };
constexpr int CHANGES = 4;
constexpr int INDEX[CHANGES] = {ROUGHNESS, METALLIC, SPECULAR, MIN_OPACITY};
// A dull film of water scatters a reflection, a smooth one mirrors. Wet asphalt is smooth in the puddles and dark around them.
constexpr float LOOK[MODES][CHANGES] = {{}, {0.07f, 0.75f, 0.50f, 0.70f}, {0.02f, 0.90f, 0.50f, 0.90f}};

// What the material must hold: the look of the mode, more or less far from that of the game (strength 1 = as in LOOK).
inline float wanted(int mode, float strength, int change, float theirs) {
    if (mode <= GAME || mode >= MODES || !(strength > 0)) return theirs;
    return std::clamp(theirs + (LOOK[mode][change] - theirs) * std::min(strength, 1.5f), 0.01f, 1.0f);
}

}  // namespace mlr
