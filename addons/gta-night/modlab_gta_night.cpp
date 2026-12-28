// ModLab night for GTA San Andreas - The Definitive Edition: a ReShade add-on for the hours when the lamps are on. It gives lamps
// and neon a wider glow, and lets the engine light the air, so that headlights and street lamps draw a beam in fog and rain.
//
// Both are in the engine; the game leaves the lit air switched off (night_core.h). No file of the game changes, and mode "from the
// GAME" puts the numbers of the game back at once.
// One hook, on the part of the time of day that runs in every frame: the fog may only be changed from the thread that runs it.
// Keys: F5 = game > glow > lite beams > beams. Shift+F5 = a screenshot of all four from the same spot, saved by ReShade.
// modlab-night.log has what was found, and the frame rate and the load of the graphics card per mode. Hooks: MinHook (BSD-2).
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <algorithm>
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <mutex>
#include <string>

#include "../gta-weather/third_party/minhook/include/MinHook.h"
#include "night_core.h"

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab night";
const char *DESCRIPTION = "Glow around lamps and beams of light in the fog for GTA San Andreas DE. F5 = change, Shift+F5 = compare.";

namespace {
using namespace mln;

std::wstring g_dir;
bool g_dutch = false;
std::atomic<int> g_mode{GLOW};
std::atomic<float> g_strength{1}, g_night{0};
std::atomic<bool> g_working{false};
std::string g_problem;
Found g;

const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }
const char *mode_name(int m) {
    return m == GAME ? tr("van de GAME", "from the GAME") : m == GLOW ? tr("GLOED", "GLOW") : m == LITE ? tr("BUNDELS ZUINIG", "BEAMS LITE") : tr("BUNDELS", "BEAMS");
}

void log(const char *fmt, ...) {
    static std::mutex m;
    std::lock_guard<std::mutex> lock(m);
    static FILE *f = _wfopen((g_dir + L"modlab-night.log").c_str(), L"w");
    if (!f) return;
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fflush(f);
}

std::wstring ini() { return g_dir + L"modlab-night.ini"; }

// Exists from loading until the game has run well for a minute. Found at the start: the last session ended right after loading,
// perhaps because of this add-on, so this session goes without it.
std::wstring busy_file() { return g_dir + L"modlab-night.busy"; }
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

// ---- the night (game thread) --------------------------------------------------------------------------------------------

// Reads go through the system, which refuses an address that is gone (loading a game) instead of crashing.
template <class T> bool peek(const void *at, T &v) { SIZE_T n = 0; return at && ReadProcessMemory(GetCurrentProcess(), at, &v, sizeof v, &n) && n == sizeof v; }

Glow g_glow[2];
Beams g_beams;
Grid g_grid;

uint8_t *fog_of(uint8_t *tod) {
    uint8_t *actor = nullptr, *fog = nullptr;
    float d;
    return peek(tod + TOD_FOG, actor) && peek(actor + FOG_COMPONENT, fog) && peek(fog + FOG_REACH, d) ? fog : nullptr;
}

void (*o_update)(uint8_t *, float);
void hook_update(uint8_t *tod, float dt) {
    g_beams.before(fog_of(tod));
    o_update(tod, dt);

    const int mode = g_mode;
    const float strength = g_strength, night = night_of(*g.hours + *g.minutes / 60.0f);
    g_night = night;
    uint8_t *volumes[2] = {};
    const bool was_held[2] = {g_glow[0].held, g_glow[1].held};
    for (int i = 0; i < 2; ++i) {
        float t[3];
        if (!peek(tod + TOD_VOLUMES[i], volumes[i]) || !peek(volumes[i] + TINTS + 5 * TINT_SIZE, t)) volumes[i] = nullptr;
    }
    glow_frame(g_glow, volumes[0], volumes[1], mode == GAME ? 0 : strength * night);
    for (int i = 0; i < 2; ++i)
        if (const Glow &w = g_glow[i]; w.held && !was_held[i])
            log("glow: volume %d, weights %.3f %.3f %.3f %.3f %.3f %.3f, set by the game: %d", i, w.theirs[0][0], w.theirs[1][0], w.theirs[2][0], w.theirs[3][0],
                w.theirs[4][0], w.theirs[5][0], (int)w.flags[0]);
        else if (!w.held && was_held[i] && w.volume) {
            const auto now = [&](int n) { return *(const float *)(w.volume + TINTS + n * TINT_SIZE); };
            log("glow back: volume %d, weights %.3f %.3f %.3f %.3f %.3f %.3f", i, now(0), now(1), now(2), now(3), now(4), now(5));
        }
    const bool on = has_beams(mode) && night > 0 && strength > 0;
    g_grid.frame(on && mode == LITE);
    uint8_t *fog = fog_of(tod);
    const bool was = g_beams.held;
    if (g_beams.after(fog, on, strength, night)) ((void (*)(uint8_t *))g.mark_dirty)(fog);
    if (g_beams.held && !was)
        log("beams on: density %.4f, thickness %.2f > %.2f, was on %d, forward %.2f, reach %.0f, grid %d x %d", Beams::at(fog, FOG_DENSITY), g_beams.thick, g_beams.ours,
            (int)g_beams.was_on, g_beams.forward, g_beams.reach, (int)*g.grid_pixels, (int)*g.grid_depth);
    g_working = g_glow[0].held || g_glow[1].held || g_beams.held;
}

const char *install() {
    const auto *base = (const uint8_t *)GetModuleHandleW(nullptr);
    const auto *nt = (const IMAGE_NT_HEADERS64 *)(base + ((const IMAGE_DOS_HEADER *)base)->e_lfanew);
    Image x{base, nullptr, nt->OptionalHeader.SizeOfImage, 0};
    const auto *s = IMAGE_FIRST_SECTION(nt);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; ++i, ++s)
        if (!memcmp(s->Name, ".text", 6)) { x.text = base + s->VirtualAddress; x.text_size = s->Misc.VirtualSize; }
    if (!x.text) return ".text";
    if (const char *missing = find(x, g)) return missing;
    g_grid.at[0] = g.grid_pixels;
    g_grid.at[1] = g.grid_depth;
    if (MH_Initialize() != MH_OK) return "MinHook";
    if (MH_CreateHook((void *)g.update, (void *)hook_update, (void **)&o_update) != MH_OK || MH_EnableHook(MH_ALL_HOOKS) != MH_OK) {
        MH_Uninitialize();
        return "hook";
    }
    return nullptr;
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
        log("mode %d, night %.2f: %.1f fps, %u of %u frames over 25 ms, card %.0f%% at %.0f MHz; thickness undone %u of %u", g_mode.load(), g_night.load(),
            1000 * c.frames / c.ms, c.slow, c.frames, c.load / c.frames, c.clock / c.frames, g_beams.undones, g_beams.written);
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

// ---- keys, message and comparison ---------------------------------------------------------------------------------------

DWORD g_notice = 0;
void save() {
    WritePrivateProfileStringW(L"night", L"mode", std::to_wstring(g_mode.load()).c_str(), ini().c_str());
    WritePrivateProfileStringW(L"night", L"strength", std::to_wstring((int)(g_strength * 100)).c_str(), ini().c_str());
}

// Shift+F5: every mode gets 90 frames to settle (the lit air is collected over several frames), then ReShade saves the picture.
int g_shot = -1, g_wait = 0, g_before = 0;
void compare(reshade::api::effect_runtime *rt) {
    if (g_shot < 0 || g_wait-- > 0) return;
    static const char *const names[MODES] = {" night-0-game", " night-1-glow", " night-2-lite", " night-3-beams"};
    rt->save_screenshot(names[g_shot]);
    if (++g_shot < MODES) { g_mode = g_shot; g_wait = 90; return; }
    g_shot = -1;
    g_mode = g_before;
    g_notice = GetTickCount();
    log("compared at night %.2f", g_night.load());
}

void on_present(reshade::api::effect_runtime *rt) {
    if (!g_problem.empty()) return;
    static DWORD first = 0;
    if (!first) {
        first = g_notice = GetTickCount();
        if (HANDLE t = CreateThread(nullptr, 0, watch_gpu, nullptr, 0, nullptr)) CloseHandle(t);
    }
    if (GetTickCount() - first > 60000) running_well();
    if (g_shot < 0 && rt->is_key_pressed(VK_F5)) {
        if (rt->is_key_down(VK_SHIFT)) {
            g_before = g_mode;
            g_notice = 0;
            g_mode = g_shot = GAME;
            g_wait = 90;
        } else {
            tell_cost();
            g_mode = (g_mode + 1) % MODES;
            save();
            g_notice = GetTickCount();
        }
    }
    compare(rt);
    count_frame();
}

void tell_state() {
    ImGui::TextUnformatted(g_mode == GAME ? tr("Alles is van de game", "Everything is from the game")
                           : g_night <= 0 ? tr("Overdag verandert er niets", "Nothing changes by day")
                           : g_working    ? tr("Werkt", "Working")
                                          : tr("Niet herkend: er verandert niets", "Not recognised: nothing changes"));
}

void on_overlay(reshade::api::effect_runtime *) {
    if (!g_notice || GetTickCount() - g_notice > 4000) return;
    ImGui::SetNextWindowPos(ImVec2(40, 190), ImGuiCond_Always);     // under the messages of the ModLab weather, light and wet roads
    ImGui::SetNextWindowBgAlpha(0.7f);
    if (ImGui::Begin("##modlab-night-notice", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoInputs |
                                                         ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoNav)) {
        ImGui::Text(tr("Nacht: %s (F5 = wisselen, Shift+F5 = vergelijken)", "Night: %s (F5 = change, Shift+F5 = compare)"), mode_name(g_mode));
        tell_state();
    }
    ImGui::End();
}

void draw(reshade::api::effect_runtime *) {
    if (!g_problem.empty()) { ImGui::TextWrapped("%s: %s", tr("Doet niets", "Does nothing"), g_problem.c_str()); return; }
    for (int m = 0; m < MODES; ++m) {
        if (m) ImGui::SameLine();
        if (ImGui::RadioButton(mode_name(m), g_mode == m) && g_shot < 0) { g_mode = m; save(); }
    }
    float s = g_strength;
    if (ImGui::SliderFloat(tr("Sterkte", "Strength"), &s, 0, 1.5f, "%.2f")) g_strength = std::clamp(s, 0.0f, 1.5f);
    if (ImGui::IsItemDeactivatedAfterEdit()) save();
    tell_state();
    ImGui::Text("%u%%, %u MHz", g_load.load(), g_clock.load());
}

// For the F3 menu (modlab_gta_menu.addon64): value -1 reads, 0 and up writes. The answer is what holds now, or -1 when this
// add-on does nothing or does not know the key. The menu draws in the same thread as this add-on.
int option(int key, int value) {
    if (!g_problem.empty()) return -1;
    if (key == 0) { if (value >= 0 && value < MODES && g_shot < 0) { tell_cost(); g_mode = value; save(); } return g_mode; }
    if (key == 1) { if (value >= 0) { g_strength = std::min(150, std::max(0, value)) / 100.0f; save(); } return (int)(g_strength * 100 + 0.5f); }
    if (key == 2) { if (value > 0 && g_shot < 0) { g_before = g_mode; g_notice = 0; g_mode = g_shot = GAME; g_wait = 90; } return g_shot >= 0; }
    return -1;
}

}  // namespace

extern "C" __declspec(dllexport) int modlab_night_option(int key, int value) { return option(key, value); }

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH];
        GetModuleFileNameW(module, p, MAX_PATH);
        g_dir = p;
        g_dir.resize(g_dir.find_last_of(L"\\/") + 1);
        if (!reshade::register_addon(module)) return FALSE;
        g_dutch = GetPrivateProfileIntW(L"night", L"dutch", 0, ini().c_str()) != 0;
        g_mode = GetPrivateProfileIntW(L"night", L"mode", GLOW, ini().c_str()) % MODES;
        g_strength = std::clamp((int)GetPrivateProfileIntW(L"night", L"strength", 100, ini().c_str()), 0, 150) / 100.0f;
        std::string status = "ready";        // for the log, always in English: the page of ModLab reads it
        const char *missing = nullptr;
        if (crashed_last_time()) {
            status = "skipped once, because the game ended right after the last start";
            g_problem = tr("overgeslagen, omdat de game de vorige keer vlak na het starten stopte. Volgende start doet het weer mee",
                           "skipped once, because the game ended right after the last start");
        } else if ((missing = install())) {
            status = std::string("not active, missing: ") + missing;
            g_problem = std::string(tr("past niet bij deze versie van de game: ", "does not fit this version of the game: ")) + missing;
        }
        log("ModLab night: %s", status.c_str());
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_overlay(nullptr, draw);
    } else if (reason == DLL_PROCESS_DETACH) {
        running_well();         // a crash does not come here
        if (g_problem.empty()) { MH_DisableHook(MH_ALL_HOOKS); MH_Uninitialize(); }
        reshade::unregister_addon(module);
    }
    return TRUE;
}
