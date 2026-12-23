// Finds console variables of Unreal Engine 4.26 in the loaded game by name, and holds them at a value for as long as wanted.
// The method (follow the registration call of the variable) comes from SkyGfxDE (MIT, third_party/SkyGfxDE-LICENSE.txt).
#pragma once
#include <atomic>
#include <cstdint>
#include <cstring>

namespace mll {

struct Image { const uint8_t *base, *text; size_t size, text_size; };

// Registration of a TAutoConsoleVariable: lea rdx, name; call [rax+10h or 18h]; ...; call [rdx+58h (int) or 60h (float)];
// lea rcx, ..; mov [holder], rax. holder points at two values: [0] of the game thread, [1] of the render thread.
inline int32_t **find_cvar(const Image &x, const char *name, bool is_float) {
    uint16_t wide[64] = {};
    size_t n = strlen(name);
    if (n > 62) return nullptr;
    for (size_t i = 0; i < n; ++i) wide[i + 1] = (uint8_t)name[i];     // starts with a zero, so not the end of another name
    const size_t len = (n + 2) * 2;
    const uint8_t *str = nullptr;
    for (size_t o = 0; o + len <= x.size && !str; o += 2)
        if (x.base[o + 2] == (uint8_t)name[0] && !memcmp(x.base + o, wide, len)) str = x.base + o + 2;
    if (!str) return nullptr;
    const auto target = [](const uint8_t *insn) { int32_t r; memcpy(&r, insn + 3, 4); return insn + 7 + r; };
    const uint8_t as_type[] = {0xFF, 0x52, (uint8_t)(is_float ? 0x60 : 0x58), 0x48, 0x8D, 0x0D};
    for (const uint8_t *c = x.text, *end = c + x.text_size - 0x60; c < end; ++c) {
        c = (const uint8_t *)memchr(c, 0x48, end - c);
        if (!c) break;
        if (c[1] != 0x8D || c[2] != 0x15 || target(c) != str) continue;
        for (const uint8_t *k = c + 7; k < c + 0x40; ++k)
            if (!memcmp(k, as_type, sizeof as_type) && k[10] == 0x48 && k[11] == 0x89 && k[12] == 0x05) return (int32_t **)target(k + 10);
    }
    return nullptr;
}

// A variable registered by reference: lea r8, variable; mov [rsp+20h], 0; lea rdx, name; call [rax+38h]. One plain value.
inline int32_t *find_ref(const Image &x, const char *name) {
    uint16_t wide[64] = {};
    const size_t n = strlen(name);
    if (n > 62) return nullptr;
    for (size_t i = 0; i < n; ++i) wide[i + 1] = (uint8_t)name[i];
    const size_t len = (n + 2) * 2;
    const uint8_t *str = nullptr;
    for (size_t o = 0; o + len <= x.size && !str; o += 2)
        if (x.base[o + 2] == (uint8_t)name[0] && !memcmp(x.base + o, wide, len)) str = x.base + o + 2;
    if (!str) return nullptr;
    const auto target = [](const uint8_t *insn) { int32_t r; memcpy(&r, insn + 3, 4); return insn + 7 + r; };
    for (const uint8_t *c = x.text + 15, *end = x.text + x.text_size - 0x40; c < end; ++c) {
        c = (const uint8_t *)memchr(c, 0x48, end - c);
        if (!c) break;
        if (c[1] != 0x8D || c[2] != 0x15 || target(c) != str) continue;
        if (c[-15] == 0x4C && c[-14] == 0x8D && c[-13] == 0x05) return (int32_t *)target(c - 15);
    }
    return nullptr;
}

// One variable: hold() while the look is on, release() gives the game its own value back. When the game changes the value itself
// (the graphics options), that becomes the value to go back to.
struct CVar {
    const char *name;
    bool is_float;
    int32_t **holder;
    int32_t theirs[2], ours;
    bool held;
    int32_t *value() const { return holder ? *holder : nullptr; }
    void hold(int32_t v) {
        int32_t *p = value();
        if (!p) return;
        for (int i = 0; i < 2; ++i) {
            const int32_t now = __atomic_load_n(p + i, __ATOMIC_RELAXED);
            if (!held || now != ours) theirs[i] = now;
        }
        for (int i = 0; i < 2; ++i) __atomic_store_n(p + i, v, __ATOMIC_RELAXED);
        ours = v;
        held = true;
    }
    void release() {
        int32_t *p = value();
        if (!p || !held) return;
        for (int i = 0; i < 2; ++i)
            if (__atomic_load_n(p + i, __ATOMIC_RELAXED) == ours) __atomic_store_n(p + i, theirs[i], __ATOMIC_RELAXED);
        held = false;
    }
};

inline int32_t bits(float f) { int32_t i; memcpy(&i, &f, 4); return i; }

enum { SSGI, SSGI_QUALITY, SSGI_HALF, SSR_QUALITY, SSR_ROUGH, CSM_SIZE, CVARS };
inline CVar g_cvars[CVARS] = {{"r.SSGI.Enable", false}, {"r.SSGI.Quality", false}, {"r.SSGI.HalfRes", false},
                              {"r.SSR.Quality", false}, {"r.SSR.MaxRoughness", true}, {"r.Shadow.MaxCSMResolution", false}};

enum Mode { GAME, LIGHT, FULL, MODES };
constexpr int32_t KEEP = INT32_MIN;     // this mode leaves the variable alone
inline const int32_t VALUES[MODES][CVARS] = {{KEEP, KEEP, KEEP, KEEP, KEEP, KEEP},
                                             {1, 2, 1, KEEP, KEEP, KEEP},
                                             {1, 4, 0, 4, bits(0.8f), 4096}};

inline void apply(int mode) {
    for (int i = 0; i < CVARS; ++i) {
        const int32_t v = VALUES[mode][i];
        if (v == KEEP) g_cvars[i].release();
        else g_cvars[i].hold(v);
    }
}

// Street lamps (cm): how far away a lamp still lights the street, and how far away it still casts shadows. The game reads them
// for every lamp that it streams in. A larger value of the game itself stays.
struct Lamps { const char *name; int32_t want[MODES]; int32_t *at; int32_t theirs, ours; bool held; };
inline Lamps g_lamps[2] = {{"gta.streetlightdistance", {KEEP, 12000, 15000}}, {"gta.streetlight.shadowdistance", {KEEP, 2500, 5000}}};
inline void apply_lamps(int mode) {
    for (Lamps &l : g_lamps) {
        if (!l.at) continue;
        const int32_t now = __atomic_load_n(l.at, __ATOMIC_RELAXED);
        if (!l.held || now != l.ours) l.theirs = now;
        const int32_t v = l.want[mode] == KEEP || l.want[mode] < l.theirs ? l.theirs : l.want[mode];
        if (now != v) __atomic_store_n(l.at, v, __ATOMIC_RELAXED);
        l.ours = v;
        l.held = true;
    }
}

// The strength of the sun and of the sky light. The sky light fills shadows evenly from all sides, which hides the light that
// SSGI bounces around: less of it gives deeper shadows with colour in them, and costs nothing.
struct Contrast { float sun, sky; };
inline const Contrast CONTRAST[MODES] = {{1, 1}, {1.25f, 0.55f}, {1.35f, 0.40f}};

// 0 at night, 1 by day. At night the "sun" is the moon, and the shadows are dark already.
inline float day_of(float hours) {
    const auto ramp = [](float x) { return x < 0 ? 0.0f : x > 1 ? 1.0f : x; };
    return ramp((hours - 5.5f) / 2) * ramp((21 - hours) / 2);
}
inline Contrast contrast_of(int mode, float strength, float hours) {
    const float day = day_of(hours);
    const Contrast c = CONTRAST[mode];
    return {1 + (c.sun - 1) * strength * day, 1 + (c.sky - 1) * strength * (0.3f + 0.7f * day)};
}

// A value of the game that is multiplied. When the game writes a new one, that is the new value to multiply.
struct Scaled {
    float theirs = 0, ours = 0;
    bool held = false;
    float next(float now, float k) {
        if (!held || now != ours) theirs = now;
        held = true;
        return ours = theirs * k;
    }
};

}  // namespace mll
