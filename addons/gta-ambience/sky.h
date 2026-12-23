// Rain and lightning of San Andreas DE, read from the running game. The place is found by the code of CWeather::Update; when
// that code looks different in another version of the game, nothing is read. Works on any loaded image, so it can be tested.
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
}  // namespace sky
