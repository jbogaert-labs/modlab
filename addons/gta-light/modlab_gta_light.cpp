// ModLab light for GTA San Andreas - The Definitive Edition: a ReShade add-on that switches on light that Unreal Engine 4 has in
// it but that the game leaves off: indirect light from what is on screen (SSGI: colour that bounces from sunlit walls, darker
// corners) and, in the full mode, reflections on more surfaces (SSR). It is traced on the screen, not hardware ray tracing: the
// game was built without the shaders for that (r.RayTracing=False).
//
// It also makes the sun a little stronger and the sky light, which fills every shadow evenly, weaker, and gives
// sun and moon contact shadows, which darken the place where things touch the ground.
// It writes console variables of the engine and a few numbers of the game's time of day and its sun and moon: no hooks, no files of the game. Off = the
// values of the game.
// Keys: F8 = game > light > normal > full. The light mode has only the shadows and the sun, for slower computers. F11 = a screenshot
// of all four from the same spot, saved by ReShade.
// modlab-light.log has the frame rate and the load of the graphics card per mode.
#include <windows.h>
#define ImTextureID ImU64
#include <imgui.h>
#include <reshade.hpp>

#include <algorithm>
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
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
float g_strength = 1;       // of the deeper shadows and stronger sun, 0 to 1.5
std::string g_problem;

const char *tr(const char *nl, const char *en) { return g_dutch ? nl : en; }
const char *mode_name(int m) { return m == GAME ? tr("van de GAME", "from the GAME") : m == LIGHT ? "MODLAB" : m == LITE ? tr("MODLAB ZUINIG", "MODLAB LITE") : tr("MODLAB VOL", "MODLAB FULL"); }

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

// ---- sun and sky light --------------------------------------------------------------------------------------------------

// The object with the light of this moment (AGTATimeOfDay) and the clock. Patterns and offsets: SkyGfxDE. The game multiplies both
// numbers with the colours of the moment in every frame, so writing them is enough. Reads and writes go through the system, which
// refuses an address that is gone (loading a game) instead of crashing.
constexpr size_t ENGINE_TOD = 0x688, TOD_SKY = 0x66C, TOD_SUN = 0x37BC;
uint8_t *const *g_engine = nullptr;
const uint8_t *g_hours = nullptr, *g_minutes = nullptr;

template <class T> bool peek(const void *at, T &v) { SIZE_T n = 0; return at && ReadProcessMemory(GetCurrentProcess(), at, &v, sizeof v, &n) && n == sizeof v; }
void poke(void *at, float v) { WriteProcessMemory(GetCurrentProcess(), at, &v, sizeof v, nullptr); }

// The sun and the moon: actor > light component > its copy for the renderer (proxy). Writing both works at once and stays when the
// engine makes a new copy. Offsets found in the game: the properties by name, the proxy where the engine makes it.
constexpr size_t TOD_LIGHTS[2] = {0x27A8, 0x27B0}, ACTOR_LIGHT = 0x220, LIGHT_CONTACT = 0x258, LIGHT_FLAGS = 0x25C, LIGHT_PROXY = 0x2B8,
                 PROXY_LIGHT = 0x18, PROXY_CONTACT = 0xF0, PROXY_FLAGS = 0x148;
constexpr uint8_t IN_CM = 1;    // bit 0 of both flags: the length is in cm, not a part of the screen

struct Contact {
    uint8_t *light = nullptr;
    float theirs = 0;
    bool theirs_cm = false, held = false;

    static void write(uint8_t *at, size_t length_at, size_t flags_at, float length, bool cm) {
        float l;
        uint8_t f;
        if (!peek(at + length_at, l) || !peek(at + flags_at, f)) return;
        const uint8_t flags = cm ? f | IN_CM : f & ~IN_CM;
        if (l != length) poke(at + length_at, length);
        if (f != flags) WriteProcessMemory(GetCurrentProcess(), at + flags_at, &flags, 1, nullptr);
    }
    void frame(uint8_t *actor, float cm, const char *name) {
        uint8_t *now = nullptr, *proxy = nullptr, *owner = nullptr;
        float length = 0;
        uint8_t flags = 0;
        if (!peek(actor + ACTOR_LIGHT, now) || !peek(now + LIGHT_CONTACT, length) || !peek(now + LIGHT_FLAGS, flags)) return;
        if (!(length >= 0 && length < 1000)) return;        // not what we think it is
        if (now != light) {
            light = now;
            held = false;
            log("%s: contact shadows of the game %.3f", name, length);
        }
        if (cm > 0 && !held) {
            const bool ours = length == cm && (flags & IN_CM);      // still there from before
            theirs = ours ? 0 : length;
            theirs_cm = !ours && (flags & IN_CM);
            held = true;
        }
        if (!held) return;
        const float want = cm > 0 ? cm : theirs;
        const bool want_cm = cm > 0 || theirs_cm;
        write(light, LIGHT_CONTACT, LIGHT_FLAGS, want, want_cm);
        if (peek(light + LIGHT_PROXY, proxy) && proxy && peek(proxy + PROXY_LIGHT, owner) && owner == light)
            write(proxy, PROXY_CONTACT, PROXY_FLAGS, want, want_cm);
        if (cm <= 0) held = false;
    }
} g_contact[2];
bool g_contact_known = false;       // the game has the lights laid out as above

void light_frame(int mode) {
    static uint8_t *known = nullptr;
    static Scaled sun, sky;
    uint8_t *engine = nullptr, *tod = nullptr;
    float a = 0, b = 0;
    if (!peek(g_engine, engine) || !peek(engine + ENGINE_TOD, tod) || !peek(tod + TOD_SUN, a) || !peek(tod + TOD_SKY, b)) return;
    if (!(a > 0.01f && a < 1e6f && b > 0.001f && b < 1e4f)) return;     // not started yet, or not what we think it is
    if (tod != known) {
        // the previous one gets its own values back, or it would be multiplied twice if the game returns to it
        float v;
        if (known && peek(known + TOD_SUN, v) && v == sun.ours) poke(known + TOD_SUN, sun.theirs);
        if (known && peek(known + TOD_SKY, v) && v == sky.ours) poke(known + TOD_SKY, sky.theirs);
        sun = sky = Scaled();
        known = tod;
        log("sun %.3f, sky light %.3f", a, b);
    }
    const Contrast c = contrast_of(mode, g_strength, *g_hours + *g_minutes / 60.0f);
    const float na = sun.next(a, c.sun), nb = sky.next(b, c.sky);
    if (na != a) poke(tod + TOD_SUN, na);
    if (nb != b) poke(tod + TOD_SKY, nb);
    for (int i = 0; g_contact_known && i < 2; ++i) {
        uint8_t *actor = nullptr;
        if (peek(tod + TOD_LIGHTS[i], actor) && actor) g_contact[i].frame(actor, CONTACT[mode], i ? "moon" : "sun");
    }
}

const uint8_t *find_unique(const Image &x, const char *pattern) {
    int p[64], n = 0;
    for (const char *s = pattern; *s && n < 64; s += s[2] ? 3 : 2) p[n++] = *s == '?' ? -1 : (int)strtol(std::string(s, 2).c_str(), nullptr, 16);
    const uint8_t *found = nullptr;
    for (const uint8_t *c = x.text, *end = c + x.text_size - n; c < end; ++c) {
        c = (const uint8_t *)memchr(c, p[0], end - c);
        if (!c) break;
        int k = 1;
        while (k < n && (p[k] < 0 || c[k] == p[k])) ++k;
        if (k < n) continue;
        if (found) return nullptr;
        found = c;
    }
    return found;
}
bool find_light(const Image &x) {
    const uint8_t *update = find_unique(x, "4C 8B DC 55 56 49 8D 6B A1 48 81 EC C8 00 00 00 45 0F 29 4B A8 48 8B 05 ?? ?? ?? ?? 48 33 C4 48 89 45 D7");
    // without its first bytes, which the ModLab weather replaces
    const uint8_t *weather = find_unique(x, "F6 05 ?? ?? ?? ?? 0F 44 0F 29 64 24 50 48 89 58 10 48 89 70 18 48 89 78 F8 4C 89 78 E8");
    if (!update || !weather) return false;
    weather -= 10;
    const uint8_t *e = update + 0xE2, *m = weather + 0x5E, *h = weather + 0x5D3;
    if (memcmp(e, "\x48\x8B\x0D", 3) || memcmp(update + 0x2F4, "\x48\x8B\xB9\x88\x06\x00\x00", 7) || memcmp(m, "\x0F\xB6\x05", 3) || memcmp(h, "\x0F\xB6\x35", 3)) return false;
    const auto target = [](const uint8_t *insn) { int32_t r; memcpy(&r, insn + 3, 4); return insn + 7 + r; };
    g_engine = (uint8_t *const *)target(e);
    g_minutes = target(m);
    g_hours = target(h);
    // the constructor of the proxy copies both numbers, and the scene keeps the proxy in the light
    g_contact_known = find_unique(x, "8B 82 58 02 00 00 89 83 F0 00 00 00") && find_unique(x, "32 82 5C 02 00 00 8B D6 24 01 32 83 48 01 00 00") &&
                      find_unique(x, "FF 90 B0 05 00 00 48 8B F0 48 85 C0 0F 84 ?? ?? ?? ?? 48 89 83 B8 02 00 00");
    if (!g_contact_known) log("no contact shadows: this version of the game has its lights in another way");
    return true;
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
    static const char *const names[MODES] = {" light-0-game", " light-1-modlab", " light-2-full", " light-3-lite"};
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
        set_mode(NEXT[g_mode]);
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
    light_frame(g_mode);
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
    for (int m : {GAME, LITE, LIGHT, FULL}) {
        if (m != GAME) ImGui::SameLine();
        if (ImGui::RadioButton(mode_name(m), g_mode == m) && g_shot < 0) { set_mode(m); save_mode(); }
    }
    if (ImGui::SliderFloat(tr("Schaduwen en zon", "Shadows and sun"), &g_strength, 0, 1.5f, "%.2f")) g_strength = std::clamp(g_strength, 0.0f, 1.5f);
    if (ImGui::IsItemDeactivatedAfterEdit()) WritePrivateProfileStringW(L"light", L"strength", std::to_wstring((int)(g_strength * 100)).c_str(), ini().c_str());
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
    return find_light(x) ? nullptr : "time of day";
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
        g_strength = std::clamp((int)GetPrivateProfileIntW(L"light", L"strength", 100, ini().c_str()), 0, 150) / 100.0f;
        if (crashed_last_time()) log("ModLab light: skipped once, because the game ended right after the last start"), g_problem = tr("overgeslagen, omdat de game de vorige keer vlak na het starten stopte. Volgende start doet het weer mee",
                                                "skipped once, because the game ended right after the last start");
        else if (const char *missing = find_all()) log("ModLab light: not active, missing: %s", missing), g_problem = std::string("missing ") + missing;
        if (g_problem.empty()) log("ModLab light: ready");
        reshade::register_event<reshade::addon_event::reshade_present>(on_present);
        reshade::register_event<reshade::addon_event::reshade_overlay>(on_overlay);
        reshade::register_overlay(nullptr, draw);
    } else if (reason == DLL_PROCESS_DETACH) {
        running_well();         // a crash does not come here
        reshade::unregister_addon(module);
    }
    return TRUE;
}
