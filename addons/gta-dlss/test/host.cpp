// Runs the built add-on under Wine:  host.exe <addon> <SanAndreas.exe>. Acts as ReShade, and as the game: it maps the real
// SanAndreas.exe without starting it and makes the table and settings of the DLSS plugin in it.
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade_events.hpp>
#include <reshade_overlay.hpp>
#include <cstdarg>
#include <cstdio>
#include <map>
#include <string>

#include "../dlss_core.h"

static imgui_function_table_19250 g_table;
static std::map<int, void *> g_events;
static void (*g_draw)(void *);
static HMODULE g_game;
static bool g_f3;
static std::string g_text, g_click;

extern "C" {
__declspec(dllexport) bool ReShadeRegisterAddon(void *, uint32_t) { return true; }
__declspec(dllexport) void ReShadeUnregisterAddon(void *) {}
__declspec(dllexport) const void *ReShadeGetImGuiFunctionTable(uint32_t v) { return v == 19250 ? &g_table : nullptr; }
__declspec(dllexport) void ReShadeRegisterEvent(int e, void *f) { g_events[e] = f; }
__declspec(dllexport) void ReShadeRegisterEventForAddon(void *, int e, void *f) { g_events[e] = f; }
__declspec(dllexport) void ReShadeUnregisterEvent(int, void *) {}
__declspec(dllexport) void ReShadeUnregisterEventForAddon(void *, int, void *) {}
__declspec(dllexport) void ReShadeRegisterOverlay(const char *, void (*f)(void *)) { g_draw = f; }
__declspec(dllexport) void ReShadeRegisterOverlayForAddon(void *, const char *, void (*f)(void *)) { g_draw = f; }
__declspec(dllexport) void ReShadeUnregisterOverlay(const char *, void *) {}
__declspec(dllexport) void ReShadeUnregisterOverlayForAddon(void *, const char *, void *) {}
}

static void stub() { puts("FAIL unexpected call"); fflush(stdout); ExitProcess(3); }
static bool key_pressed(void *, uint32_t k) { return k == VK_F3 && g_f3; }
static void screen(void *, uint32_t *w, uint32_t *h) { *w = 3840; *h = 2160; }
static void text_v(const char *f, va_list a) { char b[512]; vsnprintf(b, sizeof b, f, a); g_text += std::string(b) + " | "; }
static void text(const char *a, const char *) { g_text += std::string(a) + " | "; }

static HMODULE WINAPI module_handle(LPCWSTR name) { return name ? GetModuleHandleW(name) : g_game; }
static void patch(HMODULE m) {          // the add-on gets the mapped game for GetModuleHandleW(nullptr)
    auto *b = (uint8_t *)m;
    auto *nt = (IMAGE_NT_HEADERS64 *)(b + ((IMAGE_DOS_HEADER *)b)->e_lfanew);
    auto *d = (IMAGE_IMPORT_DESCRIPTOR *)(b + nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
    for (; d->Name; ++d)
        for (auto *n = (uint64_t *)(b + d->OriginalFirstThunk), *t = (uint64_t *)(b + d->FirstThunk); *n; ++n, ++t)
            if (!(*n >> 63) && !strcmp((char *)b + *n + 2, "GetModuleHandleW")) {
                DWORD old;
                VirtualProtect(t, 8, PAGE_READWRITE, &old);
                *t = (uint64_t)module_handle;
            }
}

#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); fflush(stdout); ExitProcess(1); } } while (0)

int main(int argc, char **argv) {
    using namespace mld;
    for (size_t i = 0; i < sizeof g_table / sizeof(void *); ++i) ((void **)&g_table)[i] = (void *)stub;
    g_table.Begin = [](const char *, bool *, ImGuiWindowFlags) { return true; };
    g_table.End = [] {};
    g_table.SetNextWindowPos = [](const ImVec2 &, ImGuiCond, const ImVec2 &) {};
    g_table.SetNextWindowBgAlpha = [](float) {};
    g_table.SameLine = [](float, float) {};
    g_table.TextV = g_table.TextWrappedV = text_v;
    g_table.TextUnformatted = text;
    g_table.RadioButton = [](const char *l, bool on) { g_text += std::string(on ? "(x)" : "( )") + l + " "; return g_click == l; };
    void *vt[80];
    for (auto &p : vt) p = (void *)stub;
    vt[11] = (void *)screen;
    vt[13] = (void *)key_pressed;
    void *rt = vt;

    g_game = LoadLibraryExA(argv[2], nullptr, DONT_RESOLVE_DLL_REFERENCES);
    CHECK(g_game);
    const bool other = argc > 3 && std::string(argv[3]) == "other";
    auto *b = (uint8_t *)g_game;
    static uint8_t table[TABLE_MODES * MODE_SIZE];
    static int enable[2] = {1, 1}, mode[2] = {1, 1};
    static bool automatic[2];
    float *quality = (float *)(table + QUALITY_ROW + OPTIMAL);
    *quality = 0.667f;
    table[QUALITY_ROW + IS_SUPPORTED] = 1;
    DWORD old;
    if (other) {
        VirtualProtect(b + CODE[0].at, 1, PAGE_EXECUTE_READWRITE, &old);
        b[CODE[0].at] ^= 1;
    }
    HMODULE m = LoadLibraryA(argv[1]);
    CHECK(m);
    patch(m);
    const auto present = (void (*)(void *))g_events[(int)reshade::addon_event::reshade_present];
    const auto overlay = (void (*)(void *))g_events[(int)reshade::addon_event::reshade_overlay];
    CHECK(present && overlay && g_draw);
    const auto frame = [&](bool f3) { g_text.clear(); g_f3 = f3; present(&rt); g_f3 = false; overlay(&rt); };

    if (other || (argc > 3 && std::string(argv[3]) == "skipped")) {
        frame(false);
        frame(true);
        g_draw(&rt);
        printf("%s\n", g_text.c_str());
        CHECK(*quality == 0.667f && !*(uint64_t *)(b + TABLE));
        FreeLibrary(m);
        puts("OK");
        fflush(stdout);
        ExitProcess(0);
    }
    frame(false);                       // the plugin has not started yet
    printf("%s\n", g_text.c_str());
    *(void **)(b + TABLE) = table;
    *(int *)(b + TABLE + 8) = TABLE_MODES;
    *(void **)(b + CVAR_ENABLE) = enable;
    *(void **)(b + CVAR_MODE) = mode;
    *(void **)(b + CVAR_AUTO) = automatic;
    frame(false);
    printf("%s\n", g_text.c_str());
    CHECK(*quality == 0.667f);          // starts with the number of the game
    for (const float want : {0.8f, 1.0f, 0.667f, 0.8f, 1.0f}) {
        frame(true);
        printf("%s\n", g_text.c_str());
        CHECK(*quality == want && g_text.find("F3") != std::string::npos);
        CHECK(GetFileAttributesA("modlab-dlss.busy") != INVALID_FILE_ATTRIBUTES);     // not a minute yet
    }
    mode[0] = 0;
    frame(false);
    printf("%s\n", g_text.c_str());
    CHECK(*quality == 0.667f);
    mode[0] = 1;
    enable[0] = 0;
    frame(false);
    printf("%s\n", g_text.c_str());
    CHECK(*quality == 0.667f);
    enable[0] = 1;
    for (int i = 0; i < 2000; ++i) frame(false);        // enough for a line with the frame rate
    CHECK(*quality == 1.0f);
    g_text.clear();
    g_click = "80%";
    g_draw(&rt);
    g_click.clear();
    printf("%s\n", g_text.c_str());
    frame(false);
    CHECK(*quality == 0.8f);
    g_text.clear();
    FreeLibrary(m);
    CHECK(*quality == 0.667f);          // back when it stops
    puts("OK");
    fflush(stdout);
    ExitProcess(0);
}
