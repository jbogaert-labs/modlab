// ModLab GTA audio probe (read-only): finds the vehicle audio settings table of GTA San Andreas DE in the game's
// memory and writes it to modlab-audio-probe.txt next to this DLL. It changes nothing in the game.
//
// The table (232 entries, one per vehicle model 400-631) holds per model the player and dummy engine bank, bass factor,
// engine pitch, horn, doors and radio. It is found by its content, not by a fixed address: the bass factors of the
// first six models (0.78, 0.70, 0.90, 0.0, 0.78, 0.85) at a regular stride, each followed by an engine pitch of 1.0.
// Called from CLEO/modlab-audio-probe[mem][dll].js. Build: ./build.sh
#include <windows.h>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace {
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

float f32(const unsigned char *p) { float v; memcpy(&v, p, 4); return v; }
bool close_to(float a, float b) { return std::fabs(a - b) < 1e-4f; }

const float BASS[6] = {0.78f, 0.70f, 0.90f, 0.0f, 0.78f, 0.85f};
}

extern "C" __declspec(dllexport) int modlab_audio_probe()
{
    char path[MAX_PATH] = {0};
    HMODULE self = nullptr;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       (LPCSTR)&modlab_audio_probe, &self);
    GetModuleFileNameA(self, path, MAX_PATH);
    char *slash = strrchr(path, '\\');
    strcpy(slash ? slash + 1 : path, "modlab-audio-probe.txt");
    FILE *out = fopen(path, "w");
    if (!out) return -1;

    const unsigned char *base = (const unsigned char *)GetModuleHandleA(nullptr);
    auto dos = (const IMAGE_DOS_HEADER *)base;
    auto nt = (const IMAGE_NT_HEADERS *)(base + dos->e_lfanew);
    size_t size = nt->OptionalHeader.SizeOfImage;
    char exe[MAX_PATH] = {0};
    GetModuleFileNameA(nullptr, exe, MAX_PATH);
    fprintf(out, "ModLab audio probe 1\nexe %s\nimage size %zu\n", exe, size);

    int hits = 0;
    auto sec = IMAGE_FIRST_SECTION(nt);
    for (int s = 0; s < nt->FileHeader.NumberOfSections; ++s, ++sec) {
        const unsigned char *a = base + sec->VirtualAddress;
        size_t n = sec->Misc.VirtualSize;
        if (!readable(a, n)) { fprintf(out, "section %.8s not readable, skipped\n", (const char *)sec->Name); continue; }
        for (size_t i = 0; i + 4 * 64 * 6 < n && hits < 4; i += 4) {
            if (!close_to(f32(a + i), BASS[0]) || !close_to(f32(a + i + 4), 1.0f)) continue;
            for (size_t st = 16; st <= 96; st += 4) {
                bool ok = true;
                for (int k = 1; k < 6 && ok; ++k)
                    ok = close_to(f32(a + i + k * st), BASS[k]) && close_to(f32(a + i + k * st + 4), 1.0f);
                if (!ok) continue;
                ++hits;
                size_t lead = 16 < i ? 16 : i;   // bytes before the bass factor that belong to the entry
                fprintf(out, "HIT section %.8s offset 0x%zx (rva 0x%zx) stride %zu bass_at +%zu\n",
                        (const char *)sec->Name, i, (size_t)(a + i - base), st, lead);
                const unsigned char *t = a + i - lead;
                if (!readable(t, st * 232)) { fprintf(out, "table not readable\n"); break; }
                for (int e = 0; e < 232; ++e) {
                    fprintf(out, "%d", 400 + e);
                    for (size_t b = 0; b < st; ++b) fprintf(out, " %02x", t[e * st + b]);
                    fprintf(out, "\n");
                }
                break;
            }
        }
    }
    fprintf(out, "hits %d\n", hits);
    fclose(out);
    return hits;
}

BOOL WINAPI DllMain(HINSTANCE, DWORD, LPVOID) { return TRUE; }
