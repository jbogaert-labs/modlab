// Rain and lightning of San Andreas DE, read from the running game, and the volume of its own rain and thunder. The places are
// found by the code of the game; when that looks different in another version, nothing is read or changed. Works on any loaded
// image, so it can be tested.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>

namespace sky {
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
        std::memcpy(v, s + 8, 8); std::memcpy(v + 2, s + 36, 4);        // size and place in memory, flags
        if (!(v[2] & 0x40000000)) continue;                             // readable
        out[n++] = {base + v[1], v[0], (v[2] & 0x20000000) != 0, (v[2] & 0x80000000) != 0};
    }
    return n;
}

class Sky {
    const float *rain_ = nullptr;
    const uint32_t *length_ = nullptr, *when_ = nullptr;
    uint32_t waiting_ = 0, strength_ = 0;

public:
    bool find(const uint8_t *base)
    {
        // The first ten bytes are left out: the weather add-on of ModLab puts its own jump there.
        static const int code[] = {0xF6, 0x05, -1, -1, -1, -1, 0x0F, 0x44, 0x0F, 0x29, 0x64, 0x24, 0x50, 0x48, 0x89, 0x58, 0x10, 0x48, 0x89,
                                   0x70, 0x18, 0x48, 0x89, 0x78, 0xF8, 0x4C, 0x89, 0x78, 0xE8};
        constexpr size_t N = sizeof code / sizeof *code, SKIPPED = 10, REACH = 0x500;
        Section s[32];
        int count = sections(base, s, 32), found = 0;
        const uint8_t *f = nullptr, *end = nullptr;
        for (int i = 0; i < count; ++i) {
            if (!s[i].code || s[i].size < REACH) continue;
            const uint8_t *p = s[i].at + SKIPPED, *last = s[i].at + s[i].size - N;
            while (p < last && (p = (const uint8_t *)std::memchr(p, code[0], last - p))) {
                size_t k = 1;
                while (k < N && (code[k] < 0 || p[k] == code[k])) ++k;
                if (k == N) { ++found; f = p - SKIPPED; end = s[i].at + s[i].size; }
                ++p;
            }
        }
        if (found != 1 || (size_t)(end - f) < REACH) return false;
        // Where an instruction of `head` bytes and a relative address points to: 4 bytes in writable data, or null.
        auto target = [&](size_t at, const char *bytes, size_t head) -> const uint8_t * {
            if (std::memcmp(f + at, bytes, head)) return nullptr;
            int32_t rel;
            std::memcpy(&rel, f + at + head, 4);
            const uint8_t *t = f + at + head + 4 + rel;
            for (int i = 0; i < count; ++i) if (s[i].data && t >= s[i].at && t + 4 <= s[i].at + s[i].size) return t;
            return nullptr;
        };
        auto r = target(0x451, "\xF3\x44\x0F\x11\x0D", 5), l = target(0x22C, "\x89\x05", 2), w = target(0x242, "\x89\x0D", 2);
        if (!r || !l || !w) return false;
        rain_ = (const float *)r; length_ = (const uint32_t *)l; when_ = (const uint32_t *)w;
        return true;
    }
    float rain() const
    {
        if (!rain_) return 0;
        float v = *rain_;
        return std::isfinite(v) ? v < 0 ? 0.f : v > 1 ? 1.f : v : 0.f;
    }
    bool flash() const { return when_ && *when_; }          // lightning was seen, its thunder still has to come
    // Once per frame: 0..1 at the moment the game plays its thunder, otherwise -1. The game sets the time of the thunder with the
    // flash and clears it when the thunder sounds; a long flash is a near one.
    float thunder()
    {
        if (!when_) return -1;
        uint32_t now = *when_, was = waiting_;
        waiting_ = now;
        if (now) { strength_ = *length_; return -1; }
        return was ? (strength_ > 20 ? 20 : strength_) / 20.f : -1;
    }
};

// The game keeps the volume of every sound event as one signed byte (dB) in a table that it loads itself. Rain and thunder are
// turned down there while ModLab plays its own, and get their old value back afterwards.
class Quiet {
    static constexpr int THUNDER = 141, RAIN = 143, CITY = 144;
    static constexpr int8_t THUNDER_DB = 4, RAIN_DB = -12, CITY_DB = -19, SILENT = -128;
    int8_t *const *table_ = nullptr;

    static bool turn(int8_t &v, int8_t normal, bool quiet)
    {
        int8_t want = quiet ? SILENT : normal;
        if (v == want) return false;
        v = want;
        return true;
    }

public:
    bool find(const uint8_t *base)
    {
        // The function that plays the thunder; at 0x131 it reads the address of the table.
        static const uint8_t code[] = {0x48, 0x8B, 0xC4, 0x55, 0x41, 0x54, 0x48, 0x8D, 0xA8, 0x68, 0xFF, 0xFF, 0xFF, 0x48, 0x81, 0xEC, 0x88, 0x01, 0, 0};
        constexpr size_t N = sizeof code, RARE = 9, AT = 0x131, REACH = AT + 7;
        Section s[32];
        int count = sections(base, s, 32), found = 0;
        const uint8_t *f = nullptr;
        for (int i = 0; i < count; ++i) {
            if (!s[i].code || s[i].size < REACH) continue;
            const uint8_t *p = s[i].at + RARE, *last = s[i].at + s[i].size - REACH + RARE;
            while (p <= last && (p = (const uint8_t *)std::memchr(p, code[RARE], last - p + 1))) {
                if (!std::memcmp(p - RARE, code, N)) { ++found; f = p - RARE; }
                ++p;
            }
        }
        if (found != 1 || std::memcmp(f + AT, "\x48\x8B\x05", 3)) return false;
        int32_t rel;
        std::memcpy(&rel, f + AT + 3, 4);
        const uint8_t *t = f + REACH + rel;
        for (int i = 0; i < count; ++i) if (s[i].data && t >= s[i].at && t + 8 <= s[i].at + s[i].size && (uintptr_t)t % 8 == 0) table_ = (int8_t *const *)t;
        return table_ != nullptr;
    }
    // True when the table is loaded and holds the values of the game (or the silence from here): only then it is touched.
    bool ready() const
    {
        const int8_t *t = table_ ? *table_ : nullptr;
        return t && t[CITY] == CITY_DB && (t[RAIN] == RAIN_DB || t[RAIN] == SILENT) && (t[THUNDER] == THUNDER_DB || t[THUNDER] == SILENT);
    }
    // Returns true when something changed.
    bool set(bool rain, bool thunder)
    {
        if (!ready()) return false;
        int8_t *t = *table_;
        bool a = turn(t[RAIN], RAIN_DB, rain), b = turn(t[THUNDER], THUNDER_DB, thunder);
        return a || b;
    }
};
}  // namespace sky
