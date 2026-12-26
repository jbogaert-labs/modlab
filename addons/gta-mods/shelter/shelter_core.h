// Finds the function with which San Andreas DE decides how much rain is drawn near, further and far away, plus the rain and the
// wetness of the roads. No Windows in here, so it can be tested on any loaded image (test/).
//
// The game asks one virtual function for three numbers, 0 to 1: at the camera, 10 m ahead and 30 m ahead. It answers with zones
// that were placed by hand, which most bridges do not have. The place of that function in its class table is swapped for ours,
// which asks the original first and only ever lowers the answer. If anything looks different, nothing is found and nothing changes.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>

namespace shelter {
struct Section { const uint8_t *at; size_t size; bool code, data; };

inline int sections(const uint8_t *base, Section *out, int most)
{
    uint32_t pe, v[4];
    uint16_t count, opt;
    std::memcpy(&pe, base + 0x3c, 4);
    std::memcpy(&count, base + pe + 6, 2); std::memcpy(&opt, base + pe + 20, 2);
    const uint8_t *s = base + pe + 24 + opt;
    int n = 0;
    for (int i = 0; i < count && n < most; ++i, s += 40) {
        std::memcpy(v, s + 8, 8); std::memcpy(v + 2, s + 36, 4);
        if (!(v[2] & 0x40000000)) continue;
        out[n++] = {base + v[1], v[0], (v[2] & 0x20000000) != 0, (v[2] & 0x80000000) != 0};
    }
    return n;
}

using Ask = void (*)(void *self, float *near_, float *mid, float *far_);
constexpr size_t SLOT = 0x380;          // place of the function in the class table

// The rain on the screen is one material with three layers. Each layer grows with the distance of what is behind it: the second from
// 3 m, the third from 18 m (DepthParams: start, growth per cm, twice; read from its compiled shader). Under a roof these starts move
// to where the roof ends, so it keeps raining out there. The first layer has no start and is off under a roof, so the others grow
// faster there, and are drawn stronger (FULL), to make up for it. Offsets are those of a material instance of the game: parent, and its list of vector settings.
struct Colour { alignas(16) float v[4]; };
using SetVector = void (*)(void *material, const void *name, const Colour *value);
constexpr size_t PARENT = 0xD0, VECTORS = 0xF0, VECTOR_SIZE = 0x30;
inline const Colour OPEN = {{300, .0008f, 1800, .0002f}};
constexpr float FULL[2] = {1.6f, 1.4f};       // second and third layer, seen from under a roof
inline Colour behind(float start_cm) { return {{start_cm, .005f, start_cm, .0025f}}; }

// The name of that setting, from the list of the material that this instance was made from; null when it is another material.
inline const void *depth_name(const uint8_t *instance)
{
    const uint8_t *parent, *list;
    int32_t n;
    if (!instance) return nullptr;
    std::memcpy(&parent, instance + PARENT, 8);
    if (!parent) return nullptr;
    std::memcpy(&list, parent + VECTORS, 8); std::memcpy(&n, parent + VECTORS + 8, 4);
    if (!list || n < 1 || n > 64) return nullptr;
    for (int i = 0; i < n; ++i, list += VECTOR_SIZE) if (!std::memcmp(list + 0x10, OPEN.v, 16)) return list;
    return nullptr;
}

struct Game {
    SetVector set_vector = nullptr;
    const uint8_t *from[2] = {};        // where the two callers go on; both keep the material in rbx
    Ask *slot = nullptr;                // in the class table
    Ask ask = nullptr;                  // the function of the game
    const float *rain = nullptr;
    float *wet = nullptr;

    // Null when all is found, otherwise what is missing.
    const char *find(const uint8_t *base)
    {
        Section s[32];
        const int count = sections(base, s, 32);
        // The only place in the code that holds these bytes (-1: any byte); null when there is none or more than one.
        auto only = [&](const int16_t *p, size_t n, size_t rare, size_t reach) -> const uint8_t * {
            const uint8_t *hit = nullptr;
            for (int i = 0; i < count; ++i) {
                if (!s[i].code || s[i].size < reach + rare) continue;
                const uint8_t *c = s[i].at + rare, *last = s[i].at + s[i].size - reach + rare;
                while (c <= last && (c = (const uint8_t *)std::memchr(c, p[rare], last - c + 1))) {
                    const uint8_t *f = c - rare;
                    size_t k = 0;
                    while (k < n && (p[k] < 0 || f[k] == p[k])) ++k;
                    if (k == n) { if (hit) return nullptr; hit = f; }
                    ++c;
                }
            }
            return hit;
        };
        auto target = [&](const uint8_t *at, const char *bytes, size_t head) -> const uint8_t * {
            if (std::memcmp(at, bytes, head)) return nullptr;
            int32_t rel;
            std::memcpy(&rel, at + head, 4);
            const uint8_t *t = at + head + 4 + rel;
            for (int i = 0; i < count; ++i) if (s[i].data && t >= s[i].at && t + 4 <= s[i].at + s[i].size) return t;
            return nullptr;
        };
        static const int16_t VIS[] = {0x48, 0x89, 0x5C, 0x24, 8, 0x48, 0x89, 0x74, 0x24, 0x10, 0x48, 0x89, 0x7C, 0x24, 0x18, 0xF3, 0x0F, 0x10, 5, -1, -1, -1, -1,
                                      0x0F, 0x57, 0xC9, 0xC7, 2, 0, 0, 0x80, 0x3F, 0x33, 0xFF, 0x0F, 0x2F, 0xC1, 0x41, 0xC7, 0, 0, 0, 0x80, 0x3F};
        // Where the answer is used: "does this weather have rain culling", and the call through the class table 0x32 further on.
        static const int16_t USE2[] = {0x41, 0x80, 0xBF, 0x28, 1, 0, 0, 0, 0x0F, 0x28, 0xF7, 0x0F, 0x84, -1, -1, -1, -1, 0x41, 0x0F, 0x2E, 0xFB};
        static const int16_t VECTOR[] = {0x48, 0x89, 0x5C, 0x24, 0x10, 0x48, 0x89, 0x6C, 0x24, 0x18, 0x48, 0x89, 0x74, 0x24, 0x20, 0x57, 0x41, 0x56, 0x41, 0x57, 0x48, 0x83, 0xEC, 0x20,
                                         0x44, 0x8B, 0x0A, 0x48, 0x8D, 0xB9, 0xF0, 0, 0, 0, 0x48, 0x63, 0x77, 8, 0x45, 0x33, 0xFF, 0x44, 0x8B};
        static const int16_t USE[] = {0x80, 0xBE, 0x28, 1, 0, 0, 0, 0x0F, 0x84, -1, -1, -1, -1, 0x41, 0x0F, 0x2E, 0xF3};
        // The weather function; its first ten bytes are left out, because the weather add-on of ModLab puts a jump there.
        static const int16_t WEATHER[] = {0xF6, 5, -1, -1, -1, -1, 0x0F, 0x44, 0x0F, 0x29, 0x64, 0x24, 0x50, 0x48, 0x89, 0x58, 0x10, 0x48, 0x89,
                                          0x70, 0x18, 0x48, 0x89, 0x78, 0xF8, 0x4C, 0x89, 0x78, 0xE8};
        const uint8_t *vis = only(VIS, sizeof VIS / 2, 26, 0x342), *use = only(USE, sizeof USE / 2, 2, 0x40), *w = only(WEATHER, sizeof WEATHER / 2, 0, 0x500);
        if (!vis) return "rain per distance";
        if (!use || std::memcmp(use + 0x32, "\xFF\x90\x80\x03\x00\x00", 6)) return "use of the rain per distance";
        const uint8_t *use2 = only(USE2, sizeof USE2 / 2, 3, 0x40), *vec = only(VECTOR, sizeof VECTOR / 2, 30, 0xf0);
        if (!use2 || std::memcmp(use2 + 0x31, "\xFF\x90\x80\x03\x00\x00", 6)) return "second use of the rain per distance";
        if (!vec) return "settings of a material";
        if (!w) return "weather";
        w -= 10;
        const uint8_t *r = target(w + 0x451, "\xF3\x44\x0F\x11\x0D", 5), *t = target(w + 0x3D6, "\xF3\x44\x0F\x11\x15", 5);
        if (!r || !t || t != target(w + 0x384, "\xF3\x44\x0F\x10\x15", 5)) return "rain and wetness";
        const uint8_t *in_table = nullptr;
        auto is_code = [&](const uint8_t *at) {
            const uint8_t *p;
            std::memcpy(&p, at, sizeof p);
            for (int i = 0; i < count; ++i) if (s[i].code && p >= s[i].at && p < s[i].at + s[i].size) return true;
            return false;
        };
        for (int i = 0; i < count; ++i) {
            if (s[i].code || s[i].data) continue;                   // class tables are read-only data
            for (const uint8_t *p = s[i].at, *end = p + s[i].size / 8 * 8; p < end; p += 8) {
                if (std::memcmp(p, &vis, 8)) continue;
                if (in_table || p < s[i].at + SLOT || p + 0x30 > end) return "class table (twice)";
                in_table = p;
            }
        }
        if (!in_table || !is_code(in_table - SLOT) || !is_code(in_table - 0x80) || !is_code(in_table + 0x28)) return "class table";
        set_vector = (SetVector)vec; from[0] = use + 0x38; from[1] = use2 + 0x37; slot = (Ask *)in_table; ask = (Ask)vis; rain = (const float *)r; wet = (float *)t;
        return nullptr;
    }
};

inline float unit(float v) { return v >= 0 ? v <= 1 ? v : 1.f : 0.f; }       // also for what is not a number

// Roads that dry up under a long roof. The game moves its wetness a little every frame, starting from what is there; `truth` is
// what it would have been without us, so the road is at once as wet as it should be when the roof ends.
struct Road {
    float truth = 0, last = -1;
    void frame(float &wet, float dry)
    {
        const float now = unit(wet), step = now - last;
        truth = last < 0 || std::fabs(step) > .05f ? now : unit(truth + step);
        dry = unit(dry);
        if (dry > 0 || last >= 0) wet = truth * (1 - dry);
        last = dry > 0 ? wet : -1;
    }
};
}  // namespace shelter
