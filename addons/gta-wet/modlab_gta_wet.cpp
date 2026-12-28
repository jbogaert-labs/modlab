// ModLab wet roads for GTA San Andreas - The Definitive Edition: a ReShade add-on that makes streets reflect while it rains.
//
// The game has a wet layer of its own over the map, but a rough one (wet_core.h). The add-on lets the game show it and dry it up
// as always, and only changes how smooth and how strong it is, so the reflections of the engine (SSR) become visible in it.
// No file of the game changes; mode "from the GAME" puts the numbers of the game back at once.
// One hook, on the function of the game that updates this layer: materials may only be changed from the thread that runs it.
// Keys: F7 = game > wet > mirror. Shift+F7 = a screenshot of all three from the same spot, saved by ReShade.
// modlab-wet.log tells what was found. Hooks: MinHook (BSD-2).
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
#include "wet_core.h"

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab wet roads";
const char *DESCRIPTION = "Wet, reflecting streets in the rain for GTA San Andreas DE. F7 = change, Shift+F7 = compare.";

namespace {
using namespace mlr;

std::wstring g_dir;
bool g_dutch = false;
std::atomic<int> g_mode{WET};
std::atomic<float> g_strength{1}, g_wetness{0};
enum State { WAITING, WORKING, UNKNOWN };
std::atomic<int> g_state{WAITING};
std::string g_problem;
Found g;

const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }
const char *mode_name(int m) { return m == GAME ? tr("van de GAME", "from the GAME") : m == WET ? tr("NAT", "WET") : tr("SPIEGEL", "MIRROR"); }

void log(const char *fmt, ...) {
    static std::mutex m;
    std::lock_guard<std::mutex> lock(m);
    static FILE *f = _wfopen((g_dir + L"modlab-wet.log").c_str(), L"w");
    if (!f) return;
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fflush(f);
}

std::wstring ini() { return g_dir + L"modlab-wet.ini"; }

// Exists from loading until the game has run well for a minute. Found at the start: the last session ended right after loading,
// perhaps because of this add-on, so this session goes without it.
std::wstring busy_file() { return g_dir + L"modlab-wet.busy"; }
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

// ---- the wet layer (game thread) ----------------------------------------------------------------------------------------

// Reads go through the system, which refuses an address that is gone (loading a game) instead of crashing.
template <class T> bool peek(const void *at, T &v) { SIZE_T n = 0; return at && ReadProcessMemory(GetCurrentProcess(), at, &v, sizeof v, &n) && n == sizeof v; }

void wet_frame(uint8_t *tod) {
    static uint8_t *known_for = nullptr;        // the material that was looked at last
    static Number theirs[COUNT];
    static float sent[CHANGES];
    static bool ok = false;
    float wetness = 0;
    if (peek(g.wetness, wetness)) g_wetness = wetness;
    uint8_t *actor = nullptr, *decal = nullptr, *material = nullptr, *parent = nullptr;
    if (!peek(tod + TOD_ACTOR, actor) || !peek(actor + ACTOR_DECAL, decal) || !peek(decal + DECAL_MATERIAL, material) || !material) return;
    if (material != known_for) {
        known_for = material;
        Numbers n{};
        const bool list = peek(material + MATERIAL_PARENT, parent) && peek(parent + MATERIAL_NUMBERS, n) && n.count == COUNT;
        ok = list && peek((const void *)n.at, theirs) && known(theirs);
        // Before the first rain the layer still has the material from the file, which has no copy to change yet.
        if (!ok) {
            Numbers own{};
            Number first[COUNT];
            const bool original = peek(material + MATERIAL_NUMBERS, own) && own.count == COUNT && peek((const void *)own.at, first) && known(first);
            g_state = original ? WAITING : UNKNOWN;
            log(original ? "waiting for the first rain" : "another material than expected (%d numbers): nothing changes", (int)n.count);
            return;
        }
        for (int i = 0; i < CHANGES; ++i) sent[i] = theirs[INDEX[i]].value;
        g_state = WORKING;
        log("wet layer found: roughness %.3f, metallic %.3f, specular %.3f, opacity from %.3f", sent[0], sent[1], sent[2], sent[3]);
    }
    if (!ok) return;
    const int mode = g_mode;
    const float strength = g_strength;
    for (int i = 0; i < CHANGES; ++i) {
        const Number &t = theirs[INDEX[i]];
        const float v = wanted(mode, strength, i, t.value);
        if (v == sent[i]) continue;
        ((void (*)(uint8_t *, const uint8_t *, float))g.set_scalar)(material, t.info, v);
        sent[i] = v;
    }
}

void (*o_update)(uint8_t *);
void hook_update(uint8_t *tod) {
    o_update(tod);
    wet_frame(tod);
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
    if (MH_Initialize() != MH_OK) return "MinHook";
    if (MH_CreateHook((void *)g.update, (void *)hook_update, (void **)&o_update) != MH_OK || MH_EnableHook(MH_ALL_HOOKS) != MH_OK) {
        MH_Uninitialize();
        return "hook";
    }
    return nullptr;
}

// ---- keys, message and comparison ---------------------------------------------------------------------------------------

DWORD g_notice = 0;
void save() {
    WritePrivateProfileStringW(L"wet", L"mode", std::to_wstring(g_mode.load()).c_str(), ini().c_str());
    WritePrivateProfileStringW(L"wet", L"strength", std::to_wstring((int)(g_strength * 100)).c_str(), ini().c_str());
}

// Shift+F7: every mode gets 90 frames to settle (reflections are collected over several frames), then ReShade saves the picture.
int g_shot = -1, g_wait = 0, g_before = 0;
void compare(reshade::api::effect_runtime *rt) {
    if (g_shot < 0 || g_wait-- > 0) return;
    static const char *const names[MODES] = {" wet-0-game", " wet-1-wet", " wet-2-mirror"};
    rt->save_screenshot(names[g_shot]);
    if (++g_shot < MODES) { g_mode = g_shot; g_wait = 90; return; }
    g_shot = -1;
    g_mode = g_before;
    g_notice = GetTickCount();
    log("compared at wetness %.2f", g_wetness.load());
}

void on_present(reshade::api::effect_runtime *rt) {
    if (!g_problem.empty()) return;
    static DWORD first = 0;
    if (!first) g_notice = first = GetTickCount();
    if (GetTickCount() - first > 60000) running_well();
    if (g_shot < 0 && rt->is_key_pressed(VK_F7)) {
        if (rt->is_key_down(VK_SHIFT)) {
            g_before = g_mode;
            g_notice = 0;
            g_mode = g_shot = GAME;
            g_wait = 90;
        } else {
            g_mode = (g_mode + 1) % MODES;
            save();
            g_notice = GetTickCount();
        }
    }
    compare(rt);
}

void tell_state() {
    if (g_state == UNKNOWN) ImGui::TextUnformatted(tr("Natte laag niet herkend: er verandert niets", "Wet layer not recognised: nothing changes"));
    else if (g_state == WAITING) ImGui::TextUnformatted(tr("Wacht op de eerste regen", "Waiting for the first rain"));
    else ImGui::Text(tr("Straten nu %.0f%% nat", "Streets now %.0f%% wet"), 100 * g_wetness);
}

void on_overlay(reshade::api::effect_runtime *) {
    if (!g_notice || GetTickCount() - g_notice > 4000) return;
    ImGui::SetNextWindowPos(ImVec2(40, 140), ImGuiCond_Always);     // under the messages of the ModLab weather and light
    ImGui::SetNextWindowBgAlpha(0.7f);
    if (ImGui::Begin("##modlab-wet-notice", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoInputs |
                                                         ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoNav)) {
        ImGui::Text(tr("Natte straten: %s (F7 = wisselen, Shift+F7 = vergelijken)", "Wet roads: %s (F7 = change, Shift+F7 = compare)"), mode_name(g_mode));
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
    ImGui::TextWrapped("%s", tr("De game toont natte straten alleen als Visuals in het menu op stand 3 of 4 staat.",
                                "The game only shows wet roads with Visuals in its menu on the third or fourth setting."));
}

// For the F3 menu (modlab_gta_menu.addon64): value -1 reads, 0 and up writes. The answer is what holds now, or -1 when this
// add-on does nothing or does not know the key. The menu draws in the same thread as this add-on.
int option(int key, int value) {
    if (!g_problem.empty()) return -1;
    if (key == 0) { if (value >= 0 && value < MODES && g_shot < 0) { g_mode = value; save(); } return g_mode; }
    if (key == 1) { if (value >= 0) { g_strength = std::min(150, std::max(0, value)) / 100.0f; save(); } return (int)(g_strength * 100 + 0.5f); }
    if (key == 2) { if (value > 0 && g_shot < 0) { g_before = g_mode; g_notice = 0; g_mode = g_shot = GAME; g_wait = 90; } return g_shot >= 0; }
    return -1;
}

}  // namespace

extern "C" __declspec(dllexport) int modlab_wet_option(int key, int value) { return option(key, value); }

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH];
        GetModuleFileNameW(module, p, MAX_PATH);
        g_dir = p;
        g_dir.resize(g_dir.find_last_of(L"\\/") + 1);
        if (!reshade::register_addon(module)) return FALSE;
        g_dutch = GetPrivateProfileIntW(L"wet", L"dutch", 0, ini().c_str()) != 0;
        g_mode = GetPrivateProfileIntW(L"wet", L"mode", WET, ini().c_str()) % MODES;
        g_strength = std::clamp((int)GetPrivateProfileIntW(L"wet", L"strength", 100, ini().c_str()), 0, 150) / 100.0f;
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
        log("ModLab wet roads: %s", status.c_str());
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
