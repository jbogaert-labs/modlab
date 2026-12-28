// ModLab camera for GTA San Andreas - The Definitive Edition: a ReShade add-on that gives the picture a film look: a curve with
// deeper shadows and softer highlights, cool shadows against warm light, an exposure and white balance that follow the clock, and,
// separately, a slight softness in the far distance.
// It fills in the post-process settings that Unreal Engine 4 works with anyway, so the colours cost nothing. No hooks, no files of
// the game, no shaders. Off = the values of the game. Bloom, lens flares, fog and automatic exposure are left alone.
// Keys: F4 = film look on or off, Shift+F4 = soft distance on or off, Ctrl+F4 = a screenshot of the game, the look, and the look
// with the soft distance, from the same spot, saved by ReShade. modlab-camera.log has the frame rate of each.
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <algorithm>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <string>

#include "cvars.h"
#include "film.h"
#include "find.h"

extern "C" {
__declspec(dllexport) extern const char *NAME;
__declspec(dllexport) extern const char *DESCRIPTION;
}
const char *NAME = "ModLab camera";
const char *DESCRIPTION = "Film look for GTA San Andreas DE. F4 = look, Shift+F4 = soft distance, Ctrl+F4 = compare.";

namespace {
std::wstring g_dir;
bool g_dutch = false, g_film = true, g_soft = false, g_night = false;
float g_strength = 1, g_softness = 1;       // 0 to 1.5
std::string g_problem;
mlf::Found g_found;
mll::CVar g_quality = {"r.DepthOfFieldQuality", false};     // 0 when the option of the game is off

const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }

void log(const char *fmt, ...) {
    static FILE *f = _wfopen((g_dir + L"modlab-camera.log").c_str(), L"w");
    if (!f) return;
    va_list a;
    va_start(a, fmt);
    vfprintf(f, fmt, a);
    va_end(a);
    fputc('\n', f);
    fflush(f);
}

std::wstring ini() { return g_dir + L"modlab-camera.ini"; }
void save(const wchar_t *key, int v) { WritePrivateProfileStringW(L"camera", key, std::to_wstring(v).c_str(), ini().c_str()); }
int load(const wchar_t *key, int v) { return GetPrivateProfileIntW(L"camera", key, v, ini().c_str()); }

// Exists from loading until the game has run well for a minute. Found at the start: the last session ended right after loading,
// perhaps because of this add-on, so this session goes without it.
std::wstring busy_file() { return g_dir + L"modlab-camera.busy"; }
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

// Reads and writes go through the system, which refuses an address that is gone (loading a game) instead of crashing.
struct Memory {
    template <class T> bool peek(const void *at, T &v) { SIZE_T n = 0; return at && ReadProcessMemory(GetCurrentProcess(), at, &v, sizeof v, &n) && n == sizeof v; }
    template <class T> void poke(void *at, T v) { WriteProcessMemory(GetCurrentProcess(), at, &v, sizeof v, nullptr); }
} g_mem;

// The volume with the settings for outdoors. The game keeps a pointer to it that it never clears, so its class is checked each time.
constexpr size_t VOLUME_SETTINGS = 0x260, VOLUME_FSTOP = 0x860;
uint8_t *volume() {
    uint8_t *v = nullptr;
    const uint8_t *type = nullptr;
    return g_mem.peek(g_found.volume, v) && g_mem.peek(v, type) && (type == g_found.type || type == g_found.world_type) ? v : nullptr;
}

// Once, when a minute of playing has not been enough to start: what is there instead, so the log never stays at "ready".
void explain(float seconds) {
    static float waited = 0;
    if (waited < 0 || (waited += seconds) < 60) return;
    waited = -1;
    uint8_t *v = nullptr;
    const uint8_t *type = nullptr;
    float temp = 0, gain = 0, toe = 0;
    g_mem.peek(g_found.volume, v);
    g_mem.peek(v, type);
    if (v) g_mem.peek(v + VOLUME_SETTINGS + 0x24, temp), g_mem.peek(v + VOLUME_SETTINGS + 0x6C, gain), g_mem.peek(v + VOLUME_SETTINGS + 0x188, toe);
    log("not working yet: volume %p, type %llx, temperature %.0f, gain %.2f, toe %.3f", (void *)v,
        type ? (unsigned long long)(type - (const uint8_t *)GetModuleHandleW(nullptr)) : 0ull, temp, gain, toe);
}

void camera_frame(float seconds) {
    static uint8_t *known = nullptr;
    static mlf::Look now = mlf::THEIRS, own = mlf::THEIRS;
    static mlf::Slot fstop = {VOLUME_FSTOP, 0, 0};
    uint8_t *v = volume();
    if (!v) { g_quality.release(); explain(seconds); return; }
    uint8_t *s = v + VOLUME_SETTINGS;
    if (v != known) {
        float temp = 0, gain = 0, toe = 0;
        g_mem.peek(s + 0x24, temp);
        g_mem.peek(s + 0x6C, gain);
        g_mem.peek(s + 0x188, toe);
        if (!(temp > 1500 && temp < 15000 && gain > 0.1f && gain < 20 && toe >= 0 && toe <= 1)) { explain(seconds); return; }     // not filled in yet
        for (mlf::Slot &x : mlf::g_look) x.held = false;
        for (mlf::Slot &x : mlf::g_blur) x.held = false;
        fstop.held = false;
        known = v;
        for (int i = 0; i < mlf::LOOK_FLOATS; ++i)
            if (i != mlf::EXPOSURE) g_mem.peek(s + mlf::g_look[i].at, (&own.slope)[i]);
        log("working, settings of the game: temperature %.0f, gain %.2f, toe %.3f, slope %.2f, shoulder %.2f, saturation %.2f, vignette %.2f", temp, gain, toe,
            own.slope, own.shoulder, own.saturation, own.vignette);
    }
    uint8_t h = 12, m = 0;
    g_mem.peek(g_found.hours, h);
    g_mem.peek(g_found.minutes, m);
    if (g_film) {
        // follows within about two seconds, so a jump of the clock does not show
        now = mlf::mix(now, mlf::look_at(h + m / 60.0f, g_strength, g_night), std::min(1.0f, seconds / 0.5f));
        mlf::hold_look(g_mem, s, mlf::look_for(own, now));
    } else {
        mlf::release_look(g_mem, s);
        now = mlf::THEIRS;
    }
    if (g_soft && g_softness > 0) {
        mlf::g_blur[0].hold(g_mem, s, mlf::BLUR.radius * g_softness);
        mlf::g_blur[1].hold(g_mem, s, mlf::BLUR.half_km);
        fstop.hold(g_mem, v, 32);       // the smallest opening: no other blur than that of the distance
        g_quality.hold(2);
    } else {
        for (mlf::Slot &x : mlf::g_blur) x.release(g_mem, s);
        fstop.release(g_mem, v);
        g_quality.release();
    }
}

struct Cost { double ms = 0; unsigned frames = 0, slow = 0; } g_cost;
void tell_cost() {
    if (g_cost.frames > 120)
        log("look %s, soft distance %s: %.1f fps, %u of %u frames over 25 ms", g_film ? "on" : "off", g_soft ? "on" : "off",
            1000 * g_cost.frames / g_cost.ms, g_cost.slow, g_cost.frames);
    g_cost = Cost();
}
float frame_seconds() {
    static LARGE_INTEGER last{}, freq{};
    static int skip = 60, state = -1;
    LARGE_INTEGER now;
    if (!freq.QuadPart) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    const double ms = last.QuadPart ? 1000.0 * (now.QuadPart - last.QuadPart) / freq.QuadPart : 0;
    last = now;
    if (state != g_film + 2 * g_soft) { state = g_film + 2 * g_soft; skip = 60; }
    if (skip > 0) --skip;
    else if (ms < 500) {                                    // more is loading or paused
        g_cost.ms += ms;
        g_cost.slow += ms > 25;
        if (++g_cost.frames >= 1800) tell_cost();
    }
    return (float)std::min(ms, 100.0) / 1000;
}

DWORD g_notice = 0;
void set(bool film, bool soft) {
    if (film == g_film && soft == g_soft) return;
    tell_cost();
    g_film = film;
    g_soft = soft;
}
void keep() {
    save(L"film", g_film);
    save(L"soft", g_soft);
    g_notice = GetTickCount();
}

// Ctrl+F4: each of the three gets time to settle, then ReShade saves the picture.
int g_shot = -1, g_wait = 0;
bool g_before[2];
void start_shot(int i) {
    set(i > 0, i > 1);
    g_shot = i;
    g_wait = 150;
}
void compare(reshade::api::effect_runtime *rt) {
    if (g_shot < 0 || g_wait-- > 0) return;
    static const char *const names[] = {" camera-0-game", " camera-1-look", " camera-2-look-and-soft-distance"};
    rt->save_screenshot(names[g_shot]);
    if (g_shot < 2) { start_shot(g_shot + 1); return; }
    g_shot = -1;
    set(g_before[0], g_before[1]);
    g_notice = GetTickCount();
    log("compared");
}

// The menu of ModLab (modlab_gta_menu.addon64) opens with F3 and F4: a key that it uses is not ours.
bool menu_has(int key) {
    HMODULE m = GetModuleHandleW(L"modlab_gta_menu.addon64");
    auto f = m ? (int (*)(int))(void *)GetProcAddress(m, "modlab_menu_key") : nullptr;
    return f && f(key);
}

void on_present(reshade::api::effect_runtime *rt) {
    if (!g_problem.empty()) return;
    static DWORD first = 0;
    if (!first) first = g_notice = GetTickCount();
    if (GetTickCount() - first > 60000) running_well();
    if (g_shot < 0 && rt->is_key_pressed(VK_F4) && !menu_has(VK_F4) && !rt->is_key_down(VK_MENU)) {
        if (rt->is_key_down(VK_CONTROL)) {
            g_before[0] = g_film;
            g_before[1] = g_soft;
            g_notice = 0;
            start_shot(0);
        } else {
            if (rt->is_key_down(VK_SHIFT)) set(g_film, !g_soft);
            else set(!g_film, g_soft);
            keep();
        }
    }
    compare(rt);
    camera_frame(frame_seconds());
}

void on_overlay(reshade::api::effect_runtime *) {
    if (!g_notice || GetTickCount() - g_notice > 4000) return;
    ImGui::SetNextWindowPos(ImVec2(40, 190), ImGuiCond_Always);     // under the messages of the ModLab weather, light and roads
    ImGui::SetNextWindowBgAlpha(0.7f);
    if (ImGui::Begin("##modlab-camera-notice", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoInputs |
                                                            ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoNav))
        ImGui::Text(tr("Filmkleur: %s (F4)   Zachte verte: %s (Shift+F4)   Vergelijken: Ctrl+F4", "Film look: %s (F4)   Soft distance: %s (Shift+F4)   Compare: Ctrl+F4"),
                    g_film ? tr("aan", "on") : tr("uit", "off"), g_soft ? tr("aan", "on") : tr("uit", "off"));
    ImGui::End();
}

void slider(const char *label, float &v, const wchar_t *key) {
    if (ImGui::SliderFloat(label, &v, 0, 1.5f, "%.2f")) v = std::clamp(v, 0.0f, 1.5f);
    if (ImGui::IsItemDeactivatedAfterEdit()) save(key, (int)(v * 100 + 0.5f));
}
void draw(reshade::api::effect_runtime *) {
    if (!g_problem.empty()) { ImGui::TextWrapped("%s: %s", tr("Doet niets", "Does nothing"), g_problem.c_str()); return; }
    bool film = g_film, soft = g_soft;
    const bool a = ImGui::Checkbox(tr("Filmkleur (F4)", "Film look (F4)"), &film), b = ImGui::Checkbox(tr("Zachte verte (Shift+F4)", "Soft distance (Shift+F4)"), &soft);
    if ((a || b) && g_shot < 0) { set(film, soft); keep(); }
    if (ImGui::Checkbox(tr("Filmkleur ook 's nachts", "Film look by night too"), &g_night)) save(L"night", g_night);
    slider(tr("Sterkte kleur", "Strength of the look"), g_strength, L"strength");
    slider(tr("Sterkte zachte verte", "Strength of the soft distance"), g_softness, L"softness");
}

const char *find_all() {
    const auto *base = (const uint8_t *)GetModuleHandleW(nullptr);
    const auto *nt = (const IMAGE_NT_HEADERS64 *)(base + ((const IMAGE_DOS_HEADER *)base)->e_lfanew);
    mll::Image x{base, nullptr, nt->OptionalHeader.SizeOfImage, 0};
    const auto *s = IMAGE_FIRST_SECTION(nt);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; ++i, ++s)
        if (!memcmp(s->Name, ".text", 6)) { x.text = base + s->VirtualAddress; x.text_size = s->Misc.VirtualSize; }
    if (!x.text) return ".text";
    if (!(g_quality.holder = mll::find_cvar(x, g_quality.name, g_quality.is_float))) return g_quality.name;
    return mlf::find_game(x, g_found);
}

// For the F3 menu (modlab_gta_menu.addon64): value -1 reads, 0 and up writes. The answer is what holds now, or -1 when this
// add-on does nothing or does not know the key. The menu draws in the same thread as this add-on.
int option(int key, int value) {
    if (!g_problem.empty()) return -1;
    if (key == 0 || key == 1) {
        if (value >= 0 && g_shot < 0) { set(key == 0 ? value > 0 : g_film, key == 1 ? value > 0 : g_soft); keep(); g_notice = 0; }
        return key == 0 ? g_film : g_soft;
    }
    if (key == 2) { if (value >= 0) { g_night = value > 0; save(L"night", g_night); } return g_night; }
    if (key == 3) { if (value >= 0) { g_strength = std::min(150, std::max(0, value)) / 100.0f; save(L"strength", (int)(g_strength * 100 + 0.5f)); } return (int)(g_strength * 100 + 0.5f); }
    if (key == 4) { if (value >= 0) { g_softness = std::min(150, std::max(0, value)) / 100.0f; save(L"softness", (int)(g_softness * 100 + 0.5f)); } return (int)(g_softness * 100 + 0.5f); }
    if (key == 5) { if (value > 0 && g_shot < 0) { g_before[0] = g_film; g_before[1] = g_soft; g_notice = 0; start_shot(0); } return g_shot >= 0; }
    return -1;
}

}  // namespace

extern "C" __declspec(dllexport) int modlab_camera_option(int key, int value) { return option(key, value); }

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t p[MAX_PATH];
        GetModuleFileNameW(module, p, MAX_PATH);
        g_dir = p;
        g_dir.resize(g_dir.find_last_of(L"\\/") + 1);
        if (!reshade::register_addon(module)) return FALSE;
        g_dutch = load(L"dutch", 0) != 0;
        g_film = load(L"film", 1) != 0;
        g_soft = load(L"soft", 0) != 0;
        g_night = load(L"night", 0) != 0;
        g_strength = std::clamp(load(L"strength", 100), 0, 150) / 100.0f;
        g_softness = std::clamp(load(L"softness", 100), 0, 150) / 100.0f;
        if (crashed_last_time()) log("ModLab camera: skipped once, because the game ended right after the last start"), g_problem = tr("overgeslagen, omdat de game de vorige keer vlak na het starten stopte. Volgende start doet het weer mee",
                                                "skipped once, because the game ended right after the last start");
        else if (const char *missing = find_all()) log("ModLab camera: not active, missing: %s", missing), g_problem = std::string("missing ") + missing;
        if (g_problem.empty()) log("ModLab camera: ready in %s", g_found.game);
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_overlay(nullptr, draw);
    } else if (reason == DLL_PROCESS_DETACH) {
        running_well();         // a crash does not come here
        reshade::unregister_addon(module);
    }
    return TRUE;
}
