// ModLab GTA audio: own engine sound per car for GTA San Andreas DE, without changing the game's files.
//
// The game links every vehicle model to a player and a dummy engine bank in a table in memory (audio_table.h). This
// DLL is loaded by the CLEO Redux script CLEO/modlab-gta-audio[mem][dll].js when the game starts and:
//   modlab_audio_apply()  reads modlab-gta-audio.txt next to the DLL (written by ModLab: model, new banks, original
//                         banks) and points those models at their own bank. A model is only changed when its banks
//                         still are the expected originals; otherwise nothing is written. Log: modlab-gta-audio.log.
//   modlab_audio_probe()  read-only: writes the whole table to modlab-audio-probe.txt (for new game versions).
// The table is in read-only memory: each write unprotects 2 bytes with VirtualProtect and restores the protection.
// Removing the script (or the DLL) restores the original sounds on the next start.
// Build: ./build.sh   Test (Linux, logic only): ./test.sh
#include <windows.h>
#include <cstdio>
#include <cstring>
#include <string>

#include "audio_table.h"

namespace {
std::string beside(const char *name)
{
    char path[MAX_PATH] = {0};
    HMODULE self = nullptr;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       (LPCSTR)&beside, &self);
    GetModuleFileNameA(self, path, MAX_PATH);
    char *slash = strrchr(path, '\\');
    strcpy(slash ? slash + 1 : path, name);
    return path;
}

bool readable(const unsigned char *p, size_t n)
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

std::vector<audio_table::Found> find_in_image(FILE *log)
{
    std::vector<audio_table::Found> all;
    const unsigned char *base = (const unsigned char *)GetModuleHandleA(nullptr);
    auto nt = (const IMAGE_NT_HEADERS *)(base + ((const IMAGE_DOS_HEADER *)base)->e_lfanew);
    auto sec = IMAGE_FIRST_SECTION(nt);
    for (int s = 0; s < nt->FileHeader.NumberOfSections; ++s, ++sec) {
        const unsigned char *a = base + sec->VirtualAddress;
        size_t n = sec->Misc.VirtualSize;
        if (!readable(a, n)) continue;
        for (auto &f : audio_table::find(a, n)) {
            if (log) fprintf(log, "table in %.8s at rva 0x%zx, stride %zu\n", (const char *)sec->Name,
                             (size_t)(f.table - base), f.stride);
            all.push_back(f);
        }
    }
    return all;
}

bool write16(unsigned char *p, int16_t v)
{
    DWORD old = 0;
    if (!VirtualProtect(p, 2, PAGE_READWRITE, &old)) return false;
    std::memcpy(p, &v, 2);
    DWORD tmp = 0;
    VirtualProtect(p, 2, old, &tmp);
    return true;
}
}  // namespace

extern "C" __declspec(dllexport) int modlab_audio_apply()
{
    FILE *log = fopen(beside("modlab-gta-audio.log").c_str(), "w");
    std::string text;
    if (FILE *cfg = fopen(beside("modlab-gta-audio.txt").c_str(), "rb")) {
        char buf[4096];
        size_t n;
        while ((n = fread(buf, 1, sizeof buf, cfg)) > 0) text.append(buf, n);
        fclose(cfg);
    }
    auto slots = audio_table::parse(text);
    if (log) fprintf(log, "ModLab GTA audio 1\n%zu car(s) in modlab-gta-audio.txt\n", slots.size());
    if (slots.empty()) { if (log) fclose(log); return 0; }
    auto found = find_in_image(log);
    if (found.size() != 1) {
        if (log) { fprintf(log, "expected exactly one table, found %zu: nothing changed\n", found.size()); fclose(log); }
        return -1;
    }
    int applied = 0;
    bool failed = false;
    for (auto &s : slots) {
        auto r = audio_table::apply(found[0], s, [&](unsigned char *p, int16_t v) { failed |= !write16(p, v); });
        if (r == audio_table::Result::Applied && !failed) ++applied;
        if (log) fprintf(log, "model %d -> banks %d/%d: %s\n", s.model, s.bank_p, s.bank_d,
                         failed ? "write failed" : r == audio_table::Result::Applied ? "applied"
                         : r == audio_table::Result::Already ? "already set" : "skipped (unexpected original banks)");
    }
    if (log) fclose(log);
    return failed ? -2 : applied;
}

extern "C" __declspec(dllexport) int modlab_audio_probe()
{
    FILE *out = fopen(beside("modlab-audio-probe.txt").c_str(), "w");
    if (!out) return -1;
    auto found = find_in_image(out);
    for (auto &f : found) {
        if (!readable(f.table, f.stride * audio_table::ENTRIES)) continue;
        for (int e = 0; e < audio_table::ENTRIES; ++e) {
            fprintf(out, "%d", audio_table::FIRST_MODEL + e);
            for (size_t b = 0; b < f.stride; ++b) fprintf(out, " %02x", f.table[e * f.stride + b]);
            fprintf(out, "\n");
        }
    }
    fprintf(out, "hits %zu\n", found.size());
    fclose(out);
    return (int)found.size();
}

BOOL WINAPI DllMain(HINSTANCE, DWORD, LPVOID) { return TRUE; }
