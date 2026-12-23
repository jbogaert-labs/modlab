// The film look for GTA San Andreas DE: which numbers the post-process settings of the game get at which hour. No Windows and no
// game in here, so the tests and the example pictures use exactly what the add-on uses.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iterator>

namespace mlf {

// The game has a curve from light in the scene to light on the screen (slope, toe = shadows, shoulder = highlights), a colour of
// the light (temp), and gains per part of the picture. exposure multiplies the gain of the game.
struct Look {
    float slope, toe, shoulder, temp, exposure, saturation;
    float shadows[3], highlights[3];
    float vignette;
};
constexpr int LOOK_FLOATS = sizeof(Look) / sizeof(float);

// On average ours are as bright as the game, measured on screenshots.
// What San Andreas itself has (read from its level and confirmed in its code).
inline const Look THEIRS = {0.88f, 0.525f, 0.26f, 8750, 1, 1.15f, {1, 1, 1}, {1, 1, 1}, 0.3f};

inline const Look DAY = {0.95f, 0.530f, 0.33f, 8400, 1.00f, 1.14f, {0.95f, 1.03f, 1.10f}, {1.05f, 1.00f, 0.93f}, 0.32f};
inline const Look GOLD = {0.95f, 0.528f, 0.32f, 9250, 1.12f, 1.19f, {0.93f, 1.01f, 1.12f}, {1.07f, 1.00f, 0.91f}, 0.33f};
inline const Look NIGHT = {0.99f, 0.520f, 0.35f, 7600, 1.18f, 1.07f, {0.86f, 1.00f, 1.18f}, {1.05f, 1.00f, 0.94f}, 0.42f};

struct Key { float hour; const Look *look; };
inline const Key KEYS[] = {{0, &NIGHT}, {4.5f, &NIGHT}, {6.5f, &GOLD}, {9, &DAY}, {17, &DAY}, {19.5f, &GOLD}, {21.5f, &NIGHT}, {24, &NIGHT}};

inline Look mix(const Look &a, const Look &b, float t) {
    Look r;
    const float *x = &a.slope, *y = &b.slope;
    float *z = &r.slope;
    for (int i = 0; i < LOOK_FLOATS; ++i) z[i] = x[i] + (y[i] - x[i]) * t;
    return r;
}

// What the look adds to San Andreas is added to the values the other games have, within sound limits.
inline Look look_for(const Look &own, const Look &wanted) {
    Look r;
    const float *o = &own.slope, *w = &wanted.slope, *t = &THEIRS.slope;
    for (int i = 0; i < LOOK_FLOATS; ++i) (&r.slope)[i] = o[i] + (w[i] - t[i]);
    r.slope = std::clamp(r.slope, 0.6f, 1.2f);
    r.toe = std::clamp(r.toe, 0.3f, 0.7f);
    r.shoulder = std::clamp(r.shoulder, 0.1f, 0.5f);
    r.temp = std::clamp(r.temp, 4000.0f, 14000.0f);
    r.vignette = std::clamp(r.vignette, 0.0f, 0.6f);
    return r;
}

// strength 0 = the game, 1 = ours, up to 1.5. night: also by night; without it the night keeps the values of the game.
inline Look look_at(float hour, float strength, bool night) {
    hour = std::fmod(std::fmod(hour, 24.0f) + 24.0f, 24.0f);
    const auto look = [&](size_t i) { return KEYS[i].look == &NIGHT && !night ? THEIRS : *KEYS[i].look; };
    Look r = look(0);
    for (size_t i = 1; i < std::size(KEYS); ++i)
        if (hour <= KEYS[i].hour) {
            const float t = (hour - KEYS[i - 1].hour) / (KEYS[i].hour - KEYS[i - 1].hour);
            r = mix(look(i - 1), look(i), t * t * (3 - 2 * t));
            break;
        }
    return mix(THEIRS, r, strength);
}

// Soft distance: radius in pixels of a picture 1920 wide, reached far away; half of it at half_km.
struct Blur { float radius, half_km; };
inline const Blur BLUR = {1.5f, 0.6f};
inline float blur_at(float metres, const Blur &b) { return b.radius * (1 - std::exp2(-metres / 1000 / b.half_km)); }

// The settings lie in the game as FPostProcessSettings (Unreal 4.26). One float there, with the bit that says it counts. The game
// writes none of these itself after loading; a value that is not ours is therefore a new one of the game, and the one to go back to.
struct Slot {
    uint16_t at;                // in the settings
    uint8_t flag_at, flag;      // the byte and bit of bOverride_...; 0 = always on in the game
    float theirs = 0, ours = 0;
    bool theirs_on = false, held = false;

    template <class Mem> void hold(Mem &m, uint8_t *s, float v) {
        float now;
        uint8_t f = 0;
        if (!m.peek(s + at, now) || !m.peek(s + flag_at, f)) return;
        if (!held || now != ours) theirs = now;
        if (!held) theirs_on = f & flag;
        if (now != v) m.poke(s + at, v);
        if ((f & flag) != flag) m.poke(s + flag_at, (uint8_t)(f | flag));
        ours = v;
        held = true;
    }
    template <class Mem> void release(Mem &m, uint8_t *s) {
        float now;
        uint8_t f;
        if (!held) return;
        held = false;
        if (!m.peek(s + at, now) || !m.peek(s + flag_at, f)) return;
        if (now == ours) m.poke(s + at, theirs);
        if (flag && !theirs_on) m.poke(s + flag_at, (uint8_t)(f & ~flag));
    }
};

// Same order as Look. exposure is the fourth number of ColorGain and saturation that of ColorSaturation: the game rewrites the
// other three of each in every frame (its brightness and contrast options), and leaves these alone.
inline Slot g_look[LOOK_FLOATS] = {{0x184, 4, 0x80}, {0x188, 5, 1}, {0x18C, 5, 2}, {0x24, 0, 1}, {0x6C, 0, 0x20}, {0x3C, 0, 4},
                                   {0xB0, 1, 4}, {0xB4, 1, 4}, {0xB8, 1, 4}, {0x150, 2, 0x10}, {0x154, 2, 0x10}, {0x158, 2, 0x10},
                                   {0x400, 0xC, 4}};
constexpr int EXPOSURE = 4;
inline Slot g_blur[2] = {{0x48C, 0x17, 1}, {0x488, 0x17, 2}};     // radius, km

template <class Mem> void hold_look(Mem &m, uint8_t *s, const Look &l) {
    const float *v = &l.slope;
    for (int i = 0; i < LOOK_FLOATS; ++i) {
        float want = v[i];
        if (i == EXPOSURE) {                                       // times what the game has
            float now;
            if (!m.peek(s + g_look[i].at, now)) continue;
            want *= g_look[i].held && now == g_look[i].ours ? g_look[i].theirs : now;
        }
        g_look[i].hold(m, s, want);
    }
}
// The three numbers of a colour share one bit, so all of them go back in the reverse order.
template <class Mem> void release_look(Mem &m, uint8_t *s) { for (int i = 0; i < LOOK_FLOATS; ++i) g_look[LOOK_FLOATS - 1 - i].release(m, s); }

}  // namespace mlf
