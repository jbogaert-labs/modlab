// The part of the ModLab weather system that needs no game and no Windows: which colours belong to an hour and a
// weather, and which weather comes next. Tested by test/core_test.cpp.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include "atmosphere_table.h"
#include "sky_table.h"

namespace mlw {

enum Class { EXTRASUNNY, SUNNY, SMOG, CLOUDY, RAIN, FOG, SAND, CLASSES, SNOW = CLASSES, NONE = -1 };        // SNOW: the rain of the game, shown as snow
enum Field { ZENITH, HORIZON, AMBIENT, SUN, CLOUD, FIELDS };
enum Region { COUNTRY, LA, SF, VEGAS, DESERT, SA_REGIONS, VICE = SA_REGIONS, LIBERTY, REGIONS };   // San Andreas: the order of the game
enum Title { SAN_ANDREAS, VICE_CITY, GTA3 };

// The weather types of each game. The others (underwater, interiors, special scenes) keep the colours of the game.
inline int class_of(Title title, int type) {
    static const int sa[20] = {EXTRASUNNY, SUNNY, SMOG, SMOG, CLOUDY, SUNNY, EXTRASUNNY, CLOUDY, RAIN, FOG, SUNNY, EXTRASUNNY,
                               CLOUDY, EXTRASUNNY, SUNNY, CLOUDY, RAIN, EXTRASUNNY, SUNNY, SAND};
    static const int older[6] = {SUNNY, CLOUDY, RAIN, FOG, EXTRASUNNY, RAIN};      // 4 and 5 (hurricane): Vice City only
    if (title == SAN_ANDREAS) return type >= 0 && type < 20 ? sa[type] : NONE;
    return type >= 0 && type < (title == VICE_CITY ? 6 : 4) ? older[type] : NONE;
}

// The type to ask for, or -1 when this place does not have such weather. GTA III turns fog into clouds by itself.
inline int type_of(int cls, int region) {
    static const int t[REGIONS][CLASSES] = {
        {13, 14, 14, 15, 16, 9, 15}, {0, 1, 2, 4, 16, 9, 4}, {6, 5, 5, 7, 8, 9, 7}, {11, 10, 10, 12, 16, 9, 12}, {17, 18, 18, 12, 16, 18, 19},
        {4, 0, -1, 1, 2, 3, -1}, {-1, 0, -1, 1, 2, -1, -1}};
    if (region < 0 || region >= REGIONS || cls < 0 || cls >= CLASSES) return -1;
    return t[region][cls];
}

inline float luma(const float *c) { return 0.2126f * c[0] + 0.7152f * c[1] + 0.0722f * c[2]; }
inline float clampf(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }

struct Colour { float rgb[3]; float level; };   // rgb with luminance 1, level relative to 13:00 of the same weather

struct Tuning { float night = 1.0f, contrast = 0.5f; };

// contrast: daylight falls by a factor of 10000 or more after sunset. Eyes and the exposure of the game follow only part
// of that, so the level is (real level)^contrast, and never lower than the night floor.
inline Colour sky_colour(int cls, int field, float hours, const Tuning &t) {
    static const float floor_[FIELDS] = {0.012f, 0.012f, 0.10f, 0.0f, 0.012f};
    hours = std::fmod(std::fmod(hours, 24.0f) + 24.0f, 24.0f);
    const float x = hours * 2;
    const int i = std::min((int)x, 47), j = (i + 1) % 48;
    const float f = x - i;
    const float *a = kSky[cls][i][field], *b = kSky[cls][j][field];
    Colour c;
    for (int k = 0; k < 3; ++k)   // logarithmic, as dusk fades; plain where the sun is gone
        c.rgb[k] = a[k] > 0 && b[k] > 0 ? std::exp(std::log(a[k]) * (1 - f) + std::log(b[k]) * f) : a[k] * (1 - f) + b[k] * f;
    const float l = luma(c.rgb), noon = luma(kSky[cls][26][field]);
    if (l <= 0) { c.rgb[0] = c.rgb[1] = c.rgb[2] = 1; c.level = 0; return c; }
    // Between yellow and blue the real horizon is a little green for some minutes. On a screen that looks like a colour
    // fault, so green never leads.
    c.rgb[1] = std::min(c.rgb[1], std::max(c.rgb[0], c.rgb[2]));
    const float l2 = luma(c.rgb), la = luma(a), lb = luma(b);
    for (float &v : c.rgb) v /= l2;
    float level = std::pow(l / noon, t.contrast);
    if (la <= 0 || lb <= 0) level = std::pow(la / noon, t.contrast) * (1 - f) + std::pow(lb / noon, t.contrast) * f;   // sunrise, sunset
    c.level = std::max(level, floor_[field] * t.night);
    return c;
}

// The brightness stays that of the game, hour by hour: its exposure, its clouds and its lamps are made for it. A level of
// our own made the day dark, the clouds black and the gaps between them white. These are small corrections on it: the sun
// and the sky of the game bleach light ground and white out.
inline float day_of(int cls, int field) {
    if (cls == RAIN) return field == ZENITH || field == HORIZON ? 0.8f : 1;
    if (cls != EXTRASUNNY && cls != SUNNY && cls != SMOG) return 1;
    return field == SUN ? 0.9f : field == ZENITH || field == HORIZON ? 0.85f : 1;
}

inline bool overcast(int cls) { return cls == CLOUDY || cls == RAIN || cls == FOG; }

inline void mix(float *c, const float *to, float part) { for (int k = 0; k < 3; ++k) c[k] += (to[k] - c[k]) * part; }

inline void set_luma(float *c, float to) {
    const float l = luma(c);
    if (l > 0) for (int k = 0; k < 3; ++k) c[k] *= to / l;
}

// Pink dusk under blue turns the whole sky of the game purple, and the clouds with it: green never far below red and blue.
inline void no_purple(float *c) {
    c[1] = std::max(c[1], 0.95f * (c[0] + c[2]) / 2);
    set_luma(c, 1);
}

inline float sun_height(float hours, float lamp);
// 1 while the sun goes under, and a little after; 0 in the morning.
inline float dusk_of(float hours) {
    if (hours < 15) return 0;
    const float h = sun_height(hours, 30), x = h > 4 ? clampf((22 - h) / 18, 0, 1) : clampf((h + 7.5f) / 5, 0, 1);
    return x * x * (3 - 2 * x);
}

// The colour for a place in the game, luminance 1.
inline void place_colour(Title title, int cls, int field, float hours, const Tuning &t, float *out) {
    static const float white[3] = {1, 1, 1}, moon[3] = {0.82f, 1.02f, 1.33f}, cool[3] = {0.94f, 1.01f, 1.08f};
    const Colour c = sky_colour(cls, field, hours, t);
    std::copy_n(c.rgb, 3, out);
    if (field == HORIZON && !overcast(cls) && cls != SAND)      // most of the sky on the screen is low: not too pale
        mix(out, sky_colour(cls, ZENITH, hours, t).rgb, 0.35f);
    if (field == ZENITH || field == HORIZON) {
        // The game draws its clouds in front of the sky, so between them shows the clear sky, not the grey of the deck.
        const float part = cls == CLOUDY ? 0.8f : cls == RAIN ? 0.6f : cls == FOG ? 0.4f : 0;
        mix(out, sky_colour(EXTRASUNNY, field, hours, t).rgb, field == ZENITH ? part : part * 0.5f);
        if (field == HORIZON && overcast(cls)) mix(out, cool, 0.5f);      // no brown haze at sunrise and sunset
    }
    if ((field == ZENITH || field == HORIZON) && !overcast(cls) && cls != SAND) {
        // The game mixes white haze into its sky, so by day the colour goes in stronger than it should come out.
        const float day = clampf(sky_colour(EXTRASUNNY, ZENITH, hours, t).level / 0.2f, 0, 1), more = (field == ZENITH ? 1.0f : 0.4f) * day;
        for (int k = 0; k < 3; ++k) out[k] = std::max(out[k] + (out[k] - 1) * more, 0.05f);
    }
    if (field == ZENITH || field == HORIZON || field == CLOUD) no_purple(out);
    if (field == AMBIENT) mix(out, white, 0.6f);     // half of the light in the shade comes from the ground, not from the sky
    if (field == SUN) {      // the game keeps a lamp on after sunset, in orange: moonlight
        const float up = clampf(sky_colour(EXTRASUNNY, SUN, hours, t).level / 0.2f, 0, 1);
        // This one lamp also lights the clouds. They hang high, where the last sun is gold and not yet the deep orange of the ground.
        out[1] = std::max(out[1], 0.50f * out[0]);
        out[2] = std::max(out[2], 0.24f * out[0]);
        set_luma(out, 1);
        mix(out, moon, 1 - up);
        // It also colours the haze. Through a closed deck no warm light comes, or rain looks like a sandstorm.
        if (overcast(cls)) std::copy_n(cool, 3, out);
    }
    // Miami: warm sun over a turquoise horizon. New York: cooler and more subdued.
    static const float warm[3] = {1.10f, 0.99f, 0.81f}, turquoise[3] = {0.62f, 1.06f, 1.52f};
    if (title == VICE_CITY && !overcast(cls)) {
        const float day = clampf(sky_colour(EXTRASUNNY, ZENITH, hours, t).level / 0.2f, 0, 1);
        if (field == SUN) mix(out, warm, 0.35f * day);
        if (field == HORIZON) mix(out, turquoise, 0.25f * day);
        // The evenings on the postcards: pink low in the sky and on the clouds, violet above.
        static const float pink[FIELDS][3] = {{1.02f, 0.93f, 1.28f}, {1.42f, 0.82f, 0.98f}, {1.16f, 0.93f, 1.06f}, {1.45f, 0.86f, 0.66f}, {1.45f, 0.84f, 0.92f}};
        static const float part[FIELDS] = {0.45f, 0.65f, 0.40f, 0.45f, 0.65f};
        mix(out, pink[field], part[field] * dusk_of(hours));
        set_luma(out, 1);
    }
    if (title == GTA3) {         // grey and chilly, and never quite dry
        static const float grey[3] = {0.95f, 1.00f, 1.07f};
        if (field == SUN) mix(out, white, 0.35f);
        else { mix(out, cool, 0.3f); mix(out, grey, 0.35f); }
        set_luma(out, 1);
    }
}

// Snow: a light, even deck. The ground is white, so more light comes back up than in rain.
inline void snow_colour(int field, float *out) {
    static const float pale[3] = {0.96f, 1.00f, 1.05f};
    mix(out, pale, 0.7f);
    set_luma(out, 1);
}
inline float snow_light(int field) { return field == ZENITH ? 1.7f : field == HORIZON ? 1.6f : field == AMBIENT ? 1.25f : field == SUN ? 0.8f : 1.3f; }

// Mist in the morning: from half past four, thickest around six, gone by nine. Not every day the same: day counts the mornings.
inline float mist_of(float hours) {
    const float in = clampf((hours - 4.5f) / 1.25f, 0, 1), out = clampf((9 - hours) / 2, 0, 1);
    return in * in * (3 - 2 * in) * out * out * (3 - 2 * out);
}
inline float day_chance(uint32_t day, uint32_t salt) {
    uint32_t x = day * 0x9e3779b1u ^ salt * 0x85ebca77u;
    x = (x ^ (x >> 15)) * 0x2c1b3c6du; x = (x ^ (x >> 12)) * 0x297a2d39u; x ^= x >> 15;
    return (x >> 8) / 16777216.0f;
}
inline float misty(int cls) {
    static const float h[CLASSES + 1] = {0.8f, 1, 0.6f, 0.9f, 0, 1, 0, 0};
    return cls < 0 ? 0.0f : h[cls];
}

// The cities of ModLab lie in the sea east of San Andreas: Vice City in the south, Liberty City in the north.
inline Title city_at(float x, float y) { return !(x > 3255) ? SAN_ANDREAS : y < 400 ? VICE_CITY : GTA3; }

// ---- the sky of the engine itself ---------------------------------------------------------------------------------------

// Air with the numbers of the earth, as Unreal's sky atmosphere wants them; the table is made with the same ones.
struct Air { float ground, height, multi, rayleigh, rayleigh_colour[3], rayleigh_fall, mie, mie_absorb, mie_g, mie_fall, ozone, ozone_colour[3]; };
inline Air air_of(float dust) {     // dust: 1 = a clear day, more = milky air with a wide glow around the sun
    return {6360, 60, 1, 0.0331f, {0.175287f, 0.409607f, 1}, 8, 0.003996f * dust, 0.000444f * dust, 0.8f, 1.2f, 0.001881f, {0.345561f, 0.85f, 0.045189f}};
}
inline float dust_of(int cls) {
    static const float d[CLASSES] = {0.8f, 1.2f, 5.0f, 2.5f, 3.5f, 6.0f, 6.0f};
    return cls < 0 ? 1.0f : d[cls];
}

// How bright that sky is low above the horizon, for a sun of strength 1 at this height in degrees.
inline float sky_light(float elevation) {
    const float x = clampf((elevation + 8) / 2, 0, 48.999f);
    const int i = (int)x;
    const float f = x - i;
    return std::exp(std::log(kAtmosphere[i][0]) * (1 - f) + std::log(kAtmosphere[i + 1][0]) * f);
}

// The height of the sun in degrees, on a summer day at the latitude of Los Angeles; tools/sky_table.py has the same sun.
// The game never lets its lamp come below 30 degrees, to keep the shadows short. A sky lit from there has no sunset, so
// the sky gets the real height, and at noon that of the lamp, which is lower then.
inline float sun_height(float hours, float lamp) {
    const float rad = 3.14159265f / 180, lat = 34 * rad, tilt = 23.44f * rad;
    const float up = std::sin(lat) * std::sin(tilt) + std::cos(lat) * std::cos(tilt) * std::cos((hours - 13) * 15 * rad);
    return clampf(std::asin(clampf(up, -1, 1)) / rad, -8, std::max(lamp, 30.0f));
}

// The same height as the game counts it when it fades its lamps: half the strength on the horizon, black at 11.5 degrees below.
inline float lamp_fade_height(float elevation) { return std::sin(elevation * 3.14159265f / 180) + 0.1f; }

// The dome of the game has the stars and the moon, so it stays for the night. Two limits: no flicker around one of them.
inline bool real_sky(bool now, int cls, float hours) {
    if (cls < 0 || cls == SAND) return false;
    const float day = sky_colour(EXTRASUNNY, ZENITH, hours, Tuning()).level;
    return day > (now ? 0.022f : 0.032f);       // late: then the lamp of the sun is nearly out, and little changes at once
}

// The night slider: 1 by day, t.night at night.
inline float night_of(float hours, const Tuning &t) {
    const float day = clampf(sky_colour(EXTRASUNNY, ZENITH, hours, Tuning()).level / 0.2f, 0, 1);
    return t.night + (1 - t.night) * day;
}

// How thick the haze of the game is per weather (1 = as the game has it), and how strong the effects of ReShade are.
inline float haze_of(int cls) {
    static const float h[CLASSES] = {0.30f, 0.40f, 0.80f, 0.45f, 0.45f, 0.80f, 1.00f};
    return cls < 0 ? 1.0f : h[cls];
}
inline float reshade_fog_of(int cls) {
    static const float h[CLASSES] = {0.15f, 0.25f, 0.60f, 0.35f, 0.45f, 0.80f, 0.90f};
    return cls < 0 ? 1.0f : h[cls];
}
inline float stars_of(int cls) {
    static const float h[CLASSES] = {1, 0.9f, 0.5f, 0.1f, 0, 0, 0};
    return cls < 0 ? 1.0f : h[cls];
}

// Clear nights: which weather has no clouds after dark. Rain, fog and a sandstorm keep them.
inline float bare_of(int cls) {
    static const float h[CLASSES] = {1, 1, 1, 1, 0, 0, 0};
    return cls < 0 ? 0.0f : h[cls];
}
inline float bare_stars_of(int cls) {
    static const float h[CLASSES] = {1, 1, 0.8f, 0.9f, 0, 0, 0};
    return cls < 0 ? 1.0f : h[cls];
}

// 0 by day and at sunset (the clouds may still glow), 1 when the sun is 6.5 degrees down.
inline float dark_of(float hours) {
    const float x = clampf((-1.5f - sun_height(hours, 30)) / 5, 0, 1);
    return x * x * (3 - 2 * x);
}

// The sky of the game gets darker until eight, lights up again until nine and loses nearly everything in the minutes around
// eleven. Night falls evenly here: every hour 0.4 of what was left. 19:00 and midnight stay as bright as they were.
inline float dusk_limit(int field, float hours) {
    if ((field != ZENITH && field != HORIZON) || hours < 19) return 1e9f;
    return (field == ZENITH ? 0.055f : 0.35f) * std::exp(-0.92f * (hours - 19));
}

// Brightness as the eye counts it: equal steps are equal parts. dark: below this level all is black.
// One step of dt seconds from v to target, in tau seconds, but never faster than rate (0.06 = twice as bright in 11 seconds).
inline float glide(float v, float target, float dt, float tau, float rate, float dark = 0.02f) {
    const float a = std::log(std::max(v, 0.0f) + dark), b = std::log(std::max(target, 0.0f) + dark), most = rate * dt;
    return std::max(std::exp(a + clampf((b - a) * (1 - std::exp(-dt / tau)), -most, most)) - dark, 0.0f);
}

// Next weather: a walk between neighbours (rain comes from clouds and goes back to clouds), with odds per region and
// time of day. r1 and r2 are random numbers in [0, 1). rain: 1 = normal, 0 = never, 3 = often.
inline int next_class(int now, int region, int hour, float rain, float r1, float r2) {
    static const float keep[CLASSES] = {0.75f, 0.70f, 0.60f, 0.65f, 0.70f, 0.60f, 0.55f};
    const bool morning = hour >= 3 && hour < 9, afternoon = hour >= 11 && hour < 19;
    const bool allowed_now = (now != FOG || hour < 10) && (now != SAND || region == DESERT) && (now != SMOG || region == LA)
                             && (now != RAIN || rain > 0) && type_of(now, region) >= 0;
    if (now >= 0 && allowed_now && r1 < (region == LIBERTY && now == SUNNY ? 0.82f : keep[now])) return now;     // no clear type there to go to
    static const float wet[REGIONS] = {1.2f, 0.5f, 1.3f, 0.35f, 0.25f, 0.8f, 1.2f};
    float w[CLASSES] = {};
    switch (now) {
    case EXTRASUNNY: w[SUNNY] = 1; break;
    case SUNNY: w[EXTRASUNNY] = 0.6f; w[CLOUDY] = 0.7f * (0.6f + wet[region] / 2); break;
    case CLOUDY: w[SUNNY] = 1; w[RAIN] = 0.6f * wet[region] * rain; break;
    case RAIN: w[CLOUDY] = 1; break;
    default: w[SUNNY] = 1; w[CLOUDY] = 0.5f; break;      // from smog, fog, sand or an unknown weather
    }
    if (now != RAIN) {
        if (region == LA && afternoon) w[SMOG] += 0.35f;
        if (morning && (region == SF || region == COUNTRY)) w[FOG] += region == SF ? 0.8f : 0.25f;
        if (region == DESERT && afternoon) w[SAND] += 0.15f;
    }
    if (morning && region == VICE) w[FOG] += 0.05f;
    if (now >= 0) w[now] = 0;
    for (int i = 0; i < CLASSES; ++i) if (type_of(i, region) < 0) w[i] = 0;
    float sum = 0;
    for (float v : w) sum += v;
    float x = r2 * sum;
    for (int i = 0; i < CLASSES; ++i) if (w[i] > 0 && (x -= w[i]) < 0) return i;
    return SUNNY;
}

}  // namespace mlw
