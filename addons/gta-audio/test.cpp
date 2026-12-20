// Logic test for audio_table.h on Linux: a fake table in a buffer, find it, apply slots, refuse wrong originals.
#include <cassert>
#include <cstdio>
#include <vector>
#include "audio_table.h"
using namespace audio_table;

int main()
{
    const size_t st = 40, lead = 1000;
    std::vector<unsigned char> buf(lead + st * ENTRIES + 100000, 0);
    const float bass[6] = {0.78f, 0.70f, 0.90f, 0.0f, 0.78f, 0.85f};
    for (int e = 0; e < ENTRIES; ++e) {
        unsigned char *p = buf.data() + lead + e * st;
        int16_t bp = 87, bd = 86;
        std::memcpy(p + BANK_P_AT, &bp, 2); std::memcpy(p + BANK_D_AT, &bd, 2);
        float b = e < 6 ? bass[e] : 0.5f, one = 1.0f;
        std::memcpy(p + BASS_AT, &b, 4); std::memcpy(p + BASS_AT + 4, &one, 4);
    }
    auto f = find(buf.data(), buf.size());
    assert(f.size() == 1 && f[0].table == buf.data() + lead && f[0].stride == st);
    auto slots = parse("# test\n445 60 59 87 86\n405 61 60 1 2\nbad line\n999 1 1 1 1\n");
    assert(slots.size() == 2);
    int writes = 0;
    auto w = [&](unsigned char *p, int16_t v) { std::memcpy(p, &v, 2); ++writes; };
    assert(apply(f[0], slots[0], w) == Result::Applied && writes == 2);
    assert(i16(buf.data() + lead + 45 * st + BANK_P_AT) == 60 && i16(buf.data() + lead + 45 * st + BANK_D_AT) == 59);
    assert(apply(f[0], slots[0], w) == Result::Already && writes == 2);
    assert(apply(f[0], slots[1], w) == Result::Mismatch && writes == 2);
    assert(i16(buf.data() + lead + 5 * st + BANK_P_AT) == 87);
    std::vector<unsigned char> empty(200000, 0);
    assert(find(empty.data(), empty.size()).empty());
    std::puts("OK   gta-audio: table found, slot applied, wrong originals refused");
    return 0;
}
