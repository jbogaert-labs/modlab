// ModLab shelter for GTA San Andreas DE: no rain under bridges, in tunnels and under roofs.
//
// Loaded by CLEO/modlab-gta-shelter[mem][dll].js, which looks up from the camera and tells every frame what is covered:
//   modlab_shelter_hello(version)            1 = works, 0 = skipped once, < 0 = this game is different, nothing changes
//   modlab_shelter_busy()                    1 while it rains or the roads are wet
//   modlab_shelter_set(roof, outside, start, dry, deep)   0/1: roof above the camera; rain in view outside; cm ahead where that
//                                            starts (0 = as in the open); 0..1000: how dry the road is; 0/1: deep inside
//   modlab_shelter_cover()                   for the rain sound: 0 open, 1 under a roof, 2 deep inside
// When the script stops, the game has its own rain back after 0.3 s. No file of the game is changed. Log: modlab-gta-shelter.log
#include <windows.h>
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <string>
#include "shelter_core.h"

namespace {
constexpr int VERSION = 2;
shelter::Game g;
shelter::Road g_road;
std::atomic<int> g_roof{0}, g_outside{1}, g_start{0}, g_deep{0};
std::atomic<uint64_t> g_seen{0};
bool g_ready = false;

std::wstring beside(const wchar_t *name)
{
    wchar_t path[MAX_PATH * 2] = {0};
    HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCWSTR)&beside, &self);
    std::wstring p(path, GetModuleFileNameW(self, path, MAX_PATH * 2));
    return p.substr(0, p.find_last_of(L'\\') + 1) + name;
}

void note(const char *what, const char *more = "")
{
    static bool first = true;
    FILE *f = _wfopen(beside(L"modlab-gta-shelter.log").c_str(), first ? L"w" : L"a");
    first = false;
    if (!f) return;
    fprintf(f, "%s%s\n", what, more);
    fclose(f);
}

bool fresh() { return GetTickCount64() - g_seen < 300; }

// Moves the depth settings of the rain towards what they should be, in about 0.2 s. Runs where the game sets the others itself.
void depth(uint8_t *material, bool covered)
{
    static shelter::Colour now = shelter::OPEN;
    static bool touched = false;
    static uint64_t last = 0;
    const uint64_t t = GetTickCount64();
    if (!covered && !touched) return;
    const shelter::Colour to = covered ? g_start > 0 ? shelter::behind((float)g_start) : g_outside ? shelter::OPEN : now : shelter::OPEN;
    const float k = 1 - std::exp(-(float)std::min<uint64_t>(t - last, 100) / 70);
    bool there = true;
    for (int i = 0; i < 4; ++i) {
        now.v[i] += (to.v[i] - now.v[i]) * k;
        if (std::fabs(now.v[i] - to.v[i]) > to.v[i] * .01f) there = false;
    }
    if (there) now = to;
    last = t;
    if (const void *name = shelter::depth_name(material)) {
        alignas(16) uint8_t copy[16];
        std::memcpy(copy, name, 16);
        g.set_vector(material, copy, &now);
        static bool told = false;
        if (!told) { told = true; note("rain moved to where the roof ends"); }
    }
    // Two or more materials can be in use while the weather changes: keep writing the open values for a while.
    static uint64_t open_since = 0;
    if (covered) { touched = true; open_since = 0; }
    else if (there) { if (!open_since) open_since = t; else if (t - open_since > 60000) touched = false; }
}

extern "C" void modlab_shelter_ask(void *self, float *a, float *b, float *c, uint8_t *material, const uint8_t *from)
{
    g.ask(self, a, b, c);
    const bool covered = fresh() && g_roof;
    if (from == g.from[0] || from == g.from[1]) depth(material, covered);
    if (!covered) return;
    *a = 0;
    if (!g_outside) *b = *c = 0;
    else if (g_start > 0) { *b = shelter::FULL[0]; *c = shelter::FULL[1]; }         // also where the game has a dry zone ahead: the start already leaves that out
}

// Passes on the material that both callers keep in rbx, and which caller it was.
extern "C" void modlab_shelter_entry();
asm(R"(
    .text
    .globl modlab_shelter_entry
    .def modlab_shelter_entry; .scl 2; .type 32; .endef
    .seh_proc modlab_shelter_entry
modlab_shelter_entry:
    subq $0x38, %rsp
    .seh_stackalloc 0x38
    .seh_endprologue
    movq %rbx, 0x20(%rsp)
    movq 0x38(%rsp), %rax
    movq %rax, 0x28(%rsp)
    call modlab_shelter_ask
    addq $0x38, %rsp
    ret
    .seh_endproc
)");

bool install()
{
    DWORD old;
    if (!VirtualProtect(g.slot, 8, PAGE_READWRITE, &old)) return false;
    InterlockedExchangePointer((void **)g.slot, (void *)&modlab_shelter_entry);
    VirtualProtect(g.slot, 8, old, &old);
    return true;
}

// Left behind when the game ends within ten seconds of the first rain with this DLL: then the next start goes without it.
std::wstring busy_file() { return beside(L"modlab-gta-shelter.busy"); }
uint64_t g_calm = 0;
}  // namespace

extern "C" {
__declspec(dllexport) long long modlab_shelter_hello(int version)
{
    if (version != VERSION) { note("script and DLL do not belong together"); return -1; }
    if (g_ready) return 1;
    if (DeleteFileW(busy_file().c_str())) { note("the game ended right after this started last time: skipped once"); return 0; }
    if (const char *missing = g.find((const uint8_t *)GetModuleHandleW(nullptr))) { note("nothing changes, not found: ", missing); return -2; }
    HMODULE self;           // the game calls this DLL from now on: never unload it
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN, (LPCWSTR)&modlab_shelter_entry, &self);
    if (!install()) { note("nothing changes, the class table cannot be written"); return -3; }
    g_ready = true;
    note("ModLab shelter: ready");
    return 1;
}

__declspec(dllexport) long long modlab_shelter_busy() { return g_ready && (*g.rain > 0 || *g.wet > 0 || g_road.last >= 0); }

__declspec(dllexport) long long modlab_shelter_set(int roof, int outside, int start, int dry, int deep)
{
    if (!g_ready) return -1;
    const uint64_t now = GetTickCount64();
    static bool started = false;
    if (!started && *g.rain > 0) {
        started = true; g_calm = now + 10000;
        if (FILE *f = _wfopen(busy_file().c_str(), L"w")) fclose(f);
        note("first rain");
    }
    if (g_calm && now > g_calm) { g_calm = 0; DeleteFileW(busy_file().c_str()); note("working"); }
    g_roof = roof != 0; g_outside = outside != 0; g_start = std::clamp(start, 0, 20000); g_deep = deep != 0;
    g_seen = now;
    g_road.frame(*g.wet, std::clamp(dry, 0, 1000) / 1000.f);
    return 0;
}

__declspec(dllexport) long long modlab_shelter_cover() { return !g_ready || !fresh() || !g_roof ? 0 : g_deep ? 2 : 1; }
}
