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
    for (size_t i = 0; i < n; ++i) wide[i] = (uint8_t)name[i];
    const size_t len = (n + 1) * 2;
    const uint8_t *str = nullptr;
    // First with a zero in front, so not the end of another name. Text of one byte per letter that ends in front of it looks like a letter
    // too (the build of the Epic Games Store), so after that any place where names start: a multiple of 8.
    for (const bool strict : {true, false})
        for (size_t o = strict ? 2 : 0; o + len <= x.size && !str; o += strict ? 2 : 8)
            if (x.base[o] == (uint8_t)name[0] && !memcmp(x.base + o, wide, len) && (!strict || (!x.base[o - 1] && !x.base[o - 2]))) str = x.base + o;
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

}  // namespace mll
