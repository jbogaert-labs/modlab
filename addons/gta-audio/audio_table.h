// Vehicle audio settings table of GTA San Andreas DE: finding it by its content and changing the engine bank of a
// model. Plain C++ without Windows, so test.sh can check the logic on Linux.
//
// Layout found in the game (ModLab probe, 20 Dec 2026): 232 entries of 40 bytes, one per vehicle model 400-631, in
// .rdata. Per entry: sound type (+0), player engine bank (int16, +2), dummy engine bank (int16, +4), bass setting
// (+6), bass factor (float, +8), engine pitch (float, +12), ... The table is found by the bass factors of the first six
// models (0.78, 0.70, 0.90, 0.0, 0.78, 0.85) at a regular stride, each followed by an engine pitch of 1.0.
#pragma once
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace audio_table {

constexpr int FIRST_MODEL = 400;
constexpr int ENTRIES = 232;
constexpr size_t BASS_AT = 8;     // bass factor in the entry
constexpr size_t BANK_P_AT = 2;   // player engine bank
constexpr size_t BANK_D_AT = 4;   // dummy engine bank

inline float f32(const unsigned char *p) { float v; std::memcpy(&v, p, 4); return v; }
inline bool close_to(float a, float b) { return std::fabs(a - b) < 1e-4f; }
inline int16_t i16(const unsigned char *p) { int16_t v; std::memcpy(&v, p, 2); return v; }

struct Found { const unsigned char *table = nullptr; size_t stride = 0; };

// Searches [a, a+n) for the table. Returns all matches (normally exactly one).
inline std::vector<Found> find(const unsigned char *a, size_t n)
{
    static const float BASS[6] = {0.78f, 0.70f, 0.90f, 0.0f, 0.78f, 0.85f};
    std::vector<Found> out;
    for (size_t i = BASS_AT; i + 96 * ENTRIES < n; i += 4) {
        if (!close_to(f32(a + i), BASS[0]) || !close_to(f32(a + i + 4), 1.0f)) continue;
        for (size_t st = 16; st <= 96; st += 4) {
            bool ok = true;
            for (int k = 1; k < 6 && ok; ++k)
                ok = close_to(f32(a + i + k * st), BASS[k]) && close_to(f32(a + i + k * st + 4), 1.0f);
            if (ok) { out.push_back({a + i - BASS_AT, st}); break; }
        }
    }
    return out;
}

struct Slot { int model = 0, bank_p = 0, bank_d = 0, orig_p = 0, orig_d = 0; };

// Lines "model bank_p bank_d orig_p orig_d"; '#' starts a comment. Wrong lines are skipped.
inline std::vector<Slot> parse(const std::string &text)
{
    std::vector<Slot> out;
    size_t pos = 0;
    while (pos < text.size()) {
        size_t e = text.find('\n', pos);
        std::string line = text.substr(pos, e == std::string::npos ? std::string::npos : e - pos);
        pos = e == std::string::npos ? text.size() : e + 1;
        if (line.empty() || line[0] == '#') continue;
        Slot s;
        if (std::sscanf(line.c_str(), "%d %d %d %d %d", &s.model, &s.bank_p, &s.bank_d, &s.orig_p, &s.orig_d) != 5) continue;
        if (s.model < FIRST_MODEL || s.model >= FIRST_MODEL + ENTRIES) continue;
        if (s.bank_p < 0 || s.bank_p > 32767 || s.bank_d < 0 || s.bank_d > 32767) continue;
        out.push_back(s);
    }
    return out;
}

enum class Result { Applied, Already, Mismatch };

// Where the two banks of a model are. write(ptr, value) does the actual (protected) write.
template <class Write>
Result apply(const Found &t, const Slot &s, Write write)
{
    unsigned char *e = const_cast<unsigned char *>(t.table) + (size_t)(s.model - FIRST_MODEL) * t.stride;
    int p = i16(e + BANK_P_AT), d = i16(e + BANK_D_AT);
    if (p == s.bank_p && d == s.bank_d) return Result::Already;
    if (p != s.orig_p || d != s.orig_d) return Result::Mismatch;   // not the table we expect: change nothing
    write(e + BANK_P_AT, (int16_t)s.bank_p);
    write(e + BANK_D_AT, (int16_t)s.bank_d);
    return Result::Applied;
}

}  // namespace audio_table
