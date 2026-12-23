// The vehicle audio table in the running game: finding it in the image of the exe and writing to it. The logic
// without Windows is in ../gta-audio/audio_table.h.
#pragma once
#include <windows.h>
#include <cstdio>
#include "../gta-audio/audio_table.h"
#include "old_table.h"

namespace audio_image {
inline bool readable(const unsigned char *p, size_t n)
{
    MEMORY_BASIC_INFORMATION mi;
    const unsigned char *end = p + n;
    while (p < end) {
        if (!VirtualQuery(p, &mi, sizeof mi) || mi.State != MEM_COMMIT || (mi.Protect & (PAGE_NOACCESS | PAGE_GUARD)))
            return false;
        p = (const unsigned char *)mi.BaseAddress + mi.RegionSize;
    }
    return true;
}

// Runs find(start, size) on every readable part of the exe and collects what it returns.
template <class Find>
auto search(Find find) -> decltype(find((const unsigned char *)nullptr, (size_t)0))
{
    decltype(find((const unsigned char *)nullptr, (size_t)0)) all;
    const unsigned char *base = (const unsigned char *)GetModuleHandleA(nullptr);
    auto nt = (const IMAGE_NT_HEADERS *)(base + ((const IMAGE_DOS_HEADER *)base)->e_lfanew);
    auto sec = IMAGE_FIRST_SECTION(nt);
    for (int s = 0; s < nt->FileHeader.NumberOfSections; ++s, ++sec) {
        const unsigned char *a = base + sec->VirtualAddress;
        size_t n = sec->Misc.VirtualSize;
        if (!readable(a, n)) continue;
        for (auto &f : find(a, n)) all.push_back(f);
    }
    return all;
}

inline bool write16(unsigned char *p, int16_t v)
{
    DWORD old = 0;
    if (!VirtualProtect(p, 2, PAGE_READWRITE, &old)) return false;
    std::memcpy(p, &v, 2);
    DWORD tmp = 0;
    VirtualProtect(p, 2, old, &tmp);
    return true;
}

}  // namespace audio_image
