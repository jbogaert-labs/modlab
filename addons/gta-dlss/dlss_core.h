// The render size of DLSS in GTA San Andreas DE, without Windows or ReShade, so that test/core_test.cpp can check it.
//
// The game has the NVIDIA DLSS plugin for Unreal Engine 4.26 built in. At the start that plugin asks DLSS for the best render
// size of every mode and keeps the answers in a table on the heap. In every frame it reads from there which part of the screen
// the engine must render: 0.667 for Quality. The size of the screen stays the same, so 1.0 in that place makes DLSS work on
// the full picture: DLAA. The engine takes any number between 0.01 and 4, makes its buffers and the DLSS feature again when the
// size changes, and derives the sharpness of its textures (mip bias) from the size by itself.
// The smallest and largest size in the table are only read by a function that describes the modes, so they stay as they are.
#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>

namespace mld {

enum Mode { QUALITY, HIGH, DLAA, MODES };
constexpr float FRACTION[MODES] = {0, 0.8f, 1.0f};      // 0 = the number of the game

// Addresses in SanAndreas.exe 1.0.112.48699928, from the start of the image
constexpr uint32_t TABLE = 0x53A6400;                   // TArray: pointer, number of modes
constexpr uint32_t CVAR_ENABLE = 0x53A6300, CVAR_MODE = 0x53A6330, CVAR_AUTO = 0x53A6348;      // pointers to the values
constexpr int TABLE_MODES = 5, MODE_SIZE = 0x2C;
constexpr int QUALITY_ROW = 2 * MODE_SIZE, IS_SUPPORTED = 0x1C, OPTIMAL = 0x20;
constexpr int CVAR_QUALITY = 1;

// The Epic Games Store has another build of that version: these addresses lie a bit further there.
constexpr uint32_t EPIC = 0x48;

// The code that reads those addresses. Its offsets are relative, so equal bytes also prove the addresses.
struct Code { uint32_t at; uint8_t size; uint8_t bytes[20]; };
constexpr Code CODE[] = {
    {0xDD060B, 19, {0x48, 0x8B, 0x05, 0xEE, 0x5D, 0x5D, 0x04, 0xB9, 0x58, 0, 0, 0, 0xF3, 0x0F, 0x10, 0x44, 0x01, 0x20, 0xC3}},   // the size of Quality
    {0xDD05E0, 20, {0x83, 0xFA, 0xFE, 0x74, 0x5C, 0x83, 0xFA, 0xFF, 0x74, 0x47, 0x85, 0xD2, 0x74, 0x30, 0x83, 0xFA, 0x01, 0x74, 0x18, 0x83}},
    {0xDD04BD, 7, {0x48, 0x8B, 0x05, 0x6C, 0x5E, 0x5D, 0x04}},      // the chosen mode
    {0xDD032A, 7, {0x48, 0x8B, 0x1D, 0xCF, 0x5F, 0x5D, 0x04}},      // on or off
    {0xDCF09D, 7, {0x48, 0x8B, 0x1D, 0xA4, 0x72, 0x5D, 0x04}},      // automatic mode
};
constexpr Code CODE_EPIC[] = {
    {0xDD124B, 19, {0x48, 0x8B, 0x05, 0xF6, 0x51, 0x5D, 0x04, 0xB9, 0x58, 0, 0, 0, 0xF3, 0x0F, 0x10, 0x44, 0x01, 0x20, 0xC3}},
    {0xDD1220, 20, {0x83, 0xFA, 0xFE, 0x74, 0x5C, 0x83, 0xFA, 0xFF, 0x74, 0x47, 0x85, 0xD2, 0x74, 0x30, 0x83, 0xFA, 0x01, 0x74, 0x18, 0x83}},
    {0xDD10FD, 7, {0x48, 0x8B, 0x05, 0x74, 0x52, 0x5D, 0x04}},
    {0xDD0F6A, 7, {0x48, 0x8B, 0x1D, 0xD7, 0x53, 0x5D, 0x04}},
    {0xDCFCDD, 7, {0x48, 0x8B, 0x1D, 0xAC, 0x66, 0x5D, 0x04}},
};

// Memory: bool read(address, to, size) and bool write(address, from, size). Both return false for an address that is gone.
template <class Memory> bool code_fits(Memory &m, uint64_t base, const Code (&code)[5] = CODE) {
    for (const Code &c : code) {
        uint8_t b[sizeof c.bytes];
        if (!m.read(base + c.at, b, c.size) || memcmp(b, c.bytes, c.size)) return false;
    }
    return true;
}

// How far the addresses lie from those above in this build, -1 = unknown code.
template <class Memory> int64_t shift_of(Memory &m, uint64_t base) {
    return code_fits(m, base) ? 0 : code_fits(m, base, CODE_EPIC) ? (int64_t)EPIC : -1;
}

enum State { WAITING, OFF, OTHER_MODE, ACTIVE, REFUSED };

struct Size {
    uint64_t base = 0, at = 0;      // base: start of the image plus shift_of; at: the number of Quality, 0 = not seen yet
    float original = 0, ours = 0;
    bool held = false;              // our number is in the table
    State state = WAITING;
    const char *why = "";           // of REFUSED, which is final

    template <class Memory> State step(Memory &m, int mode) {
        if (state == REFUSED) return state;
        uint64_t table = 0, enable = 0, chosen = 0, automatic = 0;
        int32_t modes = 0, on = 0, quality = 0;
        uint8_t supported = 0, by_itself = 0;
        if (!m.read(base + TABLE, &table, 8) || !m.read(base + TABLE + 8, &modes, 4) || !table || modes != TABLE_MODES ||
            !m.read(base + CVAR_ENABLE, &enable, 8) || !m.read(base + CVAR_MODE, &chosen, 8) || !m.read(base + CVAR_AUTO, &automatic, 8) ||
            !enable || !chosen || !automatic || !m.read(enable, &on, 4) || !m.read(chosen, &quality, 4) || !m.read(automatic, &by_itself, 1) ||
            !m.read(table + QUALITY_ROW + IS_SUPPORTED, &supported, 1))
            return gone(m);
        const uint64_t now_at = table + QUALITY_ROW + OPTIMAL;
        if (now_at != at) {                                             // the first time, or the plugin made its table again
            float v;
            if (!m.read(now_at, &v, 4)) return gone(m);
            if (supported != 1) return state = OFF;                     // this graphics card has no Quality
            if (!std::isfinite(v) || v < 0.60f || v > 0.72f) return refuse("the size of Quality is not between 0.60 and 0.72");
            at = now_at;
            original = v;
            held = false;
        }
        if (!on || !supported) { restore(m); return state == REFUSED ? state : state = OFF; }
        if (quality != CVAR_QUALITY || by_itself) { restore(m); return state == REFUSED ? state : state = OTHER_MODE; }
        if (mode <= QUALITY || mode >= MODES) { restore(m); return state == REFUSED ? state : state = ACTIVE; }
        float v;
        if (!m.read(at, &v, 4)) return gone(m);
        if (!same(v, held ? ours : original)) { held = false; return refuse("something else changed the size of Quality"); }
        if (!held || !same(ours, FRACTION[mode])) {
            const float f = FRACTION[mode];
            if (!m.write(at, &f, 4)) return refuse("the size of Quality cannot be written");
            ours = f;
            held = true;
        }
        return state = ACTIVE;
    }

    // Puts the number of the game back, unless somebody else wrote there in the meantime.
    template <class Memory> bool restore(Memory &m) {
        if (!held) return true;
        held = false;
        float v;
        if (!m.read(at, &v, 4) || !same(v, ours)) { refuse("something else changed the size of Quality"); return false; }
        if (!m.write(at, &original, 4)) { refuse("the size of Quality cannot be written"); return false; }
        return true;
    }

    float now() const { return held ? ours : original; }

private:
    static bool same(float a, float b) { return !memcmp(&a, &b, 4); }
    State refuse(const char *reason) { why = reason; return state = REFUSED; }
    template <class Memory> State gone(Memory &m) {
        if (held) restore(m);
        return state == REFUSED ? state : state = WAITING;
    }
};

// The engine rounds every side up to a multiple of 4.
inline int rendered(int side, float fraction) { return ((int)std::ceil(side * fraction - 0.001f) + 3) & ~3; }

}  // namespace mld
