// Finds the post-process volume of San Andreas and the clock in the loaded game, by the code that uses them.
#pragma once
#include <cstdlib>
#include <string>
#include "../gta-light/cvars.h"

namespace mlf {

struct Found { uint8_t *const *volume; const uint8_t *type, *sa_type, *hours, *minutes; };

inline const uint8_t *find_unique(const mll::Image &x, const char *pattern) {
    int p[64], n = 0;
    for (const char *s = pattern; *s && n < 64; s += s[2] ? 3 : 2) p[n++] = *s == '?' ? -1 : (int)strtol(std::string(s, 2).c_str(), nullptr, 16);
    const uint8_t *found = nullptr;
    for (const uint8_t *c = x.text, *end = c + x.text_size - n; c < end; ++c) {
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

// What is missing, or null. The update of the volume is checked too: it shows that the settings lie where film.h expects them.
inline const char *find_game(const mll::Image &x, Found &f) {
    const auto target = [](const uint8_t *insn) { int32_t r; memcpy(&r, insn + 3, 4); return insn + 7 + r; };
    // start of play: cmp byte [rcx+804h], 0; mov [volume], rcx; jne; movups xmm0, [rcx+2B0h] (gamma)
    const uint8_t *begin = find_unique(x, "80 B9 04 08 00 00 00 48 89 0D ?? ?? ?? ?? 75 ?? 0F 10 81 B0 02 00 00");
    // constructor: lea rax, [type]; mov dword [rbx+860h], 8.0; mov [rbx], rax
    const uint8_t *make = find_unique(x, "48 8D 05 ?? ?? ?? ?? C7 83 60 08 00 00 00 00 00 41 48 89 03");
    // constructor of the kind that San Andreas places in its world: the same, plus a field: lea rax, [type]; mov qword [rbx+8A8h], 0; mov [rbx], rax
    const uint8_t *make_sa = find_unique(x, "48 8D 05 ?? ?? ?? ?? 48 C7 83 A8 08 00 00 00 00 00 00 48 89 03");
    if (!begin || !make || !make_sa) return "camera volume";
    // update: gamma.w and the first three of gain at once; the opening from [r14+860h] to the settings
    if (!find_unique(x, "41 0F 11 86 BC 02 00 00") || !find_unique(x, "F3 41 0F 59 86 60 08 00 00") || !find_unique(x, "F3 45 0F 11 86 68 05 00 00")) return "camera settings";
    const uint8_t *weather = find_unique(x, "F6 05 ?? ?? ?? ?? 0F 44 0F 29 64 24 50 48 89 58 10 48 89 70 18 48 89 78 F8 4C 89 78 E8");
    if (!weather) return "clock";
    weather -= 10;          // its first bytes are replaced by the ModLab weather
    const uint8_t *m = weather + 0x5E, *h = weather + 0x5D3;
    if (memcmp(m, "\x0F\xB6\x05", 3) || memcmp(h, "\x0F\xB6\x35", 3)) return "clock";
    f = {(uint8_t *const *)target(begin + 7), target(make), target(make_sa), target(h), target(m)};
    return nullptr;
}

}  // namespace mlf
