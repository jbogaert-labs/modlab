// A wheel that only exists in shared memory: the test turns it, the made-up dinput8.dll shows it to the program and writes down the force.
#pragma once
#include <windows.h>
struct Fake {
    volatile LONG here, vendor, axis[8], button[8];         // axes 0 to 65535, all of them present up to `axes`
    volatile LONG level, effects, playing, updates, exclusive, sent, opened;     // what the program did
    volatile LONG rude;                                     // an effect taken away while it was playing
    volatile LONG started;                                  // when the last push began, in ms: each lasts a tenth of a second
    volatile LONG driver, pads, plugs, stick, gas, brake, keys, reports, taken;      // ViGEmBus: there or not, controllers now and ever, and what it was told; taken: numbers of others
    volatile LONG refuse;                                   // no force any more
};
inline Fake *fake()
{
    static Fake *f = (Fake *)MapViewOfFile(CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, sizeof(Fake), L"ModLabFakeWheel"), FILE_MAP_ALL_ACCESS, 0, 0, sizeof(Fake));
    return f;
}
inline LONG motor() { return fake()->playing && (DWORD)(GetTickCount() - (DWORD)fake()->started) <= 100 ? fake()->level : 0; }       // what the rim feels now
