// ModLab light for GTA San Andreas - The Definitive Edition: a ReShade add-on that switches on light that Unreal Engine 4 has in
// it but that the game leaves off: indirect light from what is on screen (SSGI: colour that bounces from sunlit walls, darker
// corners) and, in the full mode, reflections on more surfaces (SSR). It is traced on the screen, not hardware ray tracing: the
// game was built without the shaders for that (r.RayTracing=False).
//
// It writes console variables of the engine and nothing else: no hooks, no files of the game. Off = the values of the game.
// Keys: F8 = game > light > full. F11 = a screenshot of all three from the same spot, saved by ReShade.
// modlab-light.log has the frame rate and the load of the graphics card per mode.
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <string>

#include "cvars.h"

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab light";
const char *DESCRIPTION = "Indirect light and more reflections for GTA San Andreas DE. F8 = change, F11 = compare.";

namespace {
using namespace mll;

std::wstring g_dir;
bool g_dutch = false;
int g_mode = LIGHT;
std::string g_problem;

const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }
const char *mode_name(int m) { return m == GAME ? tr("van de GAME", "from the GAME") : m == LIGHT ? "MODLAB" : tr("MODLAB VOL", "MODLAB FULL"); }

void log(const char *fmt, ...) {
    static FILE *f = _wfopen((g_dir + L"modlab-light.log").c_str(), L"w");
    if (!f) return;
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fflush(f);
}

std::wstring ini() { return g_dir + L"modlab-light.ini"; }

// Exists from loading until the game has run well for a minute. Found at the start: the last session ended right after loading,
// perhaps because of this add-on, so this session goes without it.
std::wstring busy_file() { return g_dir + L"modlab-light.busy"; }
bool g_busy = false;
bool crashed_last_time() {
    if (DeleteFileW(busy_file().c_str())) return true;
    if (FILE *f = _wfopen(busy_file().c_str(), L"w")) { fclose(f); g_busy = true; }
    return false;
}
void running_well() {
    if (g_busy) DeleteFileW(busy_file().c_str());
    g_busy = false;
}

// ---- cost per mode ----------------------------------------------------------------------------------------------------

// Load (%) and clock (MHz) of the graphics card, from the NVIDIA driver. The frame rate alone says nothing when it is capped.
std::atomic<unsigned> g_load{0}, g_clock{0};
DWORD WINAPI watch_gpu(LPVOID) {
    HMODULE m = LoadLibraryW(L"nvml.dll");
    if (!m) return 0;
    struct Use { unsigned gpu, memory; };
    const auto init = (int (*)())GetProcAddress(m, "nvmlInit_v2");
    const auto card = (int (*)(unsigned, void **))GetProcAddress(m, "nvmlDeviceGetHandleByIndex_v2");
    const auto use = (int (*)(void *, Use *))GetProcAddress(m, "nvmlDeviceGetUtilizationRates");
    const auto clock = (int (*)(void *, int, unsigned *))GetProcAddress(m, "nvmlDeviceGetClockInfo");
    void *d = nullptr;
    if (!init || !card || !use || !clock || init() || card(0, &d)) return 0;
    for (;; Sleep(500)) {
        Use u{};
        unsigned c = 0;
        if (!use(d, &u)) g_load = u.gpu;
        if (!clock(d, 0, &c)) g_clock = c;
    }
}

struct Cost { double ms = 0, load = 0, clock = 0; unsigned frames = 0, slow = 0; } g_cost;

void tell_cost() {
    const Cost &c = g_cost;
    if (c.frames > 120)
        log("mode %d: %.1f fps, %u of %u frames over 25 ms, card %.0f%% at %.0f MHz", g_mode, 1000 * c.frames / c.ms, c.slow, c.frames,
            c.load / c.frames, c.clock / c.frames);
    g_cost = Cost();
}

void count_frame() {
    static LARGE_INTEGER last{}, freq{};
    static int skip = 0, mode = -1;
    LARGE_INTEGER now;
    if (!freq.QuadPart) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    const double ms = 1000.0 * (now.QuadPart - last.QuadPart) / freq.QuadPart;
    last = now;
    if (mode != g_mode) { mode = g_mode; skip = 60; }       // the first second after a change says nothing yet
    if (skip > 0) { --skip; return; }
    if (ms > 500) return;                                   // loading or paused
    g_cost.ms += ms;
    g_cost.load += g_load;
    g_cost.clock += g_clock;
    g_cost.slow += ms > 25;
    if (++g_cost.frames >= 1800) tell_cost();
}

// ---- keys, message and comparison -------------------------------------------------------------------------------------

DWORD g_notice = 0;
void set_mode(int m) {
    if (m == g_mode) return;
    tell_cost();
    g_mode = m;
}
void save_mode() { WritePrivateProfileStringW(L"light", L"mode", std::to_wstring(g_mode).c_str(), ini().c_str()); }

// F11: every mode gets 90 frames to settle (the engine collects this light over several frames), then ReShade saves the picture.
int g_shot = -1, g_wait = 0, g_before = 0;
void compare(reshade::api::effect_runtime *rt) {
    if (g_shot < 0) return;
    if (g_wait-- > 0) return;
    static const char *const names[MODES] = {" light-0-game", " light-1-modlab", " light-2-full"};
    rt->save_screenshot(names[g_shot]);
    if (++g_shot < MODES) { set_mode(g_shot); g_wait = 90; return; }
    g_shot = -1;
    set_mode(g_before);
    g_notice = GetTickCount();
    log("compared");
}

void on_present(reshade::api::effect_runtime *rt) {
    if (!g_problem.empty()) return;
    static DWORD first = 0;
    if (!first) {
        first = GetTickCount();
        g_notice = first;
        if (HANDLE t = CreateThread(nullptr, 0, watch_gpu, nullptr, 0, nullptr)) CloseHandle(t);
    }
    if (GetTickCount() - first > 60000) running_well();
    if (g_shot < 0 && rt->is_key_pressed(VK_F8)) {
        set_mode((g_mode + 1) % MODES);
        save_mode();
        g_notice = GetTickCount();
    } else if (g_shot < 0 && rt->is_key_pressed(VK_F11)) {
        g_before = g_mode;
        g_notice = 0;
        g_shot = GAME;
        g_wait = 90;
        set_mode(GAME);
    }
    compare(rt);
    apply(g_mode);
    count_frame();
}

void on_overlay(reshade::api::effect_runtime *) {
    if (!g_notice || GetTickCount() - g_notice > 4000) return;
    ImGui::SetNextWindowPos(ImVec2(40, 90), ImGuiCond_Always);      // under the message of the ModLab weather
    ImGui::SetNextWindowBgAlpha(0.7f);
    if (ImGui::Begin("##modlab-light-notice", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoInputs |
                                                           ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoNav))
        ImGui::Text(tr("Licht: %s (F8 = wisselen, F11 = vergelijken)", "Light: %s (F8 = change, F11 = compare)"), mode_name(g_mode));
    ImGui::End();
}

void draw(reshade::api::effect_runtime *) {
    if (!g_problem.empty()) { ImGui::TextWrapped("%s: %s", tr("Doet niets", "Does nothing"), g_problem.c_str()); return; }
    for (int m = 0; m < MODES; ++m) {
        if (m) ImGui::SameLine();
        if (ImGui::RadioButton(mode_name(m), g_mode == m) && g_shot < 0) { set_mode(m); save_mode(); }
    }
    ImGui::Text("%u%%, %u MHz", g_load.load(), g_clock.load());
}

const char *find_all() {
    const auto *base = (const uint8_t *)GetModuleHandleW(nullptr);
    const auto *nt = (const IMAGE_NT_HEADERS64 *)(base + ((const IMAGE_DOS_HEADER *)base)->e_lfanew);
    Image x{base, nullptr, nt->OptionalHeader.SizeOfImage, 0};
    const auto *s = IMAGE_FIRST_SECTION(nt);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; ++i, ++s)
        if (!memcmp(s->Name, ".text", 6)) { x.text = base + s->VirtualAddress; x.text_size = s->Misc.VirtualSize; }
    if (!x.text) return ".text";
    for (CVar &c : g_cvars)
        if (!(c.holder = find_cvar(x, c.name, c.is_float))) return c.name;
    return nullptr;
}

}  // namespace

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH];
        GetModuleFileNameW(module, p, MAX_PATH);
        g_dir = p;
        g_dir.resize(g_dir.find_last_of(L"\\/") + 1);
        if (!reshade::register_addon(module)) return FALSE;
        g_dutch = GetPrivateProfileIntW(L"light", L"dutch", 0, ini().c_str()) != 0;
        g_mode = GetPrivateProfileIntW(L"light", L"mode", LIGHT, ini().c_str()) % MODES;
        if (crashed_last_time()) g_problem = tr("overgeslagen, omdat de game de vorige keer vlak na het starten stopte. Volgende start doet het weer mee",
                                                "skipped once, because the game ended right after the last start");
        else if (const char *missing = find_all()) g_problem = std::string("missing ") + missing;
        log("ModLab light: %s", g_problem.empty() ? "ready" : g_problem.c_str());
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_overlay(nullptr, draw);
    } else if (reason == DLL_PROCESS_DETACH) {
        running_well();         // a crash does not come here
        reshade::unregister_addon(module);
    }
    return TRUE;
}
