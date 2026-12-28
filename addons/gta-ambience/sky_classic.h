// Rain and lightning of GTA III and Vice City DE. These games play their weather differently from San Andreas (sky.h): the thunder
// waits in a variable until its time has come, and the volume of the rain is calculated in the code. So the thunder is taken over
// from that variable, and the calculation is replaced by zero while ModLab plays its own rain. The places are found by the code of
// the game; when that looks different, nothing is read or changed.
#pragma once
#include <vector>
#include "sky.h"

namespace sky {
class Classic {
public:
    using Poke = bool (*)(uint8_t *at, const uint8_t *bytes, size_t n);     // writes into the code of the game

private:
    static constexpr uint32_t DRY = 8;          // flag of a zone without rain, such as a tunnel
    static constexpr int32_t MALL = 13;         // place in Vice City that counts as outside for the sound
    struct Thunder { uint32_t when; float strength; };
    struct Spot { uint8_t *at = nullptr; uint8_t old[5] = {}, quiet[5] = {}; size_t n = 0; };

    Section s_[32];
    int count_ = 0;
    const float *rain_ = nullptr;
    volatile uint32_t *when_ = nullptr;
    const uint32_t *time_ = nullptr, *length_ = nullptr, *camera_ = nullptr, *player_ = nullptr;
    const int32_t *area_ = nullptr;
    Spot rain_spot_, car_spot_;
    std::vector<Thunder> coming_;
    uint32_t waiting_ = 0, strength_ = 0;
    bool silent_ = false;

    // The only place with this code ("F3 0F ?? 05", ?? is any byte), or null.
    const uint8_t *place(const char *text) const
    {
        int code[64], n = 0;
        for (const char *p = text; *p && n < 64; p += p[2] ? 3 : 2) {
            auto hex = [](char c) { return c <= '9' ? c - '0' : c - 'A' + 10; };
            code[n++] = *p == '?' ? -1 : hex(p[0]) * 16 + hex(p[1]);
        }
        const uint8_t *found = nullptr;
        for (int i = 0; i < count_; ++i) {
            if (!s_[i].code || s_[i].size < (size_t)n) continue;
            const uint8_t *p = s_[i].at, *end = p + s_[i].size - n + 1;
            while (p < end && (p = (const uint8_t *)std::memchr(p, code[0], end - p))) {
                int k = 1;
                while (k < n && (code[k] < 0 || p[k] == code[k])) ++k;
                if (k == n) {
                    if (found) return nullptr;
                    found = p;
                }
                ++p;
            }
        }
        return found;
    }
    // What the relative address at `at` points to, for an instruction that ends at `next`: 4 bytes in writable data, or null.
    template <class T> T *target(const uint8_t *f, int at, int next) const
    {
        if (!f) return nullptr;
        int32_t rel;
        std::memcpy(&rel, f + at, 4);
        const uint8_t *t = f + next + rel;
        for (int i = 0; i < count_; ++i)
            if (s_[i].data && t >= s_[i].at && t + 4 <= s_[i].at + s_[i].size && (uintptr_t)t % 4 == 0) return (T *)t;
        return nullptr;
    }
    static Spot spot(const uint8_t *at, std::vector<uint8_t> quiet)
    {
        Spot s;
        if (!at) return s;
        s.at = (uint8_t *)at; s.n = quiet.size();
        std::memcpy(s.old, at, s.n); std::memcpy(s.quiet, quiet.data(), s.n);
        return s;
    }
    static bool write(const Spot &s, bool quiet, Poke poke)
    {
        const uint8_t *from = quiet ? s.old : s.quiet, *to = quiet ? s.quiet : s.old;
        return s.at && !std::memcmp(s.at, from, s.n) && poke(s.at, to, s.n);        // another mod changed it: left alone
    }

public:
    bool find(const uint8_t *base)
    {
        count_ = sections(base, s_, 32);
        const uint8_t *thunder = place("8B 05 ?? ?? ?? ?? 85 C0 74 ?? 39 05 ?? ?? ?? ?? 76 ?? 8B 05 ?? ?? ?? ??");
        auto when = target<uint32_t>(thunder, 2, 6), time = target<uint32_t>(thunder, 12, 16), length = target<uint32_t>(thunder, 20, 24);
        auto rain = target<const float>(place("F3 0F 10 0D ?? ?? ?? ?? F3 0F 11 87 A4 26 00 00"), 4, 8);
        if (!when || !time || !length || !rain) return false;
        when_ = when; time_ = time; length_ = length; rain_ = rain;
        // From here on everything is optional.
        const uint8_t *dry = place("F6 05 ?? ?? ?? ?? 08 74 0D F6 05 ?? ?? ?? ?? 08 0F 85 ?? ?? ?? ?? 48 8B 05 ?? ?? ?? ?? C7 05");
        camera_ = target<const uint32_t>(dry, 2, 7); player_ = target<const uint32_t>(dry, 11, 16);
        area_ = target<const int32_t>(place("80 3D ?? ?? ?? ?? 00 0F 85 ?? ?? ?? ?? 8B 05 ?? ?? ?? ?? 85 C0 74 09 83 F8 0D"), 15, 19);
        // Volume = whole number of (rain x 25): the conversion to a whole number becomes "zero".
        const uint8_t *v = place("F3 0F 59 ?? ?? ?? ?? ?? 89 0D ?? ?? ?? ?? 48 8B ?? C7 05 ?? ?? ?? ?? 04 00 00 00 66 C7 05 ?? ?? ?? ?? 00 01 F3 0F 2C ??");
        if (v && (v[0x27] & 0xF8) == 0xC0) rain_spot_ = spot(v + 0x24, {0x31, 0xC0, 0x66, 0x90});
        const uint8_t *c = place("F3 0F 10 15 ?? ?? ?? ?? F3 41 0F 59 C4 F3 44 0F 2C C8 41 0F B6 D1");
        if (c) c += 0xD;
        else if ((c = place("F3 0F 10 15 ?? ?? ?? ?? F3 44 0F 2C C9 41 0F B6 D1 E8 ?? ?? ?? ?? 88 05"))) c += 8;
        car_spot_ = spot(c, {0x45, 0x31, 0xC9, 0x66, 0x90});
        return true;
    }
    bool found() const { return rain_ != nullptr; }
    bool can_silence_rain() const { return rain_spot_.at != nullptr; }
    // 0..1, and 0 where both the camera and the player are in a zone without rain.
    float rain() const
    {
        if (!rain_ || (camera_ && player_ && (*camera_ & DRY) && (*player_ & DRY))) return 0;
        float v = *rain_;
        return std::isfinite(v) ? v < 0 ? 0.f : v > 1 ? 1.f : v : 0.f;
    }
    bool indoors() const { return area_ && *area_ != 0 && *area_ != MALL; }

    // Once per frame from the script: 0..1 when it thunders, otherwise -1. With `take` the game does not play its own thunder:
    // it is taken out of the waiting variable, which the scripts always see before the game does.
    float thunder(bool take)
    {
        if (!when_) return -1;
        uint32_t now = *when_, time = *time_, was = waiting_;
        auto strength = [](uint32_t v) { return (v > 20 ? 20 : v) / 20.f; };
        if (take && now) {
            if (coming_.size() < 8) coming_.push_back({now, strength(*length_)});
            *when_ = 0;
            waiting_ = 0;
        } else {
            waiting_ = now;
            if (now) strength_ = *length_;
            else if (was) return strength(strength_);           // the game played it
        }
        for (size_t i = 0; i < coming_.size(); ++i) {
            Thunder t = coming_[i];
            bool lost = t.when > time && t.when - time > 10000;         // another saved game was loaded
            if (time <= t.when && !lost) continue;
            coming_.erase(coming_.begin() + i);
            return lost ? -1 : t.strength;
        }
        return -1;
    }
    // The game's own rain, also that on vehicles. Returns true when something changed.
    bool silence(bool quiet, Poke poke)
    {
        if (quiet == silent_ || !rain_spot_.at) return false;
        bool done = write(rain_spot_, quiet, poke);
        write(car_spot_, quiet, poke);
        silent_ = quiet;
        return done;
    }
};
}  // namespace sky
